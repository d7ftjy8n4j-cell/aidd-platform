"""Character-level SMILES language model, and the evaluation that keeps it honest.

A generator is the easiest place in a cheminformatics platform to accidentally
lie, because "it produced 500 molecules" sounds like a result. It is not. This
module therefore ships the model and its audit together:

* every headline number carries its denominator, and invalid strings are counted
  against validity rather than quietly dropped from the sample;
* novelty is defined as *exact canonical* novelty against the corpus, which is a
  weaker and more checkable claim than "new chemistry";
* scaffold novelty is reported separately, because a molecule can be a new string
  and still sit on a scaffold the corpus already exhausted;
* nothing here predicts activity. A generated structure has no measured potency,
  and no score in this module may be presented as one.

The corpus for the shipped route is the ChEMBL EGFR snapshot already in the
repository. Its pIC50 column is **not** used: this is a language model over
SMILES syntax, not a supervised activity model.
"""

from __future__ import annotations

import hashlib
import math
import random
from io import BytesIO

import numpy as np
import pandas as pd
from rdkit import Chem, DataStructs, rdBase
from rdkit.Chem import rdFingerprintGenerator
from rdkit.Chem.Scaffolds import MurckoScaffold

try:  # pragma: no cover - exercised by the availability test
    import torch
    from torch import nn

    TORCH_ERROR = None
except Exception as exc:  # pragma: no cover
    torch = None
    nn = None
    TORCH_ERROR = exc


SCHEMA = "ycg-generator-card/1"
WEIGHT_SCHEMA = "ycg-lstm-weights/1"
PAD, START, END = "<pad>", "<start>", "<end>"
SPECIALS = (PAD, START, END)


def available() -> dict:
    if TORCH_ERROR is None:
        return {
            "available": True,
            "torch": torch.__version__,
            "device": "cpu",
            "note": "CPU 单线程训练与采样；GPU 未参与。",
        }
    return {
        "available": False,
        "reason": f"PyTorch 不可用: {TORCH_ERROR}",
        "install": "conda install -c pytorch pytorch",
    }


def _require_torch() -> None:
    if TORCH_ERROR is not None:
        raise RuntimeError(f"PyTorch 不可用，无法运行生成模型。原始错误: {TORCH_ERROR}")


def _parse(smiles):
    """Parse one string without flooding stderr.

    Invalid SMILES are the *expected* input here — every sample is a guess until
    RDKit accepts it — so the per-string parse warnings would bury the real
    output. The count of failures is still reported, as validity.
    """
    with rdBase.BlockLogs():
        return Chem.MolFromSmiles(smiles) if isinstance(smiles, str) else None


# ------------------------------------------------------------------ tokenising


def build_vocab(corpus: list[str]) -> list[str]:
    """Special tokens first, then every character the corpus actually uses."""
    seen = sorted({ch for smiles in corpus for ch in smiles})
    if not seen:
        raise ValueError("语料为空，无法构建词表")
    return [*SPECIALS, *seen]


def encode(smiles: str, tokens: list[str], max_len: int) -> list[int]:
    """``<start> … <end>`` as indices; raises when the sequence cannot fit."""
    index = {token: i for i, token in enumerate(tokens)}
    unknown = sorted({ch for ch in smiles if ch not in index})
    if unknown:
        raise ValueError(f"字符不在词表中: {unknown[:5]}")
    if len(smiles) + 2 > max_len:
        raise ValueError(f"序列超出 max_len={max_len}")
    return [index[START], *(index[ch] for ch in smiles), index[END]]


def decode(ids, tokens: list[str]) -> str:
    """Stop at ``<end>``; drop padding and the start marker."""
    out = []
    for i in ids:
        token = tokens[int(i)]
        if token == END:
            break
        if token in (PAD, START):
            continue
        out.append(token)
    return "".join(out)


def prepare(corpus: list[str], *, max_len: int = 120) -> dict:
    """Filter the corpus and build the vocabulary in one auditable step.

    Sequences longer than ``max_len`` are dropped, not truncated: a truncated
    SMILES is a different molecule that may not even parse, and silently
    generating from it would poison both training and the reported rates.
    """
    usable = [s for s in corpus if isinstance(s, str) and s]
    kept = [s for s in usable if len(s) + 2 <= max_len]
    dropped = len(usable) - len(kept)
    if len(kept) < 10:
        raise ValueError(f"可用序列过少（{len(kept)}），无法训练")
    tokens = build_vocab(kept)
    return {
        "sequences": kept,
        "tokens": tokens,
        "max_len": max_len,
        "n_input": len(usable),
        "n_used": len(kept),
        "n_dropped_too_long": dropped,
        "corpus_sha256": hashlib.sha256(
            "\n".join(kept).encode()
        ).hexdigest(),
    }


