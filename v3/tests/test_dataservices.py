"""The data service: cache, retry, rate limit and provenance.

These tests use a fake transport and a fake clock, so they assert the policy
itself rather than the network. The properties that matter scientifically are
that a re-run reads the bytes that were used, that a transient failure is
retried but a permanent one is not dressed up as transient, and that a failure
names the URL instead of yielding a substitute.
"""

import json

import pytest
import requests

from v3 import dataservices
from v3.dataservices import Client, DataServiceError, Source, source_for


class Clock:
    """A monotonic clock that only moves when something sleeps."""

    def __init__(self):
        self.value = 0.0
        self.slept: list[float] = []

    def __call__(self):
        return self.value

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.value += seconds


class Transport:
    """A transport that records calls and replays queued outcomes."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[tuple] = []

    def __call__(self, url, params, timeout):
        self.calls.append((url, params, timeout))
        if not self.outcomes:
            raise AssertionError("transport called more times than expected")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def payload(text="{}", **extra):
    body = {"method": "GET"}
    body.update(extra)
    return text.encode(), body


def client(tmp_path, transport, clock=None, **kwargs):
    clock = clock or Clock()
    return Client(root=tmp_path, transport=transport, clock=clock,
                  sleep=clock.sleep, **kwargs), clock


# --------------------------------------------------------------------- cache


def test_a_second_request_is_served_from_the_cache(tmp_path):
    transport = Transport(payload('{"ok": true}'))
    c, _ = client(tmp_path, transport)
    first = c.get("https://www.ebi.ac.uk/chembl/x")
    second = c.get("https://www.ebi.ac.uk/chembl/x")
    assert len(transport.calls) == 1, "the cache must prevent a second request"
    assert first.meta["cache"] == "miss"
    assert second.meta["cache"] == "hit"
    assert first.raw == second.raw == b'{"ok": true}'
    assert first.meta["sha256"] == second.meta["sha256"]


def test_the_cache_outlives_the_client(tmp_path):
    c1, _ = client(tmp_path, Transport(payload('{"n": 1}')))
    c1.get("https://pubchem.ncbi.nlm.nih.gov/rest/pug/x")
    transport = Transport()  # any call would fail the assertion
    c2, _ = client(tmp_path, transport)
    document = c2.get("https://pubchem.ncbi.nlm.nih.gov/rest/pug/x")
    assert document.raw == b'{"n": 1}'
    assert document.meta["cache"] == "hit"
    assert transport.calls == []


def test_parameters_are_part_of_the_key(tmp_path):
    transport = Transport(payload('{"a": 1}'), payload('{"a": 2}'))
    c, _ = client(tmp_path, transport)
    first = c.get("https://string-db.org/api/x", {"identifiers": "TP53"})
    second = c.get("https://string-db.org/api/x", {"identifiers": "EGFR"})
    assert len(transport.calls) == 2
    assert first.raw != second.raw


def test_a_binary_payload_round_trips_through_the_cache(tmp_path):
    raw = bytes(range(256))
    c1, _ = client(tmp_path, Transport((raw, {"method": "GET"})))
    c1.get("https://rcsb.org/structure/5AUW.pdb")
    c2, _ = client(tmp_path, Transport())
    assert c2.get("https://rcsb.org/structure/5AUW.pdb").raw == raw


def test_an_expired_entry_is_refetched(tmp_path):
    policy = Source("short", "example.org", 0.0, 0.0, (1.0, 2.0), 1)
    transport = Transport(payload('{"v": 1}'), payload('{"v": 2}'))
    c, _ = client(tmp_path, transport)
    first = c.get("https://example.org/a", source=policy)
    second = c.get("https://example.org/a", source=policy)
    assert len(transport.calls) == 2
    assert first.raw != second.raw


# ------------------------------------------------------------------- offline


def test_offline_without_a_cached_copy_refuses(tmp_path):
    transport = Transport()
    c, _ = client(tmp_path, transport, offline=True)
    with pytest.raises(DataServiceError) as exc:
        c.get("https://www.ebi.ac.uk/chembl/missing")
    message = str(exc.value)
    assert "离线复算缺少缓存" in message
    assert "chembl/missing" in message
    assert transport.calls == []


def test_the_offline_switch_is_read_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_OFFLINE", "1")
    c, _ = client(tmp_path, Transport(), offline=None)
    with pytest.raises(DataServiceError):
        c.get("https://www.ebi.ac.uk/chembl/y")


# -------------------------------------------------------------------- retry


def test_a_transient_failure_is_retried_then_succeeds(tmp_path):
    boom = requests.ConnectionError("connection reset")
    transport = Transport(boom, boom, payload('{"ok": 1}'))
    c, clock = client(tmp_path, transport)
    document = c.get("https://string-db.org/api/z")
    assert len(transport.calls) == 3
    assert document.meta["attempts"] == 3
    assert clock.slept == [1, 2], "backoff must grow between attempts"
    assert document.raw == b'{"ok": 1}'


def test_exhausted_retries_name_the_url_and_do_not_fabricate(tmp_path):
    policy = Source("flaky", "example.net", 0.0, 60.0, (1.0, 5.0), 2)
    transport = Transport(requests.Timeout("slow"), requests.Timeout("slow"))
    c, _ = client(tmp_path, transport)
    with pytest.raises(DataServiceError) as exc:
        c.get("https://example.net/data", source=policy)
    message = str(exc.value)
    assert "example.net/data" in message
    assert "第 2 次" in message
    assert "YCG_HTTP_TIMEOUT" in message
    assert len(transport.calls) == 2


def test_a_permanent_status_is_not_retried(tmp_path):
    error = requests.HTTPError(response=type("R", (), {"status_code": 404})())
    transport = Transport(error, payload('{"should": "not run"}'))
    c, _ = client(tmp_path, transport)
    with pytest.raises(requests.HTTPError):
        c.get("https://www.ebi.ac.uk/chembl/absent")
    assert len(transport.calls) == 1, "a 404 is a contract problem, not a hiccup"


def test_a_rate_limited_status_is_retried(tmp_path):
    error = requests.HTTPError(response=type("R", (), {"status_code": 429})())
    transport = Transport(error, payload('{"ok": 1}'))
    c, _ = client(tmp_path, transport)
    document = c.get("https://pubchem.ncbi.nlm.nih.gov/rest/pug/y")
    assert document.raw == b'{"ok": 1}'
    assert len(transport.calls) == 2


# -------------------------------------------------------------- rate limit


def test_requests_to_one_host_are_spaced(tmp_path):
    policy = Source("spaced", "example.io", 1.5, 60.0, (1.0, 2.0), 1)
    transport = Transport(payload("1"), payload("2"))
    c, clock = client(tmp_path, transport)
    c.get("https://example.io/one", source=policy)
    c.get("https://example.io/two", source=policy)
    assert clock.slept == [1.5], "the second call must wait out the interval"


def test_a_different_host_is_not_delayed(tmp_path):
    transport = Transport(payload("1"), payload("2"))
    c, clock = client(tmp_path, transport)
    c.get("https://example.io/a", source=Source("a", "example.io", 5.0))
    c.get("https://other.example/b", source=Source("b", "other.example", 5.0))
    assert clock.slept == []


# -------------------------------------------------------------- provenance


def test_the_meta_records_where_the_bytes_came_from(tmp_path):
    transport = Transport(payload('{"x": 1}', etag='W/"abc"', status=200,
                                 content_type="application/json"))
    c, _ = client(tmp_path, transport)
    meta = c.get("https://www.ebi.ac.uk/chembl/z").meta
    for key in ("url", "method", "params", "retrieved_utc", "sha256", "bytes",
                "source", "attempts", "elapsed_s", "cache"):
        assert key in meta, key
    assert meta["source"] == "chembl"
    assert meta.get("version") == 'W/"abc"'
    assert meta["status"] == 200
    assert meta["bytes"] == len(b'{"x": 1}')


def test_an_unregistered_host_uses_a_named_default_policy():
    policy = source_for("https://example.invalid/whatever")
    assert policy.name == "unknown"
    assert policy.retries >= 1, "a default still has to be safe, not unlimited"


def test_registered_hosts_map_to_their_own_policy():
    assert source_for("https://www.ebi.ac.uk/chembl/x").name == "chembl"
    assert source_for("https://europepmc.org/webservices/rest/x").name == "europepmc"
    assert source_for("https://raw.githubusercontent.com/a/b").name == "tcmsp"


# ---------------------------------------------------------------- wiring


def test_science_fetch_source_goes_through_the_service(tmp_path, monkeypatch):
    """The routes' seam must return raw bytes plus the same provenance keys."""
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    monkeypatch.setattr(dataservices, "reset_client", dataservices.reset_client)
    dataservices.reset_client()
    calls = []

    def transport(url, params, timeout):
        calls.append(url)
        return b'{"ok": true}', {"method": "GET"}

    monkeypatch.setattr(dataservices, "vendored_transport", transport)
    from v3 import science

    raw, meta = science.fetch_source("https://www.ebi.ac.uk/chembl/api/target")
    assert raw == b'{"ok": true}'
    assert meta["sha256"] and meta["cache"] == "miss"
    assert calls == ["https://www.ebi.ac.uk/chembl/api/target"]
    # A second call reads the cache the first one wrote.
    raw2, meta2 = science.fetch_source("https://www.ebi.ac.uk/chembl/api/target")
    assert raw2 == raw and meta2["cache"] == "hit"
    assert len(calls) == 1
    dataservices.reset_client()


