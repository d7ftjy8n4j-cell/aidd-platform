"""Identifier resolution, tested against injected payloads.

The live services are exactly what makes this module worth having, and exactly
what makes it untestable if the tests depend on them: ChEMBL answered HTTP 500 for
the whole of one afternoon while this was written. So the logic under test here is
fed recorded shapes, and the one test that does go live lives in
``test_resolve_live.py`` where the ``network`` marker can exclude it.

What each test pins:

* a single unambiguous answer is written into the identity;
* more than one candidate is **never** resolved by taking the first;
* a source that could not be asked is a named problem, not a missing field that
  looks like "the database has nothing".
"""

import json

import pytest

from v3 import entities, resolve
from v3.dataservices import DataServiceError


class FakeDocument:
    def __init__(self, payload, *, cache="miss"):
        self.raw = json.dumps(payload).encode("utf-8")
        self.meta = {
            "sha256": "a" * 64,
            "retrieved_utc": "2026-12-03T00:00:00Z",
            "cache": cache,
            "host": "fake.local",
        }


class FakeClient:
    """Routes on URL plus query parameters; anything unrouted is a test bug."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, params=None):
        params = dict(params or {})
        self.calls.append((url, params))
        key = url + "?" + "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        for fragment, responder in self.routes.items():
            if fragment in key:
                if callable(responder):
                    return responder(url, params)
                return FakeDocument(responder)
        raise AssertionError(f"未路由的请求：{key}")


UNIPROT = {
    "primaryAccession": "P00533",
    "entryType": "UniProtKB reviewed (Swiss-Prot)",
    "genes": [{"geneName": {"value": "EGFR"}}],
    "organism": {"taxonId": 9606},
    "proteinDescription": {"recommendedName": {"fullName": {"value": "EGFR"}}},
}
ENSEMBL = {"id": "ENSG00000146648", "display_name": "EGFR", "biotype": "protein_coding"}
CHEMBL_ONE = {
    "targets": [
        {
            "target_chembl_id": "CHEMBL203",
            "organism": "Homo sapiens",
            "target_type": "SINGLE PROTEIN",
            "pref_name": "Epidermal growth factor receptor erbB1",
        }
    ]
}


def test_one_clean_candidate_fills_every_namespace():
    client = FakeClient(
        {
            "rest.uniprot.org": UNIPROT,
            "rest.ensembl.org": ENSEMBL,
            "chembl": CHEMBL_ONE,
        }
    )
    result = resolve.target(uniprot="P00533", client=client)
    identity = result["identity"]

    assert identity["gene_symbol"] == "EGFR"
    assert identity["uniprot"] == ["P00533"]
    assert identity["chembl_target"] == "CHEMBL203"
    assert identity["ensembl"] == "ENSG00000146648"
    assert identity["organism_tax_id"] == "9606"
    assert identity["problems"] == []
    assert result["problems"] == []


def test_every_answer_carries_the_url_and_digest_it_came_from():
    client = FakeClient(
        {
            "rest.uniprot.org": UNIPROT,
            "rest.ensembl.org": ENSEMBL,
            "chembl": CHEMBL_ONE,
        }
    )
    result = resolve.target(uniprot="P00533", client=client)
    assert len(result["provenance"]) == 3
    for record in result["provenance"]:
        assert record["url"].startswith("https://")
        assert record["sha256"] == "a" * 64
        assert record["retrieved_utc"]
    assert any("chembl" in record["url"] for record in result["provenance"])


def test_three_chembl_candidates_are_not_resolved_by_taking_the_first():
    three = {
        "targets": [
            {"target_chembl_id": "CHEMBL203", "target_type": "SINGLE PROTEIN",
             "organism": "Homo sapiens", "pref_name": "EGFR"},
            {"target_chembl_id": "CHEMBL9991", "target_type": "SINGLE PROTEIN",
             "organism": "Homo sapiens", "pref_name": "EGFR variant"},
            {"target_chembl_id": "CHEMBL9992", "target_type": "SINGLE PROTEIN",
             "organism": "Homo sapiens", "pref_name": "EGFR mutant"},
        ]
    }
    client = FakeClient(
        {"rest.uniprot.org": UNIPROT, "rest.ensembl.org": ENSEMBL, "chembl": three}
    )
    result = resolve.target(uniprot="P00533", client=client)

    assert result["identity"]["chembl_target"] is None, "不得自动选定"
    codes = [problem["code"] for problem in result["problems"]]
    assert "ambiguous" in codes
    detail = next(p["detail"] for p in result["problems"] if p["code"] == "ambiguous")
    for candidate in ("CHEMBL203", "CHEMBL9991", "CHEMBL9992"):
        assert candidate in detail
    assert len(result["candidates"]["chembl"]) == 3


def test_only_non_single_protein_records_are_not_treated_as_the_target():
    complexes = {
        "targets": [
            {"target_chembl_id": "CHEMBL1111", "target_type": "PROTEIN COMPLEX",
             "organism": "Homo sapiens", "pref_name": "EGFR dimer"},
        ]
    }
    client = FakeClient(
        {"rest.uniprot.org": UNIPROT, "rest.ensembl.org": ENSEMBL, "chembl": complexes}
    )
    result = resolve.target(uniprot="P00533", client=client)
    assert result["identity"]["chembl_target"] is None
    assert any("非单一蛋白" in p["detail"] for p in result["problems"])


def test_a_failed_source_is_a_named_problem_not_an_empty_field():
    def boom(url, params):
        raise DataServiceError("数据源获取失败：HTTP 500")

    client = FakeClient(
        {"rest.uniprot.org": UNIPROT, "rest.ensembl.org": ENSEMBL, "chembl": boom}
    )
    result = resolve.target(uniprot="P00533", client=client)

    assert result["identity"]["chembl_target"] is None
    unavailable = [p for p in result["problems"] if p["code"] == "source_unavailable"]
    assert unavailable, result["problems"]
    assert "ChEMBL" in unavailable[0]["detail"]
    assert resolve.CHEMBL_PAGE in unavailable[0]["detail"]
    assert "DataServiceError" in unavailable[0]["detail"]
    # the healthy sources still resolved: one outage does not blank the record
    assert result["identity"]["uniprot"] == ["P00533"]
    assert result["identity"]["ensembl"] == "ENSG00000146648"


def test_a_symbol_with_two_uniprot_entries_is_ambiguous():
    search = {
        "results": [
            {**UNIPROT, "primaryAccession": "P00533"},
            {**UNIPROT, "primaryAccession": "P00534"},
        ]
    }
    client = FakeClient(
        {
            "uniprotkb/search": search,
            "rest.ensembl.org": ENSEMBL,
            "chembl": CHEMBL_ONE,
        }
    )
    result = resolve.target("EGFR", client=client)
    assert result["identity"]["uniprot"] == [], "两个候选不得合并成一个"
    assert any(p["code"] == "ambiguous" for p in result["problems"])
    assert {c["accession"] for c in result["candidates"]["uniprot"]} == {
        "P00533",
        "P00534",
    }


def test_a_symbol_with_one_uniprot_entry_is_used_and_then_resolved():
    client = FakeClient(
        {
            "uniprotkb/search": {"results": [UNIPROT]},
            "rest.ensembl.org": ENSEMBL,
            "chembl": CHEMBL_ONE,
        }
    )
    result = resolve.target("EGFR", client=client)
    assert result["identity"]["uniprot"] == ["P00533"]
    assert result["identity"]["chembl_target"] == "CHEMBL203"
    assert result["identity"]["gene_symbol"] == "EGFR"


def test_a_non_coding_ensembl_gene_is_reported_not_used():
    client = FakeClient(
        {
            "rest.uniprot.org": UNIPROT,
            "rest.ensembl.org": {"id": "ENSG00000212345", "biotype": "lncRNA"},
            "chembl": CHEMBL_ONE,
        }
    )
    result = resolve.target(uniprot="P00533", client=client)
    assert result["identity"]["ensembl"] is None
    assert any("不是蛋白编码基因" in p["detail"] for p in result["problems"])


# ------------------------------------------------------------------- disease

OLS_EXACT = {
    "response": {
        "numFound": 1,
        "docs": [
            {
                "obo_id": "DOID:9352",
                "label": "type 2 diabetes mellitus",
                "ontology_name": "doid",
            }
        ],
    }
}
OLS_EFO_CROSS = {
    "response": {
        "numFound": 1,
        "docs": [
            {
                "obo_id": "MONDO:0005148",
                "label": "type 2 diabetes mellitus",
                "ontology_name": "efo",
            }
        ],
    }
}
OLS_MONDO = {
    "response": {
        "numFound": 1,
        "docs": [
            {
                "obo_id": "MONDO:0005148",
                "label": "type 2 diabetes mellitus",
                "ontology_name": "mondo",
            }
        ],
    }
}


def ols_routes():
    return {
        "ontology=doid": OLS_EXACT,
        "ontology=efo": OLS_EFO_CROSS,
        "ontology=mondo": OLS_MONDO,
    }


def test_a_disease_name_resolves_to_the_two_ontologies_that_have_it():
    result = resolve.disease("type 2 diabetes mellitus", client=FakeClient(ols_routes()))
    identity = result["identity"]
    assert identity["doid"] == "DOID:9352"
    assert identity["mondo"] == "MONDO:0005148"
    # EFO imports MONDO: the id it answered with is not an EFO id, so the EFO
    # field stays empty and the cross-reference is explained instead.
    assert identity["efo"] is None
    assert any("跨本体映射" in note for note in result["notes"])
    assert len(result["provenance"]) == 3


def test_a_label_that_is_only_almost_right_is_not_resolved():
    almost = {
        "response": {
            "docs": [
                {"obo_id": "DOID:9352", "label": "type 2 diabetes mellitus study",
                 "ontology_name": "doid"}
            ]
        }
    }
    client = FakeClient({"ontology=": almost})
    result = resolve.disease("type 2 diabetes", client=client)
    assert result["identity"]["doid"] is None
    assert result["identity"]["mondo"] is None
    assert all(p["code"] == "missing" for p in result["problems"])


def test_two_exact_terms_in_one_ontology_are_ambiguous():
    duplicate = {
        "response": {
            "docs": [
                {"obo_id": "DOID:9352", "label": "type 2 diabetes mellitus",
                 "ontology_name": "doid"},
                {"obo_id": "DOID:11715", "label": "Type 2 Diabetes Mellitus",
                 "ontology_name": "doid"},
            ]
        }
    }
    client = FakeClient({"ontology=": duplicate})
    result = resolve.disease("type 2 diabetes mellitus", client=client)
    assert result["identity"]["doid"] is None
    assert any(p["code"] == "ambiguous" for p in result["problems"])


def test_a_disease_lookup_that_fails_says_so_per_ontology():
    def boom(url, params):
        raise DataServiceError("数据源获取失败：HTTP 500")

    result = resolve.disease("type 2 diabetes mellitus", client=FakeClient({"ols4": boom}))
    assert result["identity"]["doid"] is None
    unavailable = [p for p in result["problems"] if p["code"] == "source_unavailable"]
    assert len(unavailable) == 3, "每个本体各自报告，不合并成一条"
    assert all("OLS" in p["detail"] for p in unavailable)


def test_the_identity_record_is_the_one_entities_validates():
    """The resolver returns an entities record, so format checks still apply."""
    result = resolve.disease("type 2 diabetes mellitus", client=FakeClient(ols_routes()))
    record = entities.disease(**{k: v for k, v in result["identity"].items() if k != "problems"})
    assert record.as_dict() == result["identity"]


# ------------------------------------------------------------------- over HTTP


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from v3.api import app

    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    client = FakeClient(
        {
            "rest.uniprot.org": UNIPROT,
            "rest.ensembl.org": ENSEMBL,
            "chembl": CHEMBL_ONE,
            "ontology=doid": OLS_EXACT,
            "ontology=efo": OLS_EFO_CROSS,
            "ontology=mondo": OLS_MONDO,
        }
    )
    monkeypatch.setattr(resolve, "default_client", lambda: client)
    return TestClient(app, base_url="http://localhost")


def test_the_target_endpoint_returns_the_resolved_record(api):
    response = api.get("/api/resolve/target", params={"uniprot": "P00533"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["identity"]["chembl_target"] == "CHEMBL203"
    assert body["identity"]["ensembl"] == "ENSG00000146648"
    assert body["provenance"]


def test_the_target_endpoint_refuses_an_empty_or_malformed_query(api):
    assert api.get("/api/resolve/target").status_code == 422
    assert api.get("/api/resolve/target", params={"uniprot": "not-an-accession"}).status_code == 422
    assert api.get("/api/resolve/target", params={"symbol": "EG FR; drop"}).status_code == 422


def test_the_disease_endpoint_returns_the_resolved_record(api):
    response = api.get(
        "/api/resolve/disease", params={"name": "type 2 diabetes mellitus"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["identity"]["doid"] == "DOID:9352"
    assert body["identity"]["mondo"] == "MONDO:0005148"
    assert body["notes"]


def test_the_disease_endpoint_refuses_a_too_short_name(api):
    assert api.get("/api/resolve/disease", params={"name": "a"}).status_code == 422