# ----------------------------------------------------------------------- model


if nn is not None:  # pragma: no cover - class body needs a live torch

    class SMILESLSTM(nn.Module):
        def __init__(self, vocab_size, *, emb=64, hidden=128, layers=2, dropout=0.1):
            super().__init__()
            self.embed = nn.Embedding(vocab_size, emb, padding_idx=0)
            self.lstm = nn.LSTM(
                emb,
                hidden,
                num_layers=layers,
                batch_first=True,
                dropout=dropout if layers > 1 else 0.0,
            )
            self.head = nn.Linear(hidden, vocab_size)

        def forward(self, x, state=None):
            embedded = self.embed(x)
            out, state = self.lstm(embedded, state)
            return self.head(out), state

else:  # pragma: no cover
    SMILESLSTM = None


def build_model(vocab_size: int, *, emb=64, hidden=128, layers=2, dropout=0.1):
    _require_torch()
    return SMILESLSTM(
        vocab_size, emb=emb, hidden=hidden, layers=layers, dropout=dropout
    )


# ------------------------------------------------------------------- transport


def export_weights(model) -> dict:
    """Plain numbers, same policy as the GNN: no pickle in an archive."""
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


def import_weights(weights: dict, *, vocab_size: int, emb=64, hidden=128, layers=2,
                   dropout=0.1):
    _require_torch()
    if weights.get("schema") != WEIGHT_SCHEMA:
        raise ValueError(f"权重 schema 不符: {weights.get('schema')!r}")
    model = build_model(
        vocab_size, emb=emb, hidden=hidden, layers=layers, dropout=dropout
    )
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


def _seed_everything(seed: int, threads: int = 1) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(max(1, int(threads)))


def train_lstm(
    prepared: dict,
    *,
    seed: int = 42,
    epochs: int = 12,
    batch_size: int = 128,
    learning_rate: float = 2e-3,
    emb: int = 64,
    hidden: int = 128,
    layers: int = 2,
    dropout: float = 0.1,
    threads: int = 1,
) -> tuple[object, dict]:
    """Teacher-forced next-character training on the cleaned corpus."""
    _require_torch()
    _seed_everything(seed, threads)

    tokens, max_len = prepared["tokens"], prepared["max_len"]
    index = {token: i for i, token in enumerate(tokens)}
    sequences = [encode(s, tokens, max_len) for s in prepared["sequences"]]

    padded = np.zeros((len(sequences), max_len), dtype=np.int64)
    lengths = np.zeros(len(sequences), dtype=np.int64)
    for row, seq in enumerate(sequences):
        padded[row, : len(seq)] = seq
        lengths[row] = len(seq)

    x = torch.from_numpy(padded[:, :-1])
    y = torch.from_numpy(padded[:, 1:])
    mask = torch.arange(x.shape[1]).unsqueeze(0) < torch.from_numpy(lengths - 1).unsqueeze(1)

    model = build_model(len(tokens), emb=emb, hidden=hidden, layers=layers, dropout=dropout)
    optimiser = torch.optim.Adam(model.parameters(), lr=learning_rate)
    loss_fn = nn.CrossEntropyLoss(ignore_index=0)

    # Bucket by length so a batch does not pad every short molecule up to the
    # longest one in a random draw. Batch *order* is still shuffled each epoch,
    # which keeps the gradient sequence from being fixed while removing most of
    # the wasted timesteps.
    order = np.argsort(lengths, kind="stable")
    buckets = [
        torch.from_numpy(order[i : i + batch_size])
        for i in range(0, len(order), batch_size)
    ]

    generator = torch.Generator().manual_seed(seed)
    history = []
    for epoch in range(1, epochs + 1):
        model.train()
        sequence = torch.randperm(len(buckets), generator=generator).tolist()
        total, seen = 0.0, 0
        for slot in sequence:
            batch = buckets[slot]
            logits, _ = model(x[batch])
            flat_logits = logits.reshape(-1, logits.shape[-1])
            flat_target = y[batch].reshape(-1)
            flat_mask = mask[batch].reshape(-1)
            loss = loss_fn(flat_logits[flat_mask], flat_target[flat_mask])
            optimiser.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            optimiser.step()
            total += float(loss) * int(flat_mask.sum())
            seen += int(flat_mask.sum())
        history.append({"epoch": epoch, "train_loss": total / max(seen, 1)})
    model.eval()
    meta = {
        "epochs": epochs,
        "batch_size": batch_size,
        "learning_rate": learning_rate,
        "emb": emb,
        "hidden": hidden,
        "layers": layers,
        "dropout": dropout,
        "seed": seed,
        "torch_threads": max(1, int(threads)),
        "n_sequences": len(sequences),
        "vocab_size": len(tokens),
        "final_train_loss": history[-1]["train_loss"],
        "history": history,
        "timing": "不记录墙钟耗时（不可复现）；任务时长见任务运行时日志",
    }
    return model, meta


