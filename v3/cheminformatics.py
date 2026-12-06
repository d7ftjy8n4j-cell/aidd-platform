"""Cheminformatics descriptors for a candidate list: clusters, common core, features.

Three questions a screening result cannot answer on its own, and what this module
computes for them:

* **Are the hits actually different molecules?** Twelve 2-D descriptors cannot
  separate positional isomers, so a "top 20" is often a handful of scaffolds.
  :func:`butina_clusters` groups the set by Tanimoto distance (Butina).
* **Is there a common core?** :func:`mcs` returns the maximum common substructure
  as SMARTS plus the fraction of the set that contains it.
* **What interaction features are present?** :func:`pharmacophore_profile` counts
  RDKit base features (donor / acceptor / aromatic / hydrophobe / ionizable).

Plus :func:`chemical_space`, a 2-D projection so a reviewer can see whether the
shortlist is a cluster of analogues or spread across the deck.

Honesty rules baked in here:

* Every function reports the inputs it could not parse instead of dropping them.
* The projection is labelled as PCA over Morgan bits — not UMAP, not t-SNE. No
  embedding model is installed, and calling a PCA plot "chemical space embedding"
  without saying so would overstate what the reader is looking at.
* A common substructure is a *description* of the set, not evidence that the core
  is responsible for activity.
"""

from rdkit import Chem, DataStructs, RDLogger
from rdkit.Chem import AllChem, rdFMCS
from rdkit.Chem import ChemicalFeatures
from rdkit import RDConfig

import os

RDLogger.DisableLog("rdApp.*")

FP_RADIUS = 2
FP_BITS = 2048
CLUSTER_CUTOFF = 0.4
MAX_MOLECULES = 5000


class ChemError(ValueError):
    """Raised when a request cannot produce a meaningful descriptor."""


def _molecules(smiles):
    """Parse, keeping the order and reporting every unparseable entry."""
    parsed, rejected = [], []
    for index, entry in enumerate(smiles):
        mol = Chem.MolFromSmiles(entry) if isinstance(entry, str) else None
        if mol is None or mol.GetNumAtoms() == 0:
            rejected.append({"index": index, "smiles": entry if isinstance(entry, str) else None})
            continue
        parsed.append((index, entry, mol))
    return parsed, rejected


def _check_size(smiles):
    if not isinstance(smiles, (list, tuple)):
        raise ChemError("输入必须是 SMILES 列表")
    if len(smiles) > MAX_MOLECULES:
        raise ChemError(f"一次最多分析 {MAX_MOLECULES} 个分子，实际 {len(smiles)}")
    if not smiles:
        raise ChemError("没有可分析的分子")


def _fingerprints(mols):
    return [
        AllChem.GetMorganFingerprintAsBitVect(mol, FP_RADIUS, nBits=FP_BITS)
        for mol in mols
    ]


# ------------------------------------------------------------------- clusters


def butina_clusters(smiles, cutoff=CLUSTER_CUTOFF):
    """Group molecules by Tanimoto distance with the Butina algorithm.

    ``cutoff`` is the *distance* threshold: 0.4 means two molecules join the same
    cluster once their similarity is at least 0.6. The assignment, the neighbour
    count and the cluster size are all returned so a shortlist can be reported as
    "n distinct clusters" rather than "n molecules".
    """
    _check_size(smiles)
    if not 0 < float(cutoff) < 1:
        raise ChemError("cutoff 必须在 0 与 1 之间（它是距离阈值）")
    parsed, rejected = _molecules(smiles)
    if len(parsed) < 2:
        raise ChemError("聚类至少需要 2 个可解析分子")
    fingerprints = _fingerprints([mol for _, _, mol in parsed])
    distances = []
    for i, fp in enumerate(fingerprints):
        row = DataStructs.BulkTanimotoSimilarity(fp, fingerprints)
        distances.append([1.0 - value for value in row])
    from rdkit.ML.Cluster import Butina

    # This RDKit build takes the condensed lower triangle (n*(n-1)/2 distances),
    # not the full square matrix: build it in the order Butina expects.
    count = len(parsed)
    condensed = [distances[i][j] for i in range(1, count) for j in range(i)]
    clusters = Butina.ClusterData(condensed, count, cutoff, isDistData=True)
    assignments, neighbours = {}, {}
    for cluster_id, members in enumerate(clusters):
        for member in members:
            assignments[member] = cluster_id
            neighbours[member] = len(members)
    rows = [
        {
            "smiles": smiles[original_index],
            "cluster": assignments[position],
            "cluster_size": neighbours[position],
        }
        for position, (original_index, _raw, _mol) in enumerate(parsed)
    ]
    sizes = [len(members) for members in clusters]
    return {
        "method": "Butina 聚类（Morgan r=2, 2048 bit；阈值为距离）",
        "cutoff": float(cutoff),
        "n_molecules": len(rows),
        "n_clusters": len(clusters),
        "n_singletons": sum(1 for size in sizes if size == 1),
        "largest_cluster": max(sizes) if sizes else 0,
        "largest_cluster_share": round(max(sizes) / len(rows), 6) if rows else None,
        "assignments": rows,
        "rejected": rejected,
    }


