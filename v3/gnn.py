"""Target-bound graph neural network, trained on the same split as the forest.

Why this module exists next to :mod:`v3.model`
---------------------------------------------
``v3.model`` trains a random forest and exports its trees as plain lists, so a
reviewer can replay every decision without a framework. This module does the
same job for a graph neural network, under three deliberate constraints:

* the held-out set comes from the **same procedure** as the forest — non-chiral
  Murcko scaffolds plus ``GroupShuffleSplit(random_state=42)`` — so the two
  models can be compared without re-splitting the data and without pretending
  either of them saw a prospective cohort;
* the weights leave the process as plain numbers, not a pickle, so an archive
  can be opened and scored without executing anything and without a matching
  Python environment;
* nothing here reports a number the run did not produce. If PyTorch is absent,
  or the labels collapse to one class, or a scaffold group would straddle the
  split, the call fails and says why.

The legacy teaching implementation in ``utils/teach_lab.py`` is *not* reused.
It splits randomly at 8:2, which puts the same Murcko scaffold in train and test;
that is the leakage P0-A forbids, and no amount of naming makes it a held-out
estimate. Its atom features are also raw atomic number and mass as continuous
inputs, which is a magnitude problem rather than a chemistry one.
"""

from __future__ import annotations

import hashlib
import math
import random
import time
from io import BytesIO

import numpy as np
import pandas as pd
from rdkit import Chem, DataStructs
from rdkit.Chem import rdFingerprintGenerator
from rdkit.Chem.Scaffolds import MurckoScaffold
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    roc_auc_score,
)
from sklearn.model_selection import GroupShuffleSplit

from utils.teach_lab import DESCRIPTOR_NAMES, clean_activity_data, compute_descriptors

try:  # pragma: no cover - exercised by the availability test
    import torch
    from torch import nn
    from torch_geometric.data import Data
    from torch_geometric.loader import DataLoader
    from torch_geometric.nn import GINEConv, global_max_pool, global_mean_pool

    TORCH_ERROR = None
except Exception as exc:  # pragma: no cover - depends on the environment
    torch = None
    nn = None
    Data = None
    DataLoader = None
    GINEConv = None
    global_max_pool = global_mean_pool = None
    TORCH_ERROR = exc


SCHEMA = "ycg-gnn-card/1"
FEATURE_SCHEMA = "ycg-gnn-features/1"
WEIGHT_SCHEMA = "ycg-gnn-weights/1"

#: Element vocabulary. Anything outside lands in the trailing "other" slot, so a
#: boron or a metal never shifts the meaning of the carbon slot.
ELEMENT_VOCAB = ("C", "N", "O", "S", "F", "Cl", "Br", "I", "P", "Si")
DEGREE_VOCAB = (0, 1, 2, 3, 4, 5)
CHARGE_VOCAB = (-2, -1, 0, 1, 2)
HCOUNT_VOCAB = (0, 1, 2, 3, 4)
BOND_VOCAB = (
    Chem.BondType.SINGLE,
    Chem.BondType.DOUBLE,
    Chem.BondType.TRIPLE,
    Chem.BondType.AROMATIC,
)

ATOM_DIM = (
    len(ELEMENT_VOCAB)
    + 1
    + len(DEGREE_VOCAB)
    + 1
    + len(CHARGE_VOCAB)
    + 1
    + 5
    + 1  # hybridisation: SP, SP2, SP3, SP3D, SP3D2 + other
    + len(HCOUNT_VOCAB)
    + 1
    + 2  # aromatic, in ring
)
BOND_DIM = len(BOND_VOCAB) + 1 + 2  # type + other, conjugated, in ring

