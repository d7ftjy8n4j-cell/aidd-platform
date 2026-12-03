"""Tests for the target-bound GNN engine.

The load-bearing claim in this module is not "a GNN trains". It is that the GNN
and the forest are scored on **the same held-out molecules**, so their metrics
are comparable and neither number is a random-split artefact. Most of these
tests exist to keep that claim true: if someone changes the split procedure in
one module and not the other, this file fails.
"""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import v3.gnn as gnn
from v3 import model as forest

RAW = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "raw"
    / "chembl_egfr_activities.csv"
)


@pytest.fixture(scope="module")
def run():
    """Train once, share across tests. ~10 s on CPU."""
    raw = RAW.read_bytes()
    card, membership, metrics = gnn.benchmark(raw)
    return {"raw": raw, "card": card, "membership": membership, "metrics": metrics}


# ------------------------------------------------------------- featurisation


def test_feature_dimensions_are_declared_and_consistent():
    """The dimension must be derivable from the named slots, not a magic number."""
    assert gnn.ATOM_DIM == len(gnn.ATOM_FEATURE_NAMES) == 38
    assert gnn.BOND_DIM == len(gnn.BOND_FEATURE_NAMES) == 7


def test_featurize_is_deterministic():
    smiles = "CC(=O)Oc1ccccc1C(=O)O"
    first, second = gnn.featurize(smiles), gnn.featurize(smiles)
    assert np.array_equal(first["x"], second["x"])
    assert np.array_equal(first["edge_index"], second["edge_index"])
    assert np.array_equal(first["edge_attr"], second["edge_attr"])
    assert first["x"].shape == (13, gnn.ATOM_DIM)
    assert first["edge_index"].shape == (2, 26)  # 13 bonds, both directions
    assert first["edge_attr"].shape == (26, gnn.BOND_DIM)


def test_single_atom_molecule_gets_a_self_loop():
    """An empty edge_index would silently break the convolution."""
    graph = gnn.featurize("[Na+]")
    assert graph["x"].shape == (1, gnn.ATOM_DIM)
    assert graph["edge_index"].tolist() == [[0], [0]]
    assert graph["edge_attr"].shape == (1, gnn.BOND_DIM)


def test_halogens_do_not_share_the_carbon_slot():
    """Chloromethane and ethane must not featurise to the same atom vectors."""
    chlorine = gnn.featurize("CCl")["x"]
    ethane = gnn.featurize("CC")["x"]
    assert chlorine.shape == ethane.shape
    assert not np.array_equal(chlorine, ethane)
    # the chlorine atom lands in the Cl slot, not "other"
    assert chlorine[1][gnn.ELEMENT_VOCAB.index("Cl")] == 1.0
    assert chlorine[1][-1] == 0.0


def test_featurize_rejects_invalid_smiles():
    with pytest.raises(ValueError):
        gnn.featurize("not-a-molecule")


def test_non_string_input_is_rejected():
    with pytest.raises(ValueError):
        gnn.featurize(None)


# ---------------------------------------------------------------- the split


def test_split_has_no_shared_scaffold(run):
    membership = run["membership"]
    train = set(membership[membership.split == "train"].scaffold)
    test = set(membership[membership.split == "test"].scaffold)
    assert not (train & test)
    assert run["metrics"]["shared_scaffolds"] == 0


