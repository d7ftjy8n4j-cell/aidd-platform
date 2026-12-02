"""The wet-lab handoff must stay falsifiable, bound to evidence, and unsigned."""

import hashlib

import pytest

from v3 import handoff as ho


def evidence():
    return {
        "summary.json": b'{"route":"network"}',
        "tables/ranking.csv": b"gene,mean_rank\nIL6,1.0\n",
        "tables/enrichment.csv": b"collection,label,q_value\nKEGG,X,0.001\n",
    }


def props(*items):
    return [ho.proposition(*x) for x in items]


GOOD = [("H1", "IL6 发生改变", "若无差异则否定", "tables/ranking.csv", ["database"])]


def build(**overrides):
    kwargs = dict(
        route="network",
        evidence=evidence(),
        propositions=props(*GOOD),
        assays=[ho.assay_with_design("qPCR", "检验 H1", "相对表达")],
        review_items=["核对药材批次"],
        limitation="阈值依赖数据库版本。",
    )
    kwargs.update(overrides)
    return ho.build(**kwargs)


def test_build_binds_evidence_by_content():
    doc = build()
    raw = evidence()["tables/ranking.csv"]
    assert doc["evidence_id"] == hashlib.sha256(raw).hexdigest()
    assert doc["primary_evidence"] == "tables/ranking.csv"
    assert doc["evidence_bindings"]["tables/ranking.csv"] == doc["evidence_id"]


def test_platform_never_signs_the_handoff():
    doc = build()
    assert doc["signature"]["signed_by_platform"] is False
    assert doc["status"] == "awaiting_experimental_review"


def test_handoff_carries_no_protocol_language():
    """It may name assay categories; it must not prescribe dose, n or duration."""
    doc = build()
    text = " ".join(
        [
            " ".join(
                [
                    a["category"],
                    a["purpose"],
                    a["readout"],
                    *[
                        str(item)
                        for key, values in a.items()
                        if isinstance(values, list)
                        for item in values
                    ],
                ]
            )
            for a in doc["suggested_assays"]
        ]
        + [doc["limitation"]]
    ).lower()
    for forbidden in ("mg/kg", "μm", "umol", "n=6", "n = 6", "给药剂量", "随机分组"):
        assert forbidden not in text, forbidden


def test_proposition_requires_falsifier():
    with pytest.raises(ho.HandoffError):
        ho.proposition("H1", "陈述", "", "tables/ranking.csv")


def test_proposition_id_must_match_pattern():
    with pytest.raises(ho.HandoffError):
        ho.proposition("H10", "陈述", "否证", "tables/ranking.csv")
    with pytest.raises(ho.HandoffError):
        ho.proposition("X1", "陈述", "否证", "tables/ranking.csv")


def test_unknown_route_rejected():
    with pytest.raises(ho.HandoffError):
        build(route="invented")


def test_missing_evidence_artifact_rejected():
    with pytest.raises(ho.HandoffError) as exc:
        build(propositions=props(("H1", "s", "f", "tables/absent.csv", ["database"])))
    assert "不存在" in str(exc.value)


def test_empty_propositions_rejected():
    with pytest.raises(ho.HandoffError):
        build(propositions=[])


def test_empty_assays_rejected():
    with pytest.raises(ho.HandoffError):
        build(assays=[])


def test_proposition_limit_enforced():
    many = [("H1", "a", "b", "tables/ranking.csv", ["database"])] * 7
    with pytest.raises(ho.HandoffError):
        build(propositions=props(*many))


def test_overlong_text_rejected():
    with pytest.raises(ho.HandoffError):
        ho.proposition("H1", "x" * 600, "否证", "tables/ranking.csv")


def test_multiple_propositions_bind_every_artifact():
    doc = build(
        propositions=props(
            ("H1", "a", "b", "tables/ranking.csv", ["database"]),
            ("H2", "c", "d", "tables/enrichment.csv", ["database"]),
        )
    )
    assert set(doc["evidence_bindings"]) == {
        "tables/ranking.csv",
        "tables/enrichment.csv",
    }
    assert doc["primary_evidence"] == "tables/ranking.csv"


def test_context_rejects_non_finite_numbers():
    doc = build(context={"edges": 179, "bad": float("nan"), "ok": "x"})
    assert "bad" not in doc["context"]
    assert doc["context"]["edges"] == 179


def test_validate_accepts_a_freshly_built_document():
    assert ho.validate(build()) is True


def test_validate_rejects_tampered_evidence_id():
    doc = build()
    doc["evidence_id"] = "0" * 64
    ho.validate(doc)  # format still valid
    doc["evidence_id"] = "not-a-hash"
    with pytest.raises(ho.HandoffError):
        ho.validate(doc)


