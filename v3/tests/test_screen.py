"""Screening route: bounds, exclusion of training structures, domain, handoff."""

import json
from io import BytesIO

import pandas as pd
import pytest
from rdkit import Chem

from v3 import screen
from v3.science import CSV, encoded


def noop(_):
    pass


# --------------------------------------------------------------- pure helpers


def test_bounds_defaults():
    assert screen._bounds({}) == (
        screen.DEFAULT_MAX_SCREEN,
        screen.DEFAULT_TOP_K,
        True,
        "score",
    )


def test_bounds_reject_out_of_range():
    for bad in ({"max_screen": 99}, {"max_screen": 10_001}, {"max_screen": "500"},
                {"top_k": 9}, {"top_k": 201}, {"ro5_only": "yes"},
                {"ranking": "alphabetic"}):
        with pytest.raises(ValueError):
            screen._bounds(bad)


def test_bounds_accept_valid():
    assert screen._bounds({"max_screen": 100, "top_k": 10, "ro5_only": False}) == (100, 10, False, "score")
    assert screen._bounds({"ranking": "scaffold"})[3] == "scaffold"


def test_canonical_normalises_equivalent_smiles():
    a, ka = screen._canonical("CCO")
    b, kb = screen._canonical("OCC")
    assert a == b and ka == kb


def test_canonical_rejects_invalid():
    assert screen._canonical("not-a-smiles") == (None, None)
    assert screen._canonical(None) == (None, None)


def test_ro5_boundaries():
    ok = {"MW": 500.0, "HBA": 10, "HBD": 5, "LogP": 5.0}
    assert screen._ro5(ok) is True
    assert screen._ro5({**ok, "MW": 500.1}) is False
    assert screen._ro5({**ok, "LogP": 5.1}) is False
    assert screen._ro5({**ok, "HBA": 11}) is False
    assert screen._ro5({**ok, "HBD": 6}) is False


def test_properties_match_rdkit_for_ethanol():
    props = screen._properties(Chem.MolFromSmiles("CCO"))
    assert props["HBD"] == 1
    assert props["HBA"] == 1
    assert 46.0 < props["MW"] < 46.1
    assert props["RotB"] == 0


def test_bootstrap_ci_is_deterministic_and_brackets_the_mean():
    values = [1] * 80 + [0] * 20
    a = screen._bootstrap_ci(values)
    b = screen._bootstrap_ci(values)
    assert a == b
    assert a[0] <= 0.8 <= a[1]


def test_bootstrap_ci_handles_empty():
    assert screen._bootstrap_ci([]) is None


# ------------------------------------------------------- training exclusion


def _fixture(n_candidates=60):
    # Use the full archive: the scaffold split needs both classes represented on
    # each side, which a head() slice cannot guarantee.
    train = pd.read_csv(CSV)
    train_raw = train.to_csv(index=False).encode()

    # Mix real candidates with molecules that are literally in the training set:
    # those must be dropped as leakage, not scored.
    leaked = train.head(5)[["smiles"]].rename(columns={"smiles": "SMILES"})
    leaked["pIC50"] = 6.0
    extra = pd.DataFrame({
        "SMILES": ["CC(=O)Oc1ccccc1C(=O)O", "CN1C=NC2=C1C(=O)N(C(=O)N2C)C",
                   "CC(C)Cc1ccc(cc1)C(C)C(=O)O", "OC(=O)c1ccccc1O", "CCN(CC)CC"],
        "pIC50": [5.0, 4.0, 6.5, 5.5, 3.0],
    })
    cand = pd.concat([leaked, extra], ignore_index=True).head(n_candidates)
    raw = cand.to_csv(index=False).encode()
    state = {"sources": {"candidates.csv": (raw, {"sha256": "unused"})}}
    return state, train_raw, cand


@pytest.fixture(scope="module")
def screened():
    """One real screening run shared by the end-to-end assertions (~60-90 s)."""
    state, train_raw, cand = _fixture()
    caps = {}
    outs = screen.analyze(
        state, train_raw, {"max_screen": 100, "top_k": 10}, noop, encoded, captures=caps
    )
    return {
        "outs": outs,
        "caps": caps,
        "cand": cand,
        "summary": json.loads(outs["summary.json"]),
    }


