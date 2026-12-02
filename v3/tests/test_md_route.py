"""The MD route end to end: upload, simulate, hand off, declare its class.

These tests exercise the route the way the worker calls it, with the fixtures
the engine tests use. They check what a reviewer would check: the archive
carries a parseable observables table, the handoff never claims a stability or
an affinity result, and the route declares the reproducibility class it can
actually meet instead of letting replay fail as "divergent".
"""

import csv
import io
import json

import pytest

from v3 import archive, md_route
from v3.tests import fixtures

PS = 0.001


def state():
    return {
        "case": {},
        "question": "对上传的受体与配体跑短程分子动力学",
        "offline": True,
        "fetcher": lambda url, params=None: (b"", {}),
        "sources": {
            "receptor.pdb": (
                fixtures.crambin_pdb(),
                {"sha256": fixtures.crambin_digest()},
            ),
            "ligand.sdf": (fixtures.ligand_sdf(), {"sha256": "0" * 64}),
        },
    }


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2).encode()


def progress(_message):
    return None


@pytest.fixture(scope="module")
def outputs(tmp_path_factory):
    if not __import__("v3.md", fromlist=["x"]).openmm_available()[0]:
        pytest.skip("OpenMM is required")
    return md_route.analyze(
        state(),
        {"ps": PS, "seed": 20260414},
        progress,
        encoded,
    )


def test_the_route_needs_both_uploads():
    blank = state()
    blank["sources"] = {}
    with pytest.raises(ValueError) as exc:
        md_route.analyze(blank, {}, progress, encoded)
    assert "receptor.pdb" in str(exc.value)


def test_the_archive_carries_the_observables_and_the_trajectory(outputs):
    assert "summary.json" in outputs
    assert "tables/observables.csv" in outputs
    assert "report.md" in outputs
    assert "handoff.json" in outputs
    assert outputs["trajectory.dcd"][4:8] == b"CORD"


def test_the_observables_table_is_a_parseable_csv(outputs):
    """A comma inside a unit string once made this table unreadable."""
    rows = list(csv.reader(io.StringIO(outputs["tables/observables.csv"].decode())))
    assert rows[0] == ["quantity", "value", "unit"]
    assert all(len(row) == 3 for row in rows), rows
    labels = [row[0] for row in rows[1:]]
    assert "surface_area_upper_bound" in labels
    assert "backbone_rmsd" in labels


def test_the_summary_records_the_parameters_and_the_engine(outputs):
    summary = json.loads(outputs["summary.json"])
    assert summary["route"] == "md"
    assert summary["parameters"]["ps"] == PS
    assert summary["parameters"]["seed"] == 20260414
    assert summary["parameters"]["nonbonded_method"] == "PME"
    assert summary["openmm_version"]
    assert summary["rdkit_version"]
    assert summary["platform"]
    assert summary["n_particles"] > 0
    assert len(summary["trajectory"]["sha256"]) == 64


def test_the_summary_does_not_call_the_area_bound_a_sasa(outputs):
    summary = json.loads(outputs["summary.json"])
    assert "sasa_upper_bound_nm2" in summary
    assert "sasa_nm2" not in summary


def test_the_report_states_the_class_and_the_limit(outputs):
    report = outputs["report.md"].decode("utf-8")
    assert "上界" in report
    assert "不是 Shrake-Rupley" not in report.split("面积上界")[0]
    assert "复现类别" in report
    assert md_route.RECOMPUTE["class"] in report


def test_the_handoff_never_claims_a_measurement(outputs):
    doc = json.loads(outputs["handoff.json"])
    assert doc["route"] == "md"
    joined = " ".join(doc["platform_does_not_establish"])
    assert "未执行任何湿实验测量" in joined
    assert "短时轨迹不证明复合物稳定" in joined
    assert doc["signature"]["signed_by_platform"] is False


def test_the_route_declares_an_honest_recompute_class():
    """Replay at 1e-12 would fail a route that cannot be bit-reproduced."""
    policy = md_route.RECOMPUTE
    assert policy["class"] == "environment-dependent"
    assert policy["rel_tol"] > 1e-12
    assert "trajectory.dcd" in policy["exclude_members"]
    assert "tables/observables.csv" not in policy["exclude_members"]
    assert "3e-4" in policy["reason"]


def test_the_archive_reads_that_class_from_the_route():
    assert archive.recompute_policy("md")["class"] == "environment-dependent"
    default = archive.recompute_policy("target")
    assert default["class"] == "byte-identical"
    assert default["rel_tol"] == pytest.approx(1e-12)
