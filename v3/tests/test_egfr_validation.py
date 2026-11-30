import copy
import json

import pytest

from v3.egfr_validation import activity_label, curate, load_snapshots, metrics, parent_key
from v3.science import run


@pytest.fixture
def sample():
    sources = {}
    load_snapshots(sources, False)
    def read(kind):
        return json.loads(sources["CHEMBL5509029-" + kind + ".json"][0])
    return read("assay"), read("activities")


def test_threshold_and_single_class_metrics():
    assert [activity_label(v) for v in [1000, 1001, 9999, 10000]] == [1, None, None, 0]
    m = metrics([1, 1], [0.9, 0.4])
    assert m["roc_auc"] is None and m["specificity"] is None and m["balanced_accuracy"] is None
    assert m["sensitivity"] == 0.5
    assert metrics([],[])["brier"] is None


def test_stress_fixture_contains_two_classes(sample):
    rows, report = curate(*sample, set(), set())
    assert report["historical_overlap"] == 0
    assert sum(r["label"] for r in rows) == 1 and len(rows) == 17


def test_leakage_on_noneligible_row_drops_entire_assay(sample):
    assay, page = sample
    r = next(r for r in page["activities"] if r["standard_relation"] != "=")
    rows, audit = curate(assay, page, set(), {parent_key(r["canonical_smiles"])})
    assert not rows and audit["historical_overlap"] >= 1
    assert parent_key("C[C@H](O)C(=O)[O-].[Na+]") == parent_key("C[C@@H](O)C(=O)O")


def test_reject_incomplete_assay_or_wrong_target(sample):
    assay, page = sample
    other = copy.deepcopy(page)
    other["page_meta"]["total_count"] += 1
    with pytest.raises(ValueError):
        curate(assay, other, set(), set())
    with pytest.raises(ValueError):
        curate({**assay,"target_chembl_id":"wrong"}, page, set(), set())


def test_offline_snapshot_missing_or_tampered():
    with pytest.raises(ValueError, match="离线"):
        run("egfr_external", {}, offline=True, progress=lambda _: None)
    sources = {}
    load_snapshots(sources, False)
    sources["CHEMBL5509029-activities.json"] = (b"changed",{})
    with pytest.raises(ValueError, match="摘要"):
        load_snapshots(sources, True)
