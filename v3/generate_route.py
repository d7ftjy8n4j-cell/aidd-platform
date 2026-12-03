"""The ``generate`` route: a corpus in, structures out, and no activity anywhere.

The route exists to answer one narrow question — *what does this language model
produce, and how much of it survives basic chemical sanity checks?* It does not
answer, and must never appear to answer, whether any generated molecule is
active. There is no potency column in the output, no model score, and the
report says so in the first paragraph.

Filtering is reported as a funnel with counts at every step, because "we kept 41
molecules" means nothing without "out of how many, and what was removed".
"""

import math

import pandas as pd
from rdkit import Chem, rdBase
from rdkit.Chem import Descriptors
from rdkit.Chem.Scaffolds import MurckoScaffold

from v3 import alerts
from v3 import generate as gen
from v3 import handoff as ho


SCHEMA = "ycg-generation-run/1"

DEFAULTS = {
    "epochs": 20,
    "threads": 8,
    "n_generate": 300,
    "temperature": 0.8,
    "max_len": 120,
    "seed": 42,
    "hidden": 128,
    "emb": 64,
    "layers": 2,
}
LIMITS = {
    "epochs": (1, 60),
    "threads": (1, 16),
    "n_generate": (1, 1000),
    "temperature": (0.3, 1.6),
    "max_len": (40, 160),
    "hidden": (32, 256),
    "emb": (16, 128),
    "layers": (1, 3),
}

#: Lipinski's rule of five, the same cut-offs the screening route uses.
RO5 = {"MW": 500.0, "HBD": 5, "HBA": 10, "LogP": 5.0}


def _clip(options: dict) -> dict:
    resolved = dict(DEFAULTS)
    for key, (low, high) in LIMITS.items():
        if key in (options or {}):
            try:
                value = float(options[key])
            except (TypeError, ValueError):
                raise ValueError(f"选项 {key} 必须是数值")
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"选项 {key} 必须在 [{low}, {high}] 内")
            resolved[key] = int(value) if isinstance(DEFAULTS[key], int) else value
    seed = (options or {}).get("seed", DEFAULTS["seed"])
    try:
        resolved["seed"] = int(seed)
    except (TypeError, ValueError):
        raise ValueError("选项 seed 必须是整数")
    return resolved


def _properties(mol):
    return {
        "MW": float(Descriptors.ExactMolWt(mol)),
        "HBD": int(Descriptors.NumHDonors(mol)),
        "HBA": int(Descriptors.NumHAcceptors(mol)),
        "LogP": float(Descriptors.MolLogP(mol)),
        "TPSA": float(Descriptors.TPSA(mol)),
        "RotB": int(Descriptors.NumRotatableBonds(mol)),
    }


def _passes_ro5(props: dict) -> bool:
    return (
        props["MW"] <= RO5["MW"]
        and props["HBD"] <= RO5["HBD"]
        and props["HBA"] <= RO5["HBA"]
        and props["LogP"] <= RO5["LogP"]
    )


def _parse(smiles):
    """Invalid samples are expected here; count them, do not log them."""
    with rdBase.BlockLogs():
        return Chem.MolFromSmiles(smiles) if isinstance(smiles, str) else None


def _scaffold(smiles: str) -> str:
    mol = _parse(smiles)
    if mol is None:
        return "<unparsable>"
    return (
        MurckoScaffold.MurckoScaffoldSmiles(mol=mol, includeChirality=False)
        or "<acyclic>"
    )


