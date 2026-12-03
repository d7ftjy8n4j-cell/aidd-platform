"""Two bounded human pharmacology workflows. No UI, model inference or write-capable agent."""

from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
import math
import os
from pathlib import Path
import sys
import time
import requests
from typing import Callable

import pandas as pd
from rdkit import Chem
from v3.bootstrap import PHARM, ROOT
from v3.dataservices import default_client

if not (PHARM / "lab/research.py").is_file():
    raise RuntimeError("Run python -m v3.bootstrap first")
sys.path.insert(0, str(PHARM))
from lab import analysis, research
from utils.teach_lab import compute_descriptors, DESCRIPTOR_NAMES

TARGET = "https://www.ebi.ac.uk/chembl/api/data/target/CHEMBL203.json"
STRUCTURE = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/5280343/property/InChIKey/JSON"
CSV = ROOT.parent / "data/raw/chembl_egfr_activities.csv"
META = CSV.with_suffix(".meta.json")
CANDIDATES = ROOT.parent / "data/raw/chembl_egfr_full_2026.csv"
CANDIDATES_SHA = "22005ea86e30cbd0e3f697e613e3c23004d0e0ac92e124a3001b061497609109"
CHECKOUT_SHA = "b61f866d26929fdc922dcc7b60454dfe86f3dc35da8ed53536614fcae7324193"
EXPORT_SHA = "79068a1ed591d3ee650101057d70c288424df38456d5702ded7c9fc4e479c70c"
CASE = {"herb": "甘草", "doid": "DOID:9352", "ob_min_pct": 30, "dl_min": 0.18}

#: Card text is a claim about scope, so it is fixed here rather than assembled
#: per run: a model that quietly widens its own scope between runs is worse than
#: no card at all.
DATASET_NAME = "ChEMBL 人类 EGFR IC50 活性快照"
DATASET_LIMITATIONS = (
    "单一历史快照：精确 ChEMBL release 未确定，也没有时间外推验证。",
    "标签只来自 IC50 一个终点；未混入 Ki/Kd/EC50，但也未跨终点校准。",
    "只覆盖同一数据库内部的骨架外推，不代表跨实验室或前瞻性预测能力。",
)
DATASET_LICENCE = "ChEMBL 数据 CC BY-SA 3.0；精确 release 未确定，公开使用前需补查"
MODEL_LIMITATIONS = (
    "随机森林在训练范围外只做外推，卡片不提供不确定度区间。",
    "概率未校准：单棵树投票均值不是经过频率校准的概率。",
    "适用域只有逐描述符的训练范围检查，偏宽，不能代替相似性域。",
)
MODEL_INTENDED_USE = (
    "在同一历史快照衍生的问题上做候选排序与优先级比较。",
    "为湿实验选择提供待验证假设，不提供疗效结论。",
)
MODEL_OUT_OF_SCOPE = (
    "临床疗效、毒性或安全性判断。",
    "未在卡片登记的靶点；EGFR 模型不得迁移到其他激酶。",
    "把骨架留出 AUC 当作前瞻性预测性能或外部验证结果。",
)


def training_cards(*, card, metrics, meta, model_id, route):
    """Build the dataset/model card pair for one training run.

    Everything here is measured upstream — ``card`` is the exported model, the
    ``metrics`` and ``cleaning`` stages come from the same benchmark call, and
    ``meta`` is the archived snapshot metadata. Nothing is filled in by hand.
    """
    from v3 import cards as cardmod

    cleaned = metrics["n_train"] + metrics["n_test"]
    dataset = cardmod.dataset_card(
        name=DATASET_NAME,
        source={
            "url": meta.get("url")
            or "https://www.ebi.ac.uk/chembl/api/data/activity.json"
            "?target_chembl_id=CHEMBL203&standard_type=IC50",
            "method": meta.get("method")
            or f"chembl_webresource_client {meta.get('chembl_client_version', '未知')} 一次性导出",
            "retrieved_utc": meta["created_utc"],
            "sha256": card["source_sha256"],
        },
        target=card["target"],
        endpoint={
            "activity_type": "IC50",
            "unit": "nM",
            "definition": "pIC50 = 9 - log10(IC50[nM])；阳性 pIC50 ≥ 6，阴性 ≤ 5，5–6 之间排除",
        },
        labels={
            "positive": "pIC50 ≥ 6（IC50 ≤ 1 μM）",
            "negative": "pIC50 ≤ 5（IC50 ≥ 10 μM）",
            "excluded": "5 < pIC50 < 6 的中间活性，以及清洗阶段剔除的重复或冲突记录",
        },
        counts={
            "rows_in_file": int(meta.get("n_records") or cleaned),
            "molecules_after_cleaning": cleaned,
            "train": metrics["n_train"],
            "test": metrics["n_test"],
            "test_positive": metrics["n_test_positive"],
        },
        cleaning=metrics["cleaning"],
        split={
            "method": card["split_method"],
            "shared_scaffolds": metrics["shared_scaffolds"],
        },
        licence=DATASET_LICENCE,
        limitations=DATASET_LIMITATIONS,
        member="data/activities.csv",
    )
    model = cardmod.model_card(
        model_sha256=model_id,
        route=route,
        target=card["target"],
        endpoint=card["endpoint"],
        threshold=metrics["threshold"],
        features=card["features"],
        feature_source="utils.teach_lab.DESCRIPTOR_NAMES",
        hyperparameters=card["parameters"],
        dataset={
            "card_sha256": cardmod.digest(dataset),
            "member": "cards/dataset-card.json",
            "split": card["split_method"],
            "n_train": metrics["n_train"],
            "n_test": metrics["n_test"],
            "n_test_positive": metrics["n_test_positive"],
        },
        metrics={key: metrics[key] for key in (
            "roc_auc", "average_precision", "balanced_accuracy")},
        calibration={
            "state": "uncalibrated",
            "method": "未对森林投票均值做任何校准；egfr_external 路线另做了冻结模型的正则化 sigmoid 校准",
        },
        applicability_domain={
            "rule": f"每个描述符都要落在训练范围 [{len(card['training_ranges'])} 个区间] 内；"
                    "screen 路线另行加最大 Tanimoto 相似性判据",
            "training_ranges": card["training_ranges"],
        },
        intended_use=MODEL_INTENDED_USE,
        out_of_scope=MODEL_OUT_OF_SCOPE,
        limitations=MODEL_LIMITATIONS,
        member="cards/model-card.json",
    )
    return dataset, model


