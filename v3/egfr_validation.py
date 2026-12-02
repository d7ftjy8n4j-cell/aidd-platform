"""Retrospective external assay validation of the frozen V3 EGFR random forest."""
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from hashlib import sha256
from io import BytesIO
import json
import math
from statistics import median

import numpy as np
import pandas as pd
from rdkit import Chem, DataStructs
from rdkit.Chem import rdFingerprintGenerator
from rdkit.Chem.MolStandardize import rdMolStandardize
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score

from v3.bootstrap import ROOT
from v3.model import benchmark, predict

BASE_MODEL = "707854272871c945dbb4b6627e0a2d336cdd125c95cca3bb7bc1ef4e638a03da"
ASSAYS = ("CHEMBL5546057", "CHEMBL5737421", "CHEMBL6083489", "CHEMBL6096527",
          "CHEMBL6127512", "CHEMBL6179679", "CHEMBL6183453", "CHEMBL6184534")
STRESS_ASSAYS = ("CHEMBL5141216", "CHEMBL5509029", "CHEMBL5738864")
BUNDLE = ROOT / "examples/egfr_validation"
FP = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)


def load_snapshots(sources, offline):
    index = json.loads((BUNDLE / "index.json").read_bytes())
    for name, meta in index.items():
        if name not in sources:
            if offline:
                raise ValueError(f"离线复算缺少快照 {name}")
            sources[name] = gzip.decompress((BUNDLE / (name + ".gz")).read_bytes()), meta
        if sha256(sources[name][0]).hexdigest() != meta["sha256"]:
            raise ValueError(f"固定测定快照摘要不符 {name}")


@lru_cache(maxsize=8192)
def parent_key(smiles):
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError("无法核对分子身份")
    parent = rdMolStandardize.ChargeParent(mol)
    return Chem.MolToInchiKey(parent).split("-")[0]


def curate(assay, page, old_ids, old_keys):
    rows = page["activities"]
    key = assay["assay_chembl_id"]
    doc = assay["document_chembl_id"]
    if (not rows or page["page_meta"]["total_count"] != len(rows) or page["page_meta"]["next"]
        or page["page_meta"]["offset"] != 0 or len({x["activity_id"] for x in rows}) != len(rows)):
        raise ValueError(f"测定记录缺失或重复 {key}")
    if ((assay["target_chembl_id"], assay["assay_organism"], assay["confidence_score"], assay["assay_type"],
         assay["variant_sequence"]) != ("CHEMBL203", "Homo sapiens", 9, "B", None)):
        raise ValueError(f"不兼容的测定元数据 {key}")
    overlaps = set()
    buckets = defaultdict(list)
    audit = Counter()
    for r in rows:
        if (r["assay_chembl_id"], r["document_chembl_id"], r["target_chembl_id"], str(r["target_tax_id"]),
            r["assay_type"], r["assay_variant_mutation"]) != (key, doc, "CHEMBL203", "9606", "B", None):
            raise ValueError(f"测定、文献、物种或变体不一致 {key}")
        structure = parent_key(r["canonical_smiles"])
        if structure in old_keys or {r["molecule_chembl_id"], r["parent_molecule_chembl_id"]} & old_ids:
            overlaps.add(structure)
        if (r["standard_type"], r["standard_units"], r["standard_relation"]) != ("IC50", "nM", "="):
            audit["endpoint_unit_or_relation"] += 1
        elif r["data_validity_comment"] or r["potential_duplicate"]:
            audit["validity_or_duplicate_flag"] += 1
        else:
            v = float(r["standard_value"])
            if not math.isfinite(v) or v <= 0:
                raise ValueError(f"无效 IC50 {r['activity_id']}")
            buckets[structure].append(r)
    report = {"assay": key, "document": doc, "year": rows[0]["document_year"], "records": len(rows),
              "historical_overlap": len(overlaps), "row_exclusions": dict(audit)}
    result = []
    if not overlaps:
        for ident, group in sorted(buckets.items()):
            values = [float(r["standard_value"]) for r in group]
            # Connectivity is conservative for leakage. Do not average stereoisomers or discordant labels.
            labels = {activity_label(v) for v in values}
            if len({r["canonical_smiles"] for r in group}) > 1 or len(labels) > 1:
                audit["ambiguous_structure_or_class_groups"] += 1
                continue
            label = labels.pop()
            if label is None:
                audit["intermediate_groups"] += 1
                continue
            r = group[0]
            result.append({"assay": key, "document": doc, "year": r["document_year"], "structure_key": ident,
                           "molecule": r["molecule_chembl_id"], "smiles": r["canonical_smiles"],
                           "activity_ids": "|".join(str(x["activity_id"]) for x in group),
                           "ic50_nM": median(values), "label": label})
    report["exclusions"] = dict(audit)
    report["eligible_molecules"] = len(result)
    return result, report


