"""Tests for the eight professional roles.

Two properties carry the weight here:

* a role can only call what it was given — checked on the way out (tool list
  filtered) and on the way back (every call re-validated);
* prose and evidence stay in separate fields, so nothing the model wrote can be
  mistaken for a platform computation.

No network is used: the provider transport is injected, which is also how a real
model's shape is verified without a key.
"""

import json
from pathlib import Path

import pytest

from v3 import agents, providers, toolregistry


def provider() -> providers.Provider:
    return providers.Provider(
        name="stub", base_url="http://127.0.0.1:1/v1", model="stub", api_key=None
    )


def transport_returning(*, content=None, tool_calls=None):
    message = {}
    if content is not None:
        message["content"] = content
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    raw = {"choices": [{"message": message}], "usage": {"total_tokens": 11}}

    def send(url, body, headers, timeout):  # signature of providers._post
        send.last_request = {"url": url, "body": body}
        return raw

    send.last_request = None
    return send


def call(name, arguments):
    return {
        "id": "call-1",
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


# ----------------------------------------------------------------- identity


def test_eight_roles_are_declared_with_unique_ids():
    roles = agents.roles()
    assert len(roles) == 8
    assert len({role["id"] for role in roles}) == 8
    assert {role["id"] for role in roles} == {
        "literature", "hypothesis", "pharmacology", "omics",
        "drug_discovery", "structure", "wet_lab", "reviewer",
    }
    assert all(role["purpose"] for role in roles)


def test_every_allowlist_entry_really_exists():
    """A role listing a non-existent tool must fail, not silently never use it."""
    agents.ensure_ready()
    available = set(toolregistry.names())
    for role in agents.ROLES:
        assert role.allowed_tools <= available


def test_unknown_role_is_named_in_the_error():
    with pytest.raises(agents.RoleError) as excinfo:
        agents.get("philosopher")
    assert "philosopher" in str(excinfo.value)


# ------------------------------------------------------------ tool isolation


def test_reviewer_cannot_see_propose_plan():
    names = {item["name"] for item in agents.tools_for("reviewer")}
    assert "propose_plan" not in names
    assert "describe_routes" in names


def test_hypothesis_can_see_propose_plan():
    names = {item["name"] for item in agents.tools_for("hypothesis")}
    assert "propose_plan" in names


def test_reviewer_asking_for_propose_plan_is_refused(tmp_path, monkeypatch):
    """Hiding the tool is not enough; the call comes back and must be rejected."""
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    transport = transport_returning(
        tool_calls=[call("propose_plan", {"route": "target", "rationale": "x",
                                          "hypotheses": [], "discrimination": ""})]
    )
    with pytest.raises(agents.RoleError) as excinfo:
        agents.run("reviewer", "审查这份计划", provider=provider(), transport=transport)
    assert "不允许" in str(excinfo.value)
    assert "propose_plan" in str(excinfo.value)


def test_unregistered_tool_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    transport = transport_returning(tool_calls=[call("delete_everything", {})])
    with pytest.raises(agents.RoleError) as excinfo:
        agents.run("pharmacology", "随便算点东西", provider=provider(), transport=transport)
    assert "delete_everything" in str(excinfo.value)


# --------------------------------------------------------------- execution


def test_allowed_tool_runs_and_returns_platform_data(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    transport = transport_returning(
        content="先看平台支持哪些路线。",
        tool_calls=[call("describe_routes", {})],
    )
    result = agents.run(
        "literature", "平台能跑哪些研究路线？", provider=provider(), transport=transport
    )
    assert result["role"] == "literature"
    assert result["text"] == "先看平台支持哪些路线。"
    assert len(result["tool_calls"]) == 1
    routes = result["tool_calls"][0]["result"]["routes"]
    assert len(routes) == 13
    assert "gnn" in routes


def test_propose_plan_produces_a_reviewable_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    plan = {"route": "target", "rationale": "核查 EGFR 参考分子",
            "hypotheses": [], "discrimination": ""}
    transport = transport_returning(tool_calls=[call("propose_plan", plan)])
    result = agents.run(
        "hypothesis", "核查人类 EGFR 的参考分子记录", provider=provider(), transport=transport
    )
    assert result["tool_calls"][0]["result"]["plan"]["route"] == "target"


def test_bad_tool_arguments_surface_as_a_role_error(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    broken = {"id": "c", "type": "function",
              "function": {"name": "propose_plan", "arguments": "{not json"}}
    transport = transport_returning(tool_calls=[broken])
    with pytest.raises(agents.RoleError) as excinfo:
        agents.run("hypothesis", "给个计划", provider=provider(), transport=transport)
    assert "参数" in str(excinfo.value)


# ------------------------------------------------------- honesty of the output


def test_plain_text_reply_is_marked_unverified(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    transport = transport_returning(content="我认为这个靶点值得研究。")
    result = agents.run("omics", "这个数据够吗", provider=provider(), transport=transport)
    assert result["tool_calls"] == []
    assert result["text"].startswith("我认为")
    assert "未经核对" in result["caveat"]
    assert "不能取自 text" in result["caveat"]


def test_empty_question_is_refused():
    with pytest.raises(agents.RoleError):
        agents.run("literature", "   ", provider=provider(),
                   transport=transport_returning(content="x"))


def test_the_call_is_recorded_in_the_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    transport = transport_returning(tool_calls=[call("describe_routes", {})])
    result = agents.run("structure", "有哪些路线", provider=provider(), transport=transport)
    assert result["ledger"], "调用必须记账"
    ledger = Path(tmp_path) / "llm-ledger.jsonl"
    assert ledger.is_file()
    entries = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert entries and entries[-1]["purpose"] == "agent:structure"


def test_role_prompt_carries_the_shared_rules():
    prompt = agents.get("wet_lab").system_prompt()
    for needle in ("不得编造", "只能调用本次请求中提供的工具", "临床疗效"):
        assert needle in prompt
    assert "平台不代替实验室执行" in prompt


def test_module_has_no_ui_dependency():
    source = (Path(__file__).resolve().parents[1] / "agents.py").read_text(
        encoding="utf-8"
    )
    assert "streamlit" not in source


# --------------------------------------------------------------------- API


def test_roles_are_visible_over_http_without_a_key():
    from fastapi.testclient import TestClient

    from v3.api import app

    client = TestClient(app, base_url="http://localhost")
    response = client.get("/api/agents")
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert len(body["roles"]) == 8
    reviewer = next(role for role in body["roles"] if role["id"] == "reviewer")
    assert "propose_plan" not in reviewer["allowed_tools"]
    assert b"sk-" not in response.content
    assert "未经核对" in body["note"]