def attach_training_cards(output, summary, *, card, metrics, meta, model_id, route):
    """Write both cards into the archive and record their digests in the summary."""
    from v3 import cards as cardmod

    dataset, model = training_cards(
        card=card, metrics=metrics, meta=meta, model_id=model_id, route=route
    )
    output["cards/dataset-card.json"] = cardmod.dumps(dataset)
    output["cards/model-card.json"] = cardmod.dumps(model)
    output["cards/model-card.md"] = cardmod.to_markdown(model).encode()
    summary["dataset_card_sha256"] = cardmod.digest(dataset)
    summary["model_card_sha256"] = cardmod.digest(model)
    return dataset, model
def attach_gnn_cards(output, summary, *, card, metrics, meta, model_id):
    """Cards for the graph model.

    ``training_cards`` cannot be reused: it reads the forest's 12-descriptor
    ordering and its sklearn hyperparameters, and a GNN has neither. The two
    builder functions below are the same ones, fed with what this run measured,
    so both routes emit the same card schema and a reviewer can diff them.
    """
    from v3 import cards as cardmod

    cleaned = metrics["n_train"] + metrics["n_test"]
    dataset = cardmod.dataset_card(
        name=DATASET_NAME,
        source={
            "url": meta.get("url")
            or "https://www.ebi.ac.uk/chembl/api/data/activity.json"
            "?target_chembl_id=CHEMBL203&standard_type=IC50",
            "method": meta.get("method")
            or f"chembl_webresource_client {meta.get('chembl_client_version', '未知')} 一次性导出",
            "retrieved_utc": meta["created_utc"],
            "sha256": card["source_sha256"],
        },
        target=card["target"],
        endpoint={
            "activity_type": "IC50",
            "unit": "nM",
            "definition": "pIC50 = 9 - log10(IC50[nM])；阳性 pIC50 ≥ 6，阴性 ≤ 5，5–6 之间排除",
        },
        labels={
            "positive": "pIC50 ≥ 6（IC50 ≤ 1 μM）",
            "negative": "pIC50 ≤ 5（IC50 ≥ 10 μM）",
            "excluded": "5 < pIC50 < 6 的中间活性，以及清洗阶段剔除的重复或冲突记录",
        },
        counts={
            "rows_in_file": int(meta.get("n_records") or cleaned),
            "molecules_after_cleaning": cleaned,
            "train": metrics["n_train"],
            "test": metrics["n_test"],
            "test_positive": metrics["n_test_positive"],
        },
        cleaning=metrics["cleaning"],
        split={
            "method": card["split"]["method"],
            "shared_scaffolds": metrics["shared_scaffolds"],
        },
        licence=DATASET_LICENCE,
        limitations=DATASET_LIMITATIONS,
        member="data/activities.csv",
    )
    model = cardmod.model_card(
        model_sha256=model_id,
        route="gnn",
        target=card["target"],
        endpoint=card["endpoint"],
        threshold=metrics["threshold"],
        features=[
            f"atom: {card['featurisation']['atom_dim']} 维（元素 / 度 / 形式电荷 / 杂化 / 氢数 one-hot + 芳香性 + 成环）",
            f"bond: {card['featurisation']['bond_dim']} 维（键型 one-hot + 共轭 + 成环）",
            "graph: 逐键双向边；单原子分子加自环",
        ],
        feature_source="v3.gnn.ATOM_FEATURE_NAMES / BOND_FEATURE_NAMES",
        hyperparameters={
            "architecture": card["architecture"],
            "framework": card["framework"],
            "training": {
                key: card["training"][key]
                for key in (
                    "epochs_requested",
                    "epochs_run",
                    "best_epoch",
                    "patience",
                    "batch_size",
                    "learning_rate",
                    "weight_decay",
                    "pos_weight",
                )
            },
            "seed": card["seed"],
            "torch_threads": card["torch_threads"],
        },
        dataset={
            "card_sha256": cardmod.digest(dataset),
            "member": "cards/dataset-card.json",
            "split": card["split"]["method"],
            "n_train": metrics["n_train"],
            "n_test": metrics["n_test"],
            "n_test_positive": metrics["n_test_positive"],
        },
        metrics={
            key: metrics[key]
            for key in ("roc_auc", "average_precision", "balanced_accuracy")
        },
        calibration={
            "state": "uncalibrated",
            "method": "未对 GNN 输出做任何校准；阈值 0.5 只沿用与森林一致的报告口径",
        },
        applicability_domain={
            "rule": "逐描述符训练范围只用于外推提示；留出集到训练集的最近邻 Tanimoto 分布写在模型卡上",
            "training_ranges": card["training_ranges"],
            "proximity": card["proximity"],
        },
        intended_use=MODEL_INTENDED_USE,
        out_of_scope=(
            "临床疗效、毒性或安全性判断。",
            "未在卡片登记的靶点；EGFR 图模型不得迁移到其他激酶。",
            "把骨架留出 AUC 当作前瞻性预测性能，或把输出概率当作已校准的活性概率。",
        ),
        limitations=(
            "单次骨架留出，来自同一历史快照；无前瞻验证。",
            "概率未校准，输出不能直接读作活性概率。",
            "CPU 单线程训练，超参数未做系统搜索。",
            "权重以纯数字保存，跨 torch 版本重放可能出现浮点级差异。",
        ),
        member="cards/model-card.json",
    )
    output["cards/dataset-card.json"] = cardmod.dumps(dataset)
    output["cards/model-card.json"] = cardmod.dumps(model)
    output["cards/model-card.md"] = cardmod.to_markdown(model).encode()
    summary["dataset_card_sha256"] = cardmod.digest(dataset)
    summary["model_card_sha256"] = cardmod.digest(model)
    return dataset, model


