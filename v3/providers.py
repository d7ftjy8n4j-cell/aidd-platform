"""LLM providers behind one interface, with a token ledger.

The platform talks to three kinds of model service: a hosted OpenAI-compatible
API, DeepSeek's API, and a local `llama.cpp` server. All three speak the same
chat-completions schema, so the interface here is one transport with a preset
per service — claiming three separate protocols would be dressing up one thing
as three.

What the module does decide, and each decision is visible:

* **which provider is used** — an explicit `YCG_LLM_PROVIDER`, else the first
  service whose key is present, else the local server. The resolved provider is
  returned with every response so a report can name it;
* **whether a call may be made at all** — a token budget (`YCG_LLM_TOKEN_BUDGET`,
  default 200 000 per workspace) is spent down by the recorded usage of each
  call. When it runs out the next call is refused instead of quietly continuing;
* **what was spent** — every call appends one JSON line to `llm-ledger.jsonl`
  in the workspace, so cost is auditable after the fact.

What it never does: invent a response, or retry a call that failed for a reason
retrying cannot fix (a 401 stays a 401).
"""

import json
import os
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

import requests

CALL_TIMEOUT = (10.0, 240.0)

#: Default ceiling for one workspace, in tokens. Chosen so a long research
#: session with a reasoning model stays in the low single-digit dollars.
DEFAULT_TOKEN_BUDGET = 200_000

#: One call's completion budget, overridable per call.
DEFAULT_MAX_TOKENS = 1600
MIN_MAX_TOKENS = 64
MAX_MAX_TOKENS = 32_000


class ProviderError(RuntimeError):
    """The model service could not answer, and no answer is invented."""


class BudgetExceeded(RuntimeError):
    """The workspace has spent its model budget."""


@dataclass(frozen=True)
class Provider:
    """One configured model service."""

    name: str
    base_url: str
    model: str
    api_key: str | None
    protocol: str = "openai-chat"
    supports_tools: bool = True

    @property
    def chat_url(self) -> str:
        return self.base_url.rstrip("/") + "/chat/completions"

    def headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def describe(self) -> dict:
        """What a report may say about this provider — never the key itself."""
        return {
            "provider": self.name,
            "model": self.model,
            "base_url": self.base_url,
            "protocol": self.protocol,
            "key_present": bool(self.api_key),
        }


#: The presets this platform knows. A service is "available" when its key
#: variable is set; the local server needs none.
PRESETS: dict[str, dict] = {
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "key_env": "DEEPSEEK_API_KEY",
        "model_env": "YCG_LLM_MODEL",
        "model": "deepseek-chat",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "key_env": "OPENAI_API_KEY",
        "model_env": "YCG_LLM_MODEL",
        "model": "gpt-4o-mini",
    },
    "local": {
        "base_url": "http://127.0.0.1:18081/v1",
        "key_env": None,
        "model_env": "YCG_LLM_MODEL",
        "model": "local",
    },
}


def resolve(env=None) -> Provider:
    """The provider to use, decided in a fixed and reported order.

    Order: an explicit `YCG_LLM_PROVIDER`; then the first preset whose key is
    present, in `PREFERENCE` order; then the local server. An explicit name
    that does not exist is an error — silently falling back would make a
    typing mistake look like a working configuration.
    """
    env = os.environ if env is None else env
    base_override = env.get("YCG_LLM_BASE_URL")

    explicit = (env.get("YCG_LLM_PROVIDER") or "").strip().lower()
    if explicit:
        if explicit not in PRESETS:
            raise ProviderError(
                f"未知的 LLM provider：{explicit!r}；可选：{', '.join(sorted(PRESETS))}"
            )
        chosen = explicit
    else:
        chosen = "local"
        for name in ("deepseek", "openai"):
            key_env = PRESETS[name]["key_env"]
            if key_env and (env.get(key_env) or "").strip():
                chosen = name
                break

    preset = PRESETS[chosen]
    key_env = preset["key_env"]
    key = (env.get(key_env) or "").strip() if key_env else None
    model = (env.get(preset["model_env"]) or "").strip() or preset["model"]
    base = (base_override or "").strip() or preset["base_url"]
    return Provider(name=chosen, base_url=base, model=model, api_key=key or None)