# ------------------------------------------------------------------------ MCS


def mcs(smiles, timeout=10, max_molecules=64):
    """Maximum common substructure of a set, as SMARTS plus its coverage."""
    _check_size(smiles)
    chosen = list(smiles)[:max_molecules]
    parsed, rejected = _molecules(chosen)
    if len(parsed) < 2:
        raise ChemError("最大公共子结构至少需要 2 个可解析分子")
    mols = [mol for _, _, mol in parsed]
    result = rdFMCS.FindMCS(
        mols,
        timeout=int(timeout),
        completeRingsOnly=True,
        ringMatchesRingOnly=True,
        atomCompare=rdFMCS.AtomCompare.CompareElements,
        bondCompare=rdFMCS.BondCompare.CompareOrder,
    )
    if result.canceled:
        raise ChemError(f"MCS 搜索在 {timeout} 秒内未完成，未给出结果")
    if result.numAtoms == 0:
        raise ChemError("所选分子之间没有公共子结构")
    query = Chem.MolFromSmarts(result.smartsString)
    covered = sum(1 for mol in mols if mol.HasSubstructMatch(query)) if query else 0
    return {
        "method": "RDKit rdFMCS（元素与键序比较，仅完整环）",
        "smarts": result.smartsString,
        "n_atoms": int(result.numAtoms),
        "n_bonds": int(result.numBonds),
        "n_input": len(mols),
        "coverage": round(covered / len(mols), 6),
        "truncated_to": max_molecules if len(smiles) > max_molecules else None,
        "rejected": rejected,
        "note": "公共子结构只描述这一组分子，不构成该骨架与活性有关的证据。",
    }


# --------------------------------------------------------------- pharmacophore


def _factory():
    path = os.path.join(RDConfig.RDDataDir, "BaseFeatures.fdef")
    return ChemicalFeatures.BuildFeatureFactory(path)


def pharmacophore_profile(smiles, max_molecules=100):
    """Count RDKit base pharmacophore features across a set."""
    _check_size(smiles)
    chosen = list(smiles)[:max_molecules]
    parsed, rejected = _molecules(chosen)
    if not parsed:
        raise ChemError("没有可解析分子，无法统计药效团特征")
    factory = _factory()
    families = {}
    per_molecule = []
    for original_index, raw, mol in parsed:
        features = factory.GetFeaturesForMol(mol)
        counts = {}
        for feature in features:
            family = feature.GetFamily()
            counts[family] = counts.get(family, 0) + 1
            families[family] = families.get(family, 0) + 1
        per_molecule.append({
            "smiles": raw,
            "features": counts,
            "n_features": len(features),
        })
    return {
        "method": "RDKit BaseFeatures.fdef 特征家族计数",
        "n_molecules": len(per_molecule),
        "totals": dict(sorted(families.items())),
        "per_molecule": per_molecule,
        "rejected": rejected,
        "note": "特征计数是结构描述，不预测活性；同一家族的不同原子不做区分。",
    }


# ------------------------------------------------------------------ projection


def _pca(matrix):
    from sklearn.decomposition import PCA

    model = PCA(n_components=2, svd_solver="full", random_state=0)
    coords = model.fit_transform(matrix)
    ratio = [round(float(v), 6) for v in model.explained_variance_ratio_]
    return coords, ratio


