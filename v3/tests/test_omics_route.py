"""The omics route end to end: upload, analyse, hand off.

These tests use a recorded matrix so they run offline. They check the parts a
reviewer would check: the data type decides the method, the QC reports rather
than deletes, the figures are produced, and the handoff carries the omics
evidence level.
"""

import base64
import io
import json

import pytest
from fastapi.testclient import TestClient

from v3 import omics_route
from v3.api import app
from v3.store import db

LOCAL = {"X-YCG-Action": "local"}

MATRIX = """gene,s1,s2,s3,s4,s5,s6,s7,s8
G1,5.0,5.2,4.9,5.1,9.0,9.3,8.8,9.1
G2,3.0,3.1,2.9,3.0,3.2,3.1,3.0,3.3
G3,7.0,7.2,6.8,7.1,2.0,2.1,1.9,2.2
G4,4.0,4.1,3.9,4.0,4.2,4.0,4.1,4.3
G5,6.0,6.1,5.9,6.0,6.2,6.1,5.9,6.3
G6,1.0,1.1,0.9,1.0,1.2,1.1,0.9,1.3
"""

GROUPS = """sample,group,batch
s1,control,b1
s2,control,b1
s3,control,b2
s4,control,b2
s5,treated,b1
s6,treated,b1
s7,treated,b2
s8,treated,b2
"""

COUNTS = """gene,s1,s2,s3,s4
G1,10,12,11,9
G2,20,22,21,19
G3,30,32,31,29
G4,40,42,41,39
"""


def state(matrix=MATRIX, groups=GROUPS):
    return {
        "case": {},
        "question": "",
        "offline": True,
        "fetcher": lambda url, params=None: (b"", {}),
        "sources": {
            "expression.csv": (matrix.encode(), {"sha256": "0" * 64}),
            "samples.csv": (groups.encode(), {"sha256": "1" * 64}),
        },
    }


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2).encode()


def run(**options):
    captures = {}
    out = omics_route.analyze(state(), options, lambda m: None, encoded, captures)
    return out, captures


# ------------------------------------------------------------------- route


def test_route_produces_the_expected_members():
    out, _ = run()
    assert set(out) == {
        "summary.json",
        "tables/differential.csv",
        "tables/pca.csv",
        "tables/qc.csv",
        "report.md",
        "handoff.json",
    }


def test_summary_records_the_data_type_and_the_groups():
    summary = json.loads(run()[0]["summary.json"])
    assert summary["route"] == "omics"
    assert summary["data_type"] == "log"
    assert summary["groups"] == {"control": 4, "treated": 4}
    assert summary["n_features"] == 6
    assert summary["n_samples"] == 8


def test_summary_records_the_batches():
    summary = json.loads(run()[0]["summary.json"])
    assert summary["batches"] == ["b1", "b2"]


def test_summary_lists_the_limitations():
    summary = json.loads(run()[0]["summary.json"])
    joined = " ".join(summary["limitations"])
    assert "批次" in joined
    assert "不下载 GEO" in joined


def test_route_refuses_a_count_matrix():
    """A count matrix needs a negative-binomial model; the route says so."""
    with pytest.raises(ValueError) as exc:
        omics_route.analyze(
            state(COUNTS, "sample,group,batch\ns1,a,b1\ns2,a,b1\ns3,b,b2\ns4,b,b2\n"),
            {},
            lambda m: None,
            encoded,
        )
    assert "负二项" in str(exc.value)


def test_route_finds_the_differential_features():
    out, _ = run()
    import csv

    rows = list(
        csv.DictReader(io.StringIO(out["tables/differential.csv"].decode("utf-8")))
    )
    assert len(rows) == 6
    significant = [r["feature"] for r in rows if r["significant"] == "True"]
    assert "G1" in significant
    assert "G2" not in significant