ROUTES = {
    "network": [
        "甘草与 DOID:9352 交集",
        "STRING 人类功能网络与中心性",
        "GO / KEGG 全库检验与分库 BH 校正",
    ],
    "redock": [
        "核实人类 DAPK1 5AUW 链 A 与槲皮素身份",
        "审核 QUE A 400 口袋、结构摘要和搜索参数",
        "Vina 重对接及晶体坐标系重原子 RMSD",
    ],
    "herb_disease": [
        "甘草 OB ≥ 30、DL ≥ 0.18",
        "成分靶点与人类 UniProt 精确映射",
        "与 Hetionet DOID:9352 取交集",
        "核实 EGFR 标识后分析 CHEMBL50 参考结构",
    ],
    "egfr_external": [
        "核对固定模型与历史校准集",
        "排除与历史分子重叠的整项测定",
        "复算外部类别、概率校准及适用域指标",
    ],
    "egfr_rf": [
        "核实人类 EGFR 与 IC50 单位",
        "按骨架分组划分样本并现场训练随机森林",
        "导出模型、留出预测与完整分组",
    ],
    "gnn": [
        "核实人类 EGFR 与 IC50 单位",
        "按与随机森林完全相同的骨架划分训练靶点专属图神经网络",
        "导出纯数字权重、留出预测与可并排比较的指标",
    ],
    "generate": [
        "读取语料并构建字符级 SMILES 词表",
        "训练字符级 LSTM 并按温度采样结构",
        "逐条过滤：可解析、Lipinski、结构警报、与语料不重复",
    ],
    "screen": [
        "训练骨架留出模型并绑定靶点与终点",
        "排除与训练集重叠的结构后对候选集批量打分",
        "按适用域与 Lipinski 过滤并给出回溯核对",
    ],
    "target": [
        "核实人类 EGFR 身份",
        "核查 CHEMBL50 的 IC50 记录及 PubChem 结构标识",
        "计算 12 项分子描述符",
    ],
    "literature": [
        "按问题检索 Europe PMC 题录",
        "逐条核对 PMID / DOI 是否来自本次响应",
        "按声明类型与证据等级标注引用",
    ],
    "omics": [
        "读取表达矩阵与样本分组并做质量检查",
        "按数据类型选择归一化与检验方法",
        "主成分分析、差异表达与靶点交叉",
    ],
    "md": [
        "上传受体结构与配体，核对来源与版本",
        "溶剂化、加氢、能量最小化与短时长生产模拟",
        "报告骨架 RMSD、回转半径、表面可及面积上界与势能",
    ],
    "docking_batch": [
        "上传受体结构与配体库，核对原子、链与三维构象",
        "在研究者给定的搜索盒中逐配体对接（失败逐条列出）",
        "按同一引擎、同一盒子内的评分排序并交接可证伪命题",
    ],
}


