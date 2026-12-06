"""Model explanations: the arithmetic must add up, and the same model is explained."""

import json

import numpy as np
import pytest

from v3 import explain as explainer
from v3.model import benchmark, predict, score_features
from v3.science import CSV
from utils.teach_lab import DESCRIPTOR_NAMES, compute_descriptors

QUERCETIN = "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"


@pytest.fixture(scope="module")
def trained():
    card, membership, _metrics = benchmark(CSV.read_bytes())
    train = membership[membership.split == "train"].sort_values("molecule_chembl_id")
    return card, train.smiles.tolist()


def test_score_features_is_the_same_model_as_predict(trained):
    """If these two disagreed, an explanation would describe a different model."""
    card, _train = trained
    for smiles in (QUERCETIN, "Cc1ccccc1", "c1ccc2[nH]ccc2c1"):
        feats = compute_descriptors(smiles)
        vector = np.asarray([feats[n] for n in DESCRIPTOR_NAMES], dtype=np.float32)
        assert score_features(card, vector) == pytest.approx(
            predict(card, "CHEMBL203", smiles)["p_class_1"], abs=1e-12
        )


def test_score_features_refuses_a_wrong_length_vector(trained):
    card, _train = trained
    with pytest.raises(ValueError, match="特征向量长度"):
        score_features(card, [1.0, 2.0])


def test_additivity_holds_and_is_reported(trained):
    card, train_smiles = trained
    document = explainer.explain(
        card, [{"id": "q", "smiles": QUERCETIN}], train_smiles, max_evals=25
    )
    entry = document["explanations"][0]
    assert entry["additivity_residual"] < 1e-9, entry
    assert abs(
        sum(row["shap"] for row in entry["contributions"])
        + entry["base_value"]
        - entry["score"]
    ) < 1e-6
    assert document["max_additivity_residual"] < 1e-9
    assert len(entry["contributions"]) == len(DESCRIPTOR_NAMES)


def test_same_seed_gives_the_same_numbers(trained):
    card, train_smiles = trained
    first = explainer.explain(card, [{"smiles": QUERCETIN}], train_smiles, seed=7, max_evals=25)
    second = explainer.explain(card, [{"smiles": QUERCETIN}], train_smiles, seed=7, max_evals=25)
    assert first["explanations"][0]["contributions"] == second["explanations"][0]["contributions"]


def test_background_is_deterministic_and_declared(trained):
    card, train_smiles = trained
    document = explainer.explain(card, [{"smiles": QUERCETIN}], train_smiles, max_evals=25)
    library = document["library"]
    assert library["background_n"] == 40
    assert "等距抽取" in library["background_selection"]
    assert library["max_evals"] == 25


def test_the_note_denies_causality(trained):
    card, train_smiles = trained
    document = explainer.explain(card, [{"smiles": QUERCETIN}], train_smiles, max_evals=25)
    assert "不是因果证据" in document["note"]


def test_no_molecules_is_refused(trained):
    card, train_smiles = trained
    with pytest.raises(explainer.ExplainError, match="没有需要解释"):
        explainer.explain(card, [], train_smiles)


def test_unparsable_molecule_is_refused(trained):
    card, train_smiles = trained
    with pytest.raises(explainer.ExplainError, match="无法解析"):
        explainer.explain(card, [{"smiles": "not-a-smiles"}], train_smiles)


def test_a_missing_shap_install_degrades_explicitly(trained, monkeypatch):
    card, train_smiles = trained
    monkeypatch.setattr(explainer, "shap_available", lambda: False)
    with pytest.raises(explainer.ExplainError, match="未安装 shap"):
        explainer.explain(card, [{"smiles": QUERCETIN}], train_smiles)


def test_table_rows_cover_every_feature(trained):
    card, train_smiles = trained
    document = explainer.explain(card, [{"smiles": QUERCETIN}], train_smiles, max_evals=25)
    rows = explainer.table_rows(document)
    assert len(rows) == len(DESCRIPTOR_NAMES)
    assert json.dumps(rows[0])  # serialisable as archived
