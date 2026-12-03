"""Route-level tests for ``gnn``.

The engine tests in ``test_gnn.py`` prove the model is honest. These prove the
route is actually wired into the station: selectable, plannable, hand-off
capable, and replayable from an archive without the training environment.
"""

import json
import tempfile
from pathlib import Path

import pytest

from v3 import archive, gnn, handoff, planner, science

MEMBERS = {
    "model.json",
    "tables/model_membership.csv",
    "summary.json",
    "report.md",
    "handoff.json",
    "cards/dataset-card.json",
    "cards/model-card.json",
    "cards/model-card.md",
}


@pytest.fixture(scope="module")
def run():
    """One route execution, shared by every assertion below."""
    sources = {}
    output = science.run("gnn", sources, offline=False, progress=lambda _: None)
    return {"sources": sources, "output": output}


# ------------------------------------------------------------------- wiring


def test_route_is_declared_everywhere_it_has_to_be():
    assert "gnn" in science.ROUTES
    assert len(science.ROUTES["gnn"]) == 3
    assert "gnn" in handoff.ROUTES
    # the plan schema is what the reviewer approves, so it must accept the route
    plan = planner.Plan(route="gnn", rationale="比对同一骨架留出下的两种模型")
    assert plan.route == "gnn"


def test_frontend_can_select_the_route():
    source = (
        Path(__file__).resolve().parents[1] / "frontend" / "src" / "main.tsx"
    ).read_text(encoding="utf-8")
    listed = source.split("const names")[1].split("}")[0]
    assert "gnn:" in listed


# ---------------------------------------------------------------- execution


def test_route_archives_the_expected_members(run):
    output = run["output"]
    assert MEMBERS <= set(output)
    assert json.loads(output["summary.json"])["route"] == "gnn"


def test_archived_model_is_the_gnn_card(run):
    card = json.loads(run["output"]["model.json"])
    assert card["schema"] == gnn.SCHEMA
    assert card["weights"]["schema"] == gnn.WEIGHT_SCHEMA
    assert card["target"] == "CHEMBL203"
    assert card["endpoint"] == "IC50_nM"
    assert card["split"]["shared_scaffolds"] == 0
    assert len(card["split"]["signature"]) == 64


def test_archived_model_scores_without_the_training_environment(run):
    """The card alone must be enough: weights, ranges, featurisation spec."""
    card = json.loads(run["output"]["model.json"])
    membership = run["output"]["tables/model_membership.csv"].decode()
    held = [
        line.split(",")
        for line in membership.strip().splitlines()[1:]
        if ",test," in line
    ]
    assert held, "留出集为空，无法核对打分"
    smiles = held[0][1]
    archived = float(held[0][-1])
    result = gnn.predict(card, "CHEMBL203", smiles)
    assert abs(result["p_class_1"] - archived) < 1e-6


def test_summary_and_report_share_the_same_numbers(run):
    import hashlib

    summary = json.loads(run["output"]["summary.json"])
    report = run["output"]["report.md"].decode()
    assert f"{summary['roc_auc']:.4f}" in report
    assert summary["n_train"] + summary["n_test"] > 0
    assert summary["model_id"] == hashlib.sha256(run["output"]["model.json"]).hexdigest()


def test_report_states_the_caveats_it_must_state(run):
    report = run["output"]["report.md"].decode()
    assert "未校准" in report
    assert "不是前瞻性" in report
    assert "骨架交集 0" in report
    assert "墙钟耗时不计入归档" in report


def test_cards_bind_the_model_to_target_and_split(run):
    from v3 import cards as cardmod

    dataset = json.loads(run["output"]["cards/dataset-card.json"])
    model = json.loads(run["output"]["cards/model-card.json"])
    assert model["route"] == "gnn"
    assert model["target"]["chembl_id"] == "CHEMBL203"
    assert model["calibration"]["state"] == "uncalibrated"
    assert model["external_validation"]["state"] == "not_run_in_this_archive"
    assert model["training_data"]["card_sha256"] == cardmod.digest(dataset)
    assert model["metrics"]["roc_auc"] is not None


def test_handoff_is_awaiting_review_and_falsifiable(run):
    doc = json.loads(run["output"]["handoff.json"])
    assert doc["route"] == "gnn"
    assert doc["signature"]["signed_by_platform"] is False
    assert doc["status"] == handoff.STATUS
    for proposition in doc["propositions"]:
        assert proposition.get("falsifier"), "每条命题都必须能被证伪"


# ------------------------------------------------------------ replayability


def test_archive_replays_byte_identical(run):
    """P0-15: a third party must be able to re-run this and get the same bytes."""
    record = {
        "schema": "ycg-run/1",
        "route": "gnn",
        "task_id": "verify-gnn-route",
        "project_id": "verify",
        "question": "验证 GNN 路线的归档复算",
        "reviewer": "verify",
        "events": [],
        "approved_plan": {"route": "gnn", "rationale": "verify"},
    }
    path = Path(tempfile.mkdtemp()) / "gnn.zip"
    archive.write(path, record, run["sources"], run["output"])
    result = archive.verify(path)
    assert result["verdict"] == "byte-identical"
    assert result["recompute_class"] == archive.recompute_policy("gnn")["class"]
    assert set(result["matched_outputs"]) >= MEMBERS - {"cards/model-card.md"}
    assert result["max_relative_deviation"] == 0.0