def test_screen_end_to_end_excludes_training_structures(screened):
    summary = screened["summary"]
    cand = screened["cand"]
    preds = pd.read_csv(BytesIO(screened["outs"]["tables/screen_predictions.csv"]))

    assert summary["route"] == "screen"
    assert summary["dropped_overlap_with_training"] >= 5, summary
    assert summary["screened"] <= 100
    assert summary["shortlist_n"] <= 10

    scored = set(preds.smiles)
    for s in cand.SMILES.head(5):
        canon, _ = screen._canonical(s)
        if canon:
            assert canon not in scored, f"training structure leaked into screen: {s}"


def test_screen_outputs_are_self_consistent(screened):
    outs, summary = screened["outs"], screened["summary"]
    flow = pd.read_csv(BytesIO(outs["tables/screen_flow.csv"]))
    shortlist = pd.read_csv(BytesIO(outs["tables/screen_shortlist.csv"]))
    preds = pd.read_csv(BytesIO(outs["tables/screen_predictions.csv"]))

    stage = dict(zip(flow.stage, flow.n))
    assert stage["候选集原始记录"] == summary["candidates_total"]
    assert stage["实际打分"] == summary["screened"] == len(preds)
    assert stage["进入候选清单"] == summary["shortlist_n"] == len(shortlist)
    assert list(shortlist.score) == sorted(shortlist.score, reverse=True)


def test_screen_summary_reports_diversity_cost(screened):
    div = screened["summary"]["shortlist_diversity"]
    summary = screened["summary"]
    assert div["ranking"] == "score"
    assert 0 < div["unique_murcko_scaffold"] <= div["unique_inchikey"] <= summary["shortlist_n"]
    assert div["scaffold_coverage"] == pytest.approx(
        div["unique_murcko_scaffold"] / summary["shortlist_n"]
    )
    assert 0 < div["max_single_scaffold_share"] <= 1
    # score mode *is* the pure-score order, so the measured cost must be zero
    assert div["score_cost"] == 0
    assert div["mean_score"] == div["mean_score_if_pure_score_ranking"]


def test_screen_handoff_binds_real_artifacts(screened):
    from v3 import handoff as ho
    from v3.science import digest

    outs = screened["outs"]
    doc = json.loads(outs["handoff.json"])
    assert doc["route"] == "screen"
    assert ho.validate(doc) is True
    assert doc["signature"]["signed_by_platform"] is False
    assert digest(outs[doc["primary_evidence"]]) == doc["evidence_id"]
    for name, sha in doc["evidence_bindings"].items():
        assert digest(outs[name]) == sha, name
    assert any("回溯" in p["statement"] for p in doc["propositions"])


def test_screen_report_forbids_extrapolation(screened):
    report = screened["outs"]["report.md"].decode()
    assert "不能外推" in report
    assert "不是活性预测" in report
    assert "特异度为 0" in report


def test_screen_emits_figures_as_captures(screened):
    caps = screened["caps"]
    assert caps, "expected figures in captures"
    for name in caps:
        assert name.startswith("figures/")
        assert name.endswith((".svg", ".pdf", ".tiff", ".png"))
    stems = {n.rsplit(".", 1)[0] for n in caps}
    # four formats (svg/pdf/tiff/png) for every figure
    assert len(caps) == 4 * len(stems)
    assert {n.rsplit(".", 1)[1] for n in caps} == {"svg", "pdf", "tiff", "png"}


def test_screen_rejects_wrong_candidate_header():
    bad = pd.DataFrame({"smiles": ["CCO"], "value": [1.0]}).to_csv(index=False).encode()
    state = {"sources": {"candidates.csv": (bad, {"sha256": "x"})}}
    state_train, train_raw, _ = _fixture()
    with pytest.raises(ValueError):
        screen.analyze(state, train_raw, {}, noop, encoded, captures={})


# ------------------------------------------------- fair scaffold allocation


