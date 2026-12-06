"""A plan must state competing hypotheses and say how they are discriminated.

One hypothesis with no test is an assertion. The gate refuses such plans
before they reach a reviewer, and the schema makes the evidence links
explicit.
"""

import pytest
from pydantic import ValidationError

from v3.planner import Hypothesis, Plan, route_issue


BASE = {"route": "network", "rationale": "研究交集与富集"}


def test_plan_without_hypotheses_is_accepted():
    """Not every study needs competing hypotheses stated up front."""
    plan = Plan.model_validate(BASE)
    assert plan.hypotheses == []
    assert plan.discrimination == ""


def test_plan_rejects_more_than_four_hypotheses():
    with pytest.raises(ValidationError):
        Plan.model_validate(
            {**BASE, "hypotheses": [
                {"statement": f"h{i}", "supporting": ["a"], "status": "supported"}
                for i in range(5)
            ]}
        )


def test_hypothesis_rejects_unknown_status():
    with pytest.raises(ValidationError):
        Hypothesis(statement="x", status="probably_true")


def test_hypothesis_rejects_extra_fields():
    with pytest.raises(ValidationError):
        Hypothesis.model_validate({"statement": "x", "confidence": 0.9})


def test_hypothesis_defaults_to_insufficient_evidence():
    assert Hypothesis(statement="x").status == "insufficient_evidence"


def test_hypothesis_keeps_supporting_and_contradicting_lists():
    item = Hypothesis(
        statement="甘草经 EGFR 通路起效",
        supporting=["tables/intersection.csv"],
        contradicting=["tables/enrichment.csv"],
        status="contradicted",
    )
    assert item.supporting == ["tables/intersection.csv"]
    assert item.contradicting == ["tables/enrichment.csv"]
    assert item.status == "contradicted"


# ------------------------------------------------------------------- gate


def test_single_hypothesis_without_discrimination_is_refused():
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [{"statement": "只有一条", "supporting": ["a.csv"]}],
        }
    ).model_dump()
    issue = route_issue("研究 STRING 网络", plan)
    assert issue is not None
    assert "区分" in issue


def test_single_hypothesis_with_discrimination_is_accepted():
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [{"statement": "只有一条", "supporting": ["a.csv"]}],
            "discrimination": "用 STRING 中心性排序比较两个候选通路",
        }
    ).model_dump()
    assert route_issue("研究 STRING 网络", plan) is None


def test_multiple_hypotheses_without_discrimination_are_refused():
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [
                {"statement": "A", "supporting": ["a.csv"]},
                {"statement": "B", "contradicting": ["b.csv"]},
            ],
        }
    ).model_dump()
    issue = route_issue("研究 STRING 网络", plan)
    assert issue is not None
    assert "竞争假设" in issue


def test_multiple_hypotheses_with_discrimination_are_accepted():
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [
                {"statement": "A", "supporting": ["a.csv"]},
                {"statement": "B", "contradicting": ["b.csv"]},
            ],
            "discrimination": "分库 BH 后的 q 值比较两个通路的富集差异",
        }
    ).model_dump()
    assert route_issue("研究 STRING 网络", plan) is None


def test_hypothesis_claiming_support_without_naming_evidence_is_refused():
    """自称 supported 却点不出证据文件，是站不住的结论。"""
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [{"statement": "无证据支撑", "status": "supported"}],
            "discrimination": "由网络分析区分",
        }
    ).model_dump()
    issue = route_issue("研究 STRING 网络", plan)
    assert issue is not None
    assert "没有列出任何证据文件" in issue
    assert "insufficient_evidence" in issue


def test_hypothesis_declared_insufficient_evidence_passes_without_files():
    """门禁提示承诺的出路必须真实存在：明确标注尚未取得证据即可放行。

    放行不等于认定结论成立——状态字段会随归档一起交给审阅者，
    后续证据分级与交接都按 insufficient_evidence 处理。
    """
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [
                {"statement": "尚未取得证据", "status": "insufficient_evidence"}
            ],
            "discrimination": "由网络分析区分",
        }
    ).model_dump()
    assert route_issue("研究 STRING 网络", plan) is None


def test_hypothesis_defaults_to_insufficient_evidence_and_passes():
    """省略 status 时默认就是 insufficient_evidence，与显式标注同一处理。"""
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [{"statement": "默认状态"}],
            "discrimination": "由网络分析区分",
        }
    ).model_dump()
    assert route_issue("研究 STRING 网络", plan) is None


def test_hypothesis_with_only_contradicting_evidence_is_allowed():
    """Refuting evidence is evidence; the gate must not demand support."""
    plan = Plan.model_validate(
        {
            **BASE,
            "hypotheses": [
                {"statement": "只有反证", "contradicting": ["b.csv"],
                 "status": "contradicted"},
            ],
            "discrimination": "由网络分析区分",
        }
    ).model_dump()
    assert route_issue("研究 STRING 网络", plan) is None


def test_the_herb_diabetes_gate_still_applies():
    """The new hypothesis rule must not weaken the existing one."""
    plan = Plan.model_validate(
        {**BASE, "route": "target",
         "hypotheses": [{"statement": "A", "supporting": ["a.csv"]}],
         "discrimination": "比较参考物描述符"}
    ).model_dump()
    issue = route_issue("甘草与 2 型糖尿病的关联靶点是否包含 EGFR？", plan)
    assert issue is not None
    assert "交集分析" in issue


def test_the_herb_diabetes_network_gate_still_applies():
    plan = Plan.model_validate(
        {**BASE, "route": "herb_disease",
         "hypotheses": [{"statement": "A", "supporting": ["a.csv"]}],
         "discrimination": "比较两个通路"}
    ).model_dump()
    issue = route_issue("研究甘草与 2 型糖尿病交集基因的 STRING 网络", plan)
    assert issue is not None
    assert "网络或富集" in issue