def _project(matrix, requested):
    """Return coordinates plus a record of what was actually run.

    A missing optional dependency must never be papered over: if UMAP was asked
    for and is not installed, the request and the reason both travel with the
    result, and the axes come from PCA. The archived table then cannot be
    mistaken for a UMAP picture.
    """
    if requested == "umap":
        try:
            import umap  # noqa: F401
        except Exception as exc:
            coords, ratio = _pca(matrix)
            return coords, {
                "requested": "umap",
                "used": "pca",
                "available": False,
                "reason": f"未安装 umap-learn（{type(exc).__name__}），已退回 PCA",
                "install": "pip install umap-learn",
                "explained_variance_ratio": ratio,
            }
        import umap

        reducer = umap.UMAP(
            n_neighbors=15,
            min_dist=0.1,
            metric="jaccard",
            random_state=0,
            n_jobs=1,
        )
        coords = reducer.fit_transform(matrix)
        return coords, {
            "requested": "umap",
            "used": "umap",
            "available": True,
            "parameters": {
                "n_neighbors": 15,
                "min_dist": 0.1,
                "metric": "jaccard",
                "random_state": 0,
                "n_jobs": 1,
            },
            "explained_variance_ratio": None,
            "note": (
                "UMAP 是非线性嵌入，没有可读的解释方差；平面距离不保序，"
                "只适合看团块结构，不用于定量比较。"
            ),
        }
    coords, ratio = _pca(matrix)
    return coords, {
        "requested": "pca",
        "used": "pca",
        "available": True,
        "explained_variance_ratio": ratio,
        "note": "PCA 是线性投影，解释方差直接可读。",
    }


def chemical_space(smiles, highlight=(), max_molecules=1500, projection="pca"):
    """Two-dimensional projection of the Morgan bit matrix.

    ``pca`` is the default: deterministic, and the explained variance makes the
    information loss visible. ``umap`` is available when ``umap-learn`` is
    installed; when it is not, the call falls back to PCA **and records the
    request and the reason**, so an archive can never be read as a UMAP picture
    that was never produced.
    """
    _check_size(smiles)
    chosen = list(smiles)[: int(max_molecules)]
    parsed, rejected = _molecules(chosen)
    if len(parsed) < 3:
        raise ChemError("化学空间投影至少需要 3 个可解析分子")
    if projection not in ("pca", "umap"):
        raise ChemError(f"不支持的投影方法: {projection!r}（可选 pca / umap）")
    import numpy as np

    fingerprints = _fingerprints([mol for _, _, mol in parsed])
    matrix = np.asarray([list(fp) for fp in fingerprints], dtype=float)
    coords, info = _project(matrix, projection)

    used = info["used"]
    ratio = info.get("explained_variance_ratio")
    if used == "umap":
        method = "UMAP（Morgan r=2, 2048 bit，jaccard 距离）"
        axis_labels = ["UMAP-1", "UMAP-2"]
        note = info["note"]
    else:
        method = "PCA（Morgan r=2, 2048 bit 的二值矩阵，full SVD）"
        axis_labels = [
            f"PC1 ({ratio[0]:.1%})" if ratio else "PC1",
            f"PC2 ({ratio[1]:.1%})" if ratio else "PC2",
        ]
        base = "这是 PCA 投影，不是 UMAP / t-SNE；平面距离只近似原始 Tanimoto 距离。"
        note = (
            base
            if info["requested"] == "pca"
            else f"请求的是 UMAP，但{info['reason']}；{base}"
        )

    highlighted = set(highlight or ())
    points = [
        {
            "smiles": raw,
            "pc1": round(float(coords[position, 0]), 6),
            "pc2": round(float(coords[position, 1]), 6),
            "highlight": bool(raw in highlighted),
        }
        for position, (_index, raw, _mol) in enumerate(parsed)
    ]
    return {
        "requested": info["requested"],
        "method_id": used,
        "method": method,
        "note": note,
        "axis_labels": axis_labels,
        "projection": info,
        "n_molecules": len(points),
        "explained_variance_ratio": ratio,
        "points": points,
        "truncated_to": int(max_molecules) if len(smiles) > int(max_molecules) else None,
        "rejected": rejected,
    }
