"""Route-level tests for ``generate``.

The engine tests prove the plumbing. These prove the route never lets a
generated string masquerade as an activity prediction, and that an archive of a
generation run replays byte for byte.
"""

import json
import tempfile
from pathlib import Path

import pytest

from v3 import archive, generate_route, handoff, planner, science

OPTIONS = {"epochs": 1, "n_generate": 40, "threads": 4}


@pytest.fixture(scope="module")
def run():
    sources = {}
    output = science.run(
        "generate", sources, offline=True, progress=lambda _: None, options=OPTIONS
    )
    return {"sources": sources, "output": output}


def test_route_is_declared_everywhere():
    assert "generate" in science.ROUTES
    assert len(science.ROUTES["generate"]) == 3
    assert "generate" in handoff.ROUTES
    assert planner.Plan(route="generate", rationale="生成结构用于合成可行性评估").route == "generate"


def test_frontend_can_select_the_route():
    source = (
        Path(__file__).resolve().parents[1] / "frontend" / "src" / "main.tsx"
    ).read_text(encoding="utf-8")
    assert "generate:" in source.split("const names")[1].split("}")[0]


def test_route_produces_the_expected_members(run):
    expected = {
        "model.json",
        "summary.json",
        "report.md",
        "handoff.json",
        "tables/generated.csv",
        "tables/generated_candidates.csv",
    }
    assert expected <= set(run["output"])


def test_output_has_no_activity_column(run):
    """A potency column would be a claim the route cannot support."""
    header = run["output"]["tables/generated.csv"].decode().splitlines()[0]
    columns = [c.strip() for c in header.split(",")]
    forbidden = {"pIC50", "pic50", "activity", "score", "probability", "p_class_1"}
    assert not (set(columns) & forbidden)
    assert "smiles" in columns and "passes_all" in columns


def test_summary_declares_no_activity_prediction(run):
    summary = json.loads(run["output"]["summary.json"])
    assert summary["no_activity_prediction"] is True
    assert "不是活性预测" in summary["note"]
    assert summary["route"] == "generate"


def test_funnel_counts_are_monotone_and_denominated(run):
    funnel = json.loads(run["output"]["summary.json"])["funnel"]
    assert funnel["sampled"] == OPTIONS["n_generate"]
    assert funnel["parsed"] <= funnel["sampled"]
    assert funnel["passes_all"] <= funnel["parsed"]
    assert set(funnel["dropped"]) == {
        "unparsable",
        "lipinski_fail",
        "has_structural_alert",
        "duplicate_of_corpus",
    }
    assert funnel["sampled"] - funnel["parsed"] == funnel["dropped"]["unparsable"]


def test_candidate_table_only_holds_passing_rows(run):
    rows = run["output"]["tables/generated_candidates.csv"].decode().strip().splitlines()
    summary = json.loads(run["output"]["summary.json"])
    assert len(rows) - 1 == summary["funnel"]["passes_all"]


def test_report_opens_by_refusing_to_call_them_drugs(run):
    report = run["output"]["report.md"].decode()
    assert "这不是活性预测" in report
    assert "非法结构计入分母" in report
    assert "复核理由" in report
    assert "字符串合法不等于可合成" in report


def test_card_records_that_the_activity_column_was_unused(run):
    card = json.loads(run["output"]["model.json"])
    assert card["schema"] == generate_route.gen.SCHEMA
    assert "pIC50" in card["corpus"]["note"]
    assert card["weights"]["schema"] == generate_route.gen.WEIGHT_SCHEMA
    assert card["sampling"]["temperature"] == 0.8
    assert card["training"]["torch_threads"] == OPTIONS["threads"]


def test_metrics_in_the_card_carry_denominators(run):
    metrics = json.loads(run["output"]["model.json"])["metrics"]
    assert metrics["denominators"]["validity"] == metrics["n_sampled"]
    assert metrics["denominators"]["uniqueness"] == metrics["n_parsed"]
    assert "不是活性" in metrics["note"]


def test_handoff_is_falsifiable_and_unclaimed(run):
    doc = json.loads(run["output"]["handoff.json"])
    assert doc["route"] == "generate"
    assert doc["signature"]["signed_by_platform"] is False
    for proposition in doc["propositions"]:
        assert proposition.get("falsifier")
    joined = " ".join(doc.get("platform_does_not_establish", []))
    assert "活性" in joined or "measured" in joined.lower()


def test_options_are_validated(run):
    with pytest.raises(ValueError):
        generate_route._clip({"epochs": 999})
    with pytest.raises(ValueError):
        generate_route._clip({"temperature": 0})
    assert generate_route._clip({})["temperature"] == 0.8


def test_archive_replays_byte_identical(run):
    record = {
        "schema": "ycg-run/1",
        "route": "generate",
        "task_id": "verify-generate-route",
        "project_id": "verify",
        "question": "验证生成路线的归档复算",
        "reviewer": "verify",
        "events": [],
        "options": OPTIONS,
        "approved_plan": {"route": "generate", "rationale": "verify"},
    }
    path = Path(tempfile.mkdtemp()) / "generate.zip"
    archive.write(path, record, run["sources"], run["output"])
    result = archive.verify(path)
    assert result["verdict"] == "byte-identical"
    assert result["max_relative_deviation"] == 0.0
    assert len(result["byte_identical"]) >= 6
