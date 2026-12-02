"""A suggested assay must be actionable: controls, statistics, sample size.

The platform writes no protocol — no dose, no concentration, no duration, no
absolute sample size. What it must supply is the *shape* of the design, so a
lab can act on it. These tests hold that line from both sides: the design
elements must be present, and the forbidden specifics must stay absent.
"""

import pytest

from v3 import design, handoff as ho


def test_every_route_assay_has_the_design_elements():
    entry = ho.assay_with_design(
        "体外酶活性 / 激酶活性测定", "检验 H1", "剂量-反应曲线与 IC50 区间"
    )
    for field in ho.REQUIRED_ASSAY_FIELDS:
        assert entry.get(field), field
    assert entry["reagents"]
    assert entry["ethics"]


def test_design_elements_are_lists_of_text():
    entry = ho.assay_with_design("细胞活性（viability / proliferation）", "p", "r")
    for field in ("controls", "statistics", "sample_size_basis"):
        assert isinstance(entry[field], list)
        assert all(isinstance(v, str) and v.strip() for v in entry[field])


def test_build_refuses_an_assay_without_design_elements():
    with pytest.raises(ho.HandoffError) as exc:
        ho.build(
            "network",
            {"summary.json": b"{}"},
            [ho.proposition("H1", "s", "f", "summary.json", ["database"])],
            [ho.assay("qPCR", "p", "r")],
            ["review"],
            "limitation",
        )
    assert "设计要素" in str(exc.value)


def test_build_names_the_missing_element():
    with pytest.raises(ho.HandoffError) as exc:
        ho.build(
            "network",
            {"summary.json": b"{}"},
            [ho.proposition("H1", "s", "f", "summary.json", ["database"])],
            [ho.assay("qPCR", "p", "r", controls=["c"])],
            ["review"],
            "limitation",
        )
    assert "statistics" in str(exc.value) or "sample_size_basis" in str(exc.value)


def test_validate_rejects_a_document_whose_assay_lost_its_design():
    entry = ho.assay_with_design("qPCR", "p", "r")
    doc = ho.build(
        "network",
        {"summary.json": b"{}"},
        [ho.proposition("H1", "s", "f", "summary.json", ["database"])],
        [entry],
        ["review"],
        "limitation",
    )
    assert ho.validate(doc) is True
    doc["suggested_assays"][0].pop("controls")
    with pytest.raises(ho.HandoffError):
        ho.validate(doc)


def test_design_never_states_a_dose_or_an_absolute_sample_size():
    for category in design.DESIGN:
        elements = design.design_for(category)
        text = " ".join(
            str(v) for values in elements.values() for v in values
        ).lower()
        for forbidden in (
            "mg/kg",
            "μg/ml",
            "umol",
            "n=6",
            "n = 6",
            "给药剂量",
            "随机分组",
            "每日一次",
        ):
            assert forbidden not in text, (category, forbidden)


#: The literature review is not an effect-size-powered experiment: its sample
#: size is the whole hit set, so the effect/power rule does not apply.
NOT_EFFECT_POWERED = "研究者人工阅读与甄别（题录 → 全文）"


def test_sample_size_basis_names_the_effect_and_the_power():
    for category in design.DESIGN:
        if category == NOT_EFFECT_POWERED:
            continue
        elements = design.design_for(category)
        basis = " ".join(elements["sample_size_basis"])
        # Every basis must name both ingredients of a sample-size
        # calculation: the effect to detect and the power to detect it with.
        assert "效应" in basis, category
        assert "效能" in basis or "功效" in basis, category


def test_the_literature_basis_declares_a_census_not_a_sample():
    elements = design.design_for(NOT_EFFECT_POWERED)
    basis = " ".join(elements["sample_size_basis"])
    assert "全量" in basis
    assert "不按比例抽样" in basis


def test_every_category_names_controls():
    for category in design.DESIGN:
        elements = design.design_for(category)
        assert elements["controls"], category


def test_an_unknown_category_gets_the_generic_elements():
    elements = design.design_for("某种未登记的测定")
    for field in ho.REQUIRED_ASSAY_FIELDS:
        assert elements.get(field), field


def test_extra_overrides_a_single_element():
    elements = design.design_for(
        "体外酶活性 / 激酶活性测定", {"controls": ["自定义对照"]}
    )
    assert elements["controls"] == ["自定义对照"]
    assert elements["statistics"], "the other elements must survive the override"


def test_design_for_does_not_mutate_the_shared_template():
    first = design.design_for("细胞活性（viability / proliferation）")
    first["controls"].append("污染模板")
    second = design.design_for("细胞活性（viability / proliferation）")
    assert "污染模板" not in second["controls"]