ATOM_FEATURE_NAMES = (
    [f"element={e}" for e in ELEMENT_VOCAB]
    + ["element=other"]
    + [f"degree={d}" for d in DEGREE_VOCAB]
    + ["degree=other"]
    + [f"charge={c:+d}" for c in CHARGE_VOCAB]
    + ["charge=other"]
    + ["hybrid=SP", "hybrid=SP2", "hybrid=SP3", "hybrid=SP3D", "hybrid=SP3D2",
       "hybrid=other"]
    + [f"nH={h}" for h in HCOUNT_VOCAB]
    + ["nH=other"]
    + ["aromatic", "in_ring"]
)

BOND_FEATURE_NAMES = (
    ["bond=single", "bond=double", "bond=triple", "bond=aromatic", "bond=other",
     "conjugated", "in_ring"]
)

assert len(ATOM_FEATURE_NAMES) == ATOM_DIM
assert len(BOND_FEATURE_NAMES) == BOND_DIM


def available() -> dict:
    """Whether the GNN path can run here, and what to install if it cannot."""
    if TORCH_ERROR is None:
        return {
            "available": True,
            "torch": torch.__version__,
            "torch_geometric": _pyg_version(),
            "device": "cpu",
            "note": "本环境 torch 为 CPU 构建；GPU 未参与训练。",
        }
    return {
        "available": False,
        "reason": f"PyTorch / PyTorch Geometric 不可用: {TORCH_ERROR}",
        "install": "conda install -c pytorch pytorch && pip install torch_geometric",
    }


def _pyg_version() -> str:
    try:
        import torch_geometric

        return torch_geometric.__version__
    except Exception:  # pragma: no cover
        return "unknown"


def _require_torch() -> None:
    if TORCH_ERROR is not None:
        raise RuntimeError(
            "PyTorch / PyTorch Geometric 不可用，无法运行 GNN 流程。"
            f"原始错误: {TORCH_ERROR}"
        )


# ----------------------------------------------------------------- featurising


def _onehot(value, vocab) -> list[float]:
    slot = [0.0] * (len(vocab) + 1)
    try:
        slot[list(vocab).index(value)] = 1.0
    except ValueError:
        slot[-1] = 1.0
    return slot


def atom_features(mol: Chem.Mol) -> np.ndarray:
    """(n_atoms, ATOM_DIM) float32. Pure RDKit; no torch needed."""
    rows = []
    for atom in mol.GetAtoms():
        hybrid = atom.GetHybridization()
        row = (
            _onehot(atom.GetSymbol(), ELEMENT_VOCAB)
            + _onehot(atom.GetDegree(), DEGREE_VOCAB)
            + _onehot(atom.GetFormalCharge(), CHARGE_VOCAB)
            + _onehot(hybrid, (Chem.HybridizationType.SP,
                               Chem.HybridizationType.SP2,
                               Chem.HybridizationType.SP3,
                               Chem.HybridizationType.SP3D,
                               Chem.HybridizationType.SP3D2))
            + _onehot(atom.GetTotalNumHs(), HCOUNT_VOCAB)
            + [1.0 if atom.GetIsAromatic() else 0.0,
               1.0 if atom.IsInRing() else 0.0]
        )
        rows.append(row)
    return np.asarray(rows, dtype=np.float32)


def bond_features(bond: Chem.Bond) -> list[float]:
    return (
        _onehot(bond.GetBondType(), BOND_VOCAB)
        + [1.0 if bond.GetIsConjugated() else 0.0,
           1.0 if bond.IsInRing() else 0.0]
    )