# -------------------------------------------------------------------- sampling


def sample(
    model,
    tokens: list[str],
    n: int,
    *,
    seed: int = 42,
    temperature: float = 1.0,
    max_len: int = 120,
    batch_size: int = 256,
) -> list[str]:
    """Draw ``n`` strings. Same seed and weights reproduce the same strings."""
    _require_torch()
    if n <= 0:
        raise ValueError("n 必须为正")
    if temperature <= 0:
        raise ValueError("temperature 必须为正")
    index = {token: i for i, token in enumerate(tokens)}
    start, end = index[START], index[END]
    generator = torch.Generator().manual_seed(seed)

    model.eval()
    out: list[str] = []
    with torch.no_grad():
        for offset in range(0, n, batch_size):
            size = min(batch_size, n - offset)
            current = torch.full((size, 1), start, dtype=torch.long)
            state = None
            collected: list[list[int]] = [[] for _ in range(size)]
            finished = [False] * size
            for _ in range(max_len):
                logits, state = model(current, state)
                probs = torch.softmax(logits[:, -1, :] / temperature, dim=-1)
                nxt = torch.multinomial(probs, 1, generator=generator)
                for row in range(size):
                    token_id = int(nxt[row, 0])
                    if finished[row]:
                        continue
                    if token_id == end:
                        finished[row] = True
                        continue
                    collected[row].append(token_id)
                if all(finished):
                    break
                current = nxt
            out.extend(decode(ids, tokens) for ids in collected)
    return out


# ----------------------------------------------------------------- evaluation


def _murcko(smiles: str) -> str | None:
    mol = _parse(smiles)
    if mol is None:
        return None
    return MurckoScaffold.MurckoScaffoldSmiles(mol=mol, includeChirality=False) or "<acyclic>"


def evaluate(
    sampled: list[str],
    corpus: list[str],
    *,
    max_pairs: int = 2000,
    seed: int = 7,
) -> dict:
    """Rates with explicit denominators, and invalid strings kept in the sample.

    ``validity`` divides by everything sampled. ``uniqueness`` and ``novelty``
    divide by what parsed and by what was unique respectively, because asking
    "how many of the invalid strings were duplicates" is not a question.
    """
    if not sampled:
        raise ValueError("没有可评估的采样结果")
    n_sampled = len(sampled)

    parsed = []
    for smiles in sampled:
        mol = _parse(smiles) if smiles else None
        parsed.append((smiles, mol))
    valid = [(s, m) for s, m in parsed if m is not None]
    canonical = [Chem.MolToSmiles(m) for _, m in valid]
    unique = sorted(set(canonical))

    corpus_canonical = set()
    corpus_scaffolds = set()
    for smiles in corpus:
        mol = _parse(smiles)
        if mol is None:
            continue
        corpus_canonical.add(Chem.MolToSmiles(mol))
        scaffold = MurckoScaffold.MurckoScaffoldSmiles(
            mol=mol, includeChirality=False
        ) or "<acyclic>"
        corpus_scaffolds.add(scaffold)

    novel = [c for c in unique if c not in corpus_canonical]
    scaffolds_generated = {_murcko(c) for c in unique}
    scaffolds_generated.discard(None)
    scaffold_novel = sorted(scaffolds_generated - corpus_scaffolds)

    diversity, pairs = _internal_diversity(unique, max_pairs=max_pairs, seed=seed)

    return {
        "n_sampled": n_sampled,
        "n_parsed": len(valid),
        "n_unique": len(unique),
        "n_novel": len(novel),
        "n_scaffolds_generated": len(scaffolds_generated),
        "n_scaffold_novel": len(scaffold_novel),
        "n_corpus_canonical": len(corpus_canonical),
        "n_corpus_scaffolds": len(corpus_scaffolds),
        "validity": len(valid) / n_sampled,
        "uniqueness": len(unique) / len(valid) if valid else 0.0,
        "novelty": len(novel) / len(unique) if unique else 0.0,
        "scaffold_novelty": (
            len(scaffold_novel) / len(scaffolds_generated) if scaffolds_generated else 0.0
        ),
        "internal_diversity": diversity,
        "diversity_pairs": pairs,
        "denominators": {
            "validity": n_sampled,
            "uniqueness": len(valid),
            "novelty": len(unique),
            "scaffold_novelty": len(scaffolds_generated),
        },
        "definitions": {
            "validity": "可被 RDKit 解析的条数 / 全部采样条数（非法结构计入分母，不剔除）",
            "uniqueness": "规范化后互不相同的条数 / 可解析条数",
            "novelty": "规范化后不在语料中的条数 / 去重后条数（精确串匹配，不是新化学）",
            "scaffold_novelty": "生成的 Murcko 骨架中不在语料骨架里的比例",
            "internal_diversity": "去重分子两两 1 - Tanimoto 的均值（Morgan r=2/2048）",
        },
        "note": (
            "这些比例描述的是字符串层面的生成行为，不是可合成性、不是活性、"
            "也不是新化学实体的证据。"
        ),
    }


