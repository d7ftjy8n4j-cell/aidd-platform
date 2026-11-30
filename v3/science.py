"""Two bounded human pharmacology workflows. No UI, model inference or write-capable agent."""

from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
import math
from pathlib import Path
import sys
import time
import requests
from typing import Callable

import pandas as pd
from rdkit import Chem
from v3.bootstrap import PHARM, ROOT

if not (PHARM / "lab/research.py").is_file():
    raise RuntimeError("Run python -m v3.bootstrap first")
sys.path.insert(0, str(PHARM))
from lab import analysis, research
from utils.teach_lab import compute_descriptors, DESCRIPTOR_NAMES

TARGET = "https://www.ebi.ac.uk/chembl/api/data/target/CHEMBL203.json"
STRUCTURE = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/5280343/property/InChIKey/JSON"
CSV = ROOT.parent / "data/raw/chembl_egfr_activities.csv"
META = CSV.with_suffix(".meta.json")
CHECKOUT_SHA = "b61f866d26929fdc922dcc7b60454dfe86f3dc35da8ed53536614fcae7324193"
EXPORT_SHA = "79068a1ed591d3ee650101057d70c288424df38456d5702ded7c9fc4e479c70c"
CASE = {"herb": "甘草", "doid": "DOID:9352", "ob_min_pct": 30, "dl_min": 0.18}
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
    "target": [
        "核实人类 EGFR 身份",
        "核查 CHEMBL50 的 IC50 记录及 PubChem 结构标识",
        "计算 12 项分子描述符",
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
    for attempt in range(3):
        try:
            return research.fetch(url, params)
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as exc:
            response = getattr(exc, "response", None)
            if attempt == 2 or (
                response is not None
                and response.status_code not in (429, 500, 502, 503, 504)
            ):
                raise
            time.sleep(2**attempt)


def run(
    route: str,
    sources: dict,
    *,
    offline: bool,
    progress: Callable[[str], None],
    options: dict | None = None,
    captures: dict | None = None,
) -> dict[str, bytes]:
    if route not in ROUTES:
        raise ValueError("研究路线未经支持")
    state = {
        "case": CASE.copy(),
        "sources": sources,
        "offline": offline,
        "fetcher": fetch_source,
    }
    options = options or {}
    if route == "network":
        from v3.network import analyze

        return analyze(state, options, progress, encoded)
    if route == "redock":
        from v3.redocking import calculate

        return calculate(
            sources, options.get("structure_snapshot"), progress, encoded, captures
        )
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
        return evaluate(csv, sources, progress, encoded)
    if route == "egfr_rf":
        from v3.model import benchmark

        progress("按骨架划分并训练 EGFR 专属模型")
        card, membership, metrics = benchmark(csv)
        output["model.json"] = encoded(card)
        model_id = digest(output["model.json"])
        table("model_membership", membership)
        summary.update(model_id=model_id, **metrics)
        output["summary.json"] = encoded(summary)
        output["report.md"] = (
            f"# EGFR 骨架留出验证 · 待作者审核\n\n训练 {metrics['n_train']} 个分子，"
            f"测试 {metrics['n_test']} 个，骨架交集为 0。ROC-AUC {metrics['roc_auc']:.4f}，"
            f"平均精确率 {metrics['average_precision']:.4f}，平衡准确率 {metrics['balanced_accuracy']:.4f}。\n"
            f"模型 SHA-256 为 {model_id}。逐分子划分及预测见 tables/model_membership.csv。"
            "单次骨架留出只验证同一历史快照中的结构划分。"
        ).encode()
        return output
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
    }
    output["reference.json"] = encoded(evidence)
    evidence_id = digest(output["reference.json"])
    summary.update(
        reference="CHEMBL50",
        reference_evidence_id=evidence_id,
        descriptor_count=len(feats),
    )
    output["summary.json"] = encoded(summary)
    output["handoff.json"] = encoded(
        {
            "status": "awaiting_experimental_review",
            "evidence_id": evidence_id,
            "question": "在预先规定的独立测定条件下，参考物对人类 EGFR 的浓度响应能否重复？",
            "review_items": [
                "核对参考物结构、纯度、样本来源与上游原始 assay 条件",
                "预先约定主要终点、阳性与溶剂对照、独立重复与区间估计",
                "审核检测干扰等竞争性解释；登记失败结果及原始测量",
            ],
            "limitation": "数据库与结构证据不足以确定疾病疗效。样本量需根据实验变异及目标效应另行评估。",
        }
    )
    lines = ["# 科研结果 · 待作者审核", ""]
    if route == "herb_disease":
        lines += [
            f"甘草原始成分 {len(raw)} 项，按 OB 和 DL 筛得 {len(state['compounds'])} 项。与 DOID:9352 的映射交集包含 {len(shared)} 个基因。",
            "EGFR 在交集中，跨库对应 UniProt P00533、Entrez 1956 和 CHEMBL203。详见 tables/ 下的原始映射审计。",
            "",
        ]
    lines += [
        f"参考分子 CHEMBL50 的存档 IC50 为 {value:g} nM。PubChem CID 5280343 与该结构的完整 InChIKey 相同。",
        f"AIDD 从存档 SMILES 计算 {len(feats)} 个描述符。结果见 reference.json，证据 SHA-256 为 {evidence_id}。",
        "",
        "这些输入支持靶点关联及参考物身份的核查。活性数值来自历史数据库记录，须回查原 assay。药材内含量、人体暴露和疾病疗效均待独立研究。",
    ]
    output["report.md"] = "\n".join(lines).encode()
    return output
