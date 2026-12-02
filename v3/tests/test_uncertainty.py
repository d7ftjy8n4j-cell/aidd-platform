"""Ensemble spread: measured against the trees, labelled as disagreement not confidence."""

import numpy as np
import pytest

from v3.model import benchmark, predict, vote_stats
from v3.science import CSV

QUERCETIN = "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12"


@pytest.fixture(scope="module")
def card():
    card, _membership, _metrics = benchmark(CSV.read_bytes())
    return card


def _manual_votes(card, smiles):
    from utils.teach_lab import DESCRIPTOR_NAMES, compute_descriptors

    feats = compute_descriptors(smiles)
    x = np.asarray([feats[n] for n in DESCRIPTOR_NAMES], dtype=np.float32)
    votes = []
    for tree in card["trees"]:
        node = 0
        while tree["left"][node] != -1:
            child = ("left" if x[tree["feature"][node]].item() <= tree["threshold"][node]
                     else "right")
            node = tree[child][node]
        votes.append(tree["p1"][node])
    return np.asarray(votes, dtype=float)


def test_mean_matches_the_prediction(card):
    stats = vote_stats(card, QUERCETIN)
    assert stats["mean"] == pytest.approx(predict(card, "CHEMBL203", QUERCETIN)["p_class_1"],
                                          abs=1e-12)


def test_spread_is_the_population_std_of_the_trees(card):
    votes = _manual_votes(card, QUERCETIN)
    stats = vote_stats(card, QUERCETIN)
    assert stats["n_trees"] == len(votes) == 64
    assert stats["std"] == pytest.approx(float(votes.std()), abs=1e-12)
    assert stats["p05"] == pytest.approx(float(np.percentile(votes, 5)), abs=1e-12)
    assert stats["min"] <= stats["p05"] <= stats["mean"] <= stats["p95"] <= stats["max"]


def test_the_label_denies_being_a_confidence_interval(card):
    stats = vote_stats(card, QUERCETIN)
    assert "不是抽样置信区间" in stats["interpretation"]
    assert "未校准" in stats["interpretation"]


def test_invalid_smiles_is_refused(card):
    with pytest.raises(ValueError, match="无有效结构"):
        vote_stats(card, "not-a-smiles")
