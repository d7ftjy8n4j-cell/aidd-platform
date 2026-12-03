"""The ELN/LIMS export contract: what it may contain, and what it must refuse.

A LIMS importing this file will trust its shape, so the tests have to establish
three things: only reviewed measurements are present, the record declares that no
instrument is connected, and a record that is missing a required field is rejected
rather than exported half-built.
"""

import json
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from v3 import eln, store
from v3.api import app

H = {"X-YCG-Action": "local"}


def make_task(tmp_path, monkeypatch, *, status="complete", with_summary=True,
              with_review=True):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    key = store.create("ELN 导出测试：问句", {"route": "omics"})
    archive_name = "archive.zip"
    archive_path = tmp_path / archive_name
    members = {}
    if with_summary:
        members["summary.json"] = json.dumps(
            {"route": "omics", "evidence_level": "omics", "limitations": ["单次切片"]}
        ).encode()
        members["tables/differential.csv"] = b"gene,log2fc\nA,1.0\n"
        members["figures/volcano.svg"] = b"<svg/>"
    if with_review:
        members["review.json"] = json.dumps({"reviewer": "李四"}).encode()
    with ZipFile(archive_path, "w") as zf:
        for name, payload in members.items():
            zf.writestr(name, payload)
    with store.db() as c:
        c.execute(
            "INSERT INTO tasks VALUES(?,?,?,?,?,?,?)",
            ("task1", key, "{}", status, "fixture", store.now(), archive_name),
        )
    return key


def test_a_complete_task_exports_the_contract(tmp_path, monkeypatch):
    key = make_task(tmp_path, monkeypatch)
    record = eln.build(key, "task1", operator="张三", instrument=None)

    assert record["schema"] == "ycg.eln/1"
    assert eln.validate(record) is True
    assert record["experiment"]["task_id"] == "task1"
    assert record["experiment"]["operator"] == "张三"
    assert record["plan"]["approved_by"] == "李四"
    assert record["computed_evidence"]["tables"] == ["tables/differential.csv"]
    assert record["computed_evidence"]["figures"] == ["figures/volcano.svg"]
    assert record["computed_evidence"]["handoff"] is None
    json.dumps(record, allow_nan=False)


def test_the_record_states_that_no_device_is_connected(tmp_path, monkeypatch):
    key = make_task(tmp_path, monkeypatch)
    record = eln.build(key, "task1")
    assert record["device_integration"]["connected"] is False
    assert record["device_integration"]["instruments"] == []
    assert "未接入任何实验设备" in record["device_integration"]["note"]


def test_an_unfinished_task_is_refused(tmp_path, monkeypatch):
    key = make_task(tmp_path, monkeypatch, status="running")
    with pytest.raises(eln.ElnError, match="只有已完成的任务"):
        eln.build(key, "task1")


def test_an_archive_without_a_summary_is_refused(tmp_path, monkeypatch):
    key = make_task(tmp_path, monkeypatch, with_summary=False)
    with pytest.raises(eln.ElnError, match="summary.json"):
        eln.build(key, "task1")


def test_a_missing_reviewer_is_null_not_a_placeholder(tmp_path, monkeypatch):
    key = make_task(tmp_path, monkeypatch, with_review=False)
    record = eln.build(key, "task1")
    assert record["plan"]["approved_by"] is None


def test_validation_rejects_an_unreviewed_measurement():
    broken = {
        "schema": eln.SCHEMA,
        "experiment": {"task_id": "t"},
        "project": {},
        "plan": {},
        "computed_evidence": {},
        "measurements": [{"feedback_id": "f", "reviewer": "", "result": {"a": 1}}],
        "device_integration": {"connected": False},
    }
    with pytest.raises(eln.ElnError, match="审核人"):
        eln.validate(broken)


def test_validation_rejects_a_claim_of_device_integration():
    broken = {
        "schema": eln.SCHEMA,
        "experiment": {"task_id": "t"},
        "project": {},
        "plan": {},
        "computed_evidence": {},
        "measurements": [],
        "device_integration": {"connected": True},
    }
    with pytest.raises(eln.ElnError, match="connected"):
        eln.validate(broken)


def test_validation_rejects_a_missing_field():
    with pytest.raises(eln.ElnError, match="缺少必需字段"):
        eln.validate({"schema": eln.SCHEMA})


# ------------------------------------------------------------------ over HTTP


def test_the_endpoint_returns_the_record(tmp_path, monkeypatch):
    key = make_task(tmp_path, monkeypatch)
    client = TestClient(app, base_url="http://localhost")
    response = client.get(f"/api/projects/{key}/tasks/task1/eln")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["schema"] == "ycg.eln/1"
    assert body["experiment"]["state"] == "complete"


def test_the_endpoint_maps_an_unknown_task_to_404(tmp_path, monkeypatch):
    key = make_task(tmp_path, monkeypatch)
    client = TestClient(app, base_url="http://localhost")
    assert client.get(f"/api/projects/{key}/tasks/nope/eln").status_code == 404
