"""Identity records: formats checked, ambiguity recorded, names never matched."""

import pytest

from v3 import entities

#: Alanine, stereospecified and flat. Same connectivity, different key.
ALANINE_L = "C[C@H](N)C(=O)O"
ALANINE_FLAT = "CC(N)C(=O)O"
ALANINE_L_KEY = "QNAYBMKLOCPYGJ-REOHCLBHSA-N"
ALANINE_FLAT_KEY = "QNAYBMKLOCPYGJ-UHFFFAOYSA-N"
ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"


# ---------------------------------------------------------------- compounds


def test_a_consistent_compound_record_has_no_problems():
    ident = entities.compound(isomeric_smiles=ALANINE_L, inchikey=ALANINE_L_KEY,
                              pubchem_cid=5950, chembl_molecule="CHEMBL279919",
                              name="alanine")
    assert ident.problems == ()
    assert ident.connectivity == "QNAYBMKLOCPYGJ"
    assert ident.pubchem_cid == "5950"


def test_a_malformed_inchikey_is_refused():
    with pytest.raises(entities.IdentityError) as exc:
        entities.compound(inchikey="not-a-key")
    assert "InChIKey" in str(exc.value)


def test_a_non_numeric_pubchem_cid_is_refused():
    with pytest.raises(entities.IdentityError):
        entities.compound(pubchem_cid="CID5950")


def test_a_stereochemistry_disagreement_is_reported_not_hidden():
    """Same constitution, different stereo: a comparison that only asked
    "same molecule?" would answer yes here."""
    ident = entities.compound(isomeric_smiles=ALANINE_FLAT, inchikey=ALANINE_L_KEY)
    codes = [p["code"] for p in ident.problems]
    assert "stereo" in codes
    assert ident.connectivity == entities.connectivity(ALANINE_L_KEY)


def test_a_different_constitution_is_a_conflict():
    ident = entities.compound(isomeric_smiles=ASPIRIN, inchikey=ALANINE_L_KEY)
    assert [p["code"] for p in ident.problems] == ["conflict"]


def test_canonical_and_isomeric_smiles_must_agree_on_connectivity():
    ident = entities.compound(canonical_smiles=ASPIRIN, isomeric_smiles=ALANINE_L)
    assert [p["code"] for p in ident.problems] == ["conflict"]


def test_an_unparsable_smiles_is_reported():
    ident = entities.compound(canonical_smiles="not-a-smiles", isomeric_smiles="CCO")
    assert [p["code"] for p in ident.problems] == ["invalid"]


def test_the_compound_dict_is_json_safe():
    import json

    ident = entities.compound(isomeric_smiles=ALANINE_L, inchikey=ALANINE_L_KEY,
                              pubchem_cid="5950")
    json.dumps(ident.as_dict(), allow_nan=False)


# ------------------------------------------------------------------ targets


def test_a_single_accession_target_is_clean():
    ident = entities.target(gene_symbol="EGFR", uniprot="P00533",
                            chembl_target="CHEMBL203", entrez_gene=1956,
                            organism_tax_id=9606, target_type="SINGLE PROTEIN")
    assert ident.problems == ()
    assert ident.uniprot == ("P00533",)
    assert ident.entrez_gene == "1956"


def test_two_accessions_are_reported_as_candidates_not_flattened():
    ident = entities.target(uniprot=["P00533", "P04626"], chembl_target="CHEMBL203")
    problems = [p for p in ident.problems if p["code"] == "ambiguous"]
    assert problems, ident.problems
    assert "P04626" in problems[0]["detail"]
    assert len(ident.uniprot) == 2


def test_a_malformed_accession_is_refused():
    # An empty value means "not provided" and is covered by the `missing`
    # problem below; a value that looks like an accession but is not one is a
    # format error and must fail here.
    for bad in ("P0053", "p00533", "12345", "PP00533"):
        with pytest.raises(entities.IdentityError):
            entities.target(uniprot=bad)


def test_an_isoform_accession_is_accepted():
    assert entities.target(uniprot="P00533-2").uniprot == ("P00533-2",)


def test_a_non_single_protein_target_is_flagged():
    ident = entities.target(chembl_target="CHEMBL203", target_type="PROTEIN COMPLEX")
    assert any(p["code"] == "ambiguous" for p in ident.problems)


def test_a_target_without_any_structured_identifier_is_flagged():
    ident = entities.target(gene_symbol="EGFR")
    assert any(p["code"] == "missing" for p in ident.problems)


