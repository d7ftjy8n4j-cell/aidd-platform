"""Regression guard: an upload-driven route must run through the worker.

The omics route had unit tests that passed while the route could not run from
the workstation at all: the API stored the uploaded files, and the worker
started with an empty `sources` dict, so every real task failed with
"组学路线需要上传 expression.csv". Unit tests that build `sources` by hand cannot
see that. These tests go through the public surface and the real worker, which
is the path a researcher uses.
"""

import base64
import json
import time
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from v3 import archive, store, worker
from v3.api import app
from v3.tests import fixtures

H = {"X-YCG-Action": "local"}

MATRIX = (
    "gene,s1,s2,s3,s4,s5,s6\n"
    "G1,5.0,5.2,4.9,5.1,9.0,9.3\n"
    "G2,3.0,3.1,2.9,3.0,3.2,3.1\n"
    "G3,7.0,7.2,6.8,7.1,2.0,2.1\n"
)
GROUPS = (
    "sample,group\n"
    "s1,control\ns2,control\ns3,control\n"
    "s4,treated\ns5,treated\ns6,treated\n"
)


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")


def project(api, route, question):
    return api.post(
        "/api/projects",
        headers=H,
        json={
            "question": question,
            "method": "manual",
            "manual_plan": {"route": route, "rationale": "端到端回归"},
        },
    ).json()["id"]


def upload(api, key, endpoint, kind, raw, source):
    return api.post(
        f"/api/projects/{key}/{endpoint}",
        headers=H,
        json={
            "kind": kind,
            "source": source,
            "content_base64": base64.b64encode(raw).decode(),
        },
    )


def approve(api, key, route, options):
    return api.post(
        f"/api/projects/{key}/approve",
        headers=H,
        json={
            "plan": {"route": route, "rationale": "端到端回归"},
            "reviewer": "regression",
            "options": options,
        },
    )


def test_omics_runs_from_upload_through_the_worker(api):
    key = project(api, "omics", "分析上传的表达矩阵并与靶点交叉")
    assert upload(api, key, "omics-files", "expression", MATRIX.encode(), "t").status_code == 201
    assert upload(api, key, "omics-files", "samples", GROUPS.encode(), "t").status_code == 201
    assert approve(api, key, "omics", {}).status_code == 201
    worker.work(once=True)
    task = store.project(key)["tasks"][0]
    assert task["status"] == "complete", task["message"]
    with ZipFile(store.home() / task["archive"]) as z:
        summary = json.loads(z.read("summary.json"))
        assert summary["route"] == "omics"
        assert summary["n_features"] == 3


def test_md_runs_from_upload_through_the_worker(api):
    from v3 import md

    if not md.openmm_available()[0]:
        pytest.skip("OpenMM is required")
    key = project(api, "md", "对上传的受体与配体跑短程分子动力学")
    receptor = upload(api, key, "md-files", "receptor", fixtures.crambin_pdb(), "1CRN")
    ligand = upload(api, key, "md-files", "ligand", fixtures.ligand_sdf(), "probe")
    assert receptor.status_code == 201, receptor.text
    assert ligand.status_code == 201, ligand.text
    assert receptor.json()["n_residues"] >= 40
    # Ten steps, not one: at a single step the observables are dominated by the
    # minimisation path and their deviation stops being meaningful.
    assert approve(api, key, "md", {"ps": 0.01, "seed": 20260414}).status_code == 201
    # `work(once=True)` runs one queued task, which need not be this one: another
    # test in the same session may have queued a task first. Drain until this
    # project's task reaches a terminal state instead of assuming one iteration.
    deadline = time.monotonic() + 300
    while True:
        worker.work(once=True)
        task = store.project(key)["tasks"][0]
        if task["status"] in {"complete", "failed", "cancelled"}:
            break
        if time.monotonic() > deadline:
            pytest.fail(f"MD task did not finish: {task['status']} {task['message']}")
    assert task["status"] == "complete", task["message"]
    path = store.home() / task["archive"]
    with ZipFile(path) as z:
        summary = json.loads(z.read("summary.json"))
        assert summary["route"] == "md"
        assert summary["trajectory"]["bytes"] > 0
        assert z.read("trajectory.dcd")[4:8] == b"CORD"
    # The route cannot be bit-reproduced; replay says so instead of failing.
    replay = archive.verify(path)
    assert replay["recompute_class"] == "environment-dependent"
    assert "trajectory.dcd" in replay["not_recompared"]
    assert replay["recompute_reason"]


def test_md_refuses_a_task_without_uploads(api):
    key = project(api, "md", "对上传的受体与配体跑短程分子动力学")
    resp = approve(api, key, "md", {"ps": 0.1, "seed": 1})
    assert resp.status_code == 409
    assert "上传" in resp.text


def test_md_upload_rejects_a_structure_that_is_not_a_protein(api):
    key = project(api, "md", "对上传的受体与配体跑短程分子动力学")
    resp = upload(api, key, "md-files", "receptor", b"hello\nworld\n", "broken")
    assert resp.status_code == 422
    assert "PDB" in resp.text
