"""Reproducible, target-bound EGFR benchmark with a scaffold-held-out test set."""

import hashlib
import math
from io import BytesIO

import numpy as np
import pandas as pd
from rdkit.Chem.Scaffolds import MurckoScaffold
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit
from sklearn import __version__ as sklearn_version

from utils.teach_lab import DESCRIPTOR_NAMES, clean_activity_data, compute_descriptors


def vote_stats(card: dict, smiles: str) -> dict:
    """Spread of the 64 tree votes for one molecule.

    This is the forest's internal disagreement, not a confidence interval: the
    trees were trained on bootstrap resamples of one snapshot, so a narrow spread
    means the ensemble agrees with itself, not that the prediction is right. The
    field names and the note say so; nothing here is calibrated.
    """
    feats = compute_descriptors(smiles)
    if not feats or not all(math.isfinite(v) for v in feats.values()):
        raise ValueError("预测分子无有效结构")
    x = np.asarray([feats[n] for n in card["features"]], dtype=np.float32)
    votes = []
    for tree in card["trees"]:
        node = 0
        while tree["left"][node] != -1:
            child = (
                "left"
                if x[tree["feature"][node]].item() <= tree["threshold"][node]
                else "right"
            )
            node = tree[child][node]
        votes.append(float(tree["p1"][node]))
    values = np.asarray(votes, dtype=float)
    return {
        "mean": float(values.mean()),
        "std": float(values.std()),
        "p05": float(np.percentile(values, 5)),
        "p95": float(np.percentile(values, 95)),
        "min": float(values.min()),
        "max": float(values.max()),
        "n_trees": int(values.size),
        "interpretation": (
            "森林内部 64 棵树的分歧，不是抽样置信区间，也未校准："
            "分歧小只说明这组树彼此一致。"
        ),
    }


def score_features(card: dict, values) -> float:
    """Score one already-computed descriptor vector with the archived forest.

    Kept separate from :func:`predict` so an explainer can call the exact same
    traversal on a numeric vector: if the two paths could disagree, an
    explanation would describe a different model than the one being explained.
    """
    x = np.asarray(values, dtype=np.float32)
    if x.shape != (len(card["features"]),):
        raise ValueError(
            f"特征向量长度应为 {len(card['features'])}，实际为 {x.shape}"
        )
    votes = []
    for tree in card["trees"]:
        node = 0
        while tree["left"][node] != -1:
            child = (
                "left"
                if x[tree["feature"][node]].item() <= tree["threshold"][node]
                else "right"
            )
            node = tree[child][node]
        votes.append(tree["p1"][node])
    return float(np.mean(votes))


def predict(card: dict, target: str, smiles: str) -> dict:
    if (
        target != "CHEMBL203"
        or card["target"] != target
        or card["endpoint"] != "IC50_nM"
        or card["features"] != DESCRIPTOR_NAMES
    ):
        raise ValueError("模型靶点、特征或终点不匹配")
    feats = compute_descriptors(smiles)
    if not feats or not all(math.isfinite(v) for v in feats.values()):
        raise ValueError("预测分子无有效结构")
    x = np.asarray([feats[n] for n in card["features"]], dtype=np.float32)
    outside = [
        n for n, (lo, hi) in card["training_ranges"].items() if not lo <= feats[n] <= hi
    ]
    return {
        "p_class_1": score_features(card, x),
        "outside_training_ranges": outside,
        "domain_note": "单变量范围只用于外推提示；模型未作概率校准。",
    }


def benchmark(raw: bytes) -> tuple[dict, pd.DataFrame, dict]:
    frame = pd.read_csv(BytesIO(raw))
    if (
        set(frame.target_chembl_id) != {"CHEMBL203"}
        or set(frame.standard_units) != {"nM"}
        or set(frame.activity_type) != {"IC50"}
        or frame.molecule_chembl_id.isna().any()
    ):
        raise ValueError("训练集包含不兼容的靶点、终点、单位或缺失编号")
    v = frame.standard_value.to_numpy(float)
    if (
        not np.isfinite(v).all()
        or np.any(v <= 0)
        or not np.allclose(frame.pIC50, 9 - np.log10(v), rtol=0, atol=1e-8)
    ):
        raise ValueError("训练集活性换算不一致")
    clean, stages = clean_activity_data(frame, pic50_threshold=6)
    groups = [
        MurckoScaffold.MurckoScaffoldSmiles(smiles=s, includeChirality=False)
        or "<acyclic>"
        for s in clean.smiles
    ]
    x = clean[DESCRIPTOR_NAMES].to_numpy()
    y = clean.label.to_numpy()
    train, test = next(
        GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(
            x, y, groups
        )
    )
    if (
        set(np.array(groups)[train]) & set(np.array(groups)[test])
        or min(len(set(y[train])), len(set(y[test]))) < 2
    ):
        raise ValueError("骨架数据隔离或类别支持不足")
    forest = RandomForestClassifier(
        n_estimators=64, max_depth=9, min_samples_leaf=2, n_jobs=1, random_state=42
    ).fit(x[train], y[train])
    scores = forest.predict_proba(x[test])[:, 1]
    membership = clean[["molecule_chembl_id", "smiles", "label"]].copy()
    membership["scaffold"] = groups
    membership["split"] = "train"
    membership.loc[test, "split"] = "test"
    membership["heldout_score"] = np.nan
    membership.loc[test, "heldout_score"] = scores
    card = {
        "target": "CHEMBL203",
        "uniprot": "P00533",
        "endpoint": "IC50_nM",
        "labels": "pIC50 >= 6 positive, <= 5 negative; intermediate excluded",
        "features": DESCRIPTOR_NAMES,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "sklearn": sklearn_version,
        "seed": 42,
        "parameters": forest.get_params(),
        "split_method": "GroupShuffleSplit over nonchiral Murcko scaffolds; acyclic group retained",
        "training_ranges": {
            n: [float(x[train, i].min()), float(x[train, i].max())]
            for i, n in enumerate(DESCRIPTOR_NAMES)
        },
        "trees": [],
    }
    for est in forest.estimators_:
        t = est.tree_
        counts = t.value[:, 0, :]
        card["trees"].append(
            {
                "left": t.children_left.tolist(),
                "right": t.children_right.tolist(),
                "feature": t.feature.tolist(),
                "threshold": t.threshold.tolist(),
                "p1": (counts[:, 1] / counts.sum(axis=1)).tolist(),
            }
        )
    # Verify the portable tree representation at a genuinely held-out structure.
    trial = clean.iloc[test[0]]
    prediction = predict(card, "CHEMBL203", trial.smiles)
    if not math.isclose(prediction["p_class_1"], scores[0], abs_tol=1e-12):
        raise ValueError("模型导出与现场预测不一致")
    result = {
        "n_train": len(train),
        "n_test": len(test),
        "shared_scaffolds": 0,
        "n_test_positive": int(y[test].sum()),
        "threshold": 0.5,
        "n_true_negative": int(((y[test] == 0) & (scores < 0.5)).sum()),
        "n_true_positive": int(((y[test] == 1) & (scores >= 0.5)).sum()),
        "roc_auc": float(roc_auc_score(y[test], scores)),
        "average_precision": float(average_precision_score(y[test], scores)),
        "balanced_accuracy": float(balanced_accuracy_score(y[test], scores >= 0.5)),
        "cleaning": [vars(s) for s in stages],
        "example": {"molecule_chembl_id": str(trial.molecule_chembl_id), **prediction},
        "limitations": "一次固定骨架留出；同一数据库历史快照，缺少独立前瞻验证。",
    }
    return card, membership, result
