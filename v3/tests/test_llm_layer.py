"""The model layer: provider choice, cost accounting, and the tool registry.

No network and no real model here: a scripted transport plays the service, so
these tests assert the platform's own rules — which provider is chosen, what a
call costs, what the model is allowed to ask for, and how many turns it gets.
"""

import json

import pytest
import requests

from v3 import planner, providers, toolregistry

ENV_BASE = {"YCG_LLM_MODEL": "", "YCG_LLM_BASE_URL": ""}


def env(**values):
    base = dict(ENV_BASE)
    base.update({k: v for k, v in values.items() if v is not None})
    return base


def completion(calls=None, finish="tool_calls", usage=None, model="test-model"):
    message = {"content": ""}
    if calls is not None:
        message["tool_calls"] = calls
    return {
        "id": "resp-1",
        "model": model,
        "usage": usage if usage is not None else {"prompt_tokens": 10, "completion_tokens": 5,
                                                  "total_tokens": 15},
        "choices": [{"finish_reason": finish, "message": message}],
    }


def call(name, arguments="{}", call_id="call-1"):
    return {"id": call_id, "type": "function",
            "function": {"name": name, "arguments": arguments}}


class Scripted:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.bodies = []

    def __call__(self, url, body, headers, timeout):
        self.bodies.append(body)
        if not self.responses:
            raise AssertionError("more model calls than scripted")
        return self.responses.pop(0)


# ---------------------------------------------------------------- providers


def test_an_explicit_provider_wins(monkeypatch):
    monkeypatch.setenv("YCG_LLM_PROVIDER", "openai")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-deepseek")
    provider = providers.resolve()
    assert provider.name == "openai"
    assert provider.base_url == providers.PRESETS["openai"]["base_url"]


def test_an_unknown_provider_name_is_an_error_not_a_fallback(monkeypatch):
    monkeypatch.setenv("YCG_LLM_PROVIDER", "anthropic")
    with pytest.raises(providers.ProviderError) as exc:
        providers.resolve()
    assert "anthropic" in str(exc.value)


def test_a_present_key_selects_its_service(monkeypatch):
    monkeypatch.delenv("YCG_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-deepseek")
    assert providers.resolve().name == "deepseek"


