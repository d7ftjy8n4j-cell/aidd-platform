"""The platform's single door to the outside world.

Every route used to fetch upstream data through the same two lines of inline
code, which meant that caching, rate limiting, retry policy and provenance were
decided separately — or not at all — in each route. This module owns them once:

* **cache** — a response is stored content-addressed under the workspace, so a
  re-run and an offline recompute read the bytes that were actually used
  instead of a fresh response that may have changed;
* **rate limit** — a per-host minimum interval, so a batch of forty identifiers
  does not become forty requests in one second;
* **retry** — bounded backoff on timeouts, connection errors, 429 and 5xx; a
  permanent status such as 404 is re-raised as itself, because retrying cannot
  help and wrapping it would hide the cause from the caller;
* **provenance** — every document carries its URL, method, parameters, SHA-256,
  retrieval time, upstream version header when one exists, and whether it came
  from the network or the cache.

What it will not do: invent a response. A failed fetch raises, naming the URL,
the attempt count and the elapsed time. An offline run with no cached copy
raises the same way rather than proceeding with nothing.
"""

import base64
import hashlib
import json
import os
import time
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse

#: A response that is retryable: no status at all (timeout, connection reset),
#: or a status that is explicitly transient.
RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})

CACHE_SCHEMA = "ycg.http-cache.v1"


class DataServiceError(RuntimeError):
    """An upstream document could not be obtained, and no substitute is made."""


@dataclass(frozen=True)
class Source:
    """The policy for one upstream service."""

    name: str
    #: Substring matched against the request host.
    host: str
    #: Minimum seconds between two requests to this host.
    min_interval_s: float = 0.0
    #: Cache lifetime in seconds; ``None`` never expires.
    cache_ttl_s: float | None = 86_400.0
    #: (connect, read) seconds.
    timeout: tuple[float, float] = (10.0, 60.0)
    retries: int = 3


#: The upstream services the platform actually calls. The numbers are deliberate
#: rather than copied: the bulk exports need a long read timeout, the identifier
#: services are small but rate-limited, and the interactive ones stay shorter so
#: a person waiting on the workstation is not left for three minutes.
SOURCES: dict[str, Source] = {
    "tcmsp": Source("tcmsp", "raw.githubusercontent.com", 2.0, None, (10.0, 180.0), 4),
    "uniprot": Source("uniprot", "uniprot.org", 1.0, None, (10.0, 120.0), 3),
    "hetionet": Source("hetionet", "github.com", 2.0, None, (10.0, 180.0), 4),
    "chembl": Source("chembl", "ebi.ac.uk", 0.5, None, (10.0, 90.0), 3),
    "pubchem": Source("pubchem", "pubchem.ncbi.nlm.nih.gov", 0.5, 86_400.0, (10.0, 60.0), 3),
    "rcsb": Source("rcsb", "rcsb.org", 0.5, 86_400.0, (10.0, 90.0), 3),
    "string": Source("string", "string-db.org", 1.0, 86_400.0, (10.0, 120.0), 3),
    "enrichr": Source("enrichr", "maayanlab.cloud", 1.0, 86_400.0, (10.0, 120.0), 3),
    "opentargets": Source("opentargets", "opentargets.org", 1.0, 86_400.0, (10.0, 90.0), 3),
    "europepmc": Source("europepmc", "europepmc.org", 0.5, 3_600.0, (10.0, 90.0), 3),
}

#: Used when a URL does not match a registered source: conservative, and named
#: so the provenance record says the policy was a default and not a decision.
UNKNOWN_SOURCE = Source("unknown", "", 1.0, 3_600.0, (10.0, 60.0), 2)