def featurize(smiles: str) -> dict:
    """Featurise one molecule into arrays only — deterministic, no torch.

    Bonds are emitted in both directions. A single-atom molecule (``[Na+]``,
    ``[Cl-]``) would otherwise carry an empty ``edge_index``; the self-loop keeps
    the convolution well defined instead of silently producing a graph the model
    cannot read.
    """
    mol = Chem.MolFromSmiles(smiles) if isinstance(smiles, str) else None
    if mol is None:
        raise ValueError(f"无效的 SMILES: {smiles!r}")
    x = atom_features(mol)
    if x.shape[0] == 0 or x.shape[1] != ATOM_DIM:
        raise ValueError(f"分子无原子或特征维度异常: {smiles!r}")

    src, dst, attrs = [], [], []
    for bond in mol.GetBonds():
        i, j = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
        feat = bond_features(bond)
        src.extend((i, j))
        dst.extend((j, i))
        attrs.extend((feat, feat))
    if not src:
        src, dst, attrs = [0], [0], [[0.0] * BOND_DIM]

    return {
        "x": x,
        "edge_index": np.asarray([src, dst], dtype=np.int64),
        "edge_attr": np.asarray(attrs, dtype=np.float32),
        "n_atoms": int(x.shape[0]),
        "n_bonds": int(len(src) // 2),
    }


def to_data(graph: dict, label: int | None = None):
    """Wrap a :func:`featurize` result into a PyG ``Data`` object."""
    _require_torch()
    data = Data(
        x=torch.from_numpy(graph["x"]),
        edge_index=torch.from_numpy(graph["edge_index"]),
        edge_attr=torch.from_numpy(graph["edge_attr"]),
    )
    if label is not None:
        data.y = torch.tensor([float(label)], dtype=torch.float32)
    return data


# ---------------------------------------------------------------------- splits


def scaffolds(clean: pd.DataFrame) -> list[str]:
    """Non-chiral Murcko scaffolds, with acyclic molecules kept as one group."""
    return [
        MurckoScaffold.MurckoScaffoldSmiles(smiles=s, includeChirality=False)
        or "<acyclic>"
        for s in clean.smiles
    ]


def scaffold_split(clean: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """The forest's split, reproduced exactly.

    ``v3.model.benchmark`` calls ``GroupShuffleSplit(n_splits=1, test_size=0.2,
    random_state=42).split(x, y, groups)`` with ``x`` carrying only the row count.
    Passing a differently shaped ``x`` cannot change the draw, because
    ``GroupShuffleSplit`` consumes ``groups`` alone. That is what makes the two
    models' held-out sets identical rather than merely similar.
    """
    groups = scaffolds(clean)
    y = clean.label.to_numpy()
    probe = np.zeros((len(clean), 1))
    train, test = next(
        GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42).split(
            probe, y, groups
        )
    )
    held_out = set(np.asarray(groups, dtype=object)[test])
    overlap = held_out & set(np.asarray(groups, dtype=object)[train])
    if overlap:
        raise ValueError(f"骨架跨训练/留出两侧: {sorted(overlap)[:3]}")
    if min(len(set(y[train])), len(set(y[test]))) < 2:
        raise ValueError("骨架留出后类别支持不足")
    return train, test, groups


def split_signature(clean: pd.DataFrame, test: np.ndarray) -> str:
    """Stable digest of the held-out molecule set, for cross-archive comparison."""
    ids = sorted(str(v) for v in clean.iloc[test].molecule_chembl_id)
    return hashlib.sha256("\n".join(ids).encode()).hexdigest()


def _validation_split(groups: list[str], train: np.ndarray, seed: int = 7):
    """Carve validation out of the training scaffolds only.

    Validation molecules must not share a scaffold with training molecules
    either; otherwise early stopping is tuned on memorised chemistry, and the
    best epoch becomes an artefact of leakage rather than of generalisation.
    """
    idx = np.arange(len(train))
    local_groups = [groups[i] for i in train]
    sub_train, sub_val = next(
        GroupShuffleSplit(n_splits=1, test_size=0.15, random_state=seed).split(
            np.zeros((len(idx), 1)), None, local_groups
        )
    )
    return train[sub_train], train[sub_val]


# ----------------------------------------------------------------------- model


if nn is not None:  # pragma: no cover - class body needs a live torch

    class GIN(nn.Module):
        """GINE with residual connections, batch norm, mean+max pooling."""

        def __init__(
            self,
            node_dim: int = ATOM_DIM,
            edge_dim: int = BOND_DIM,
            hidden: int = 64,
            layers: int = 3,
            dropout: float = 0.1,
        ):
            super().__init__()
            self.atom_encoder = nn.Linear(node_dim, hidden)
            self.convs = nn.ModuleList()
            self.norms = nn.ModuleList()
            for _ in range(layers):
                mlp = nn.Sequential(
                    nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, hidden)
                )
                self.convs.append(GINEConv(mlp, edge_dim=edge_dim))
                self.norms.append(nn.BatchNorm1d(hidden))
            self.dropout = dropout
            self.head = nn.Sequential(
                nn.Linear(hidden * 2, hidden), nn.ReLU(), nn.Linear(hidden, 1)
            )

        def forward(self, data):
            h = self.atom_encoder(data.x)
            for conv, norm in zip(self.convs, self.norms):
                h = h + conv(h, data.edge_index, data.edge_attr)
                h = norm(h)
                h = nn.functional.relu(h)
                h = nn.functional.dropout(h, p=self.dropout, training=self.training)
            pooled = torch.cat(
                [global_mean_pool(h, data.batch), global_max_pool(h, data.batch)], dim=1
            )
            return self.head(pooled).view(-1)