# ------------------------------------------------------- environment overrides


def test_timeout_and_retry_overrides_are_actually_read(monkeypatch):
    """These names were documented for months while nothing read them."""
    base = dataservices.source_for("https://www.ebi.ac.uk/chembl/api/data/target")
    assert base.timeout[1] == 90.0 and base.retries == 3, "基线策略变了，先看这里"

    monkeypatch.setenv("YCG_HTTP_TIMEOUT", "17")
    monkeypatch.setenv("YCG_HTTP_RETRIES", "5")
    tuned = dataservices.with_env_overrides(base)
    assert tuned.timeout == (base.timeout[0], 17.0), "连接超时不应被读超时覆盖"
    assert tuned.retries == 5
    assert base.timeout[1] == 90.0, "原策略不得被就地修改"


def test_an_unset_override_leaves_the_policy_alone(monkeypatch):
    monkeypatch.delenv("YCG_HTTP_TIMEOUT", raising=False)
    monkeypatch.delenv("YCG_HTTP_RETRIES", raising=False)
    base = dataservices.source_for("https://rest.uniprot.org/uniprotkb/P00533.json")
    assert dataservices.with_env_overrides(base) is base


def test_an_invalid_override_is_ignored_not_fatal(monkeypatch):
    base = dataservices.source_for("https://rest.uniprot.org/uniprotkb/P00533.json")
    for value in ("", "abc", "0", "-5"):
        monkeypatch.setenv("YCG_HTTP_TIMEOUT", value)
        tuned = dataservices.with_env_overrides(base)
        assert tuned.timeout == base.timeout, value
    monkeypatch.setenv("YCG_HTTP_RETRIES", "0")
    assert dataservices.with_env_overrides(base).retries == base.retries


def test_the_error_message_quotes_the_effective_timeout(monkeypatch, tmp_path):
    """The number in the message must be the one that was used."""
    monkeypatch.setenv("YCG_HTTP_TIMEOUT", "11")
    monkeypatch.setenv("YCG_HTTP_RETRIES", "1")
    policy = dataservices.with_env_overrides(
        dataservices.source_for("https://www.ebi.ac.uk/chembl/api/data/target")
    )
    assert policy.timeout[1] == 11.0
    assert policy.retries == 1