def encoded(obj: object) -> bytes:
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
    ).encode()


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def versions() -> dict:
    from utils import teach_lab

    paths = [
        ROOT / "model.py",
        ROOT / "egfr_validation.py",
        ROOT / "network.py",
        ROOT / "redocking.py",
        PHARM / "lab/vina_worker.py",
        Path(__file__),
        Path(research.__file__),
        Path(analysis.__file__),
        Path(teach_lab.__file__),
    ]
    return {
        "python": sys.version.split()[0],
        "packages": {
            n: version(n)
            for n in ("numpy", "pandas", "rdkit", "scipy", "networkx", "scikit-learn")
        },
        "implementations": {p.name: digest(p.read_bytes()) for p in paths},
    }


def fetch_source(url: str, params=None):
    """Fetch one upstream document through the platform's data service.

    The policy — cache, per-host rate limit, bounded retry with backoff, raw
    digest and upstream version — lives in `v3/dataservices.py` so every route
    inherits the same behaviour instead of each deciding for itself. This
    function stays as the seam the routes already call and returns the
    `(raw, meta)` pair they expect.

    A permanent status such as 404 is re-raised unchanged: retrying cannot help
    and wrapping it would hide the cause. Exhausted retries raise
    `DataServiceError`, naming the URL, the attempt count and how long it
    waited, because a slow network must not look like a data error.
    """
    document = default_client().get(url, params)
    return document.raw, document.meta


def trained_handoff(output, metrics, model_id, route="egfr_rf"):
    """Hand off a scaffold-held-out model, including its class imbalance.

    This model was trained on a snapshot where actives dominate the held-out
    set (228 positives versus 5 negatives). Ranking ability (ROC-AUC) and
    decision ability (balanced accuracy) diverge sharply here, so the handoff
    states both and asks the laboratory to measure the missing class.
    """
    from v3 import handoff as ho

    pos = metrics["n_test_positive"]
    neg = metrics["n_test"] - pos
    true_neg = metrics.get("n_true_negative")
    specificity = f"{true_neg}/{neg} = {true_neg / neg:.0%}" if true_neg is not None and neg else "未记录"
    propositions = [
        ho.proposition(
            "H1",
            f"该模型对骨架未见分子具有排序能力：本次骨架留出 ROC-AUC {metrics['roc_auc']:.4f}，"
            f"平均精确率 {metrics['average_precision']:.4f}。",
            "若独立新骨架样本上的排序指标接近随机（0.5），则排序能力未被证实，本命题被否定。",
            "summary.json",
            levels=["ml_prediction"],
        ),
        ho.proposition(
            "H2",
            f"固定阈值 0.5 下该模型的平衡准确率为 {metrics['balanced_accuracy']:.4f}；"
            f"留出集含 {pos} 个阳性与 {neg} 个阴性，阴性被正确判定 {specificity}。",
            "若补充真实阴性样本后平衡准确率仍不高于 0.5，则该阈值不可用于筛选，本命题被否定。",
            "tables/model_membership.csv",
            levels=["ml_prediction"],
        ),
        ho.proposition(
            "H3",
            "本次单次骨架留出（骨架交集为 0）能代表该模型在真实化学空间中的泛化程度。",
            "若换用不同骨架切分或前瞻样本后性能显著下降，则单次留出高估了泛化，本命题被否定。",
            "tables/model_membership.csv",
            levels=["ml_prediction"],
        ),
    ]
    assays = [
        ho.assay_with_design(
            "新骨架分子的体外活性测定",
            "检验 H1/H2：模型排序与判定能否被真实活性支持",
            "剂量-反应曲线与 IC50 区间，含已知阴性与阳性对照",
        ),
        ho.assay_with_design(
            "真实阴性对照集构建",
            "检验 H2：补充模型从未见过的无活性分子",
            "经实验确认无活性的分子数与比例",
        ),
        ho.assay_with_design(
            "独立化学空间抽样验证",
            "检验 H3：在骨架分布之外重估性能",
            "预先固定的抽样方案与重算指标",
        ),
    ]
    return ho.build(
        route,
        output,
        propositions,
        assays,
        [
            "核对训练数据的活性端点（IC50）、单位与靶点是否一致",
            "确认骨架划分未泄漏：同一骨架不得跨训练与测试集",
            "审查类别不平衡对阈值选择与指标解释的影响",
            "不得以随机划分或交叉验证指标替代骨架留出结果",
            "登记失败切分与负结果；模型绑定靶点、数据版本与特征定义",
        ],
        f"单次骨架留出的结论限于该历史数据快照（{metrics['n_train']} 训练 / "
        f"{metrics['n_test']} 测试，{neg} 个阴性中 {true_neg} 个被正确判定）。模型未作概率校准，"
        "适用域仅以单变量范围提示外推。样本量需由研究者按目标效应另行设计。",
        does_not_establish=[
            "平台不具备实验设备，未执行任何测量",
            "骨架留出指标不等于前瞻性筛选性能",
            "本交接不是实验方案，样本量、剂量与对照需由研究者设计",
        ],
        context={
            "model_id": model_id,
            "n_train": metrics["n_train"],
            "n_test": metrics["n_test"],
            "n_test_positive": pos,
            "n_test_negative": neg,
            "roc_auc": metrics["roc_auc"],
            "balanced_accuracy": metrics["balanced_accuracy"],
            "threshold": metrics.get("threshold"),
        },
    )