def test_validation_split_is_scaffold_disjoint():
    """Early stopping must not be tuned on chemistry the model memorised.

    Ring systems are used on purpose: every acyclic molecule collapses to the
    single ``<acyclic>`` scaffold, so a chain-only fixture has one group and no
    split is possible at all. That is a property of the featurisation, not a bug.
    """
    ring_smiles = [
        "c1ccccc1", "c1ccncc1", "c1cncnc1", "c1ccsc1", "c1ccoc1", "c1cc[nH]c1",
        "c1ccc2ccccc2c1", "c1ccc2[nH]ccc2c1", "c1ccc2ncccc2c1", "c1cc2ccccc2s1",
        "C1CCCCC1", "C1CCNCC1", "C1CCOCC1", "C1CCSCC1", "O=C1CCCCC1",
        "c1ccc2[nH]c3ccccc3c2c1", "C1CC2CCC1CC2", "c1ccc(-c2ccccc2)cc1",
        "c1ccc2occc2c1",
    ]
    clean = pd.DataFrame(
        {
            "smiles": ring_smiles,
            "label": [n % 2 for n in range(len(ring_smiles))],
            "molecule_chembl_id": [f"M{n}" for n in range(len(ring_smiles))],
        }
    )
    clean["scaffold"] = gnn.scaffolds(clean)
    assert clean.scaffold.nunique() == len(ring_smiles)
    train_idx = np.arange(15)
    sub_train, sub_val = gnn._validation_split(clean.scaffold.tolist(), train_idx)
    left = {clean.scaffold.iloc[i] for i in sub_train}
    right = {clean.scaffold.iloc[i] for i in sub_val}
    assert not (left & right)
    assert len(sub_train) + len(sub_val) == len(train_idx)
    assert len(sub_val) > 0


def test_gnn_split_is_the_forest_split(run):
    """The whole point: identical held-out molecules, so the AUCs are comparable."""
    card, membership = run["card"], run["membership"]
    _, forest_membership, _ = forest.benchmark(run["raw"])

    gnn_ids = sorted(
        str(v) for v in membership[membership.split == "test"].molecule_chembl_id
    )
    forest_ids = sorted(
        str(v)
        for v in forest_membership[forest_membership.split == "test"].molecule_chembl_id
    )
    assert gnn_ids == forest_ids
    assert len(gnn_ids) == card["split"]["n_test"]


def test_split_signature_is_reproducible(run):
    card, membership = run["card"], run["membership"]
    ids = sorted(
        str(v) for v in membership[membership.split == "test"].molecule_chembl_id
    )
    expected = hashlib.sha256("\n".join(ids).encode()).hexdigest()
    assert card["split"]["signature"] == expected
    assert card["split"]["signature"] == run["metrics"]["split_signature"]


# ------------------------------------------------------------- weight transport


def test_weights_are_plain_numbers(run):
    """No pickle, no binary blob: an archive must open without executing code."""
    payload = run["card"]["weights"]
    assert payload["schema"] == gnn.WEIGHT_SCHEMA
    for item in payload["parameters"]:
        assert set(item) == {"name", "dtype", "shape", "values"}
        assert isinstance(item["shape"], list)
        assert all(isinstance(v, float) for v in item["values"])
        assert all(math.isfinite(v) for v in item["values"])
    # the whole card has to survive a strict JSON round trip
    restored = json.loads(json.dumps(run["card"], allow_nan=False))
    assert restored["weights"]["schema"] == gnn.WEIGHT_SCHEMA


def test_weights_round_trip_reproduces_the_archived_scores(run):
    card, membership = run["card"], run["membership"]
    held = membership[membership.split == "test"].head(8)
    model = gnn.import_weights(
        card["weights"],
        hidden=int(card["architecture"]["hidden"]),
        layers=int(card["architecture"]["layers"]),
    )
    rebuilt = gnn.score_many(model, held.smiles.tolist())
    np.testing.assert_allclose(rebuilt, held.heldout_score.to_numpy(), atol=1e-6)


def test_weights_reject_a_foreign_schema(run):
    broken = json.loads(json.dumps(run["card"]["weights"]))
    broken["schema"] = "something-else/2"
    with pytest.raises(ValueError):
        gnn.import_weights(broken, hidden=64, layers=3)


def test_weights_reject_missing_parameters(run):
    broken = json.loads(json.dumps(run["card"]["weights"]))
    broken["parameters"] = broken["parameters"][:3]
    with pytest.raises(ValueError):
        gnn.import_weights(broken, hidden=64, layers=3)


# ------------------------------------------------------------------ inference


