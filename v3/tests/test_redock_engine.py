"""Redock engine selection: named, checked, never substituted.

The engine choice is a scientific parameter — Vina and Smina use different
scoring functions and their numbers are not on the same scale. So the route
must refuse a request it cannot honour rather than quietly run something else.
"""

import pytest

from v3 import redocking

H = {"X-YCG-Action": "local"}


def test_an_unknown_engine_is_refused_before_any_work():
    with pytest.raises(ValueError) as exc:
        redocking.calculate(
            {}, {"structure_snapshot": "x", "engine": "gromacs"},
            lambda _m: None, lambda _o: b"",
        )
    assert "未支持" in str(exc.value)


def test_a_missing_engine_is_named_and_not_substituted(monkeypatch):
    from v3 import docking

    monkeypatch.setattr(
        docking, "available_engines",
        lambda: {"vina": {"binary": "vina", "version": "1.2.5", "notes": ""}},
    )
    with pytest.raises(ValueError) as exc:
        redocking.calculate(
            {}, {"structure_snapshot": "x", "engine": "smina"},
            lambda _m: None, lambda _o: b"",
        )
    message = str(exc.value)
    assert "smina" in message
    assert "已安装" in message and "vina" in message
    assert "冒充" in message


def test_the_options_mapping_is_required_to_be_consistent(monkeypatch):
    """A bare snapshot string still works — an old archive replays with it."""
    from v3 import docking

    seen = {}

    def fake_available():
        return {"vina": {"binary": "vina", "version": "1.2.5", "notes": ""}}

    monkeypatch.setattr(docking, "available_engines", fake_available)
    monkeypatch.setattr(
        docking, "available_engines",
        lambda: {"vina": {"binary": "vina", "version": "1.2.5", "notes": ""}},
    )
    monkeypatch.setattr(
        redocking, "preview", lambda sources: seen.setdefault(
            "params", {"snapshot": "abc", "center": [0, 0, 0], "size": [20, 20, 20], "seed": 7}
        )
    )
    with pytest.raises(ValueError) as exc:
        # The snapshot in the options does not match the one the inputs produce.
        redocking.calculate({}, "different", lambda _m: None, lambda _o: b"")
    assert "审核快照不一致" in str(exc.value)


def test_the_store_rejects_an_option_the_redock_route_does_not_accept(api):
    key = api.post(
        "/api/projects",
        headers=H,
        json={
            "question": "核查人类 DAPK1 的 5AUW 槲皮素共晶口袋",
            "method": "manual",
            "manual_plan": {"route": "redock", "rationale": "重对接"},
        },
    ).json()["id"]
    response = api.post(
        f"/api/projects/{key}/approve",
        headers=H,
        json={
            "plan": {"route": "redock", "rationale": "重对接"},
            "reviewer": "engine",
            "options": {"structure_snapshot": "0" * 64, "threads": 4},
        },
    )
    # `Options` forbids unknown keys, so the request never reaches the store.
    assert response.status_code in {409, 422}
    assert response.json()


def test_the_store_rejects_an_engine_outside_the_allowed_set(api):
    key = api.post(
        "/api/projects",
        headers=H,
        json={
            "question": "核查人类 DAPK1 的 5AUW 槲皮素共晶口袋",
            "method": "manual",
            "manual_plan": {"route": "redock", "rationale": "重对接"},
        },
    ).json()["id"]
    response = api.post(
        f"/api/projects/{key}/approve",
        headers=H,
        json={
            "plan": {"route": "redock", "rationale": "重对接"},
            "reviewer": "engine",
            "options": {"structure_snapshot": "0" * 64, "engine": "gromacs"},
        },
    )
    # Pydantic rejects the literal before the store sees it, or the store does;
    # either way the request must not be accepted.
    assert response.status_code in {409, 422}


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from v3.api import app

    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")