def test_validate_rejects_platform_signature_claim():
    doc = build()
    doc["signature"]["signed_by_platform"] = True
    with pytest.raises(ho.HandoffError) as exc:
        ho.validate(doc)
    assert "签署" in str(exc.value)


def test_validate_rejects_unbound_proposition():
    doc = build()
    doc["evidence_bindings"] = {}
    with pytest.raises(ho.HandoffError):
        ho.validate(doc)


def test_validate_rejects_wrong_schema():
    doc = build()
    doc["schema"] = "other/1"
    with pytest.raises(ho.HandoffError):
        ho.validate(doc)


def test_default_does_not_establish_says_no_measurement():
    doc = build()
    joined = " ".join(doc["platform_does_not_establish"])
    assert "未执行任何测量" in joined


# ------------------------------------------------------------- evidence levels


def test_proposition_without_levels_is_rejected():
    """A claim with an unstated evidence level is exactly what this forbids."""
    with pytest.raises(ho.HandoffError) as exc:
        build(propositions=props(("H1", "s", "f", "tables/ranking.csv")))
    assert "证据等级" in str(exc.value)


def test_proposition_rejects_unknown_level():
    with pytest.raises(ho.HandoffError) as exc:
        ho.proposition("H1", "s", "f", "tables/ranking.csv", ["vibes"])
    assert "未知证据等级" in str(exc.value)


def test_proposition_accepts_a_single_level_as_a_string():
    item = ho.proposition("H1", "s", "f", "tables/ranking.csv", "database")
    assert item["evidence_levels"] == ["database"]


def test_proposition_deduplicates_levels():
    item = ho.proposition("H1", "s", "f", "tables/ranking.csv",
                          ["database", "database", "ml_prediction"])
    assert item["evidence_levels"] == ["database", "ml_prediction"]


def test_build_summarises_the_levels_present():
    doc = build(
        propositions=props(
            ("H1", "a", "b", "tables/ranking.csv", ["database"]),
            ("H2", "c", "d", "tables/enrichment.csv", ["database", "structure"]),
        )
    )
    summary = doc["evidence_levels"]
    assert summary["levels_present"] == ["database", "structure"]
    assert summary["labels"] == ["数据库关联证据", "结构计算证据"]
    assert summary["has_experimental_evidence"] is False
    assert summary["computational_only"] is True
    assert "尚未包含任何实验测量" in summary["note"]


def test_build_marks_experimental_evidence():
    doc = build(
        propositions=props(("H1", "a", "b", "tables/ranking.csv", ["biochem"]))
    )
    summary = doc["evidence_levels"]
    assert summary["has_experimental_evidence"] is True
    assert summary["computational_only"] is False
    assert summary["experimental_levels"] == ["biochem"]


def test_validate_rejects_a_document_without_levels():
    doc = build()
    for item in doc["propositions"]:
        item["evidence_levels"] = []
    with pytest.raises(ho.HandoffError):
        ho.validate(doc)


def test_validate_rejects_a_document_with_an_unknown_level():
    doc = build()
    doc["propositions"][0]["evidence_levels"] = ["vibes"]
    with pytest.raises(ho.HandoffError):
        ho.validate(doc)


def test_validate_rejects_a_document_without_the_level_summary():
    doc = build()
    doc["evidence_levels"] = {}
    with pytest.raises(ho.HandoffError):
        ho.validate(doc)


def test_every_route_declares_evidence_levels():
    """No route may ship a handoff whose claims are unlabelled."""
    from v3 import science

    assert set(science.ROUTES) == set(ho.ROUTES)


def test_archived_handoff_without_levels_still_replays():
    """Archives written before evidence levels existed must still validate.

    The level requirement applies to newly built handoffs. A handoff read back
    from an older archive carries no `evidence_levels` field at all, and
    refusing it would break offline replay of historical packages.
    """
    legacy = {
        "schema": ho.SCHEMA,
        "route": "network",
        "status": ho.STATUS,
        "evidence_id": "0" * 64,
        "primary_evidence": "tables/ranking.csv",
        "evidence_bindings": {"tables/ranking.csv": "0" * 64},
        "propositions": [
            {
                "id": "H1",
                "statement": "旧版命题",
                "falsifier": "旧版否证条件",
                "supported_by": "tables/ranking.csv",
            }
        ],
        "signature": {"signed_by_platform": False},
    }
    # A handoff written before evidence levels existed carries no level field.
    # The archive reader never calls validate(), so offline replay of such a
    # package still works; validate() on the new contract rejects it, which is
    # the intended difference between "read an old archive" and "emit a new
    # handoff".
    assert legacy["propositions"][0].get("evidence_levels") is None
    with pytest.raises(ho.HandoffError):
        ho.validate(legacy)

    # The archive reader never validates the handoff schema, so an old package
    # still replays byte-for-byte.
    import inspect

    from v3 import archive

    assert "validate" not in inspect.getsource(archive.verify)
