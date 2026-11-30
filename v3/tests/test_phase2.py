from hashlib import sha256
from unittest.mock import patch
import pytest
from v3 import store
from v3.science import run
from v3.redocking import heavy_atoms
from v3.planner import route_issue


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return store.create(
        "DAPK1 槲皮素重对接",
        {"plan": {"route": "redock", "rationale": "检查共晶参考姿势"}},
    )


def test_docking_snapshot_required_and_project_bound(project):
    plan = {"route": "redock", "rationale": "核对晶体口袋"}
    token = sha256(b"fixture").hexdigest()
    other = store.create("另一个结构项目", {"plan": plan})
    with store.db() as c:
        c.execute(
            "INSERT INTO structures VALUES(?,?,?)", (other, token, b"test fixture")
        )
    for options in ({}, {"structure_snapshot": token}):
        with pytest.raises(ValueError, match="快照"):
            store.submit(project, plan, "integration test", options)
    assert not store.project(project)["tasks"]


@pytest.mark.parametrize(
    "options",
    [{"ppi_min": 149}, {"ppi_min": True}, {"background": "unknown"}, {"unexpected": 1}],
)
def test_reject_invalid_network_settings(project, options):
    with pytest.raises(ValueError):
        store.submit(
            project,
            {"route": "network", "rationale": "参数检查"},
            "integration test",
            options,
        )


def test_worker_stops_without_network_snapshot():
    with (
        patch("lab.research.fetch", side_effect=AssertionError("unexpected HTTP")),
        pytest.raises(ValueError, match="快照"),
    ):
        run("network", {}, offline=True, progress=lambda _: None)


def test_pose_parser_rejects_duplicate_serials():
    line = (
        "ATOM      1  C   LIG A   1      -1.234   3.456   5.678  1.00  0.00     0.000 C"
    )
    with pytest.raises(ValueError, match="序号"):
        heavy_atoms(line + "\n" + line)


def test_disease_intersection_scope():
    assert route_issue("甘草和糖尿病的关联", {"route": "redock"})
    assert route_issue("甘草和糖尿病的关联", {"route": "network"}) is None


def test_network_request_cannot_skip_enrichment():
    assert route_issue("甘草与糖尿病基因富集", {"route": "herb_disease"})