def target_handoff(output, route, summary, ic50_nM):
    """Hand off a verified reference-compound dossier to a wet lab."""
    from v3 import handoff as ho

    statements = [
        (
            "在预先规定的独立测定条件下，参考物对人类 EGFR 的浓度响应可以重复。"
            f"本次存档记录为 IC50 {ic50_nM:g} nM（来源见 activities.csv）。",
            "若独立测定在可比条件下给出与存档记录不一致且超出区间估计的响应，则本命题被否定。",
            "reference.json",
            ["database", "biochem"],
        ),
    ]
    if route == "herb_disease":
        statements.append(
            (
                f"甘草成分的可映射靶点与 DOID:9352 的交集（本次 {summary.get('intersection')} 个基因）"
                "在疾病相关体系中呈现一致的变化方向。",
                "若交集靶点在实验体系中的变化方向彼此矛盾或与对照无差异，则本命题被否定。",
                "tables/intersection.csv",
                ["database"],
            )
        )
    statements.append(
        (
            "参考物的结构身份（PubChem CID 5280343 与完整 InChIKey 一致）足以支撑其靶点归属。",
            "若更高分辨的结构或手性分析显示该 InChIKey 对应混合物或不同立体异构体，则本命题被否定。",
            "reference.json",
            ["database"],
        )
    )
    propositions = [
        ho.proposition(f"H{index}", *item)
        for index, item in enumerate(statements, start=1)
    ]
    return ho.build(
        route,
        output,
        propositions,
        [
            ho.assay_with_design(
                "参考物浓度-响应测定（如激酶活性或细胞增殖）",
                "检验 H1：存档活性数值能否在独立条件下重现",
                "IC50 与置信区间，含阳性与溶剂对照",
            ),
            ho.assay_with_design(
                "结构确证（如高分辨质谱与手性分析）",
                "检验 H2：参考物身份与纯度是否支持靶点归属",
                "分子量与立体化学确证结果",
            ),
            ho.assay_with_design(
                "交集靶点表达或活性定量",
                "检验 H3：跨库交集是否具有实验可观测的一致性",
                "相对表达量与统计区间",
            ),
        ],
        [
            "核对参考物结构、纯度、样本来源与上游原始 assay 条件",
            "预先约定主要终点、阳性与溶剂对照、独立重复与区间估计",
            "审核检测干扰等竞争性解释；登记失败结果及原始测量",
            "确认参考物身份未被供应商批次替换",
        ],
        "数据库与结构证据不足以确定疾病疗效。样本量需根据实验变异及目标效应另行评估；"
        "本文件不提供剂量、分组或给药方案。",
        does_not_establish=[
            "平台不具备实验设备，未执行任何测量",
            "存档活性数值来自历史数据库记录，须回查原始 assay",
            "本交接不是实验方案，样本量、剂量与对照需由研究者设计",
        ],
        context={
            "route": route,
            "recorded_ic50_nM": ic50_nM,
            "intersection": summary.get("intersection"),
            "target_supported": summary.get("target_supported"),
        },
    )


