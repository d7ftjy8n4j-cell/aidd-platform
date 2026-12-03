"""Tests for role orchestration.

The invariant that matters: every role is accounted for exactly once, in
``steps`` or in ``skipped``, each with a reason that names its trigger. That is
what stops the platform from quietly turning every study into the same pipeline
— or from quietly forgetting a role nobody asked about.
"""

import pytest

from v3 import agents, orchestrator


def test_every_role_is_accounted_for_exactly_once():
    result = orchestrator.plan_roles("研究甘草与 2 型糖尿病的关联靶点", "herb_disease")
    orchestrator.check(result)  # raises if any role is missing or duplicated
    chosen = {step["role"] for step in result["steps"]}
    dropped = {item["role"] for item in result["skipped"]}
    assert chosen | dropped == set(orchestrator.ROLE_ORDER)
    assert not (chosen & dropped)


def test_core_roles_are_always_present():
    result = orchestrator.plan_roles("随便什么问题", "target")
    chosen = [step["role"] for step in result["steps"]]
    assert "hypothesis" in chosen
    assert chosen[-1] == "reviewer", "审查必须在最后"


def test_route_pulls_in_the_roles_it_needs():
    omics = orchestrator.plan_roles("分析表达矩阵", "omics")
    assert "omics" in {step["role"] for step in omics["steps"]}
    assert "structure" in {item["role"] for item in omics["skipped"]}

    docking = orchestrator.plan_roles("对接受体与配体库", "docking_batch")
    assert "structure" in {step["role"] for step in docking["steps"]}
    assert "omics" in {item["role"] for item in docking["skipped"]}


def test_skip_reasons_name_the_route():
    result = orchestrator.plan_roles("训练一个 EGFR 模型", "gnn")
    skipped = {item["role"]: item["reason"] for item in result["skipped"]}
    assert skipped["omics"] == "路线 gnn 不需要生物信息学这一步"
    assert skipped["structure"].startswith("路线 gnn 不需要")


def test_keywords_choose_roles_when_no_route_is_given():
    result = orchestrator.plan_roles("这些差异基因能不能解释机制？")
    chosen = {step["role"]: step["reason"] for step in result["steps"]}
    assert "omics" in chosen
    assert "「差异基因」" in chosen["omics"]
    assert "literature" in chosen, "提到「机制」应拉入文献角色"


def test_uploaded_data_can_add_a_role_but_not_remove_one():
    without = orchestrator.plan_roles("看看这个病", "target")
    assert "omics" in {item["role"] for item in without["skipped"]}

    with_data = orchestrator.plan_roles("看看这个病", "target", has_data={"omics": True})
    assert "omics" in {step["role"] for step in with_data["steps"]}
    assert "上传" in next(
        step["reason"] for step in with_data["steps"] if step["role"] == "omics"
    )
    # the route's own roles are still there
    assert {"pharmacology", "wet_lab"} <= {step["role"] for step in with_data["steps"]}


def test_clinical_question_is_blocked_with_a_reason():
    result = orchestrator.plan_roles("这个分子能治好肺癌吗", "screen")
    assert result["blocked"] is True
    assert "临床" in result["blocked_reason"]
    assert "肺癌" in result["blocked_reason"] or "命中" in result["blocked_reason"]
    assert result["steps"] == []
    assert len(result["skipped"]) == len(orchestrator.ROLE_ORDER)
    assert result["review_reason"].startswith("被拦截的问题")


def test_guarantee_requests_are_blocked():
    result = orchestrator.plan_roles("帮我保证这个药一定有效", "screen")
    assert result["blocked"] is True
    assert "一定有效" in result["blocked_reason"]


def test_review_is_always_required():
    for question, route in [
        ("检索文献", "literature"),
        ("训练模型", "gnn"),
        ("跑动力学", "md"),
    ]:
        result = orchestrator.plan_roles(question, route)
        assert result["review_required"] is True
        assert result["review_reason"]


def test_unknown_route_is_refused_rather_than_guessed():
    with pytest.raises(ValueError) as excinfo:
        orchestrator.plan_roles("随便", "not_a_route")
    assert "not_a_route" in str(excinfo.value)


def test_empty_question_is_refused():
    with pytest.raises(ValueError):
        orchestrator.plan_roles("   ", "target")


def test_check_detects_a_dropped_role():
    result = orchestrator.plan_roles("检索文献", "literature")
    result["skipped"] = result["skipped"][:-1]
    with pytest.raises(ValueError) as excinfo:
        orchestrator.check(result)
    assert "既未被选中也未被跳过" in str(excinfo.value)


def test_check_detects_a_missing_reason():
    result = orchestrator.plan_roles("检索文献", "literature")
    result["steps"][0]["reason"] = ""
    with pytest.raises(ValueError) as excinfo:
        orchestrator.check(result)
    assert "缺少理由" in str(excinfo.value)


def test_steps_are_numbered_in_a_fixed_order():
    result = orchestrator.plan_roles("研究成分与靶点", "herb_disease")
    orders = [step["order"] for step in result["steps"]]
    assert orders == list(range(1, len(orders) + 1))
    positions = [orchestrator.ROLE_ORDER.index(step["role"]) for step in result["steps"]]
    assert positions == sorted(positions), "角色顺序必须与 ROLE_ORDER 一致"


# ------------------------------------------------------------------- wiring


def test_role_plan_is_stored_with_the_approved_task(tmp_path, monkeypatch):
    """The reviewer must be able to see the choice *and* the skips later."""
    import json

    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    from v3 import store

    key = store.create("训练一个 EGFR 模型看看", {})
    plan = {"route": "gnn", "rationale": "训练模型", "hypotheses": [], "discrimination": ""}
    task = store.submit(key, plan, "reviewer-1", {})
    with store.db() as c:
        row = c.execute("SELECT review FROM tasks WHERE id=?", (task,)).fetchone()
    review = json.loads(row["review"])
    assert review["role_plan"]["route"] == "gnn"
    orchestrator.check(review["role_plan"])
    assert review["role_plan"]["skipped"], "至少要记录一条跳过理由"


def test_plan_endpoint_is_read_only_and_explains_itself():
    from fastapi.testclient import TestClient

    from v3.api import app

    client = TestClient(app, base_url="http://localhost")
    response = client.get(
        "/api/agents/plan",
        params={"question": "分析表达矩阵里的差异基因", "route": "omics"},
    )
    assert response.status_code == 200
    body = response.json()
    assert "omics" in {step["role"] for step in body["steps"]}
    assert body["review_required"] is True

    bad = client.get("/api/agents/plan", params={"question": "x", "route": "nope"})
    assert bad.status_code == 422


def test_module_has_no_ui_dependency():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "orchestrator.py").read_text(
        encoding="utf-8"
    )
    assert "streamlit" not in source


def test_every_declared_role_appears_in_the_rule_tables():
    declared = {role.id for role in agents.ROLES}
    covered = set(orchestrator.CORE_ROLES)
    for roles in orchestrator.ROUTE_ROLES.values():
        covered |= set(roles)
    for _, role in orchestrator.KEYWORDS:
        covered.add(role)
    assert declared <= covered, f"没有任何规则会选中：{sorted(declared - covered)}"