def test_predict_works_from_the_card_alone(run):
    card = run["card"]
    membership = run["membership"]
    held = membership[membership.split == "test"].iloc[0]
    result = gnn.predict(card, "CHEMBL203", held.smiles)
    assert set(result) == {"p_class_1", "outside_training_ranges", "domain_note"}
    assert 0.0 <= result["p_class_1"] <= 1.0
    assert abs(result["p_class_1"] - held.heldout_score) < 1e-6
    assert isinstance(result["outside_training_ranges"], list)


def test_predict_refuses_a_foreign_target(run):
    card = run["card"]
    membership = run["membership"]
    smiles = membership[membership.split == "test"].iloc[0].smiles
    with pytest.raises(ValueError):
        gnn.predict(card, "CHEMBL203_OTHER", smiles)


def test_card_binds_target_endpoint_and_features(run):
    card = run["card"]
    assert card["target"] == "CHEMBL203"
    assert card["uniprot"] == "P00533"
    assert card["endpoint"] == "IC50_nM"
    assert card["featurisation"]["schema"] == gnn.FEATURE_SCHEMA
    assert card["featurisation"]["atom_dim"] == gnn.ATOM_DIM
    assert card["featurisation"]["atom_features"] == gnn.ATOM_FEATURE_NAMES
    assert card["framework"]["device"] == "cpu"


# -------------------------------------------------------------------- metrics


def test_metrics_come_from_this_run(run):
    metrics, membership = run["metrics"], run["membership"]
    assert metrics["n_train"] + metrics["n_test"] == len(membership)
    assert 0.0 <= metrics["roc_auc"] <= 1.0
    assert 0.0 <= metrics["average_precision"] <= 1.0
    assert 0.0 <= metrics["balanced_accuracy"] <= 1.0

    from sklearn.metrics import roc_auc_score

    held = membership[membership.split == "test"]
    recomputed = roc_auc_score(held.label.to_numpy(), held.heldout_score.to_numpy())
    assert metrics["roc_auc"] == pytest.approx(recomputed, abs=1e-12)


def test_metrics_carry_the_comparison_fields_the_forest_also_reports(run):
    """Same names on both sides, so one table can hold both rows."""
    gnn_metrics = run["metrics"]
    _, _, forest_metrics = forest.benchmark(run["raw"])
    shared = {
        "n_train",
        "n_test",
        "n_test_positive",
        "shared_scaffolds",
        "threshold",
        "roc_auc",
        "average_precision",
        "balanced_accuracy",
        "n_true_positive",
        "n_true_negative",
    }
    assert shared <= set(gnn_metrics)
    assert shared <= set(forest_metrics)
    assert gnn_metrics["n_test_positive"] == forest_metrics["n_test_positive"]


def test_proximity_is_reported_as_a_readout_not_a_domain_proof(run):
    proximity = run["card"]["proximity"]
    assert 0.0 <= proximity["test_median"] <= 1.0
    assert proximity["test_p05"] <= proximity["test_median"]
    assert "不是适用域证明" in proximity["note"]


# ---------------------------------------------------------------- robustness


def test_training_rejects_a_single_class():
    frame = pd.DataFrame(
        {
            "smiles": ["CCO", "CCN", "CCC"],
            "label": [1, 1, 1],
            "molecule_chembl_id": ["A", "B", "C"],
        }
    )
    with pytest.raises(ValueError):
        gnn.train(frame, np.array([0, 1]), np.array([2]))


def test_benchmark_rejects_a_foreign_target():
    frame = pd.read_csv(RAW)
    frame["target_chembl_id"] = "CHEMBL9999"
    with pytest.raises(ValueError):
        gnn.benchmark(frame.to_csv(index=False).encode())


def test_module_has_no_ui_dependency():
    source = (Path(__file__).resolve().parents[1] / "gnn.py").read_text(
        encoding="utf-8"
    )
    assert "streamlit" not in source


def test_availability_reports_the_live_framework():
    status = gnn.available()
    assert status["available"] is True
    assert status["torch"] == gnn.torch.__version__
    assert status["torch_geometric"]