def test_without_any_key_the_local_server_is_used(monkeypatch):
    monkeypatch.delenv("YCG_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    provider = providers.resolve()
    assert provider.name == "local"
    assert provider.base_url.startswith("http://127.0.0.1")


def test_the_description_never_carries_the_key(monkeypatch):
    monkeypatch.setenv("YCG_LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-very-secret")
    described = providers.resolve().describe()
    assert described["key_present"] is True
    assert "sk-very-secret" not in json.dumps(described)


# ------------------------------------------------------------------ ledger


def test_a_call_spends_the_budget_and_leaves_a_record(tmp_path):
    provider = providers.Provider("local", "http://x/v1", "m", None)
    ledger = providers.Ledger(root=tmp_path, budget=1000)
    answer = providers.chat(provider, [{"role": "user", "content": "hi"}],
                            transport=Scripted(completion()), ledger=ledger)
    assert answer["usage"]["total_tokens"] == 15
    assert ledger.spent() == 15
    assert ledger.remaining() == 985
    lines = (tmp_path / "llm-ledger.jsonl").read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    assert entry["provider"] == "local"
    assert entry["total_tokens"] == 15
    assert entry["budget"] == 1000


def test_an_exhausted_budget_refuses_the_call(tmp_path):
    provider = providers.Provider("local", "http://x/v1", "m", None)
    ledger = providers.Ledger(root=tmp_path, budget=10)
    transport = Scripted(completion(usage={"total_tokens": 10}))
    providers.chat(provider, [{"role": "user", "content": "hi"}],
                   transport=transport, ledger=ledger)
    with pytest.raises(providers.BudgetExceeded) as exc:
        providers.chat(provider, [{"role": "user", "content": "again"}],
                       transport=transport, ledger=ledger)
    assert "预算已用尽" in str(exc.value)


def test_a_transport_error_names_the_provider_and_model():
    provider = providers.Provider("deepseek", "http://x/v1", "deepseek-chat", "k")

    def boom(url, body, headers, timeout):
        raise requests.HTTPError("401 Client Error")

    with pytest.raises(providers.ProviderError) as exc:
        providers.chat(provider, [{"role": "user", "content": "hi"}], transport=boom)
    message = str(exc.value)
    assert "deepseek" in message and "deepseek-chat" in message
    assert "401" in message


# ---------------------------------------------------------------- registry


def test_the_builtin_tools_are_registered_with_authorities():
    toolregistry.clear()
    toolregistry.ensure_builtins()
    assert toolregistry.names() == ["describe_routes", "propose_plan"]
    assert toolregistry.tool("describe_routes").authority == toolregistry.READ
    assert toolregistry.tool("propose_plan").authority == toolregistry.PROPOSE


def test_the_schema_list_is_generated_from_the_registry():
    toolregistry.ensure_builtins()
    tools = {entry["name"]: entry for entry in toolregistry.schema_list()}
    assert set(tools) == {"describe_routes", "propose_plan"}
    assert tools["propose_plan"]["parameters"]["properties"]["route"]
    assert tools["describe_routes"]["parameters"]["additionalProperties"] is False


def test_an_unknown_tool_is_refused():
    toolregistry.ensure_builtins()
    with pytest.raises(toolregistry.UnknownTool) as exc:
        toolregistry.tool("approve")
    assert "未注册" in str(exc.value)


def test_an_execute_authority_cannot_be_registered():
    with pytest.raises(ValueError):
        toolregistry.register(
            toolregistry.Tool("run_shell", "x", {}, "execute", lambda _p: {})
        )


def test_malformed_arguments_are_reported_as_such():
    toolregistry.ensure_builtins()
    with pytest.raises(ValueError) as exc:
        toolregistry.dispatch("propose_plan", "{not json")
    assert "不是合法 JSON" in str(exc.value)


def test_the_read_tool_returns_the_real_route_list():
    toolregistry.ensure_builtins()
    result = toolregistry.dispatch("describe_routes", "{}")
    assert "md" in result["routes"]
    assert "redock" in result["routes"]


# ------------------------------------------------------------ the tool loop


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("YCG_LLM_PROVIDER", "local")
    return tmp_path


def test_a_read_tool_result_is_fed_back_before_the_plan(workspace):
    transport = Scripted(
        completion([call("describe_routes")]),
        completion([call("propose_plan",
                         json.dumps({"route": "target", "rationale": "核查参考物"}))]),
    )
    result = planner.propose("核查 EGFR 参考物", transport=transport)
    assert result["plan"]["route"] == "target"
    assert result["rounds"] == 2
    assert [entry["tool"] for entry in result["read_tool_calls"]] == ["describe_routes"]
    # The second request must carry the tool result, otherwise the model was
    # never told what it asked for.
    second = transport.bodies[1]["messages"]
    assert second[-1]["role"] == "tool"
    assert "routes" in second[-1]["content"]


def test_the_loop_stops_instead_of_asking_forever(workspace):
    transport = Scripted(
        completion([call("describe_routes")]),
        completion([call("describe_routes")]),
        completion([call("describe_routes")]),
    )
    with pytest.raises(RuntimeError) as exc:
        planner.propose("核查", transport=transport)
    assert "只读工具" in str(exc.value)


def test_an_unregistered_tool_stops_the_proposal(workspace):
    transport = Scripted(completion([call("approve")]))
    with pytest.raises(RuntimeError) as exc:
        planner.propose("核查", transport=transport)
    assert "未注册" in str(exc.value)


def test_a_truncated_answer_says_how_to_fix_it(workspace):
    transport = Scripted(completion(None, finish="length"))
    with pytest.raises(RuntimeError) as exc:
        planner.propose("核查", transport=transport)
    assert "YCG_LLM_MAX_TOKENS" in str(exc.value)


def test_the_proposal_records_what_it_cost(workspace):
    transport = Scripted(
        completion([call("propose_plan",
                         json.dumps({"route": "unsupported", "rationale": "无可用路线"}))])
    )
    result = planner.propose("随便说点什么", transport=transport)
    assert result["provider"]["provider"] == "local"
    assert result["usage"]["total_tokens"] == 15
    assert result["ledger"]["spent_after"] == 15
    assert (workspace / "llm-ledger.jsonl").is_file()


def test_the_model_endpoint_names_the_provider_without_the_key(workspace, monkeypatch):
    from fastapi.testclient import TestClient

    from v3.api import app

    monkeypatch.setenv("YCG_LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-should-not-appear")
    body = TestClient(app, base_url="http://localhost").get("/api/model").json()
    assert body["provider"]["provider"] == "deepseek"
    assert body["provider"]["key_present"] is True
    assert "sk-should-not-appear" not in json.dumps(body, ensure_ascii=False)
    authorities = {tool["name"]: tool["authority"] for tool in body["tools"]}
    assert authorities == {"describe_routes": "read", "propose_plan": "propose"}
    assert body["token_budget"] > 0