else:  # pragma: no cover
    GIN = None


def build_model(*, hidden: int = 64, layers: int = 3, dropout: float = 0.1):
    _require_torch()
    return GIN(node_dim=ATOM_DIM, edge_dim=BOND_DIM, hidden=hidden,
               layers=layers, dropout=dropout)


# ------------------------------------------------------------------- transport


def export_weights(model) -> dict:
    """Plain numbers out of a trained model. No pickle, no binary blob.

    Float32 values are widened to Python floats for JSON; the widening is exact,
    so a round trip through ``json`` reproduces the parameter bit for bit.
    """
    params = []
    for name, tensor in model.state_dict().items():
        arr = tensor.detach().cpu().numpy()
        params.append(
            {
                "name": name,
                "dtype": str(arr.dtype),
                "shape": list(arr.shape),
                "values": [float(v) for v in arr.reshape(-1)],
            }
        )
    return {"schema": WEIGHT_SCHEMA, "parameters": params}


def import_weights(weights: dict, *, hidden: int, layers: int, dropout: float = 0.1):
    """Rebuild a model from :func:`export_weights` output."""
    _require_torch()
    if weights.get("schema") != WEIGHT_SCHEMA:
        raise ValueError(f"权重 schema 不符: {weights.get('schema')!r}")
    model = build_model(hidden=hidden, layers=layers, dropout=dropout)
    reference = model.state_dict()
    rebuilt = {}
    for item in weights["parameters"]:
        name = item["name"]
        if name not in reference:
            raise ValueError(f"权重含未知参数: {name}")
        tensor = torch.tensor(item["values"], dtype=torch.float32).reshape(item["shape"])
        rebuilt[name] = tensor.to(reference[name].dtype)
    missing = set(reference) - set(rebuilt)
    if missing:
        raise ValueError(f"权重缺少参数: {sorted(missing)[:3]}")
    model.load_state_dict(rebuilt, strict=True)
    model.eval()
    return model


# -------------------------------------------------------------------- training


def _seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(1)