def test_scaffold_quotas_conserve_budget():
    sizes = {"a": 100, "b": 1, "c": 7, "d": 2}
    q = screen._scaffold_quotas(sizes, 10)
    assert sum(q.values()) == 10
    assert all(q[k] <= sizes[k] for k in sizes)
    # every scaffold keeps one slot before any scaffold gets a second
    assert all(q[k] >= 1 for k in sizes)


def test_scaffold_quotas_favour_large_series_without_monopoly():
    q = screen._scaffold_quotas({"big": 400, "mid": 40, "small": 1}, 20)
    assert sum(q.values()) == 20
    assert q["big"] > q["mid"] > q["small"]
    # sqrt weighting keeps a single series from taking the whole shortlist
    assert q["big"] < 20


def test_scaffold_quotas_never_exceed_group_size():
    q = screen._scaffold_quotas({"a": 2, "b": 2, "c": 200}, 30)
    assert sum(q.values()) == 30
    assert q["a"] <= 2 and q["b"] <= 2
    assert q["c"] == 26


def test_scaffold_quotas_budget_below_scaffold_count_uses_scores():
    q = screen._scaffold_quotas(
        {"a": 5, "b": 5, "c": 5}, 2, priority={"c": 0.9, "a": 0.8, "b": 0.1}
    )
    assert sum(q.values()) == 2
    assert q == {"a": 1, "b": 0, "c": 1}


def test_scaffold_quotas_handles_pool_smaller_than_budget():
    assert screen._scaffold_quotas({"a": 2, "b": 3}, 50) == {"a": 2, "b": 3}


def test_scaffold_quotas_are_key_order_independent():
    sizes = {"x": 9, "y": 7, "z": 1}
    shuffled = dict(reversed(list(sizes.items())))
    assert screen._scaffold_quotas(sizes, 12) == screen._scaffold_quotas(shuffled, 12)


def _fake_scaffold(smiles):
    return smiles.split("_")[0]


def _analogue_pool():
    rows = [{"smiles": f"big_{i:02d}", "score": 0.999 - i * 0.001} for i in range(60)]
    rows += [{"smiles": f"mid_{i}", "score": 0.500 - i * 0.01} for i in range(6)]
    rows += [{"smiles": f"one_{i}", "score": 0.300 - i * 0.01} for i in range(3)]
    return pd.DataFrame(rows)


def test_score_ranking_still_clusters_analogues(monkeypatch):
    monkeypatch.setattr(screen, "_scaffold", _fake_scaffold)
    pool = _analogue_pool()
    top = screen.select_shortlist(pool, 10, "score")
    assert len(top) == 10
    assert top.smiles.str.startswith("big_").all()


def test_scaffold_ranking_breaks_up_the_analogue_cluster(monkeypatch):
    monkeypatch.setattr(screen, "_scaffold", _fake_scaffold)
    pool = _analogue_pool()
    score_top = screen.select_shortlist(pool, 10, "score")
    div = screen.select_shortlist(pool, 10, "scaffold")

    assert len(div) == 10
    # all three chemotypes are represented, not just the high-scoring series
    assert div.smiles.map(_fake_scaffold).nunique() == 3
    # diversity is not free: it trades mean score, and that cost is visible
    assert div.score.mean() < score_top.score.mean()


def test_scaffold_ranking_respects_quota_and_group_order(monkeypatch):
    monkeypatch.setattr(screen, "_scaffold", _fake_scaffold)
    pool = _analogue_pool()
    diag = {}
    shortlist = screen.select_shortlist(pool, 20, "scaffold", diag=diag)

    counts = shortlist.smiles.map(_fake_scaffold).value_counts()
    assert sum(counts) == 20
    assert diag["mode"] == "scaffold"
    assert diag["quota_exponent"] == screen.SCAFFOLD_QUOTA_EXPONENT
    for group in ("big", "mid", "one"):
        assert diag["quotas"][group] == int(counts[group])
        sub = shortlist[shortlist.smiles.str.startswith(f"{group}_")]
        assert list(sub.score) == sorted(sub.score, reverse=True)