def analyse_structures(sampled, corpus) -> tuple[pd.DataFrame, dict]:
    """Annotate every sample, then count a funnel that loses nothing silently."""
    corpus_canonical = set()
    corpus_scaffolds = set()
    for smiles in corpus:
        mol = _parse(smiles)
        if mol is None:
            continue
        corpus_canonical.add(Chem.MolToSmiles(mol))
        corpus_scaffolds.add(_scaffold(Chem.MolToSmiles(mol)))

    rows = []
    for index, smiles in enumerate(sampled):
        mol = _parse(smiles) if smiles else None
        if mol is None:
            rows.append(
                {
                    "sample_index": index,
                    "smiles": smiles,
                    "canonical": None,
                    "parsed": False,
                    "MW": None,
                    "HBD": None,
                    "HBA": None,
                    "LogP": None,
                    "TPSA": None,
                    "RotB": None,
                    "lipinski_pass": None,
                    "alert_count": None,
                    "alerts_clean": None,
                    "novel_to_corpus": None,
                    "scaffold": None,
                    "scaffold_novel": None,
                    "passes_all": False,
                }
            )
            continue
        canonical = Chem.MolToSmiles(mol)
        props = _properties(mol)
        scan = alerts.scan(canonical)
        scaffold = _scaffold(canonical)
        novel = canonical not in corpus_canonical
        scaffold_novel = scaffold not in corpus_scaffolds
        lipinski = _passes_ro5(props)
        clean = bool(scan["clean"])
        rows.append(
            {
                "sample_index": index,
                "smiles": smiles,
                "canonical": canonical,
                "parsed": True,
                **props,
                "lipinski_pass": lipinski,
                "alert_count": scan["alert_count"],
                "alerts_clean": clean,
                "novel_to_corpus": novel,
                "scaffold": scaffold,
                "scaffold_novel": scaffold_novel,
                "passes_all": bool(lipinski and clean and novel),
            }
        )

    frame = pd.DataFrame(rows)
    parsed = frame[frame.parsed]

    def count_true(column) -> int:
        """Count ``True`` without letting ``None`` rows in — the unparsed ones."""
        return int(column.eq(True).sum())

    lipinski_ok = count_true(parsed.lipinski_pass)
    alerts_ok = count_true(parsed.alerts_clean)
    novel_ok = count_true(parsed.novel_to_corpus)
    funnel = {
        "sampled": int(len(frame)),
        "parsed": int(len(parsed)),
        "lipinski_pass": lipinski_ok,
        "alerts_clean": alerts_ok,
        "novel_to_corpus": novel_ok,
        "passes_all": int(frame.passes_all.sum()),
        "dropped": {
            "unparsable": int((~frame.parsed).sum()),
            "lipinski_fail": int(len(parsed)) - lipinski_ok,
            "has_structural_alert": int(len(parsed)) - alerts_ok,
            "duplicate_of_corpus": int(len(parsed)) - novel_ok,
        },
        "note": (
            "漏斗逐步计数，各步不是互斥条件；passes_all 才是同时满足三项的条数。"
            "结构警报命中是复核理由，不是活性或毒性结论。"
        ),
    }
    return frame, funnel


