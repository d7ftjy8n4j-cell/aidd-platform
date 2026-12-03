"""End-to-end flow as a test: project → approval → worker → archive → replay.

`v3/e2e_demo.py` proves the same chain over real HTTP against real processes, but
it needs a spare port, two child processes and ~4 minutes. This test keeps the
invariants inside pytest: TestClient for the API surface, one worker tick for the
execution, then the same archive replay assertion.

The parameters are deliberately tiny (1 epoch, 8 molecules). That keeps CI honest
about *plumbing* while saying nothing about generation quality — which is why the
route's own metrics are asserted for shape, not for value.
"""

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from v3 import archive, store, worker
from v3.api import app

HEADERS = {"X-YCG-Action": "local"}
PLAN = {
    "route": "generate",
    "rationale": "进程内端到端回归：训练极小模型并核对归档复算",
    "hypotheses": [],
    "discrimination": "",
}
OPTIONS = {"epochs": 1, "n_generate": 8, "threads": 4}


@pytest.fixture(scope="module")
def flow(tmp_path_factory):
    """Run the whole chain once and hand back everything the assertions need.

    The workspace is switched with :class:`pytest.MonkeyPatch` and undone at
    teardown. Writing straight into ``os.environ`` leaked the temporary workspace
    into every later test in the session — which is exactly how this file first
    broke ``test_gnn_route``: those tests then looked for cached sources in a
    directory that never had any.
    """
    workspace = tmp_path_factory.mktemp("e2e")
    patch = pytest.MonkeyPatch()
    patch.setenv("YCG_WORKSPACE", str(workspace))
    patch.setenv("YCG_OFFLINE", "1")
    try:
        client = TestClient(app, base_url="http://localhost")

        created = client.post(
            "/api/projects",
            headers=HEADERS,
            json={
                "question": "进程内端到端回归：训练极小生成模型核对复算",
                "method": "manual",
                "manual_plan": PLAN,
            },
        )
        assert created.status_code == 201, created.text
        key = created.json()["id"]

        approved = client.post(
            f"/api/projects/{key}/approve",
            headers=HEADERS,
            json={"plan": PLAN, "reviewer": "e2e-test", "options": OPTIONS},
        )
        assert approved.status_code == 201, approved.text
        task = approved.json()["task_id"]

        worker.work(once=True)

        project = client.get(f"/api/projects/{key}").json()
        result = client.get(f"/api/projects/{key}/tasks/{task}/result")
        package = client.get(f"/api/projects/{key}/tasks/{task}/archive")
        feedback = client.get(f"/api/projects/{key}/tasks/{task}/feedback")
        yield {
            "client": client,
            "key": key,
            "task": task,
            "project": project,
            "result": result,
            "package": package,
            "feedback": feedback,
            "workspace": workspace,
        }
    finally:
        patch.undo()


def test_static_workspace_is_served(flow):
    response = flow["client"].get("/")
    assert response.status_code == 200
    assert b"<script" in response.content.lower()


def test_route_registry_is_reachable(flow):
    routes = flow["client"].get("/api/routes").json()
    assert len(routes) == 13
    assert "generate" in routes


def test_system_endpoint_never_leaks_a_key(flow):
    response = flow["client"].get("/api/system")
    assert response.status_code == 200
    assert b"sk-" not in response.content


def test_worker_completed_the_task(flow):
    tasks = flow["project"]["tasks"]
    assert tasks, "任务未写入项目"
    assert tasks[0]["status"] == "complete", tasks[0]


def test_result_keeps_the_no_activity_stance(flow):
    assert flow["result"].status_code == 200
    body = flow["result"].json()
    summary = body["summary"]
    assert summary["route"] == "generate"
    assert summary["no_activity_prediction"] is True
    assert "这不是活性预测" in body["report"]
    # shape, not value: tiny parameters mean nothing about quality
    metrics = summary["metrics"]
    assert metrics["denominators"]["validity"] == metrics["n_sampled"]
    assert 0.0 <= metrics["validity"] <= 1.0


def test_handoff_is_unsigned_and_falsifiable(flow):
    doc = flow["result"].json()["handoff"]
    assert doc["signature"]["signed_by_platform"] is False
    assert all(item.get("falsifier") for item in doc["propositions"])


def test_archive_downloads_and_replays_byte_identical(flow, tmp_path):
    response = flow["package"]
    assert response.status_code == 200
    assert response.content[:2] == b"PK"
    package = tmp_path / "research-package.zip"
    package.write_bytes(response.content)

    verdict = archive.verify(package)
    assert verdict["verdict"] == "byte-identical"
    assert verdict["max_relative_deviation"] == 0.0
    assert set(verdict["matched_outputs"]) == {
        "model.json",
        "summary.json",
        "report.md",
        "handoff.json",
        "tables/generated.csv",
        "tables/generated_candidates.csv",
    }


def test_archive_records_the_plan_and_the_sources(flow, tmp_path):
    import json
    from zipfile import ZipFile

    package = tmp_path / "again.zip"
    package.write_bytes(flow["package"].content)
    with ZipFile(package) as z:
        review = json.loads(z.read("review.json"))
        index = json.loads(z.read("source-index.json"))
    assert review["approved_plan"]["route"] == "generate"
    assert review["options"] == OPTIONS
    assert "corpus.csv" in index
    assert len(index["corpus.csv"]["sha256"]) == 64
    corpus = package.parent / "sources-corpus.csv"
    with ZipFile(package) as z:
        corpus.write_bytes(z.read("sources/corpus.csv"))
    assert hashlib.sha256(corpus.read_bytes()).hexdigest() == index["corpus.csv"]["sha256"]


def test_feedback_starts_empty_and_is_not_faked(flow):
    assert flow["feedback"].status_code == 200
    assert flow["feedback"].json() == []


def test_no_orphan_lock_is_left_behind(flow):
    """One worker tick must release the lock, or the next run blocks forever."""
    lock = store.home() / "worker.lock"
    assert not lock.exists() or lock.stat().st_size == 0