def run(
    route: str,
    sources: dict,
    *,
    offline: bool,
    progress: Callable[[str], None],
    options: dict | None = None,
    captures: dict | None = None,
    question: str = "",
) -> dict[str, bytes]:
    if route not in ROUTES:
        raise ValueError("研究路线未经支持")
    state = {
        "case": CASE.copy(),
        "sources": sources,
        "offline": offline,
        "fetcher": fetch_source,
        "question": question,
    }
    options = options or {}
    if route == "literature":
        from v3.literature import analyze

        return analyze(state, options, progress, encoded)
    if route == "omics":
        from v3.omics_route import analyze

        return analyze(state, options, progress, encoded, captures)
    if route == "md":
        from v3.md_route import analyze

        return analyze(state, options, progress, encoded, captures)
    if route == "docking_batch":
        from v3.docking_batch import analyze

        return analyze(state, options, progress, encoded, captures)
    if route == "generate":
        from v3.generate_route import analyze

        return analyze(state, options, progress, encoded, captures)
    if route == "network":
        from v3.network import analyze

        return analyze(state, options, progress, encoded, captures)
    if route == "redock":
        from v3.redocking import calculate

        return calculate(sources, options, progress, encoded, captures)
    output = {}

    def table(key, frame):
        output[f"tables/{key}.csv"] = frame.to_csv(
            index=False, lineterminator="\n"
        ).encode()

    summary = {"route": route, "target": "CHEMBL203"}
    if route == "herb_disease":
        progress("获取成分、蛋白映射与疾病证据")
        raw = research.components(state)
        state["compounds"] = raw.loc[raw.passed.eq(1)]
        drug, drug_audit = research.drug_evidence(state)
        disease, disease_audit = research.disease_evidence(state)
        shared = analysis.overlap(drug, disease)["shared"]
        for name, df in [
            ("components", raw),
            ("drug_mapping", drug_audit),
            ("disease_mapping", disease_audit),
            ("intersection", pd.DataFrame({"gene": shared})),
            ("target_sets", _target_sets(drug, disease)),
        ]:
            table(name, df)
        summary.update(
            herb=CASE["herb"],
            doid=CASE["doid"],
            components=len(raw),
            passed=len(state["compounds"]),
            intersection=len(shared),
            ob_min=30,
            dl_min=0.18,
        )
        # Check precise accession, species-resolved symbol AND Entrez identity before crossing engines.
        present = (
            "EGFR" in shared
            and ((drug.gene == "EGFR") & (drug.uniprot == "P00533")).any()
            and ((disease.gene == "EGFR") & (disease.entrez_gene_id == 1956)).any()
        )
        summary["target_supported"] = bool(present)
        if not present:
            output["summary.json"] = encoded(summary)
            output["report.md"] = (
                "本次交集未支持 EGFR，停止靶点衔接。见映射审计与交集表。".encode()
            )
            _attach_overlap_figure(output, captures, route)
            return output

    if route == "egfr_external":
        from v3.egfr_validation import load_snapshots
        load_snapshots(sources, offline)
    progress("核查人类靶点与记录的结构身份")
    target = json.loads(research.source(state, "chembl-target.json", TARGET))
    ids = [
        c["accession"]
        for c in target["target_components"]
        if c["component_type"] == "PROTEIN"
    ]
    if (
        target["target_chembl_id"],
        str(target["tax_id"]),
        target["target_type"],
        ids,
    ) != ("CHEMBL203", "9606", "SINGLE PROTEIN", ["P00533"]):
        raise ValueError("ChEMBL 靶点映射未满足物种或单蛋白条件")
    for key, path in [("activities.csv", CSV), ("activities.meta.json", META)]:
        if key not in sources:
            if offline:
                raise ValueError(f"缺少原始快照 {key}")
            data = path.read_bytes()
            sources[key] = (
                data,
                {
                    "sha256": digest(data),
                    "url": "git:aidd-platform@6ca5af35ab3ad45343455cffde02f8dffe637e75/data/raw/"
                    + path.name,
                    "retrieved_utc": json.loads(META.read_bytes())["created_utc"],
                    "method": "archived-file",
                },
            )
    csv, meta = (
        sources["activities.csv"][0],
        json.loads(sources["activities.meta.json"][0]),
    )
    export_digest = digest(csv.replace(b"\n", b"\r\n"))
    if (
        digest(csv) != CHECKOUT_SHA
        or export_digest != EXPORT_SHA
        or meta["sha256_csv"] != EXPORT_SHA
        or meta["target_chembl_id"] != "CHEMBL203"
    ):
        raise ValueError("历史活性记录摘要或靶点不匹配")
    if route == "egfr_external":
        from v3.egfr_validation import evaluate

        return evaluate(csv, sources, progress, encoded, captures)
    if route == "egfr_rf":
        from v3.model import benchmark

        progress("按骨架划分并训练 EGFR 专属模型")
        card, membership, metrics = benchmark(csv)
        output["model.json"] = encoded(card)
        model_id = digest(output["model.json"])
        table("model_membership", membership)
        summary.update(model_id=model_id, **metrics)
        attach_training_cards(
            output,
            summary,
            card=card,
            metrics=metrics,
            meta=meta,
            model_id=model_id,
            route=route,
        )
        output["summary.json"] = encoded(summary)
        output["report.md"] = (
            f"# EGFR 骨架留出验证 · 待作者审核\n\n训练 {metrics['n_train']} 个分子，"
            f"测试 {metrics['n_test']} 个，骨架交集为 0。ROC-AUC {metrics['roc_auc']:.4f}，"
            f"平均精确率 {metrics['average_precision']:.4f}，平衡准确率 {metrics['balanced_accuracy']:.4f}。\n"
            f"模型 SHA-256 为 {model_id}。逐分子划分及预测见 tables/model_membership.csv。"
            "单次骨架留出只验证同一历史快照中的结构划分。"
        ).encode()
        from v3 import handoff as ho

        doc = trained_handoff(output, metrics, model_id)
        ho.attach_levels(output, doc)
        output["handoff.json"] = encoded(doc)
        if captures is not None:
            from v3 import figures

            captures.update(figures.render_model(output))
        return output
    if route == "gnn":
        from v3 import gnn as gnnmod
        status = gnnmod.available()
        if not status["available"]:
            raise ValueError(status["reason"])
        progress("按与随机森林同一骨架划分训练靶点专属图神经网络")
        card, membership, metrics = gnnmod.benchmark(csv)
        output["model.json"] = encoded(card)
        model_id = digest(output["model.json"])
        table("model_membership", membership)
        summary.update(
            model_id=model_id,
            framework=card["framework"],
            architecture=card["architecture"],
            featurisation=card["featurisation"]["schema"],
            proximity=card["proximity"],
            **metrics,
        )
        attach_gnn_cards(
            output, summary, card=card, metrics=metrics, meta=meta, model_id=model_id
        )
        output["summary.json"] = encoded(summary)
        output["report.md"] = (
            f"# EGFR 靶点专属图神经网络 · 待作者审核\n\n"
            f"训练 {metrics['n_train']} 个分子，测试 {metrics['n_test']} 个。"
            f"划分与 `egfr_rf` 路线**完全相同**（留出集签名 "
            f"`{card['split']['signature'][:16]}…`，骨架交集 "
            f"{metrics['shared_scaffolds']}），所以两条路线的指标可以直接并排比较，"
            "而不是各自切分后的近似对比。\n\n"
            f"- ROC-AUC {metrics['roc_auc']:.4f}\n"
            f"- 平均精确率 {metrics['average_precision']:.4f}\n"
            f"- 固定阈值 0.5 的平衡准确率 {metrics['balanced_accuracy']:.4f}"
            f"（留出 {metrics['n_test_positive']} 阳性 / "
            f"{metrics['n_test'] - metrics['n_test_positive']} 阴性）\n\n"
            f"共训练 {metrics['epochs_run']} 轮（最佳第 {metrics['best_epoch']} 轮，"
            f"早停耐心 {card['training']['patience']}），CPU 单线程，"
            f"可训练参数 {metrics['parameters']} 个。墙钟耗时不计入归档（不可复现）。\n\n"
            f"模型 SHA-256 为 `{model_id}`。权重以纯数字写进 `model.json`，"
            "不依赖 pickle，脱离训练环境也能重算；逐分子划分与预测见 "
            "`tables/model_membership.csv`。\n\n"
            "## 口径\n\n"
            "单次骨架留出只验证同一历史快照内的结构外推，不是前瞻性性能，"
            "也与外部测定无关。输出概率未校准，0.5 只是与森林一致的报告口径，"
            "不是可用的筛选阈值。留出集到训练集的最近邻 Tanimoto 中位数为 "
            f"{card['proximity']['test_median']:.3f}（5 分位 "
            f"{card['proximity']['test_p05']:.3f}），这是邻近度读数，不是适用域证明。\n"
        ).encode()
        from v3 import handoff as ho

        doc = trained_handoff(output, metrics, model_id, route="gnn")
        ho.attach_levels(output, doc)
        output["handoff.json"] = encoded(doc)
        return output
    if route == "screen":
        from v3.screen import analyze as screen_analyze

        if "candidates.csv" not in sources:
            raw_candidates = CANDIDATES.read_bytes()
            if digest(raw_candidates) != CANDIDATES_SHA:
                raise ValueError("候选化合物集摘要不符")
            sources["candidates.csv"] = (
                raw_candidates,
                {
                    "url": "git:aidd-platform@6ca5af35ab3ad45343455cffde02f8dffe637e75"
                    "/data/raw/chembl_egfr_full_2026.csv",
                    "method": "archive",
                    "params": {},
                    # Fixed timestamp: this file ships with the checkout, and a
                    # wall-clock value here would make every replay differ.
                    "retrieved_utc": "2026-11-07T00:00:00+00:00",
                    "sha256": CANDIDATES_SHA,
                },
            )
        return screen_analyze(state, csv, options, progress, encoded, captures)
    rows = pd.read_csv(BytesIO(csv))
    matched = rows[
        (rows.molecule_chembl_id == "CHEMBL50")
        & (rows.target_chembl_id == "CHEMBL203")
        & (rows.activity_type == "IC50")
        & (rows.standard_units == "nM")
    ]
    if len(matched) != 1:
        raise ValueError("指定的实验记录不唯一或不存在")
    row = matched.iloc[0]
    value = float(row.standard_value)
    if (
        not math.isfinite(value)
        or value <= 0
        or not math.isclose(9 - math.log10(value), float(row.pIC50), abs_tol=1e-8)
    ):
        raise ValueError("端点、单位或 pIC50 不一致")
    mol = Chem.MolFromSmiles(row.smiles)
    if mol is None:
        raise ValueError("历史结构无效")
    key = Chem.MolToInchiKey(mol)
    props = json.loads(research.source(state, "pubchem-identity.json", STRUCTURE))[
        "PropertyTable"
    ]["Properties"]
    if len(props) != 1 or props[0]["CID"] != 5280343 or props[0]["InChIKey"] != key:
        raise ValueError("参考结构的完整 InChIKey 不匹配")
    progress("计算分子描述符并绑定证据")
    feats = compute_descriptors(row.smiles)
    if (
        not feats
        or list(feats) != DESCRIPTOR_NAMES
        or not all(math.isfinite(x) for x in feats.values())
    ):
        raise ValueError("分子描述符计算失败")
    from v3 import entities

    # Identity is decided by identifiers, never by a label. Both records carry
    # whatever could not be reconciled, so a reviewer sees the stereo or
    # cross-source disagreement instead of a silently chosen value.
    target_identity = entities.target(
        gene_symbol="EGFR",
        uniprot=ids,
        chembl_target=target["target_chembl_id"],
        entrez_gene=1956,
        organism_tax_id=target["tax_id"],
        target_type=target["target_type"],
    )
    reference_identity = entities.compound(
        isomeric_smiles=Chem.MolToSmiles(mol),
        inchikey=key,
        pubchem_cid=props[0]["CID"],
        chembl_molecule="CHEMBL50",
        name="CHEMBL50",
    )
    identity_problems = entities.unresolved(reference_identity) + entities.unresolved(
        target_identity
    )

    evidence = {
        "molecule": "CHEMBL50",
        "pubchem_cid": 5280343,
        "inchikey": key,
        "isomeric_smiles": Chem.MolToSmiles(mol),
        "uniprot": "P00533",
        "target": "CHEMBL203",
        "recorded_ic50_nM": value,
        "descriptors": feats,
        "checkout_sha256": CHECKOUT_SHA,
        "historical_crlf_sha256": EXPORT_SHA,
        "activity_source": "sources/activities.csv",
        "target_source": "sources/chembl-target.json",
        "identity_source": "sources/pubchem-identity.json",
        "evidence_type": "archived_database_measurement",
        "identity": {
            "target": target_identity.as_dict(),
            "reference": reference_identity.as_dict(),
        },
    }
    output["reference.json"] = encoded(evidence)
    evidence_id = digest(output["reference.json"])
    summary.update(
        reference="CHEMBL50",
        reference_evidence_id=evidence_id,
        descriptor_count=len(feats),
        identity=evidence["identity"],
        identity_problems=identity_problems,
    )
    output["summary.json"] = encoded(summary)
    from v3 import handoff as ho

    doc = target_handoff(output, route, summary, value)
    output["handoff.json"] = encoded(doc)
    lines = ["# 科研结果 · 待作者审核", ""]
    if route == "herb_disease":
        lines += [
            f"甘草原始成分 {len(raw)} 项，按 OB 和 DL 筛得 {len(state['compounds'])} 项。与 DOID:9352 的映射交集包含 {len(shared)} 个基因。",
            "EGFR 在交集中，跨库对应 UniProt P00533、Entrez 1956 和 CHEMBL203。详见 tables/ 下的原始映射审计。",
            "",
        ]
    if identity_problems:
        lines += [
            "**标识核对提示**："
            + "；".join(f"{p['code']}：{p['detail']}" for p in identity_problems)
            + "。相关结论须先解决这些差异。",
            "",
        ]
    lines += [
        f"参考分子 CHEMBL50 的存档 IC50 为 {value:g} nM。PubChem CID 5280343 与该结构的完整 InChIKey 相同。",
        f"AIDD 从存档 SMILES 计算 {len(feats)} 个描述符。结果见 reference.json，证据 SHA-256 为 {evidence_id}。",
        "",
        "这些输入支持靶点关联及参考物身份的核查。活性数值来自历史数据库记录，须回查原 assay。药材内含量、人体暴露和疾病疗效均待独立研究。",
    ]
    output["report.md"] = "\n".join(lines).encode()
    ho.attach_levels(output, doc)
    if route == "herb_disease":
        _attach_overlap_figure(output, captures, route)
    return output


def _attach_overlap_figure(output, captures, route):
    """Render the two-set Venn when the route has both sides of the intersection."""
    if captures is None:
        return
    from v3 import figures

    captures.update(figures.render(route, output))


def _target_sets(drug, disease):
    """Both sides of the intersection as one long table.

    A Venn diagram needs the sets, not just the overlap: drawing one from an
    intersection-only table would be an estimate. Written here so the figure and
    the counts come from the same archived rows.
    """
    frame = pd.concat(
        [
            pd.DataFrame({"side": "drug", "gene": sorted(set(drug.gene))}),
            pd.DataFrame({"side": "disease", "gene": sorted(set(disease.gene))}),
        ],
        ignore_index=True,
    )
    return frame
