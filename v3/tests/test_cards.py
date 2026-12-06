"""Dataset/model cards: scope claims must be explicit, measured and stable."""

import json

import pytest

from v3 import cards
from v3.science import CSV, attach_training_cards
from v3.model import benchmark


def _dataset(**over):
    base = dict(
        name="测试快照",
        source={
            "url": "https://example.invalid/activities.json",
            "method": "fixture",
            "retrieved_utc": "2026-01-01T00:00:00+00:00",
            "sha256": "a" * 64,
        },
        target="CHEMBL203",
        endpoint={
            "activity_type": "IC50",
            "unit": "nM",
            "definition": "pIC50 = 9 - log10(IC50[nM])",
        },
        labels={"positive": "p ≥ 6", "negative": "p ≤ 5", "excluded": "5 < p < 6"},
        counts={
            "rows_in_file": 10,
            "molecules_after_cleaning": 8,
            "train": 6,
            "test": 2,
            "test_positive": 1,
        },
        cleaning=[{"stage": "dedupe", "removed": 2}],
        split={"method": "scaffold holdout", "shared_scaffolds": 0},
        licence="fixture-only",
        limitations=["单一快照。"],
        member="data/activities.csv",
    )
    base.update(over)
    return cards.dataset_card(**base)


def _model(dataset, **over):
    base = dict(
        model_sha256="b" * 64,
        route="egfr_rf",
        target="CHEMBL203",
        endpoint="IC50_nM",
        threshold=0.5,
        features=["MW", "LogP"],
        feature_source="utils.teach_lab.DESCRIPTOR_NAMES",
        hyperparameters={"n_estimators": 64},
        dataset={
            "card_sha256": cards.digest(dataset),
            "member": "cards/dataset-card.json",
            "split": "scaffold holdout",
            "n_train": 6,
            "n_test": 2,
            "n_test_positive": 1,
        },
        metrics={"roc_auc": 0.81, "average_precision": 0.79, "balanced_accuracy": 0.75},
        calibration={"state": "uncalibrated", "method": "none"},
        applicability_domain={"rule": "每个描述符在训练范围内"},
        intended_use=["候选排序。"],
        out_of_scope=["临床疗效。"],
        limitations=["概率未校准。"],
        member="cards/model-card.json",
    )
    base.update(over)
    return cards.model_card(**base)


# ------------------------------------------------------------------ rejections


@pytest.mark.parametrize(
    "over",
    [
        {"name": "  "},
        {"name": 7},
        {"target": "CHEMBL9999"},
        {"limitations": []},
        {"counts": {"rows_in_file": -1, "molecules_after_cleaning": 8,
                    "train": 6, "test": 2, "test_positive": 1}},
        {"counts": {"rows_in_file": 10, "molecules_after_cleaning": 8,
                    "train": 6, "test": 2}},
        {"cleaning": []},
        {"source": {}},
    ],
)
def test_dataset_card_rejects_incomplete_claims(over):
    with pytest.raises(cards.CardError):
        _dataset(**over)


def test_unknown_target_is_refused_not_relabelled():
    """An EGFR model must not be publishable under another target id."""
    with pytest.raises(cards.CardError, match="未登记的靶点"):
        _model(_dataset(), target="CHEMBL9999")


@pytest.mark.parametrize(
    "over",
    [
        {"calibration": {"state": "good-enough"}},
        # "calibrated" without the fitted transform and its evidence is a claim, not a fact.
        {"calibration": {"state": "calibrated", "method": "sigmoid"}},
        {"calibration": {"state": "not_estimable"}},
        {"metrics": {"roc_auc": float("nan")}},
        {"features": []},
        {"out_of_scope": []},
        {"model_sha256": ""},
        {"external_validation": {"state": "looks_fine"}},
    ],
)
def test_model_card_rejects_unmeasured_or_invalid_fields(over):
    with pytest.raises(cards.CardError):
        _model(_dataset(), **over)


def test_external_validation_defaults_to_not_run():
    """Silence must read as "not evaluated", never as "passed"."""
    card = _model(_dataset())
    assert card["external_validation"]["state"] == "not_run_in_this_archive"
    assert "不要把本次骨架留出的 AUC 当作外部预测性能" in card["external_validation"]["note"]


# ---------------------------------------------------------------- determinism


def test_cards_are_byte_stable_and_keys_sorted():
    first = cards.dumps(_dataset())
    second = cards.dumps(_dataset())
    assert first == second
    assert first.endswith(b"\n")
    keys = list(json.loads(first))
    assert keys == sorted(keys)


def test_digest_matches_the_archived_bytes():
    document = _dataset()
    raw = cards.dumps(document)
    assert cards.digest(document) == __import__("hashlib").sha256(raw).hexdigest()
    assert len(cards.digest(document)) == 64


def test_markdown_renders_unknown_numbers_as_unestimable():
    card = _model(_dataset(), metrics={"roc_auc": None, "average_precision": None,
                                       "balanced_accuracy": 0.5})
    text = cards.to_markdown(card)
    assert "ROC-AUC 不可估计" in text
    assert "外部核验：`not_run_in_this_archive`" in text
    assert "MW, LogP" in text


def test_markdown_refuses_foreign_documents():
    with pytest.raises(cards.CardError):
        cards.to_markdown({"schema": "something-else/9", "kind": "model"})


# ------------------------------------------------------------ real training


@pytest.fixture(scope="module")
def trained():
    card, _membership, metrics = benchmark(CSV.read_bytes())
    meta = json.loads(CSV.with_suffix(".meta.json").read_bytes())
    return card, metrics, meta


def test_the_real_run_produces_a_chained_card_pair(trained):
    card, metrics, meta = trained
    output, summary, model_id = {}, {}, "c" * 64
    dataset, model = attach_training_cards(
        output, summary, card=card, metrics=metrics, meta=meta,
        model_id=model_id, route="egfr_rf",
    )
    assert set(output) == {
        "cards/dataset-card.json", "cards/model-card.json", "cards/model-card.md"
    }
    assert model["training_data"]["card_sha256"] == cards.digest(dataset)
    assert summary["model_card_sha256"] == cards.digest(model)
    assert summary["dataset_card_sha256"] == cards.digest(dataset)

    counts = dataset["counts"]
    assert counts["molecules_after_cleaning"] == metrics["n_train"] + metrics["n_test"]
    assert counts["test_positive"] == metrics["n_test_positive"]
    assert counts["rows_in_file"] == meta["n_records"]
    assert dataset["source"]["sha256"] == card["source_sha256"]
    assert dataset["split"]["shared_scaffolds"] == 0
    assert len(dataset["cleaning"]) >= 1


def test_the_real_model_card_records_the_measured_metrics(trained):
    card, metrics, meta = trained
    _dataset_doc, model = attach_training_cards(
        {}, {}, card=card, metrics=metrics, meta=meta,
        model_id="c" * 64, route="egfr_rf",
    )
    assert model["metrics"]["roc_auc"] == pytest.approx(metrics["roc_auc"])
    assert model["features"]["ordered"] == card["features"]
    assert model["target"] == {"chembl_id": "CHEMBL203", "uniprot": "P00533",
                               "gene": "EGFR", "organism": "Homo sapiens"}
    assert model["calibration"]["state"] == "uncalibrated"
    assert "training_ranges" in model["applicability_domain"]