def _internal_diversity(unique: list[str], *, max_pairs: int, seed: int) -> tuple[float, int]:
    """Mean pairwise Tanimoto distance over a deterministic pair subset."""
    if len(unique) < 2:
        return 0.0, 0
    generator = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
    fingerprints = []
    for smiles in unique:
        mol = _parse(smiles)
        if mol is not None:
            fingerprints.append(generator.GetFingerprint(mol))
    if len(fingerprints) < 2:
        return 0.0, 0
    rng = random.Random(seed)
    total_pairs = len(fingerprints) * (len(fingerprints) - 1) // 2
    distances: list[float] = []
    if total_pairs <= max_pairs:
        for i in range(len(fingerprints)):
            for j in range(i + 1, len(fingerprints)):
                distances.append(
                    1.0 - DataStructs.TanimotoSimilarity(fingerprints[i], fingerprints[j])
                )
    else:
        seen = set()
        while len(distances) < max_pairs:
            i = rng.randrange(len(fingerprints))
            j = rng.randrange(len(fingerprints))
            if i == j:
                continue
            key = (min(i, j), max(i, j))
            if key in seen:
                continue
            seen.add(key)
            distances.append(
                1.0 - DataStructs.TanimotoSimilarity(fingerprints[i], fingerprints[j])
            )
    return float(np.mean(distances)), len(distances)


# --------------------------------------------------------------------- corpus


def load_corpus(raw: bytes, *, column: str = "SMILES") -> list[str]:
    """Read a SMILES column. The activity column is deliberately ignored."""
    frame = pd.read_csv(BytesIO(raw))
    if column not in frame.columns:
        raise ValueError(f"语料缺少 {column} 列：{list(frame.columns)[:5]}")
    return [s for s in frame[column].astype(str).tolist() if isinstance(s, str) and s]


def build_card(
    prepared: dict,
    meta: dict,
    metrics: dict,
    weights: dict,
    *,
    source_sha256: str,
    temperature: float,
    sample_seed: int,
) -> dict:
    """The generator's own card. A classifier card would not describe it."""
    return {
        "schema": SCHEMA,
        "kind": "smiles-language-model",
        "source_sha256": source_sha256,
        "corpus": {
            "n_input": prepared["n_input"],
            "n_used": prepared["n_used"],
            "n_dropped_too_long": prepared["n_dropped_too_long"],
            "max_len": prepared["max_len"],
            "canonical_sha256": prepared["corpus_sha256"],
            "note": "只使用 SMILES 列；语料的 pIC50 列未参与训练，这不是活性模型。",
        },
        "tokenisation": {
            "scheme": "字符级",
            "specials": list(SPECIALS),
            "vocab_size": len(prepared["tokens"]),
            "tokens": prepared["tokens"],
            "note": "序列超长直接剔除，不截断：截断后的串往往是另一个（甚至无法解析的）分子。",
        },
        "architecture": {
            "type": "LSTM",
            "emb": meta["emb"],
            "hidden": meta["hidden"],
            "layers": meta["layers"],
            "dropout": meta["dropout"],
            "parameters": sum(
                int(np.prod(item["shape"])) for item in weights["parameters"]
            ),
        },
        "training": meta,
        "sampling": {
            "temperature": temperature,
            "seed": sample_seed,
            "n_requested": metrics["n_sampled"],
        },
        "metrics": metrics,
        "weights": weights,
        "limitations": [
            "语料是单一靶点历史快照，生成分布受它限制；语料外的骨架基本靠运气。",
            "字符串合法不等于可合成、稳定或安全。",
            "生成结果没有任何活性信息；本卡不提供活性分数，也不得被当作活性预测。",
            "未做性质分布偏移检验（与语料的理化性质对比）。",
            "权重为纯数字，跨 torch 版本重放可能出现浮点级差异。",
        ],
    }
