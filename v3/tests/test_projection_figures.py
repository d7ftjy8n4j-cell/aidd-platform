"""Tests for the projection method switch (UMAP) and the GSEA figure.

The point of the UMAP work is not that UMAP exists — it is that an archive can
never claim a projection it did not run. Three states are exercised here:
PCA by default, UMAP requested but unavailable (falls back, and says so), and
UMAP actually running (injected stub, so the branch is genuinely covered
without a heavyweight dependency).
"""

import sys
import types

import numpy as np
import pandas as pd
import pytest

from v3 import cheminformatics as chem
from v3 import figures

SMILES = ["CCO", "CCN", "c1ccccc1", "CC(=O)O", "CCCl", "C1CCCCC1"]


class _StubUMAP:
    """Deterministic stand-in for umap.UMAP, so the real branch gets exercised."""

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def fit_transform(self, matrix):
        n = matrix.shape[0]
        return np.stack(
            [np.arange(n, dtype=float), np.arange(n, dtype=float) * 0.5], axis=1
        )


# ------------------------------------------------------------------ projection


def test_default_projection_is_pca_and_labeled_as_such():
    space = chem.chemical_space(SMILES)
    assert space["method_id"] == "pca"
    assert space["requested"] == "pca"
    assert space["explained_variance_ratio"] is not None
    assert space["axis_labels"][0].startswith("PC1 (")
    assert "不是 UMAP" in space["note"]
    assert len(space["points"]) == len(SMILES)


def test_umap_without_the_dependency_falls_back_and_says_why(monkeypatch):
    monkeypatch.setitem(sys.modules, "umap", None)
    space = chem.chemical_space(SMILES, projection="umap")
    assert space["requested"] == "umap"
    assert space["method_id"] == "pca"
    assert space["projection"]["available"] is False
    assert "umap-learn" in space["projection"]["reason"]
    assert space["note"].startswith("请求的是 UMAP")
    # the fallback still produces usable coordinates
    assert all("pc1" in point and "pc2" in point for point in space["points"])


def test_umap_runs_when_it_is_available(monkeypatch):
    monkeypatch.setitem(sys.modules, "umap", types.SimpleNamespace(UMAP=_StubUMAP))
    space = chem.chemical_space(SMILES, projection="umap")
    assert space["method_id"] == "umap"
    assert space["explained_variance_ratio"] is None
    assert space["axis_labels"] == ["UMAP-1", "UMAP-2"]
    assert space["projection"]["parameters"]["metric"] == "jaccard"
    assert space["projection"]["parameters"]["random_state"] == 0
    assert "没有可读的解释方差" in space["note"]


def test_unknown_projection_is_rejected():
    with pytest.raises(chem.ChemError):
        chem.chemical_space(SMILES, projection="tsne")


# ----------------------------------------------------------------- GSEA figure


def _gsea_outputs():
    frame = pd.DataFrame(
        {
            "gene_set": [f"SET_{i}" for i in range(6)],
            "size": [20, 30, 40, 50, 60, 70],
            "es": [0.5, -0.4, 0.3, 0.2, -0.1, 0.05],
            "nes": [2.1, -1.9, 1.4, 0.9, -0.4, 0.2],
            "p_value": [0.001, 0.002, 0.01, 0.2, 0.5, 0.9],
            "leading_edge": ["A", "B", "C", "D", "E", "F"],
            "q_value": [0.004, 0.004, 0.02, 0.3, 0.6, 0.95],
        }
    )
    return {
        "tables/gsea.csv": frame.to_csv(index=False, lineterminator="\n").encode(),
        "summary.json": b"{}",
    }


def test_gsea_figure_is_emitted_in_four_formats():
    emitted = figures.gsea(_gsea_outputs())
    assert set(emitted) == {
        "figures/omics-gsea.svg",
        "figures/omics-gsea.pdf",
        "figures/omics-gsea.tiff",
        "figures/omics-gsea.png",
    }
    assert emitted["figures/omics-gsea.svg"].startswith(b"<?xml")


def test_gsea_figure_is_absent_when_the_table_is_absent():
    assert figures.gsea({}) == {}
    assert figures.gsea({"tables/gsea.csv": b"gene_set,nes\n"}) == {}


def test_gsea_figure_survives_a_constant_nes_column():
    frame = pd.DataFrame(
        {
            "gene_set": ["A", "B"],
            "size": [10, 20],
            "es": [0.1, 0.1],
            "nes": [0.0, 0.0],
            "p_value": [0.5, 0.5],
            "leading_edge": ["x", "y"],
            "q_value": [0.9, 0.9],
        }
    )
    outputs = {
        "tables/gsea.csv": frame.to_csv(index=False, lineterminator="\n").encode()
    }
    assert "figures/omics-gsea.svg" in figures.gsea(outputs)


# --------------------------------------------------- figure honours the method


def test_chemical_space_figure_uses_the_recorded_axis_labels():
    frame = pd.DataFrame(
        {
            "smiles": SMILES,
            "pc1": np.arange(len(SMILES), dtype=float),
            "pc2": np.arange(len(SMILES), dtype=float) * -1,
            "highlight": [True, False, False, False, False, False],
        }
    )
    import json

    outputs = {
        "tables/screen_space.csv": frame.to_csv(index=False, lineterminator="\n").encode(),
        "summary.json": json.dumps(
            {
                "cheminformatics": {
                    "chemical_space": {
                        "method_id": "umap",
                        "axis_labels": ["UMAP-1", "UMAP-2"],
                    }
                }
            }
        ).encode(),
    }
    svg = figures.chemical_space(outputs)["figures/screen-chemical-space.svg"]
    assert b"UMAP-1" in svg
    assert b"UMAP" in svg
