"""Hardening: host allow-list, local-mutation gate, capacity limits, failure paths.

These tests exist because the API is reachable from a browser on the same
machine. They assert that the boundary refuses rather than degrades: a foreign
Host, a cross-site POST, an oversized upload or a malformed archive must be
rejected with an explicit status, never silently accepted.
"""

import json
import re
from io import BytesIO
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from v3 import archive, store
from v3.api import app

LOCAL = {"X-YCG-Action": "local"}
PLAN = {"route": "target", "rationale": "核实存档靶点与参考分子"}
FORM = {"question": "检查 EGFR 的存档记录", "method": "manual", "manual_plan": PLAN}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")


@pytest.fixture
def foreign(tmp_path, monkeypatch):
    """A client whose Host header is not on the allow-list."""
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://evil.example")


def make_project(api) -> str:
    return api.post("/api/projects", headers=LOCAL, json=FORM).json()["id"]


# ---------------------------------------------------------------- P0-22 host


def test_foreign_host_is_rejected_for_reads(foreign):
    assert foreign.get("/api/routes").status_code == 400


def test_foreign_host_is_rejected_for_writes(foreign):
    assert foreign.post("/api/projects", headers=LOCAL, json=FORM).status_code == 400


def test_loopback_and_localhost_are_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    for host in ("http://127.0.0.1", "http://localhost"):
        client = TestClient(app, base_url=host)
        assert client.get("/api/routes").status_code == 200, host


# -------------------------------------------------------- P0-22 mutation gate


def test_mutation_without_local_header_is_refused(api):
    assert api.post("/api/projects", json=FORM).status_code == 403


def test_mutation_with_wrong_header_value_is_refused(api):
    assert (
        api.post("/api/projects", headers={"X-YCG-Action": "remote"}, json=FORM).status_code
        == 403
    )


def test_cross_site_mutation_is_refused(api):
    headers = {**LOCAL, "Sec-Fetch-Site": "cross-site"}
    assert api.post("/api/projects", headers=headers, json=FORM).status_code == 403


def test_reads_need_no_local_header(api):
    assert api.get("/api/projects").status_code == 200
    assert api.get("/api/routes").status_code == 200


# ------------------------------------------------------------ P0-21 input bounds


def test_too_short_question_is_rejected(api):
    r = api.post("/api/projects", headers=LOCAL, json={**FORM, "question": "abc"})
    assert r.status_code == 422


def test_too_long_question_is_rejected(api):
    r = api.post(
        "/api/projects", headers=LOCAL, json={**FORM, "question": "x" * 1001}
    )
    assert r.status_code == 422


def test_unknown_plan_route_is_rejected(api):
    bad = {**FORM, "manual_plan": {"route": "invented", "rationale": "x"}}
    assert api.post("/api/projects", headers=LOCAL, json=bad).status_code == 422


def test_plan_rejects_extra_fields(api):
    bad = {
        **FORM,
        "manual_plan": {"route": "target", "rationale": "x", "execute": True},
    }
    assert api.post("/api/projects", headers=LOCAL, json=bad).status_code == 422


def test_unknown_project_returns_404(api):
    assert api.get("/api/projects/deadbeef").status_code == 404


def test_path_traversal_project_id_returns_404(api):
    for probe in ("..%2f..%2fetc%2fpasswd", "..", "%00"):
        assert api.get(f"/api/projects/{probe}").status_code == 404, probe


def test_unknown_task_archive_returns_404(api):
    key = make_project(api)
    assert api.get(f"/api/projects/{key}/tasks/nope/archive").status_code == 404


# ------------------------------------------------- P0-21 concurrent submission


def test_second_approval_while_a_task_is_active_is_refused(api):
    key = make_project(api)
    first = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                     json={"reviewer": "验收", "plan": PLAN})
    assert first.status_code == 201
    second = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                      json={"reviewer": "验收", "plan": PLAN})
    assert second.status_code == 409


def test_cancel_unknown_task_is_refused(api):
    key = make_project(api)
    assert api.post(f"/api/projects/{key}/tasks/nope/cancel", headers=LOCAL).status_code == 409


def test_blank_reviewer_is_refused(api):
    """Rejected at the schema layer (422) before store.submit sees it."""
    key = make_project(api)
    r = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                 json={"reviewer": "   ", "plan": PLAN})
    assert r.status_code == 422


def test_options_for_a_route_that_takes_none_is_refused(api):
    key = make_project(api)
    r = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                 json={"reviewer": "验收", "plan": PLAN,
                       "options": {"ppi_min": 700}})
    assert r.status_code == 409


def test_out_of_range_ppi_threshold_is_refused(api):
    """Out-of-range values are stopped by the field constraint (422)."""
    key = make_project(api)
    net = {"route": "network", "rationale": "网络"}
    for bad in (100, 1001):
        r = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                     json={"reviewer": "验收", "plan": net, "options": {"ppi_min": bad}})
        assert r.status_code == 422, bad