def activity_label(value):
    if value <= 1000:
        return 1
    if value >= 10000:
        return 0
    return None


def metrics(y, prob):
    y = np.asarray(y, dtype=int)
    p = np.asarray(prob, dtype=float)
    calls = p >= 0.5
    pos = int(y.sum())
    neg = len(y) - pos
    tp = int((calls & (y == 1)).sum())
    tn = int((~calls & (y == 0)).sum())
    bins = []
    groups = np.minimum((p * 10).astype(int), 9)
    for i in range(10):
        mask = groups == i
        if mask.any():
            bins.append({"bin": i, "n": int(mask.sum()), "mean_score": float(p[mask].mean()),
                         "positive_rate": float(y[mask].mean())})
    return {"n": len(y), "positive": pos, "negative": neg, "tp": tp, "tn": tn, "fp": neg-tn, "fn": pos-tp,
            "sensitivity": tp/pos if pos else None, "specificity": tn/neg if neg else None,
            "balanced_accuracy": (tp/pos + tn/neg)/2 if pos and neg else None,
            "roc_auc": float(roc_auc_score(y, p)) if pos and neg else None,
            "average_precision": float(average_precision_score(y, p)) if pos and neg else None,
            "pr_baseline": pos/len(y) if len(y) else None, "brier": float(np.mean((p-y)**2)) if len(y) else None,
            "ece10": sum(b["n"]*abs(b["mean_score"]-b["positive_rate"]) for b in bins)/len(y) if len(y) else None,
            "reliability_bins": bins}