def test_route_crosses_with_the_target_set():
    out, _ = run(targets=["G1", "IL6"])
    cross = json.loads(out["summary.json"])["target_cross"]
    assert cross["n_targets"] == 2
    assert cross["overlapping_genes"] == ["G1"]
    assert cross["n_significant_overlapping"] == 1


def test_route_without_targets_says_it_cannot_cross():
    out, _ = run()
    cross = json.loads(out["summary.json"])["target_cross"]
    assert cross["n_targets"] == 0
    assert "无法交叉" in cross["note"]


def test_route_renders_the_volcano_and_the_heatmap():
    _, captures = run()
    stems = {name.rsplit(".", 1)[0] for name in captures}
    assert stems == {"figures/omics-volcano", "figures/omics-heatmap"}
    for name in captures:
        assert name.endswith((".svg", ".pdf", ".tiff", ".png"))


def test_report_states_the_qc_boundary():
    report = run()[0]["report.md"].decode("utf-8")
    assert "QC 只报告不删除" in report
    assert "限制" in report


def test_handoff_carries_the_omics_evidence_level():
    doc = json.loads(run()[0]["handoff.json"])
    assert doc["route"] == "omics"
    assert set(doc["evidence_levels"]["levels_present"]) == {"omics", "database"}
    for proposition in doc["propositions"]:
        assert "omics" in proposition["evidence_levels"]


def test_handoff_does_not_claim_a_measurement():
    doc = json.loads(run()[0]["handoff.json"])
    joined = " ".join(doc["platform_does_not_establish"])
    assert "未执行任何湿实验测量" in joined
    assert "差异表达只说明统计关联" in joined


# -------------------------------------------------------------------- API


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")


def _upload(api, key, kind, text):
    return api.post(
        f"/api/projects/{key}/omics-files",
        headers=LOCAL,
        json={
            "kind": kind,
            "source": "test",
            "content_base64": base64.b64encode(text.encode()).decode(),
        },
    )


def _project(api):
    form = {
        "question": "分析表达矩阵并与靶点交叉",
        "method": "manual",
        "manual_plan": {"route": "omics", "rationale": "组学分析"},
    }
    return api.post("/api/projects", headers=LOCAL, json=form).json()["id"]


def test_upload_accepts_a_matrix(api):
    key = _project(api)
    r = _upload(api, key, "expression", MATRIX)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["n_features"] == 6
    assert body["n_samples"] == 8
    assert len(body["sha256"]) == 64


def test_upload_accepts_a_group_table(api):
    key = _project(api)
    r = _upload(api, key, "samples", GROUPS)
    assert r.status_code == 201, r.text


def test_upload_rejects_an_unusable_matrix(api):
    key = _project(api)
    r = _upload(api, key, "expression", "gene,s1\nG1,not-a-number\n")
    assert r.status_code == 422


def test_upload_rejects_a_group_table_without_the_required_columns(api):
    key = _project(api)
    r = _upload(api, key, "samples", "sample,group2\ns1,a\n")
    assert r.status_code == 422


def test_uploaded_files_are_stored_content_addressed(api):
    key = _project(api)
    r = _upload(api, key, "expression", MATRIX)
    sha = r.json()["sha256"]
    with db() as c:
        row = c.execute(
            "SELECT sha FROM uploads WHERE project=? AND kind='expression' AND sha=?",
            (key, sha),
        ).fetchone()
    assert row is not None


def test_the_omics_route_needs_its_uploads(api):
    key = _project(api)
    r = api.post(
        f"/api/projects/{key}/approve",
        headers=LOCAL,
        json={"reviewer": "验收", "plan": {"route": "omics", "rationale": "组学分析"}},
    )
    assert r.status_code == 201, r.text


def test_the_omics_route_refuses_calculation_options(api):
    key = _project(api)
    r = api.post(
        f"/api/projects/{key}/approve",
        headers=LOCAL,
        json={
            "reviewer": "验收",
            "plan": {"route": "omics", "rationale": "组学分析"},
            "options": {"top_k": 10},
        },
    )
    assert r.status_code == 409