# ------------------------------------------------------- screen route options


SCREEN_PLAN = {"route": "screen", "rationale": "对仓库内真实候选库做批量筛选"}


def test_screen_route_is_listed_and_reachable(api):
    """The screening route must be visible in the route list, not API-only."""
    routes = api.get("/api/routes").json()
    assert "screen" in routes
    assert routes["screen"], "screen route must document its inputs"


def test_screen_accepts_its_options(api):
    key = make_project(api)
    r = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                 json={"reviewer": "验收", "plan": SCREEN_PLAN,
                       "options": {"max_screen": 500, "top_k": 20,
                                   "ro5_only": True, "ranking": "scaffold"}})
    assert r.status_code == 201, r.text


def test_screen_rejects_out_of_range_bounds(api):
    """Bounds are refused before any task is queued.

    The API's `Options` model carries the numeric constraints, so an
    out-of-range value is rejected by field validation (422). The store keeps
    its own check as a second line of defence for direct callers; both are
    asserted below so neither layer can regress unnoticed.
    """
    key = make_project(api)
    for bad in ({"top_k": 9}, {"top_k": 201}, {"max_screen": 99},
                {"max_screen": 10_001}, {"ranking": "alphabetic"},
                {"ro5_only": "yes"}):
        r = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                     json={"reviewer": "验收", "plan": SCREEN_PLAN, "options": bad})
        assert r.status_code == 422, bad

    # Store-level guard: same values refused when the API layer is bypassed.
    from v3 import store

    for bad in ({"top_k": 9}, {"top_k": 201}, {"max_screen": 99},
                {"max_screen": 10_001}, {"ranking": "alphabetic"},
                {"ro5_only": "yes"}):
        with pytest.raises(ValueError):
            store.submit(key, dict(SCREEN_PLAN), "验收", bad)

    # Nothing may be queued by a rejected approval.
    with store.db() as c:
        queued = c.execute(
            "SELECT COUNT(*) FROM tasks WHERE project=?", (key,)
        ).fetchone()[0]
    assert queued == 0


def test_screen_rejects_foreign_options(api):
    key = make_project(api)
    r = api.post(f"/api/projects/{key}/approve", headers=LOCAL,
                 json={"reviewer": "验收", "plan": SCREEN_PLAN,
                       "options": {"ppi_min": 700}})
    assert r.status_code == 409


def test_frontend_exposes_every_route():
    """The UI route list must not lag the backend route list."""
    from pathlib import Path

    from v3.science import ROUTES

    src = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "main.tsx").read_text(
        encoding="utf-8"
    )
    listed = set(re.findall(r"([a-z_]+):'", src.split("const names")[1].split("}")[0]))
    missing = {r for r in ROUTES if r not in listed and r != "unsupported"}
    assert not missing, f"routes not selectable in the UI: {sorted(missing)}"


# ---------------------------------------------------- P0-21 archive capacity


def _zip(members):
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    buf.seek(0)
    return buf


def test_archive_rejects_missing_manifest(tmp_path):
    path = tmp_path / "x.zip"
    path.write_bytes(_zip({"report.md": b"hi"}).getvalue())
    with pytest.raises(ValueError):
        archive.verify(path)


def test_archive_rejects_wrong_schema(tmp_path):
    path = tmp_path / "x.zip"
    path.write_bytes(
        _zip({"manifest.json": json.dumps({"schema": "other/1", "files": {}}).encode()}).getvalue()
    )
    with pytest.raises(ValueError):
        archive.verify(path)


def test_archive_rejects_tampered_member(tmp_path):
    """A member whose bytes no longer match the manifest must fail closed."""
    path = tmp_path / "x.zip"
    manifest = {"schema": "ycg-research/1", "versions": {}, "files": {"report.md": "0" * 64},
                "outputs": ["report.md"], "replay": "x"}
    path.write_bytes(
        _zip({"manifest.json": json.dumps(manifest).encode(), "report.md": b"changed"}).getvalue()
    )
    with pytest.raises(ValueError):
        archive.verify(path)


def test_archive_rejects_duplicate_member_names(tmp_path):
    path = tmp_path / "x.zip"
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("manifest.json", b"{}")
        z.writestr("report.md", b"a")
        z.writestr("report.md", b"b")  # duplicate entry
    path.write_bytes(buf.getvalue())
    with pytest.raises(ValueError):
        archive.verify(path)


# ------------------------------------------------- P0-21 provider failure path


def test_provider_unavailable_yields_503_and_no_plan(api, monkeypatch):
    def boom(question):
        raise RuntimeError("Provider offline")

    monkeypatch.setattr("v3.api.propose", boom)
    r = api.post("/api/projects", headers=LOCAL, json={"question": "检查 EGFR"})
    assert r.status_code == 503
    # No project must be created when planning fails.
    assert api.get("/api/projects").json() == []
