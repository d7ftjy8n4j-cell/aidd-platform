"""The identity record must reach the archive, not just the source.

A module that only its own tests call is decoration. This test runs the target
route through the API and the real worker and asserts the archived
`reference.json` carries the structured identity, so the wiring cannot be
dropped without a failure.
"""

import json
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from v3 import store, worker
from v3.api import app

H = {"X-YCG-Action": "local"}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    return TestClient(app, base_url="http://localhost")


def test_the_archived_evidence_carries_the_identity_record(api):
    key = api.post(
        "/api/projects",
        headers=H,
        json={
            "question": "核查人类 EGFR 靶点的 CHEMBL50 参考结构和 IC50 记录",
            "method": "manual",
            "manual_plan": {"route": "target", "rationale": "身份核查"},
        },
    ).json()["id"]
    assert api.post(
        f"/api/projects/{key}/approve",
        headers=H,
        json={
            "plan": {"route": "target", "rationale": "身份核查"},
            "reviewer": "identity",
            "options": {},
        },
    ).status_code == 201
    worker.work(once=True)
    task = store.project(key)["tasks"][0]
    assert task["status"] == "complete", task["message"]

    with ZipFile(store.home() / task["archive"]) as z:
        evidence = json.loads(z.read("reference.json"))
        summary = json.loads(z.read("summary.json"))

    identity = evidence["identity"]
    target = identity["target"]
    assert target["gene_symbol"] == "EGFR"
    assert target["uniprot"] == ["P00533"]
    assert target["chembl_target"] == "CHEMBL203"
    assert target["entrez_gene"] == "1956"
    assert target["organism_tax_id"] == "9606"

    reference = identity["reference"]
    assert reference["pubchem_cid"] == "5280343"
    assert len(reference["inchikey"]) == 27
    assert reference["connectivity"] == reference["inchikey"][:14]
    assert isinstance(reference["problems"], list)

    # The same record is on the API surface, and the count is explicit rather
    # than "no news is good news".
    assert summary["identity"]["target"]["uniprot"] == ["P00533"]
    assert isinstance(summary["identity_problems"], list)
