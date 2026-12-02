"""The system endpoint must describe this deployment honestly, including gaps."""

import pytest
from fastapi.testclient import TestClient

from v3.api import app


@pytest.fixture(scope="module")
def system():
    with TestClient(app, base_url="http://localhost") as client:
        response = client.get("/api/system")
    assert response.status_code == 200
    return response.json()


def test_versions_are_reported(system):
    assert system["versions"]["python"]
    packages = system["versions"]["packages"]
    assert {"numpy", "pandas", "rdkit"} <= set(packages)
    assert system["versions"]["implementations"]


def test_engines_report_what_is_installed_and_what_is_supported(system):
    engines = system["engines"]
    assert set(engines["supported"]) == {"vina", "smina"}
    assert set(engines["installed"]) <= set(engines["supported"])
    assert "plip" in engines and "open_babel" in engines


def test_optional_components_are_booleans_not_guesses(system):
    optional = system["optional"]
    assert set(optional) == {"openmm", "shap", "python_docx", "openpyxl"}
    assert all(isinstance(value, bool) for value in optional.values())


def test_routes_and_policy_are_reported(system):
    assert "screen" in system["routes"] and "docking_batch" in system["routes"]
    assert isinstance(system["data_policy"]["offline"], bool)
    assert isinstance(system["data_policy"]["cache"], bool)


def test_no_secret_material_is_returned(system):
    text = str(system).lower()
    for needle in ("api_key", "apikey", "secret", "password", "sk-"):
        assert needle not in text