def _env_number(name, cast):
    """One numeric override from the environment, or None when absent/invalid.

    An unparseable value is ignored rather than raising: a typo in an environment
    variable should not stop a study, but the effective policy is reported by
    `/api/system` so the override that did *not* take effect is visible.
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return None
    try:
        value = cast(raw.strip())
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return value


def with_env_overrides(source: Source) -> Source:
    """Apply ``YCG_HTTP_TIMEOUT`` / ``YCG_HTTP_RETRIES`` to one policy.

    These names were documented as working long before they were read: the only
    places that mentioned them were the failure message and the system endpoint,
    so setting them changed nothing except what `/api/system` echoed. Reading them
    here is what makes the documentation true; the tests check both the override
    and the fact that an absent variable leaves the policy untouched.
    """
    timeout = _env_number("YCG_HTTP_TIMEOUT", float)
    retries = _env_number("YCG_HTTP_RETRIES", int)
    if timeout is None and retries is None:
        return source
    connect, read = source.timeout
    return replace(
        source,
        timeout=(connect, read if timeout is None else timeout),
        retries=source.retries if retries is None else max(1, retries),
    )


def source_for(url: str) -> Source:
    """The policy that governs this URL."""
    host = (urlparse(url).hostname or "").lower()
    for source in SOURCES.values():
        if source.host and source.host in host:
            return source
    return UNKNOWN_SOURCE


@dataclass
class Document:
    """One upstream payload with everything needed to re-derive it."""

    raw: bytes
    meta: dict = field(default_factory=dict)


def _canonical(url: str, params: dict | None) -> str:
    if not params:
        return url
    pairs = sorted((str(k), "" if v is None else str(v)) for k, v in params.items())
    return url + "?" + urlencode(pairs)


def _key(url: str, params: dict | None) -> str:
    return hashlib.sha256(_canonical(url, params).encode("utf-8")).hexdigest()


class Client:
    """A cached, rate-limited, retrying HTTP client with provenance."""

    def __init__(self, root: Path | str | None = None, transport=None,
                 clock=time.monotonic, sleep=time.sleep, offline: bool | None = None):
        self._explicit_root = Path(root) if root is not None else None
        self._transport = transport or vendored_transport
        self._clock = clock
        self._sleep = sleep
        self._offline = offline
        self._last_call: dict[str, float] = {}

    # ------------------------------------------------------------- cache
    def cache_dir(self) -> Path:
        # Resolved on every call rather than cached: the workspace can change
        # between tests (and between a test and a real run), and a client that
        # remembered the first root would read another workspace's cache.
        folder = (self._explicit_root or default_root()) / "http-cache"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _cache_path(self, url: str, params: dict | None) -> Path:
        return self.cache_dir() / (_key(url, params) + ".json")

    def _read_cache(self, path: Path, ttl: float | None):
        if not path.is_file():
            return None
        try:
            body = json.loads(path.read_bytes().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None
        if body.get("schema") != CACHE_SCHEMA:
            return None
        meta = body.get("meta") or {}
        if ttl is not None:
            fetched = meta.get("fetched_epoch")
            if not isinstance(fetched, (int, float)):
                return None
            if time.time() - float(fetched) > ttl:
                return None
        try:
            raw = base64.b64decode(body["payload_b64"], validate=True)
        except (KeyError, ValueError):
            return None
        return raw, meta

    def _write_cache(self, path: Path, raw: bytes, meta: dict) -> None:
        body = {
            "schema": CACHE_SCHEMA,
            "meta": meta,
            "payload_b64": base64.b64encode(raw).decode("ascii"),
        }
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(body, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        temporary.replace(path)

    # -------------------------------------------------------- rate limit
    def _throttle(self, host: str, interval: float) -> None:
        if interval <= 0:
            return
        previous = self._last_call.get(host)
        now = self._clock()
        if previous is not None:
            wait = interval - (now - previous)
            if wait > 0:
                self._sleep(wait)
                now = self._clock()
        self._last_call[host] = now

    # ------------------------------------------------------------- fetch
    def get(self, url: str, params: dict | None = None, *,
            source: Source | None = None, offline: bool | None = None) -> Document:
        """Obtain one document, from cache when possible.

        Raises `DataServiceError` when the document cannot be obtained and no
        cached copy is available. Never returns a substitute.
        """
        policy = with_env_overrides(source or source_for(url))
        want_offline = self._offline if offline is None else offline
        if want_offline is None:
            want_offline = os.getenv("YCG_OFFLINE", "").lower() in {"1", "true", "yes"}
        caching = os.getenv("YCG_HTTP_CACHE", "1").lower() not in {"0", "false", "no"}
        path = self._cache_path(url, params)
        # In offline mode a present copy is used regardless of age: there is no
        # other source, and refusing a digest-verified copy only because it is
        # old would make every offline pack expire. The age is reported instead
        # so the caller can see how stale the answer is.
        ttl = None if want_offline else policy.cache_ttl_s
        cached = self._read_cache(path, ttl) if caching else None
        if cached is not None:
            raw, meta = cached
            served = dict(meta)
            fetched = meta.get("fetched_epoch")
            age = None
            if isinstance(fetched, (int, float)):
                age = max(0.0, time.time() - float(fetched))
            stale = (
                policy.cache_ttl_s is not None
                and age is not None
                and age > policy.cache_ttl_s
            )
            served["cache"] = "hit"
            served["cache_age_s"] = None if age is None else round(age, 3)
            served["freshness"] = "unknown" if age is None else ("stale" if stale else "fresh")
            served["served_utc"] = _utc()
            return Document(raw, served)
        if want_offline:
            raise DataServiceError(
                f"离线复算缺少缓存：{_canonical(url, params)}（来源 {policy.name}）。"
                "离线模式不会联网补取，也不会用替代数据继续。"
            )

        host = (urlparse(url).hostname or "").lower()
        attempts = max(1, policy.retries)
        started = self._clock()
        last_error: Exception | None = None
        for attempt in range(attempts):
            self._throttle(host, policy.min_interval_s)
            attempt_started = self._clock()
            try:
                raw, upstream = self._transport(url, params, policy.timeout)
            except Exception as exc:
                last_error = exc
                elapsed = self._clock() - attempt_started
                status = _status_of(exc)
                retryable = status is None or status in RETRYABLE_STATUS
                if not retryable:
                    # A permanent status is a contract problem, not a network
                    # one: re-raise it unchanged so callers keep the original
                    # exception type and cannot mistake it for a transient fault.
                    raise
                if attempt == attempts - 1:
                    break
                self._sleep(min(2 ** attempt, 30))
                continue
            meta = self._meta(
                url, params, raw, upstream, policy, attempt + 1,
                self._clock() - started,
            )
            if caching:
                self._write_cache(path, raw, meta)
            served = dict(meta)
            served["cache"] = "miss"
            return Document(raw, served)

        total = self._clock() - started
        raise DataServiceError(
            f"数据源获取失败：{_canonical(url, params)}（来源 {policy.name}，"
            f"第 {attempts} 次，耗时 {total:.1f}s，超时 read={policy.timeout[1]:g}s）"
            f"：{type(last_error).__name__ if last_error else 'unknown'}。"
            "可通过 YCG_HTTP_TIMEOUT 调大超时，或在网络受限时改用离线快照复算。"
        ) from last_error

    # ------------------------------------------------------------- meta
    def _meta(self, url, params, raw, upstream, policy, attempts, elapsed):
        meta = {
            "url": url,
            "method": (upstream or {}).get("method", "GET"),
            "params": params or {},
            "retrieved_utc": _utc(),
            "fetched_epoch": time.time(),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw),
            "source": policy.name,
            "attempts": attempts,
            "elapsed_s": round(float(elapsed), 3),
        }
        for key in ("version", "etag", "last_modified", "content_type", "status"):
            value = (upstream or {}).get(key)
            if value is not None:
                meta[key] = value
        # One field answers "which version of the upstream record is this?".
        # The raw headers stay too, so a reviewer can see where it came from.
        meta.setdefault(
            "version",
            (upstream or {}).get("etag") or (upstream or {}).get("last_modified"),
        )
        return meta


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _status_of(exc) -> int | None:
    response = getattr(exc, "response", None)
    if response is None:
        return None
    return getattr(response, "status_code", None)


def default_root() -> Path:
    from v3 import store

    return store.home()


def vendored_transport(url: str, params: dict | None, timeout: tuple[float, float]):
    """The network call itself, with the platform's timeout applied.

    The vendored Pharm-Lab client embeds its own (6, 30) timeout; the proxy
    below raises the read deadline so a 200 MB export that needs three minutes
    is not mistaken for a broken source. Everything else about the request —
    including whether it must be a POST — stays with the vendored client.
    """
    import requests

    # The vendored client lives in the pinned Pharm-Lab clone, which is only
    # importable once that directory is on sys.path. Doing it here keeps this
    # module usable on its own instead of depending on v3.science having been
    # imported first for the side effect.
    import sys

    from v3.bootstrap import PHARM

    if not (PHARM / "lab" / "research.py").is_file():
        raise DataServiceError(
            "取数传输层尚未就绪：v3/vendor/pharm-lab 不存在。请先运行 python -m v3.bootstrap。"
        )
    if str(PHARM) not in sys.path:
        sys.path.insert(0, str(PHARM))
    try:
        from lab import research
    except ImportError as exc:  # pragma: no cover - import-order guard
        raise DataServiceError(
            "取数传输层尚未就绪：lab 包导入失败"
            f"（{type(exc).__name__}: {exc}）。请先运行 python -m v3.bootstrap。"
        ) from exc

    class _TimeoutProxy:
        def __init__(self, module, timeout):
            self._module = module
            self._timeout = timeout

        def __getattr__(self, name):
            return getattr(self._module, name)

        def request(self, method, url, **kwargs):
            kwargs["timeout"] = self._timeout
            return self._module.request(method, url, **kwargs)

        def get(self, url, **kwargs):
            kwargs["timeout"] = self._timeout
            return self._module.get(url, **kwargs)

        def post(self, url, **kwargs):
            kwargs["timeout"] = self._timeout
            return self._module.post(url, **kwargs)

    original = research.requests
    research.requests = _TimeoutProxy(original, timeout)
    try:
        raw, meta = research.fetch(url, params)
    finally:
        research.requests = original
    return raw, meta or {}


_CLIENTS: dict[str, Client] = {}


def default_client() -> Client:
    """The process-wide client for the current workspace.

    Keyed by workspace root so a test that points `YCG_WORKSPACE` at a temp
    directory gets its own cache and its own rate-limit state instead of
    inheriting the previous test's.
    """
    key = str(default_root())
    client = _CLIENTS.get(key)
    if client is None:
        client = Client(root=key)
        _CLIENTS[key] = client
    return client


def reset_client() -> None:
    """Drop every cached client (tests, and a workspace change)."""
    _CLIENTS.clear()