def train(
    clean: pd.DataFrame,
    train_idx: np.ndarray,
    val_idx: np.ndarray,
    *,
    seed: int = 42,
    epochs: int = 60,
    patience: int = 12,
    batch_size: int = 64,
    learning_rate: float = 1e-3,
    weight_decay: float = 1e-4,
    hidden: int = 64,
    layers: int = 3,
    dropout: float = 0.1,
) -> tuple[object, dict]:
    """Fit on ``train_idx`` only; ``val_idx`` decides when to stop."""
    _require_torch()
    _seed_everything(seed)

    graphs = {}
    for i in np.concatenate([train_idx, val_idx]):
        graphs[int(i)] = to_data(featurize(clean.iloc[int(i)].smiles),
                                 label=int(clean.iloc[int(i)].label))

    train_set = [graphs[int(i)] for i in train_idx]
    val_set = [graphs[int(i)] for i in val_idx]
    train_loader = DataLoader(train_set, batch_size=batch_size, shuffle=True,
                              generator=torch.Generator().manual_seed(seed))
    val_loader = DataLoader(val_set, batch_size=batch_size, shuffle=False)

    y_train = clean.iloc[train_idx].label.to_numpy()
    positives = int(y_train.sum())
    negatives = int(len(y_train) - positives)
    if positives == 0 or negatives == 0:
        raise ValueError("训练集只有单一类别，无法训练")
    pos_weight = torch.tensor([negatives / positives], dtype=torch.float32)

    model = build_model(hidden=hidden, layers=layers, dropout=dropout)
    optimiser = torch.optim.Adam(model.parameters(), lr=learning_rate,
                                 weight_decay=weight_decay)
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=pos_weight)

    best_auc, best_epoch, best_state = -math.inf, -1, None
    history = []
    started = time.perf_counter()
    for epoch in range(1, epochs + 1):
        model.train()
        total, seen = 0.0, 0
        for batch in train_loader:
            optimiser.zero_grad()
            logits = model(batch)
            loss = loss_fn(logits, batch.y.view(-1))
            loss.backward()
            optimiser.step()
            total += float(loss) * batch.num_graphs
            seen += batch.num_graphs
        val_probs, val_labels = _score_loader(model, val_loader)
        val_auc = _safe_auc(val_labels, val_probs)
        history.append(
            {"epoch": epoch, "train_loss": total / max(seen, 1), "val_auc": val_auc}
        )
        if val_auc > best_auc + 1e-9:
            best_auc, best_epoch = val_auc, epoch
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        elif epoch - best_epoch >= patience:
            break
    elapsed = time.perf_counter() - started

    if best_state is None:
        raise ValueError("验证集未产生可用模型")
    model.load_state_dict(best_state)
    model.eval()
    meta = {
        "epochs_requested": epochs,
        "epochs_run": len(history),
        "best_epoch": best_epoch,
        "patience": patience,
        "batch_size": batch_size,
        "learning_rate": learning_rate,
        "weight_decay": weight_decay,
        "pos_weight": float(negatives / positives),
        "train_seconds": round(elapsed, 3),
        "history": history,
    }
    return model, meta


def _score_loader(model, loader) -> tuple[np.ndarray, np.ndarray]:
    """Probabilities (and labels when the graphs carry them)."""
    model.eval()
    probs, labels = [], []
    with torch.no_grad():
        for batch in loader:
            probs.extend(torch.sigmoid(model(batch)).view(-1).tolist())
            target = getattr(batch, "y", None)
            if target is not None:
                labels.extend(target.view(-1).tolist())
    return (
        np.asarray(probs, dtype=float),
        np.asarray(labels, dtype=int),
    )


def _safe_auc(labels: np.ndarray, probs: np.ndarray) -> float:
    if len(labels) == 0 or len(np.unique(labels)) < 2:
        return float("nan")
    return float(roc_auc_score(labels, probs))


def score_many(model, smiles: list[str]) -> np.ndarray:
    """Probability of class 1 for each SMILES, in input order."""
    _require_torch()
    graphs = [to_data(featurize(s)) for s in smiles]
    if not graphs:
        return np.asarray([], dtype=float)
    probs, _ = _score_loader(model, DataLoader(graphs, batch_size=64, shuffle=False))
    return probs


# ------------------------------------------------------------- applicability


def nearest_train_similarity(
    smiles: list[str], train_smiles: list[str], *, radius: int = 2, bits: int = 2048
) -> list[float]:
    """Max Tanimoto to the training set, per molecule.

    This is a proximity read-out, not a domain proof: a molecule can be close in
    Morgan space and still sit outside the chemistry the labels ever covered.
    """
    generator = rdFingerprintGenerator.GetMorganGenerator(radius=radius, fpSize=bits)
    train_fps = [generator.GetFingerprint(Chem.MolFromSmiles(s)) for s in train_smiles
                 if Chem.MolFromSmiles(s) is not None]
    if not train_fps:
        raise ValueError("训练集没有可用指纹")
    out = []
    for s in smiles:
        mol = Chem.MolFromSmiles(s)
        if mol is None:
            out.append(float("nan"))
            continue
        fp = generator.GetFingerprint(mol)
        out.append(float(max(DataStructs.BulkTanimotoSimilarity(fp, train_fps))))
    return out