def test_ensembl_identifiers_are_checked():
    assert entities.target(ensembl="ENSG00000146648").ensembl == "ENSG00000146648"
    with pytest.raises(entities.IdentityError):
        entities.target(ensembl="ENSG123")


# --------------------------------------------------------------- structures


def test_a_structure_record_keeps_the_resolution():
    ident = entities.structure(pdb_id="5AUW", chain="A", source="RCSB",
                               resolution_angstrom=1.62, ligand_id="QUE",
                               binding_site="A 400")
    assert ident.problems == ()
    assert ident.resolution_angstrom == 1.62


def test_a_missing_resolution_is_not_zero():
    assert entities.structure(pdb_id="5AUW", source="RCSB").resolution_angstrom is None


def test_an_impossible_resolution_is_refused():
    with pytest.raises(entities.IdentityError):
        entities.structure(pdb_id="5AUW", resolution_angstrom=0)


def test_a_multicharacter_chain_is_refused():
    with pytest.raises(entities.IdentityError):
        entities.structure(pdb_id="5AUW", chain="AB")


def test_a_low_resolution_structure_is_flagged_but_kept():
    ident = entities.structure(pdb_id="5AUW", source="RCSB", resolution_angstrom=4.5)
    assert ident.resolution_angstrom == 4.5
    assert any(p["code"] == "quality" for p in ident.problems)


def test_an_alphafold_model_may_not_carry_a_pdb_entry():
    ident = entities.structure(pdb_id="5AUW", source="AlphaFold")
    assert any(p["code"] == "conflict" for p in ident.problems)


# ---------------------------------------------------------------- diseases


def test_a_disease_needs_an_ontology_identifier():
    ident = entities.disease(name="2 型糖尿病")
    assert [p["code"] for p in ident.problems] == ["missing"]


def test_the_three_disease_ontologies_are_accepted():
    ident = entities.disease(name="T2D", doid="DOID:9352", efo="EFO:0001360",
                             mondo="MONDO:0005148")
    assert ident.problems == ()


def test_a_malformed_ontology_id_is_refused():
    with pytest.raises(entities.IdentityError):
        entities.disease(efo="EFO:123")


# ------------------------------------------------------------------ merging


def test_merging_two_records_with_the_same_values_raises_no_conflict():
    a = entities.compound(inchikey=ALANINE_L_KEY, pubchem_cid="5950")
    b = entities.compound(inchikey=ALANINE_L_KEY, pubchem_cid="5950")
    merged, problems = entities.merge("化合物", [a, b])
    assert problems == []
    assert merged["pubchem_cid"] == "5950"


def test_merging_two_different_cids_is_a_conflict():
    a = entities.compound(pubchem_cid="5950")
    b = entities.compound(pubchem_cid="5951")
    merged, problems = entities.merge("化合物", [a, b])
    assert merged["pubchem_cid"] == "5950", "merging must not silently pick the second"
    assert any(p["code"] == "conflict" for p in problems)


def test_record_problems_are_carried_into_the_merge():
    a = entities.compound(isomeric_smiles=ALANINE_FLAT, inchikey=ALANINE_L_KEY)
    _, problems = entities.merge("化合物", [a])
    assert any(p["code"] == "stereo" for p in problems)


# ------------------------------------------------------------- same_entity


def test_identity_is_decided_by_identifiers():
    a = entities.compound(inchikey=ALANINE_L_KEY)
    b = entities.compound(inchikey=ALANINE_L_KEY)
    assert entities.same_entity(a, b) is True


def test_a_different_stereoisomer_is_a_different_entity():
    a = entities.compound(inchikey=ALANINE_L_KEY)
    b = entities.compound(inchikey=ALANINE_FLAT_KEY)
    assert entities.same_entity(a, b) is False


def test_an_equal_name_is_not_identity():
    a = entities.compound(name="alanine")
    b = entities.compound(name="alanine")
    assert entities.same_entity(a, b) is None, "a name alone cannot establish identity"


def test_unresolved_lists_only_the_blocking_problems():
    ident = entities.compound(isomeric_smiles=ALANINE_FLAT, inchikey=ALANINE_L_KEY)
    blocking = entities.unresolved(ident)
    assert [p["code"] for p in blocking] == ["stereo"]
    clean = entities.compound(pubchem_cid="5950")
    assert entities.unresolved(clean) == []
