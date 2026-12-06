"""Cheminformatics descriptors: clusters, common core, features, projection."""

import pytest

from v3 import cheminformatics as chem

BENZENES = [
    "c1ccccc1",                  # benzene
    "Cc1ccccc1",                 # toluene
    "CCc1ccccc1",                # ethylbenzene
    "CCc1ccc(C)cc1",             # ethyl-methyl-benzene
]
FLAVONOIDS = [
    "O=c1c(O)c(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",   # quercetin
    "O=c1c(O)c(-c2ccc(O)cc2)oc2cc(O)cc(O)c12",      # kaempferol
    "O=c1cc(-c2ccc(O)c(O)c2)oc2cc(O)cc(O)c12",      # luteolin
]


# ---------------------------------------------------------------- clusters


def test_analogues_fall_into_one_cluster():
    result = chem.butina_clusters(BENZENES + FLAVONOIDS, cutoff=0.6)
    assert result["n_molecules"] == 7
    # The benzene series and the flavonoid series must not merge at this cutoff.
    assert result["n_clusters"] >= 2, result
    assert result["largest_cluster_share"] < 1.0
    assert len(result["assignments"]) == 7


def test_rejected_inputs_are_reported_not_dropped():
    result = chem.butina_clusters(BENZENES + ["not-a-smiles", ""])
    assert result["n_molecules"] == 4
    assert len(result["rejected"]) == 2
    assert result["rejected"][0]["smiles"] == "not-a-smiles"


@pytest.mark.parametrize("bad", [[], ["c1ccccc1"], ["not-a-smiles", "%%%"]])
def test_clustering_needs_at_least_two_parsable_molecules(bad):
    with pytest.raises(chem.ChemError):
        chem.butina_clusters(bad)


@pytest.mark.parametrize("cutoff", [0, 1, -0.2, 1.5])
def test_cutoff_must_be_a_distance_between_zero_and_one(cutoff):
    with pytest.raises(chem.ChemError, match="cutoff"):
        chem.butina_clusters(BENZENES, cutoff=cutoff)


def test_too_many_molecules_is_refused():
    with pytest.raises(chem.ChemError, match="最多"):
        chem.butina_clusters(["CCO"] * (chem.MAX_MOLECULES + 1))


# --------------------------------------------------------------------- MCS


def test_common_core_of_a_homologous_series_is_the_ring():
    result = chem.mcs(BENZENES)
    assert result["n_atoms"] == 6
    assert result["coverage"] == 1.0
    assert result["n_input"] == 4


def test_mcs_reports_dissimilar_molecules_as_having_no_core():
    with pytest.raises(chem.ChemError, match="没有公共子结构"):
        chem.mcs(["c1ccccc1", "C1CCCCC1", "CC(=O)O"])


def test_mcs_input_cap_is_declared():
    result = chem.mcs(BENZENES * 5, max_molecules=4)
    assert result["n_input"] == 4
    assert result["truncated_to"] == 4


# ------------------------------------------------------------- pharmacophore


def test_pharmacophore_counts_are_structural_not_predictive():
    result = chem.pharmacophore_profile(FLAVONOIDS)
    assert result["n_molecules"] == 3
    assert result["totals"]["Acceptor"] > 0
    assert result["totals"]["Aromatic"] > 0
    assert "不预测活性" in result["note"]


def test_pharmacophore_reports_unparsable_entries():
    result = chem.pharmacophore_profile(["CCO", "%%%"])
    assert result["n_molecules"] == 1
    assert result["rejected"][0]["smiles"] == "%%%"


# ---------------------------------------------------------------- projection


def test_projection_is_deterministic_and_reports_its_variance():
    first = chem.chemical_space(BENZENES + FLAVONOIDS, highlight=FLAVONOIDS)
    second = chem.chemical_space(BENZENES + FLAVONOIDS, highlight=FLAVONOIDS)
    assert first["points"] == second["points"]
    assert len(first["points"]) == 7
    assert sum(first["explained_variance_ratio"]) <= 1.000001
    assert sum(1 for point in first["points"] if point["highlight"]) == 3
    assert "不是 UMAP" in first["note"]


def test_projection_refuses_sets_too_small_to_define_a_plane():
    with pytest.raises(chem.ChemError, match="至少需要 3"):
        chem.chemical_space(["CCO", "CCC"])


def test_projection_cap_is_declared():
    result = chem.chemical_space(BENZENES * 4, max_molecules=5)
    assert result["n_molecules"] == 5
    assert result["truncated_to"] == 5