def evaluate(csv, sources, progress, encoded, captures=None):
    progress("复核固定模型和历史分组，使用原留出集拟合概率校准")
    card, members, _ = benchmark(csv)
    if sha256(encoded(card)).hexdigest() != BASE_MODEL:
        raise ValueError("原模型与冻结版本不一致")
    train = members[members.split.eq("train")]
    cal = members[members.split.eq("test")]
    calibrator = LogisticRegression(C=1, solver="lbfgs", random_state=42).fit(
        cal[["heldout_score"]].to_numpy(), cal.label)
    prior = float(train.label.mean())
    history = pd.read_csv(BytesIO(csv))
    old_ids = set(history.molecule_chembl_id)
    old_keys = {parent_key(s) for s in history.smiles}
    fingerprints = [FP.GetFingerprint(Chem.MolFromSmiles(s)) for s in train.smiles]
    details, audit = [], []
    for key in ASSAYS + STRESS_ASSAYS:
        progress("核对整项测定与历史数据的独立性：" + key)
        assay = json.loads(sources[key+"-assay.json"][0])
        if assay["assay_chembl_id"] != key:
            raise ValueError("测定身份不一致")
        pool, report = curate(assay, json.loads(sources[key+"-activities.json"][0]), old_ids, old_keys)
        report["cohort"] = "initial" if key in ASSAYS else "stress"
        audit.append(report)
        for row in pool:
            pred = predict(card, "CHEMBL203", row["smiles"])
            p = pred["p_class_1"]
            fp = FP.GetFingerprint(Chem.MolFromSmiles(row["smiles"]))
            sim = max(DataStructs.BulkTanimotoSimilarity(fp, fingerprints))
            outside = pred["outside_training_ranges"]
            row.update(cohort=report["cohort"], raw=p, calibrated=float(calibrator.predict_proba([[p]])[0,1]),
                       max_train_tanimoto=sim, outside_features="|".join(outside),
                       in_domain=bool(sim >= 0.4 and not outside))
            details.append(row)
    initial_ids = {r["structure_key"] for r in details if r["cohort"] == "initial"}
    counts = Counter((r["cohort"], r["structure_key"]) for r in details)
    for r in details:
        r["pooled"] = counts[r["cohort"], r["structure_key"]] == 1 and (
            r["cohort"] == "initial" or r["structure_key"] not in initial_ids)
    pool = [r for r in details if r["pooled"] and r["cohort"] == "initial"]
    stress = [r for r in details if r["pooled"] and r["cohort"] == "stress"]
    if not pool or not stress:
        raise ValueError("无可评估的独立分子")
    def score(group, field):
        return metrics([r["label"] for r in group], [r[field] for r in group])
    for report in audit:
        sub = [r for r in details if r["assay"] == report["assay"]]
        report.update(raw=score(sub,"raw"), calibrated=score(sub,"calibrated"))
    raw, calibrated = score(pool,"raw"), score(pool,"calibrated")
    baseline = metrics([r["label"] for r in pool], [prior]*len(pool))
    domain = [r for r in pool if r["in_domain"]]
    coverage = len(domain)/len(pool)
    gates = {"both_classes_at_least_10": min(raw["positive"],raw["negative"]) >= 10,
             "balanced_accuracy_at_least_065": (calibrated["balanced_accuracy"] or 0) >= .65,
             "both_recalls_at_least_060": min(calibrated["sensitivity"] or 0,calibrated["specificity"] or 0) >= .6,
             "brier_improves_over_prior_and_no_worse_than_raw": calibrated["brier"] < baseline["brier"] and calibrated["brier"] <= raw["brier"],
             "in_domain_coverage_at_least_half": coverage >= .5}
    stress_raw = score(stress, "raw")
    stress_cal = score(stress, "calibrated")
    stress_summary = {"raw": stress_raw, "calibrated": stress_cal,
                      "prior_baseline": metrics([r["label"] for r in stress], [prior]*len(stress)),
                      "domain_coverage": sum(r["in_domain"] for r in stress)/len(stress)}
    summary = {"route":"egfr_external","model_sha256":BASE_MODEL,"train_n":len(train),"calibration_n":len(cal),
               "calibration":{"method":"regularized sigmoid of frozen forest score","slope":float(calibrator.coef_[0,0]),
                              "intercept":float(calibrator.intercept_[0]),"prior":prior},
               "external_n":len(pool),"excluded_cross_assay_rows":sum(r["cohort"] == "initial" for r in details)-len(pool),
               "stress":stress_summary,
               "threshold":0.5,"raw":raw,"calibrated":calibrated,"prior_baseline":baseline,
               "assays":audit,"coverage":coverage,"domain_calibrated":score(domain,"calibrated"),
               "outside_domain_calibrated":score([r for r in pool if not r["in_domain"]],"calibrated"),
               "gates":gates,"screening_gate_passed":all(gates.values())}
    def fmt(x):
        return "不可估计" if x is None else f"{x:.4f}"
    passed = "通过" if all(gates.values()) else "未通过"
    report = (f"# EGFR 独立测定核验\n\n冻结模型在 {len(pool)} 个外部分子上接受回顾性核验，其中阳性 {raw['positive']} 个、阴性 {raw['negative']} 个。"
              f"固定阈值 0.5。原模型平衡准确率 {fmt(raw['balanced_accuracy'])}，校准后 {fmt(calibrated['balanced_accuracy'])}；"
              f"校准后灵敏度 {fmt(calibrated['sensitivity'])}、特异度 {fmt(calibrated['specificity'])}。"
              f"原始 / 校准 Brier 为 {fmt(raw['brier'])} / {fmt(calibrated['brier'])}。适用域覆盖 {coverage:.1%}。"
              f"筛选用途门槛{passed}。独立列出的阴性压力组共 {len(stress)} 个分子，校准后特异度 {fmt(stress_cal['specificity'])}。"
              f"逐测定、类别基线、可靠性分箱和域内外表现见 summary.json；逐分子预测见 tables/external_predictions.csv。"
              "本次测定为回顾性抽取，结论限于入选测定和当前活性定义。")
    outputs = {
        "summary.json": encoded(summary),
        "report.md": report.encode(),
        "tables/external_predictions.csv": pd.DataFrame(details).to_csv(
            index=False, lineterminator="\n"
        ).encode(),
    }
    from v3 import handoff as ho

    doc = external_handoff(outputs, summary, gates, passed)
    ho.attach_levels(outputs, doc)
    outputs["handoff.json"] = encoded(doc)
    if captures is not None:
        from v3 import figures

        captures.update(figures.render_model(outputs))
    return outputs