def max_tokens(env=None) -> int:
    """One call's completion ceiling, overridable via YCG_LLM_MAX_TOKENS."""
    env = os.environ if env is None else env
    raw = env.get("YCG_LLM_MAX_TOKENS")
    if raw is None or not str(raw).strip():
        return DEFAULT_MAX_TOKENS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_TOKENS
    return value if MIN_MAX_TOKENS <= value <= MAX_MAX_TOKENS else DEFAULT_MAX_TOKENS


def token_budget(env=None) -> int:
    env = os.environ if env is None else env
    raw = env.get("YCG_LLM_TOKEN_BUDGET")
    if raw is None or not str(raw).strip():
        return DEFAULT_TOKEN_BUDGET
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_TOKEN_BUDGET
    return value if value > 0 else DEFAULT_TOKEN_BUDGET


class Ledger:
    """Token spend for one workspace, written where it can be audited.

    The ledger is a file, not a counter in memory, so a restart does not reset
    the budget and a reviewer can add up what a study cost.
    """

    def __init__(self, root: Path | str | None = None, budget: int | None = None):
        self._root = Path(root) if root is not None else None
        self._budget = token_budget() if budget is None else int(budget)

    @property
    def path(self) -> Path:
        folder = self._root or _workspace()
        folder.mkdir(parents=True, exist_ok=True)
        return folder / "llm-ledger.jsonl"

    def spent(self) -> int:
        path = self.path
        if not path.is_file():
            return 0
        total = 0
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                total += int(json.loads(line).get("total_tokens") or 0)
            except (ValueError, TypeError):
                continue
        return total

    @property
    def budget(self) -> int:
        return self._budget

    def remaining(self) -> int:
        return max(0, self._budget - self.spent())

    def check(self) -> None:
        if self.spent() >= self._budget:
            raise BudgetExceeded(
                f"模型 token 预算已用尽（{self.spent()}/{self._budget}）。"
                "请调大 YCG_LLM_TOKEN_BUDGET，或改用规则路线继续研究。"
            )

    def record(self, provider: Provider, usage: dict | None, purpose: str) -> dict:
        usage = usage or {}
        prompt = int(usage.get("prompt_tokens") or 0)
        completion = int(usage.get("completion_tokens") or 0)
        total = int(usage.get("total_tokens") or (prompt + completion))
        entry = {
            "at": datetime.now(timezone.utc).isoformat(),
            "provider": provider.name,
            "model": provider.model,
            "purpose": purpose,
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": total,
            "spent_after": self.spent() + total,
            "budget": self._budget,
        }
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry


def _workspace() -> Path:
    from v3 import store

    return store.home()


def chat(provider: Provider, messages: list, tools: list | None = None,
         tool_choice="auto", transport=None, max_tokens_override: int | None = None,
         ledger: Ledger | None = None, purpose: str = "propose") -> dict:
    """One completion request, with the ledger charged for it."""
    if not provider.supports_tools and tools:
        raise ProviderError(f"provider {provider.name} 未声明工具调用支持")
    ledger = ledger or Ledger()
    ledger.check()

    body = {
        "model": provider.model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens_override or max_tokens(),
        "stream": False,
    }
    if tools:
        body["tools"] = [{"type": "function", "function": tool} for tool in tools]
        body["tool_choice"] = tool_choice

    send = transport or _post
    started = time.monotonic()
    try:
        raw = send(provider.chat_url, body, provider.headers(), CALL_TIMEOUT)
    except requests.RequestException as exc:
        raise ProviderError(
            f"模型服务不可达或拒绝请求（{provider.name} / {provider.model}，"
            f"耗时 {time.monotonic() - started:.1f}s）：{type(exc).__name__}: {exc}"
        ) from exc

    if "choices" not in raw:
        raise ProviderError(f"模型返回体缺少 choices（{provider.name}）：{str(raw)[:200]}")
    entry = ledger.record(provider, raw.get("usage"), purpose)
    return {"raw": raw, "provider": provider.describe(), "usage": raw.get("usage"),
            "ledger": entry, "request": body}


def _post(url, body, headers, timeout):
    response = requests.post(url, json=body, headers=headers, timeout=timeout)
    response.raise_for_status()
    return response.json()
