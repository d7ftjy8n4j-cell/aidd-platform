import json
import sys
from unittest.mock import Mock, patch
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from v3 import planner, store, worker
from v3.api import app
from v3.archive import verify
from v3.science import run

H = {"X-YCG-Action": "local"}
PLAN = {"route": "target", "rationale": "核实存档靶点和参考分子"}
FORM = {"question": "检查 EGFR 的存档记录", "method": "manual", "manual_plan": PLAN}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")


def create(api):
    return api.post("/api/projects", headers=H, json=FORM).json()["id"]


def test_core_is_headless():
    assert "streamlit" not in sys.modules


def test_model_schema_rejects_unregistered_action():
    resp = Mock()
    resp.json.return_value = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "type": "function",
                            "function": {"name": "approve", "arguments": "{}"},
                        }
                    ]
                }
            }
        ]
    }
    with (
        patch.object(planner.requests, "post", return_value=resp),
        pytest.raises(RuntimeError),
    ):
        planner.propose("检查 EGFR")


def test_failed_provider_has_no_fake_plan(api):
    with patch("v3.api.propose", side_effect=RuntimeError("Provider offline")):
        assert (
            api.post(
                "/api/projects", headers=H, json={"question": "检查 EGFR"}
            ).status_code
            == 503
        )
    assert api.get("/api/projects").json() == []


def test_local_write_gate_and_input_schema(api):
    assert api.post("/api/projects", json=FORM).status_code == 403
    assert (
        api.post(
            "/api/projects", headers={**H, "Sec-Fetch-Site": "cross-site"}, json=FORM
        ).status_code
        == 403
    )
    assert (
        api.post(
            "/api/projects", headers=H, json={**FORM, "command": "invalid"}
        ).status_code
        == 422
    )


def test_review_and_cancel(api):
    key = create(api)
    p = "/api/projects/" + key
    assert api.get(p).json()["tasks"] == []
    assert (
        api.post(
            p + "/approve", headers=H, json={"plan": PLAN, "reviewer": " "}
        ).status_code
        == 422
    )
    assert (
        api.post(
            p + "/approve",
            headers=H,
            json={"plan": {**PLAN, "route": "unsupported"}, "reviewer": "test"},
        ).status_code
        == 409
    )
    form = {"plan": PLAN, "reviewer": "test"}
    task = api.post(p + "/approve", headers=H, json=form).json()["task_id"]
    assert api.post(p + "/approve", headers=H, json=form).status_code == 409
    assert (
        api.post(
            "/api/projects/" + create(api) + "/tasks/" + task + "/cancel",
            headers=H,
            json={},
        ).status_code
        == 409
    )
    assert (
        api.post(p + "/tasks/" + task + "/cancel", headers=H, json={}).status_code
        == 200
    )
    assert api.get(p + "/tasks/" + task + "/archive").status_code == 404
    assert api.post(p + "/approve", headers=H, json=form).status_code == 201


def test_interrupted_worker_can_resubmit(api):
    key = create(api)
    task = store.submit(key, PLAN, "test")
    with store.db() as c:
        c.execute("UPDATE tasks SET status='running' WHERE id=?", (task,))
    worker.work(once=True)
    assert store.project(key)["tasks"][0]["status"] == "failed"
    assert store.submit(key, PLAN, "test") != task


def test_failed_compute_never_exports(api):
    key = create(api)
    task = store.submit(key, PLAN, "test")
    with patch.object(worker, "run", side_effect=ValueError("ambiguous identity")):
        worker.work(once=True)
    assert store.project(key)["tasks"][0]["status"] == "failed"
    assert api.get(f"/api/projects/{key}/tasks/{task}/archive").status_code == 404


def test_offline_does_not_fetch_or_substitute():
    with (
        patch("lab.research.fetch", side_effect=AssertionError("unexpected network")),
        pytest.raises(ValueError, match="快照"),
    ):
        run("target", {}, offline=True, progress=lambda _: None)


def test_corrupted_archive_is_rejected(tmp_path):
    p = tmp_path / "tampered.zip"
    with ZipFile(p, "w") as z:
        z.writestr("report.md", "changed")
        z.writestr(
            "manifest.json",
            json.dumps(
                {"schema": "ycg-research/1", "files": {"report.md": "incorrect"}}
            ),
        )
    with pytest.raises(ValueError, match="摘要"):
        verify(p)


def test_model_target_gate():
    from v3.model import predict

    with pytest.raises(ValueError, match="靶点"):
        predict(
            {"target": "CHEMBL203", "endpoint": "IC50_nM", "features": []},
            "OTHER",
            "CCO",
        )


def test_retry_does_not_mask_permanent_http_errors():
    import requests
    from v3.science import fetch_source

    err = requests.HTTPError(response=Mock(status_code=404))
    with (
        patch("lab.research.fetch", side_effect=err) as mock,
        pytest.raises(requests.HTTPError),
    ):
        fetch_source("https://example.invalid")
    assert mock.call_count == 1


def test_plan_cannot_drop_explicit_intersection(api):
    form = {**FORM, "question": "甘草与2型糖尿病共同靶点是否包括 EGFR？"}
    p = api.post("/api/projects", headers=H, json=form).json()
    assert p["proposal"]["review_issue"]
    path = "/api/projects/" + p["id"] + "/approve"
    assert (
        api.post(path, headers=H, json={"plan": PLAN, "reviewer": "test"}).status_code
        == 409
    )
    corrected = {**PLAN, "route": "herb_disease"}
    assert (
        api.post(
            path, headers=H, json={"plan": corrected, "reviewer": "test"}
        ).status_code
        == 201
    )
