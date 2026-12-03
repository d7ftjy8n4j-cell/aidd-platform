"""Effect sizes, batch centring and preranked GSEA, through the route.

The three additions answer different questions and are tested separately: how
large is the difference, did a batch shift it, and is a gene set concentrated at
one end of the ranking. None of them is allowed to claim more than that.
"""

import base64
import csv
import io
import json
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from v3 import omics as om
from v3 import store, worker
from v3.api import app

H = {"X-YCG-Action": "local"}
TAB = "\t"

GENES = [f"G{i:02d}" for i in range(12)]
SAMPLES = ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"]


def matrix_text():
    rows = ["gene," + ",".join(SAMPLES)]
    for index, gene in enumerate(GENES):
        base = 2.0 + index * 0.3
        # the treated group moves the first six genes up and the rest down
        shift = 2.0 if index < 6 else -2.0
        values = [f"{base + (0.05 * i):.3f}" for i in range(4)]
        values += [f"{base + shift + (0.05 * i):.3f}" for i in range(4)]
        rows.append(gene + "," + ",".join(values))
    return "\n".join(rows) + "\n"


GROUPS = (
    "sample,group,batch\n"
    "s1,control,b1\ns2,control,b1\ns3,control,b2\ns4,control,b2\n"
    "s5,treated,b1\ns6,treated,b1\ns7,treated,b2\ns8,treated,b2\n"
)

GMT = (
    "UP\tfirst six genes\t" + TAB.join(GENES[:6]) + "\n"
    "DOWN\tlast six genes\t" + TAB.join(GENES[6:]) + "\n"
    "SPREAD\tmixed\t" + TAB.join(GENES[::2]) + "\n"
)


# --------------------------------------------------------------- unit level


def test_the_effect_size_has_the_right_sign_and_scale():
    a = np.array([1.0, 1.2, 0.9, 1.1])
    b = np.array([3.0, 3.2, 2.9, 3.1])
    g = om._hedges_g(a, b)
    assert g > 0, "b is larger, so the standardised difference must be positive"
    assert 5 < g < 15
    assert om._hedges_g(a, a) == 0.0
    assert om._hedges_g(np.array([1.0]), np.array([2.0])) is None


def test_batch_centring_removes_a_known_offset_and_says_what_it_did():
    frame = pd.DataFrame(
        {"a1": [1.0, 10.0], "a2": [3.0, 12.0], "b1": [101.0, 110.0], "b2": [103.0, 112.0]},
        index=["g1", "g2"],
    )
    adjusted, report = om.batch_center(
        frame, {"a1": "A", "a2": "A", "b1": "B", "b2": "B"}
    )
    assert adjusted["a1"].tolist() == pytest.approx([-1.0, -1.0])
    assert adjusted["b1"].tolist() == pytest.approx([-1.0, -1.0])
    assert report["batches_used"] == {"A": 2, "B": 2}
    assert "不是 ComBat" in report["not"]
    assert report["mean_abs_offset_per_batch"]["B"] > report["mean_abs_offset_per_batch"]["A"]


def test_a_single_sample_batch_is_not_centred():
    frame = pd.DataFrame({"a1": [1.0], "a2": [3.0], "b1": [50.0]}, index=["g1"])
    with pytest.raises(om.OmicsError):
        om.batch_center(frame, {"a1": "A", "a2": "A", "b1": "B"})


def test_gmt_parsing_keeps_names_and_rejects_broken_lines():
    sets = om.parse_gmt(GMT.encode())
    assert set(sets) == {"UP", "DOWN", "SPREAD"}
    assert sets["UP"] == GENES[:6]
    with pytest.raises(om.OmicsError):
        om.parse_gmt(b"only_one_field\n")
    with pytest.raises(om.OmicsError):
        om.parse_gmt(b"")


def ranked_table():
    return pd.DataFrame(
        {"feature": GENES, "t": np.linspace(6.0, -6.0, len(GENES))}
    )


def test_gsea_finds_the_concentrated_sets_and_not_the_spread_one():
    result, meta = om.gsea(ranked_table(), om.parse_gmt(GMT.encode()), permutations=400, seed=11)
    by_name = {row.gene_set: row for row in result.itertuples()}
    assert by_name["UP"].es > 0.8 and by_name["UP"].p_value < 0.05
    assert by_name["DOWN"].es < -0.8 and by_name["DOWN"].p_value < 0.05
    assert by_name["SPREAD"].p_value > 0.2
    assert meta["gene_sets_tested"] == 3
    assert "不说明机制" in meta["note"]


