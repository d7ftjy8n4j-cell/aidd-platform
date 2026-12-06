"""Archive index and member serving, for the outputs centre.

The centre's job is to show what a finished archive contains without recomputing
anything. So the tests check three things: the grouping is faithful to the member
list, nothing unsafe can be read out of the zip, and the HTTP layer serves a figure
inline while refusing to let an archive member become script in the app's origin.
"""

import base64
import io
import json
from zipfile import ZipFile, ZIP_DEFLATED

import pytest
from fastapi.testclient import TestClient

from v3 import paper_outputs, store, worker
from v3.api import app

H = {"X-YCG-Action": "local"}


def make_archive(tmp_path, members):
    path = tmp_path / "archive.zip"
    with ZipFile(path, "w", ZIP_DEFLATED) as zf:
        for name, data in members:
            zf.writestr(name, data)
    return path


BASE_MEMBERS = [
    ("figures/target-venn.svg", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
    ("figures/target-venn.png", b"\x89PNG\r\n\x1a\n fake"),
    ("figures/target-venn.tiff", b"II*\x00 fake"),
    ("tables/ranking.csv", b"gene,degree\nEGFR,21\nTP53,18\nAKT1,9\n"),
    ("tables/empty.csv", b"gene,degree\n"),
    ("cards/dataset-card.json", b'{"target": "CHEMBL203"}'),
    ("knime/columns.json", b"[]"),
    ("sources/receptor.pdb", b"ATOM      1  N   MET A   1\n"),
    ("report.md", b"# report\n"),
    ("report.docx", b"PK fake"),
    ("summary.json", b"{}"),
    ("handoff.json", b"{}"),
    ("reference.json", b"{}"),
    ("source-index.json", b"{}"),
    ("manifest.json", b"{}"),
    ("docking/poses.pdbqt", b"MODEL 1\n"),
    ("logs/run.log", b"started\n"),
]


# ------------------------------------------------------------------ grouping


def test_the_index_groups_members_without_inventing_any(tmp_path):
    index = paper_outputs.scan(make_archive(tmp_path, BASE_MEMBERS))

    assert index["schema"] == "ycg.archive-index.v1"
    assert index["total_members"] == len(BASE_MEMBERS)

    figure = index["figures"][0]
    assert figure["stem"] == "target-venn"
    # vector first: a paper needs SVG; TIFF is the largest and comes last
    assert list(figure["formats"]) == ["svg", "png", "tiff"]
    assert figure["preferred"] == "svg"

    tables = {item["name"]: item for item in index["tables"]}
    assert tables["ranking"]["rows"] == 3
    assert tables["empty"]["rows"] == 0, "a header-only table has zero data rows"
    assert tables["ranking"]["path"] == "tables/ranking.csv"

    documents = [item["name"] for item in index["documents"]]
    assert documents[0] == "report.md", "the report is what a reader opens first"
    assert "summary.json" in documents

    assert [item["path"] for item in index["cards"]] == ["cards/dataset-card.json"]
    assert [item["path"] for item in index["knime"]] == ["knime/columns.json"]
    assert [item["path"] for item in index["docking"]] == ["docking/poses.pdbqt"]
    # a member the index has no category for is still listed, never dropped
    assert [item["path"] for item in index["other"]] == ["logs/run.log"]


def test_an_index_of_a_missing_archive_fails_rather_than_returning_an_empty_one(tmp_path):
    with pytest.raises(Exception):
        paper_outputs.scan(tmp_path / "nope.zip")


# --------------------------------------------------------------------- safety


@pytest.mark.parametrize("name", ["../escape.png", "/etc/passwd", "tables/../../x.csv"])
def test_member_paths_outside_the_archive_are_refused(tmp_path, name):
    path = make_archive(tmp_path, BASE_MEMBERS)
    with pytest.raises(ValueError):
        paper_outputs.read_member(path, name)


def test_a_doubled_slash_cannot_reach_a_different_member(tmp_path):
    """The path is normalised, then looked up as written: no aliasing, no escape."""
    path = make_archive(tmp_path, BASE_MEMBERS)
    with pytest.raises(KeyError):
        paper_outputs.read_member(path, "tables//ranking.csv")


def test_a_duplicate_member_is_an_error_not_a_coin_flip(tmp_path):
    path = make_archive(
        tmp_path,
        [("tables/ranking.csv", b"a\n1\n"), ("tables/ranking.csv", b"a\n2\n")],
    )
    with pytest.raises(ValueError, match="重复成员"):
        paper_outputs.scan(path)


def test_reading_a_member_returns_its_bytes_and_flags_truncation(tmp_path):
    path = make_archive(tmp_path, BASE_MEMBERS)
    data, truncated = paper_outputs.read_member(path, "tables/ranking.csv")
    assert data.startswith(b"gene,degree") and truncated is False
    head, truncated = paper_outputs.read_member(path, "tables/ranking.csv", limit_bytes=4)
    assert head == b"gene" and truncated is True
    with pytest.raises(KeyError):
        paper_outputs.read_member(path, "tables/missing.csv")


# ----------------------------------------------------------------- via HTTP


def matrix_text():
    genes = [f"G{i:02d}" for i in range(8)]
    samples = [f"s{i}" for i in range(1, 7)]
    rows = ["gene," + ",".join(samples)]
    for index, gene in enumerate(genes):
        base = 3.0 + index * 0.4
        shift = 1.5 if index < 4 else -1.5
        values = [f"{base:.3f}" for _ in range(3)]
        values += [f"{base + shift:.3f}" for _ in range(3)]
        rows.append(gene + "," + ",".join(values))
    return "\n".join(rows) + "\n"


GROUPS = (
    "sample,group,batch\n"
    "s1,control,b1\ns2,control,b1\ns3,control,b1\n"
    "s4,treated,b2\ns5,treated,b2\ns6,treated,b2\n"
)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")


def completed_omics_task(api):
    key = api.post(
        "/api/projects",
        headers=H,
        json={
            "question": "分析上传的表达矩阵并与靶点交叉",
            "method": "manual",
            "manual_plan": {"route": "omics", "rationale": "组学"},
        },
    ).json()["id"]
    for kind, text in (("expression", matrix_text()), ("samples", GROUPS)):
        assert (
            api.post(
                f"/api/projects/{key}/omics-files",
                headers=H,
                json={
                    "kind": kind,
                    "source": "test",
                    "content_base64": base64.b64encode(text.encode()).decode(),
                },
            ).status_code
            == 201
        )
    assert (
        api.post(
            f"/api/projects/{key}/approve",
            headers=H,
            json={
                "plan": {"route": "omics", "rationale": "组学"},
                "reviewer": "omics",
                "options": {"batch_adjust": True},
            },
        ).status_code
        == 201
    )
    worker.work(once=True)
    task = store.project(key)["tasks"][0]
    assert task["status"] == "complete", task["message"]
    return key, task["id"]


def test_the_artifacts_endpoint_describes_a_real_archive(api):
    key, task = completed_omics_task(api)
    response = api.get(f"/api/projects/{key}/tasks/{task}/artifacts")
    assert response.status_code == 200, response.text
    index = response.json()

    stems = {figure["stem"] for figure in index["figures"]}
    assert stems, "the omics route draws figures; the index must list them"
    tables = {item["name"]: item for item in index["tables"]}
    # the two-state batch evidence from C-01 is visible here, with real row counts
    assert tables["pca_uncorrected"]["rows"] == 6
    assert tables["batch_cells"]["rows"] >= 2
    documents = {item["name"] for item in index["documents"]}
    assert {"report.md", "summary.json", "handoff.json"} <= documents


def test_a_figure_is_served_inline_but_under_a_sandboxing_policy(api):
    key, task = completed_omics_task(api)
    index = api.get(f"/api/projects/{key}/tasks/{task}/artifacts").json()
    figure = index["figures"][0]
    fmt = figure["preferred"]
    response = api.get(
        f"/api/projects/{key}/tasks/{task}/artifact",
        params={"path": f"figures/{figure['stem']}.{fmt}"},
    )
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in response.headers["content-security-policy"]
    assert response.headers["content-disposition"].startswith("inline")
    assert response.content

    download = api.get(
        f"/api/projects/{key}/tasks/{task}/artifact",
        params={"path": f"figures/{figure['stem']}.{fmt}", "download": "true"},
    )
    assert download.headers["content-disposition"].startswith("attachment")


def test_only_members_of_that_archive_can_be_fetched(api):
    key, task = completed_omics_task(api)
    traversal = api.get(
        f"/api/projects/{key}/tasks/{task}/artifact",
        params={"path": "../summary.json"},
    )
    assert traversal.status_code == 422
    missing = api.get(
        f"/api/projects/{key}/tasks/{task}/artifact",
        params={"path": "tables/not-there.csv"},
    )
    assert missing.status_code == 404


def test_no_archive_means_no_index(api):
    key = api.post(
        "/api/projects",
        headers=H,
        json={
            "question": "一个尚未运行的项目",
            "method": "manual",
            "manual_plan": {"route": "omics", "rationale": "组学"},
        },
    ).json()["id"]
    response = api.get(f"/api/projects/{key}/tasks/does-not-exist/artifacts")
    assert response.status_code == 404