# ------------------------------------------------------------------- benchmark


def benchmark(raw: bytes, *, epochs: int = 60, hidden: int = 64, layers: int = 3,
              seed: int = 42) -> tuple[dict, pd.DataFrame, dict]:
    """Train, evaluate, and package one target-bound GNN.

    Returns ``(card, membership, metrics)`` with the same metric names as
    :func:`v3.model.benchmark`, so the two can be put in one table.
    """
    _require_torch()
    frame = pd.read_csv(BytesIO(raw))
    if (
        set(frame.target_chembl_id) != {"CHEMBL203"}
        or set(frame.standard_units) != {"nM"}
        or set(frame.activity_type) != {"IC50"}
        or frame.molecule_chembl_id.isna().any()
    ):
        raise ValueError("训练集包含不兼容的靶点、终点、单位或缺失编号")
    values = frame.standard_value.to_numpy(float)
    if (
        not np.isfinite(values).all()
        or np.any(values <= 0)
        or not np.allclose(frame.pIC50, 9 - np.log10(values), rtol=0, atol=1e-8)
    ):
        raise ValueError("训练集活性换算不一致")

    clean, stages = clean_activity_data(frame, pic50_threshold=6)
    train_idx, test_idx, groups = scaffold_split(clean)
    sub_train, sub_val = _validation_split(groups, train_idx)

    model, meta = train(
        clean, sub_train, sub_val, seed=seed, epochs=epochs, hidden=hidden, layers=layers
    )
    probs = score_many(model, clean.iloc[test_idx].smiles.tolist())
    y_test = clean.iloc[test_idx].label.to_numpy()
    y_train = clean.iloc[train_idx].label.to_numpy()

    membership = clean[["molecule_chembl_id", "smiles", "label"]].copy()
    membership["scaffold"] = groups
    membership["split"] = "train"
    membership.loc[test_idx, "split"] = "test"
    membership["heldout_score"] = np.nan
    membership.loc[test_idx, "heldout_score"] = probs

    similarity = nearest_train_similarity(
        clean.iloc[test_idx].smiles.tolist(), clean.iloc[train_idx].smiles.tolist()
    )
    finite_similarity = [v for v in similarity if math.isfinite(v)]
    weights = export_weights(model)
    n_params = sum(int(np.prod(p["shape"])) for p in weights["parameters"])

    card = {
        "schema": SCHEMA,
        "target": "CHEMBL203",
        "uniprot": "P00533",
        "endpoint": "IC50_nM",
        "labels": "pIC50 >= 6 positive, <= 5 negative; intermediate excluded",
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "featurisation": {
            "schema": FEATURE_SCHEMA,
            "atom_dim": ATOM_DIM,
            "bond_dim": BOND_DIM,
            "atom_features": ATOM_FEATURE_NAMES,
            "bond_features": BOND_FEATURE_NAMES,
            "direction": "both directions per bond; self-loop for single-atom graphs",
        },
        "architecture": {
            "type": "GINE",
            "layers": layers,
            "hidden": hidden,
            "pooling": "mean+max",
            "dropout": 0.1,
            "residual": True,
            "parameters": n_params,
        },
        "framework": {
            "torch": torch.__version__,
            "torch_geometric": _pyg_version(),
            "device": "cpu",
        },
        "seed": seed,
        "torch_threads": 1,
        "split": {
            "method": (
                "GroupShuffleSplit over nonchiral Murcko scaffolds; acyclic group "
                "retained; identical procedure to v3.model.benchmark"
            ),
            "seed": 42,
            "n_train": int(len(train_idx)),
            "n_test": int(len(test_idx)),
            "signature": split_signature(clean, test_idx),
            "shared_scaffolds": 0,
        },
        "validation": {
            "method": "scaffold-disjoint carve-out of the training set only",
            "seed": 7,
            "n_train": int(len(sub_train)),
            "n_val": int(len(sub_val)),
        },
        "training_ranges": {
            name: [float(clean.iloc[train_idx][name].min()), float(clean.iloc[train_idx][name].max())]
            for name in DESCRIPTOR_NAMES
        },
        "training": {
            # Wall-clock seconds are deliberately not archived: they cannot be
            # reproduced, so putting them in the card would make every replay
            # diverge for a reason that says nothing about the model. Task
            # duration is recorded by the task runtime instead.
            **{k: v for k, v in meta.items() if k != "train_seconds"},
            "timing": "不记录墙钟耗时（不可复现）；任务时长见任务运行时日志",
        },
        "proximity": {
            "metric": "max Tanimoto (Morgan r=2, 2048 bits) to a training molecule",
            "test_p05": float(np.percentile(finite_similarity, 5)) if finite_similarity else None,
            "test_median": float(np.median(finite_similarity)) if finite_similarity else None,
            "min": float(min(finite_similarity)) if finite_similarity else None,
            "note": "邻近度读数，不是适用域证明；标签覆盖范围才是硬边界。",
        },
        "weights": weights,
        "cleaning": [vars(stage) for stage in stages],
        "limitations": [
            "一次固定骨架留出，来自同一 ChEMBL 历史快照，不是前瞻性验证。",
            "概率未校准；阈值 0.5 只是沿用与森林一致的报告口径。",
            "CPU 单线程训练，超参未做系统搜索。",
            "权重以纯数字保存，跨 torch 版本重放可能出现浮点级差异。",
        ],
    }

    metrics = {
        "n_train": int(len(train_idx)),
        "n_test": int(len(test_idx)),
        "n_test_positive": int(y_test.sum()),
        "n_train_positive": int(y_train.sum()),
        "shared_scaffolds": 0,
        "threshold": 0.5,
        "roc_auc": float(roc_auc_score(y_test, probs)),
        "average_precision": float(average_precision_score(y_test, probs)),
        "balanced_accuracy": float(balanced_accuracy_score(y_test, probs >= 0.5)),
        "n_true_positive": int(((y_test == 1) & (probs >= 0.5)).sum()),
        "n_true_negative": int(((y_test == 0) & (probs < 0.5)).sum()),
        "best_epoch": meta["best_epoch"],
        "epochs_run": meta["epochs_run"],
        "split_signature": card["split"]["signature"],
        "parameters": n_params,
        "cleaning": [vars(stage) for stage in stages],
        "limitations": card["limitations"],
    }
    return card, membership, metrics


def predict(card: dict, target: str, smiles: str) -> dict:
    """Score one molecule with the archived weights, without the training set."""
    if (
        target != "CHEMBL203"
        or card.get("target") != target
        or card.get("endpoint") != "IC50_nM"
        or card.get("featurisation", {}).get("atom_dim") != ATOM_DIM
    ):
        raise ValueError("模型靶点、终点或特征定义不匹配")
    architecture = card["architecture"]
    model = import_weights(
        card["weights"],
        hidden=int(architecture["hidden"]),
        layers=int(architecture["layers"]),
    )
    probability = float(score_many(model, [smiles])[0])
    descriptors = compute_descriptors(smiles)
    outside = []
    if descriptors:
        outside = [
            name
            for name, (lo, hi) in card["training_ranges"].items()
            if not lo <= descriptors[name] <= hi
        ]
    return {
        "p_class_1": probability,
        "outside_training_ranges": outside,
        "domain_note": (
            "描述符范围只用于外推提示；GNN 概率未校准，邻近度读数见模型卡。"
        ),
    }