def test_gsea_is_deterministic_for_a_fixed_seed():
    table = ranked_table()
    sets = om.parse_gmt(GMT.encode())
    first, _ = om.gsea(table, sets, permutations=200, seed=5)
    second, _ = om.gsea(table, sets, permutations=200, seed=5)
    assert first.equals(second)


def test_gsea_refuses_a_ranking_too_short_to_rank():
    small = pd.DataFrame({"feature": GENES[:5], "t": [1, 2, 3, 4, 5]})
    with pytest.raises(om.OmicsError):
        om.gsea(small, {"X": GENES[:3]}, permutations=50)


def test_gsea_counts_the_sets_it_skipped():
    table = ranked_table()
    sets = {"tiny": GENES[:2], "huge": GENES, "missing": ["NOT_A_GENE"]}
    with pytest.raises(om.OmicsError):
        om.gsea(table, sets, permutations=50, min_size=5, max_size=10)


# --------------------------------------------------------------- route level


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")


def project(api):
    return api.post(
        "/api/projects",
        headers=H,
        json={
            "question": "分析上传的表达矩阵并与靶点交叉",
            "method": "manual",
            "manual_plan": {"route": "omics", "rationale": "组学"},
        },
    ).json()["id"]


def upload(api, key, kind, text):
    return api.post(
        f"/api/projects/{key}/omics-files",
        headers=H,
        json={
            "kind": kind,
            "source": "test",
            "content_base64": base64.b64encode(text.encode()).decode(),
        },
    )


def test_a_gmt_upload_is_validated_at_upload_time(api):
    key = project(api)
    good = upload(api, key, "genesets", GMT)
    assert good.status_code == 201, good.text
    assert good.json()["gene_sets"] == 3
    bad = upload(api, key, "genesets", "broken_line\n")
    assert bad.status_code == 422
    assert "GMT" in bad.text


def test_the_engine_rejects_an_option_it_does_not_take(api):
    key = project(api)
    upload(api, key, "expression", matrix_text())
    upload(api, key, "samples", GROUPS)
    response = api.post(
        f"/api/projects/{key}/approve",
        headers=H,
        json={
            "plan": {"route": "omics", "rationale": "组学"},
            "reviewer": "omics",
            "options": {"normalise": "zscore"},
        },
    )
    assert response.status_code in {409, 422}


def test_omics_with_gene_sets_runs_end_to_end(api):
    key = project(api)
    assert upload(api, key, "expression", matrix_text()).status_code == 201
    assert upload(api, key, "samples", GROUPS).status_code == 201
    assert upload(api, key, "genesets", GMT).status_code == 201
    assert api.post(
        f"/api/projects/{key}/approve",
        headers=H,
        json={
            "plan": {"route": "omics", "rationale": "组学"},
            "reviewer": "omics",
            "options": {"batch_adjust": True},
        },
    ).status_code == 201
    worker.work(once=True)
    task = store.project(key)["tasks"][0]
    assert task["status"] == "complete", task["message"]

    with ZipFile(store.home() / task["archive"]) as z:
        members = set(z.namelist())
        summary = json.loads(z.read("summary.json"))
        gsea = list(csv.DictReader(io.StringIO(z.read("tables/gsea.csv").decode())))
        differential = list(
            csv.DictReader(io.StringIO(z.read("tables/differential.csv").decode()))
        )
        report = z.read("report.md").decode()
        cells = list(
            csv.DictReader(io.StringIO(z.read("tables/batch_cells.csv").decode()))
        )
        pca_before = list(
            csv.DictReader(
                io.StringIO(z.read("tables/pca_uncorrected.csv").decode())
            )
        )

    assert summary["gsea"]["available"] is True
    assert summary["gsea"]["gene_sets_tested"] == 3
    assert summary["batch_adjustment"]["batches_used"] == {"b1": 4, "b2": 4}
    assert summary["source_sha256"]["genesets.gmt"]
    assert {row["gene_set"] for row in gsea} == {"UP", "DOWN", "SPREAD"}
    assert "hedges_g" in differential[0]
    assert "不是 ComBat" in report or "批次" in report

    # Both states of the matrix are archived, and the correction is auditable
    # from the archive alone.
    assert "tables/pca_uncorrected.csv" in members
    assert "tables/batch_cells.csv" in members
    assert summary["pca"]["state"] == "after_batch_adjustment"
    assert summary["pca"]["before_adjustment"]["n_components"] >= 2
    assert len(pca_before) == summary["n_samples"]
    assert summary["batch_adjustment"]["group_mean_max_shift"] == 0.0
    assert cells and {row["corrected"] for row in cells} == {"true"}
    assert "分组总均值的最大位移" in report
