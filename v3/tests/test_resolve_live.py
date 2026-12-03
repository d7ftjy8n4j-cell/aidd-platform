"""The live resolution checks: one file, so the outage can be excluded.

These tests exist to prove the resolver works against the real UniProt, Ensembl and
OLS endpoints, not just against recorded shapes. They are in a separate module so
``conftest.py`` can mark the whole file ``network`` and a deterministic run can
skip it deliberately rather than fail intermittently.

ChEMBL is deliberately treated as an *either/or*:
``identity.chembl_target`` is set **or** a ``source_unavailable`` problem names the
endpoint. That is the contract — during this work ChEMBL's API answered HTTP 500
for hours, and a test that demanded an id would have been red for reasons that had
nothing to do with this code.
"""

import pytest

from v3 import resolve


def test_egfr_resolves_through_the_live_services():
    result = resolve.target(uniprot="P00533")
    identity = result["identity"]

    assert identity["gene_symbol"] == "EGFR"
    assert identity["uniprot"] == ["P00533"]
    assert identity["organism_tax_id"] == "9606"
    # Ensembl was healthy whenever this ran; if it is not, the problem says so.
    assert identity["ensembl"] == "ENSG00000146648" or any(
        p["code"] == "source_unavailable" and "Ensembl" in p["detail"]
        for p in result["problems"]
    )


def test_chembl_either_answers_or_names_its_failure():
    result = resolve.target(uniprot="P00533")
    identity = result["identity"]
    if identity["chembl_target"]:
        assert identity["chembl_target"] == "CHEMBL203"
    else:
        failures = [p for p in result["problems"] if p["code"] == "source_unavailable"]
        assert failures, "既没有 id 也没有失败记录，等于静默丢字段"
        assert any(resolve.CHEMBL_PAGE in p["detail"] for p in failures)
        assert any("ChEMBL" in p["detail"] for p in failures)


def test_every_live_answer_records_where_it_came_from():
    result = resolve.target(uniprot="P00533")
    assert result["provenance"], "没有来源记录就不能进归档"
    for record in result["provenance"]:
        assert record["url"].startswith("https://")
        assert record["sha256"], "每份文档都要有摘要"
        assert record["retrieved_utc"]


def test_type_2_diabetes_resolves_across_ontologies():
    result = resolve.disease("type 2 diabetes mellitus")
    identity = result["identity"]
    assert identity["doid"] == "DOID:9352"
    assert identity["mondo"] == "MONDO:0005148"
    # EFO imports MONDO: an EFO-scoped search legitimately answers with a MONDO id,
    # which is recorded as a cross-reference rather than written into the EFO field.
    if identity["efo"] is None:
        assert any("跨本体映射" in note for note in result["notes"])


def test_a_name_the_ontologies_do_not_have_is_reported_as_missing():
    result = resolve.disease("not a real disease name 12345")
    identity = result["identity"]
    assert identity["doid"] is None and identity["mondo"] is None
    assert identity["problems"], "名称查不到时必须留问题记录"
    assert any(p["code"] == "missing" for p in result["problems"])