def analyze(state, options, progress, encoded, captures=None):
    from v3.science import CANDIDATES, CANDIDATES_SHA, digest

    if not gen.available()["available"]:
        raise ValueError(gen.available()["reason"])

    sources = state.setdefault("sources", {})
    if "corpus.csv" not in sources:
        raw = CANDIDATES.read_bytes()
        if digest(raw) != CANDIDATES_SHA:
            raise ValueError("生成语料摘要不符")
        sources["corpus.csv"] = (
            raw,
            {
                "sha256": digest(raw),
                "url": "git:aidd-platform@6ca5af35ab3ad45343455cffde02f8dffe637e75"
                "/data/raw/chembl_egfr_full_2026.csv",
                "method": "archived-file",
                "params": {},
                "retrieved_utc": "2026-11-07T00:00:00+00:00",
                "note": "只使用 SMILES 列；该文件的 pIC50 列不参与训练。",
            },
        )
    corpus_raw, corpus_meta = sources["corpus.csv"]

    resolved = _clip(options or {})
    progress(
        f"读取语料并构建字符级词表（{resolved['epochs']} 轮，"
        f"{resolved['threads']} 线程）"
    )
    corpus = gen.load_corpus(corpus_raw)
    prepared = gen.prepare(corpus, max_len=resolved["max_len"])

    progress("训练字符级 SMILES 语言模型")
    model, meta = gen.train_lstm(
        prepared,
        seed=resolved["seed"],
        epochs=resolved["epochs"],
        emb=resolved["emb"],
        hidden=resolved["hidden"],
        layers=resolved["layers"],
        threads=resolved["threads"],
    )

    progress(f"按温度 {resolved['temperature']} 采样 {resolved['n_generate']} 条")
    sampled = gen.sample(
        model,
        prepared["tokens"],
        resolved["n_generate"],
        seed=resolved["seed"],
        temperature=resolved["temperature"],
        max_len=resolved["max_len"],
    )

    progress("评估有效 / 唯一 / 新颖 / 骨架新颖 / 内部多样性")
    metrics = gen.evaluate(sampled, corpus)

    progress("逐条过滤：可解析、Lipinski、结构警报、与语料不重复")
    frame, funnel = analyse_structures(sampled, corpus)

    weights = gen.export_weights(model)
    card = gen.build_card(
        prepared,
        meta,
        metrics,
        weights,
        source_sha256=digest(corpus_raw),
        temperature=resolved["temperature"],
        sample_seed=resolved["seed"],
    )

    output = {
        "model.json": encoded(card),
        "tables/generated.csv": frame.to_csv(index=False, lineterminator="\n").encode(),
        "tables/generated_candidates.csv": frame[frame.passes_all][
            [
                "canonical",
                "MW",
                "HBD",
                "HBA",
                "LogP",
                "TPSA",
                "RotB",
                "alert_count",
                "scaffold",
                "scaffold_novel",
            ]
        ]
        .to_csv(index=False, lineterminator="\n")
        .encode(),
    }
    model_id = digest(output["model.json"])

    summary = {
        "route": "generate",
        "schema": SCHEMA,
        "model_id": model_id,
        "corpus": {
            "url": corpus_meta.get("url"),
            "sha256": digest(corpus_raw),
            "n_sequences": prepared["n_used"],
            "n_input": prepared["n_input"],
            "n_dropped_too_long": prepared["n_dropped_too_long"],
            "vocab_size": len(prepared["tokens"]),
            "note": "只用 SMILES 列；pIC50 未参与训练。",
        },
        "settings": resolved,
        "training": {
            "epochs": meta["epochs"],
            "final_train_loss": meta["final_train_loss"],
            "parameters": card["architecture"]["parameters"],
            "torch": gen.torch.__version__ if gen.torch else None,
        },
        "metrics": metrics,
        "funnel": funnel,
        "no_activity_prediction": True,
        "note": (
            "本路线不是活性预测：输出是结构，没有任何活性、毒性或成药性结论。"
            "Lipinski 与结构警报只是初筛阈值与复核提示。"
        ),
    }
    output["summary.json"] = encoded(summary)

    kept = funnel["passes_all"]
    output["report.md"] = (
        f"# 分子生成 · 待作者审核\n\n"
        f"**这不是活性预测。** 本路线只报告一个 SMILES 语言模型产出了什么，"
        f"以及其中多少条通过化学基本检查；生成结构没有任何实测或预测效价。\n\n"
        f"## 语料与模型\n\n"
        f"语料 `chembl_egfr_full_2026.csv` 的 SMILES 列共 {prepared['n_input']} 条，"
        f"保留 {prepared['n_used']} 条（超长剔除 {prepared['n_dropped_too_long']} 条，"
        f"不截断）；字符级词表 {len(prepared['tokens'])} 个符号。"
        f"LSTM 训练 {meta['epochs']} 轮，训练损失从 "
        f"{meta['history'][0]['train_loss']:.3f} 降到 {meta['final_train_loss']:.3f}。"
        f"**语料的 pIC50 列未参与训练**——这是语言模型，不是活性模型。\n\n"
        f"## 采样与字符串层面\n\n"
        f"温度 {resolved['temperature']}，种子 {resolved['seed']}，采样 "
        f"{metrics['n_sampled']} 条：\n\n"
        f"- 有效（RDKit 可解析）{metrics['validity']:.1%}"
        f"（{metrics['n_parsed']}/{metrics['n_sampled']}，非法结构计入分母）\n"
        f"- 唯一 {metrics['uniqueness']:.1%}（{metrics['n_unique']}/{metrics['n_parsed']}）\n"
        f"- 相对语料新颖 {metrics['novelty']:.1%}"
        f"（{metrics['n_novel']}/{metrics['n_unique']}，规范化精确匹配）\n"
        f"- 骨架新颖 {metrics['scaffold_novelty']:.1%}"
        f"（{metrics['n_scaffold_novel']}/{metrics['n_scaffolds_generated']}）\n"
        f"- 内部多样性 {metrics['internal_diversity']:.3f}"
        f"（{metrics['diversity_pairs']} 对分子，平均 1 − Tanimoto）\n\n"
        f"## 过滤漏斗\n\n"
        f"可解析 {funnel['parsed']} → Lipinski 通过 {funnel['lipinski_pass']} → "
        f"无结构警报 {funnel['alerts_clean']} → 与语料不重复 {funnel['novel_to_corpus']} → "
        f"**同时满足 {kept} 条**。各步不是互斥条件。\n\n"
        f"## 口径\n\n"
        f"- 结构警报（PAINS/Brenk）命中是**复核理由**，不是毒性或活性结论，也不自动归为错误。\n"
        f"- Lipinski 是粗筛阈值，通过它不等于成药。\n"
        f"- 字符串合法不等于可合成、稳定或安全。\n"
        f"- 低有效性首先说明模型容量与训练量不足，而不是语料「难」。\n"
    ).encode()

    propositions = [
        ho.proposition(
            "H1",
            f"本次生成的结构中，有 {kept} 条同时通过可解析、Lipinski 与结构警报三项检查，"
            "可作为合成可行性评估的起点。",
            "若这些结构经合成路线评估后绝大多数被判定不可合成，则本命题被否定。",
            "tables/generated_candidates.csv",
            levels=["ml_prediction"],
        ),
        ho.proposition(
            "H2",
            f"生成分布在语料化学空间附近：骨架新颖率 {metrics['scaffold_novelty']:.1%}，"
            f"内部多样性 {metrics['internal_diversity']:.3f}。",
            "若抽样结构经结构聚类后与语料骨架几乎重合（骨架新颖率接近 0），"
            "则本模型只是在复读语料，本命题被否定。",
            "summary.json",
            levels=["ml_prediction"],
        ),
        ho.proposition(
            "H3",
            "本路线产出的结构没有任何活性证据，任何后续活性判断都必须来自实测。",
            "若有人把本路线的输出当作活性排序使用，则本命题被违反——"
            "这属于使用错误，而非模型改进能修复。",
            "model.json",
            levels=["ml_prediction"],
        ),
    ]
    assays = [
        ho.assay_with_design(
            "生成结构的合成可行性评估",
            "检验 H1：这些结构是否真的能被做出来",
            "逐条给出合成路线，标注商业可得砌块与关键步骤；与语料中已合成的类似物对照",
        ),
        ho.assay_with_design(
            "抽样结构的体外活性初筛",
            "为后续研究提供第一批实测数据（本路线不提供活性预测）",
            "固定浓度单点初筛 + 命中者做剂量-反应；含已知阳性与阴性对照",
        ),
        ho.assay_with_design(
            "结构聚类与语料覆盖度复核",
            "检验 H2：生成分布是否只是语料重复",
            "对生成结构与语料做统一骨架聚类，报告每簇来源与占比",
        ),
    ]
    doc = ho.build(
        "generate",
        output,
        propositions,
        assays,
        [
            "核对语料确实只使用了 SMILES 列，pIC50 未进入训练",
            "确认采样温度、种子与条数已随归档保存",
            "复核有效性分母包含非法结构，未被剔除",
            "不要把结构警报命中当作毒性或活性结论",
            "任何活性主张必须来自实测数据，不得引用本路线输出",
        ],
        f"本路线训练了一个字符级 SMILES 语言模型（{meta['epochs']} 轮，"
        f"参数 {card['architecture']['parameters']} 个），在 {metrics['n_sampled']} 条采样上"
        f"有效性 {metrics['validity']:.1%}、唯一性 {metrics['uniqueness']:.1%}、"
        f"相对语料新颖性 {metrics['novelty']:.1%}。"
        f"这些是字符串与结构层面的比例，不包含任何活性、毒性或成药性结论。",
        does_not_establish=[
            "平台不具备实验设备，未做任何合成或活性测量",
            "字符串合法不等于可合成、稳定或安全",
            "生成结构不得被当作活性预测结果使用",
            "未做与语料的性质分布偏移检验",
            "证据等级 ml_prediction 在此指「由机器学习模型生成的分子结构」，"
            "不是对任何活性的预测；本路线不产出活性数值",
        ],
        context={
            "model_id": model_id,
            "n_sampled": metrics["n_sampled"],
            "validity": metrics["validity"],
            "uniqueness": metrics["uniqueness"],
            "novelty": metrics["novelty"],
            "passes_all": kept,
        },
    )
    ho.attach_levels(output, doc)
    output["handoff.json"] = encoded(doc)
    return output