def test_scaffold_ranking_is_deterministic(monkeypatch):
    monkeypatch.setattr(screen, "_scaffold", _fake_scaffold)
    pool = _analogue_pool()
    a = screen.select_shortlist(pool, 12, "scaffold")
    b = screen.select_shortlist(pool.sample(frac=1, random_state=3), 12, "scaffold")
    assert list(a.smiles) == list(b.smiles)


def test_scaffold_ranking_handles_pool_smaller_than_top_k(monkeypatch):
    monkeypatch.setattr(screen, "_scaffold", _fake_scaffold)
    pool = pd.DataFrame(
        [{"smiles": f"a_{i}", "score": 0.5 - i * 0.01} for i in range(4)]
    )
    out = screen.select_shortlist(pool, 10, "scaffold")
    assert len(out) == 4


def test_score_mode_diag_reports_no_quota(monkeypatch):
    monkeypatch.setattr(screen, "_scaffold", _fake_scaffold)
    diag = {}
    screen.select_shortlist(_analogue_pool(), 10, "score", diag=diag)
    assert diag["mode"] == "score"
    assert diag["quota_exponent"] is None and diag["largest_quota"] is None


def test_the_screening_archive_carries_the_card_pair(screened):
    """A screening score is only reviewable next to what it was trained on."""
    import hashlib

    from v3 import cards

    outs, summary = screened["outs"], screened["summary"]
    assert {
        "cards/dataset-card.json",
        "cards/model-card.json",
        "cards/model-card.md",
    } <= set(outs)
    dataset = json.loads(outs["cards/dataset-card.json"])
    model = json.loads(outs["cards/model-card.json"])
    assert dataset["kind"] == "dataset" and model["kind"] == "model"
    assert model["route"] == "screen"
    assert model["model_id"] == summary["model_id"]
    assert model["training_data"]["card_sha256"] == cards.digest(dataset)
    assert summary["dataset_card_sha256"] == cards.digest(dataset)
    assert summary["model_card_sha256"] == cards.digest(model)
    assert hashlib.sha256(outs["cards/model-card.json"]).hexdigest() == cards.digest(model)


def test_the_archive_carries_the_cheminformatics_readout(screened):
    """Clusters, common core and the PCA projection must come from this run."""
    outs, summary = screened["outs"], screened["summary"]
    chem = summary["cheminformatics"]
    assert chem["clusters"]["n_molecules"] >= 2
    assert chem["clusters"]["n_clusters"] >= 1
    assert chem["common_substructure"]["n_atoms"] >= 1
    assert chem["pharmacophore"]["totals"]
    assert "tables/shortlist_clusters.csv" in outs
    space = chem["chemical_space"]
    if space.get("available") is False:
        assert "tables/screen_space.csv" not in outs
    else:
        assert "tables/screen_space.csv" in outs
        assert sum(space["explained_variance_ratio"]) <= 1.000001
        assert "PCA" in space["method"]


def test_the_archive_carries_the_model_attribution(screened):
    """SHAP must explain the same frozen model, and the arithmetic must add up."""
    outs, summary = screened["outs"], screened["summary"]
    explanation = summary["model_explanations"]
    assert explanation.get("available") is not False, explanation
    assert explanation["library"]["max_evals"] >= 2 * 12 + 1
    assert explanation["max_additivity_residual"] < 1e-9
    assert "tables/shap_contributions.csv" in outs
    assert explanation["molecules"][0]["top"]
    assert "不是因果证据" in explanation["note"]


def test_the_archive_reports_ensemble_spread(screened):
    """Spread is measured per shortlisted molecule and labelled as disagreement."""
    outs, summary = screened["outs"], screened["summary"]
    block = summary["model_uncertainty"]
    assert block.get("available") is not False, block
    assert block["n_trees"] == 64
    assert block["n_measured"] >= 1
    assert "tables/screen_uncertainty.csv" in outs
    frame = pd.read_csv(BytesIO(outs["tables/screen_uncertainty.csv"]))
    assert {"vote_std", "vote_p05", "vote_p95", "n_trees"} <= set(frame.columns)
    assert (frame["vote_std"] >= 0).all()
    assert (frame["vote_p05"] <= frame["vote_p95"]).all()
    assert "不是抽样置信区间" in block["note"]