def external_handoff(outputs, summary, gates, passed_label):
    """A handoff for a validation that did not clear its screening gate.

    The honest next step for a model with no measured specificity is a
    measurement, not a deployment. These propositions are stated so that a wet
    lab can refute them, and the failing gates travel with the document.
    """
    from v3 import handoff as ho

    cal = summary["calibrated"]
    stress = summary["stress"]["calibrated"]
    raw = summary["raw"]
    spec = cal.get("specificity")
    stress_spec = stress.get("specificity")
    coverage = summary["coverage"]

    def pct(x):
        return "不可估计" if x is None else f"{x:.1%}"

    propositions = [
        ho.proposition(
            "H1",
            f"在独立前瞻样本上，该模型在固定阈值 0.5 下的特异度高于本次回顾性压力组结果"
            f"（本次 {pct(stress_spec)}）。",
            "若前瞻样本上的特异度仍接近零，则模型不适用于筛选用途，本命题被否定。",
            "summary.json",
            levels=["ml_prediction", "biochem"],
        ),
        ho.proposition(
            "H2",
            f"本次被模型判为阳性的分子中，经体外活性测定确认为真实活性的比例高于压力组表现"
            f"（压力组平衡准确率 {pct(stress.get('balanced_accuracy'))}）。",
            "若体外测定确认率与随机或基线相当，则模型的排序能力未被证实，本命题被否定。",
            "tables/external_predictions.csv",
            levels=["ml_prediction", "biochem"],
        ),
        ho.proposition(
            "H3",
            f"适用域判定（Tanimoto ≥ 0.4 且描述符在训练范围内）能富集真实活性分子；"
            f"本次域内覆盖率 {pct(coverage)}。",
            "若域内外分子的实测活性比例无差别，则适用域没有筛选价值，本命题被否定。",
            "tables/external_predictions.csv",
            levels=["ml_prediction", "biochem"],
        ),
    ]
    assays = [
        ho.assay_with_design(
            "体外酶活性 / 激酶活性测定",
            "检验 H2：模型的阳性判定能否被真实活性支持",
            "剂量-反应曲线与 IC50 区间，含阳性与溶剂对照",
        ),
        ho.assay_with_design(
            "前瞻性盲法样本评估",
            "检验 H1：在未用于调参的独立样本上重估特异度与灵敏度",
            "预先注册的样本集合与固定决策阈值",
        ),
        ho.assay_with_design(
            "结构类似性与适用域验证",
            "检验 H3：域内外分层后的实测活性差异",
            "按 Tanimoto 分层统计的实测活性比例",
        ),
    ]
    failing = [k for k, v in gates.items() if not v]
    return ho.build(
        "egfr_external",
        outputs,
        propositions,
        assays,
        [
            "核对 ChEMBL 测定的原始条件（细胞系、底物、ATP 浓度）是否与训练数据可比",
            "确认整项测定排除规则没有引入有利的选择偏倚",
            f"审查未通过的门槛项：{', '.join(failing) if failing else '无'}",
            "预先注册前瞻验证的样本集合与判定阈值，避免事后调整",
            "登记失败结果；不得以随机划分指标替代前瞻性性能",
        ],
        f"本次外部核验结论为「{passed_label}」。回顾性抽取的测定不能替代前瞻性验证，"
        "类别比例也不能外推到真实筛选人群。样本量需由研究者按目标效应另行设计。",
        does_not_establish=[
            "平台不具备实验设备，未执行任何测量",
            "回顾性数据库标签不等于前瞻性筛选用途的证据",
            "本交接不是实验方案，样本量、剂量与对照需由研究者设计",
        ],
        context={
            "external_n": summary["external_n"],
            "screening_gate_passed": summary["screening_gate_passed"],
            "coverage": coverage,
            "calibrated_balanced_accuracy": cal.get("balanced_accuracy"),
            "calibrated_specificity": spec,
            "stress_specificity": stress_spec,
            "raw_specificity": raw.get("specificity"),
        },
    )
