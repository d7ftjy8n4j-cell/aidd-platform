"""Screen a real compound collection with a frozen, target-bound EGFR model.

What this route does *not* do:

- It does not invent molecules. Candidates come from an archived ChEMBL export
  whose SHA-256 is pinned in `science.py` and verified on load.
- It does not predict on molecules the model was fitted on. Every candidate is
  excluded when its canonical SMILES or InChIKey key appears in the training
  frame, so the scores describe unseen chemistry.
- It does not call a score "activity". The frozen model is uncalibrated and,
  per PHASE4, failed its screening gate on an independent negative set. Scores
  are ranking signals only.

The candidate export happens to carry measured pIC50 values. We use them for one
purpose only: an explicitly labelled *retrospective* check of whether the model's
order agrees with measurement. It is never used to tune anything, and the report
states plainly that this is not a prospective result.
"""

import io
import math
from io import BytesIO

import numpy as np
import pandas as pd
from rdkit import Chem, DataStructs, RDLogger
from rdkit.Chem import AllChem, Descriptors
from rdkit.Chem.Scaffolds import MurckoScaffold

from v3 import alerts as structural_alerts
from v3 import handoff as ho
from v3.science import META, digest
from v3.model import benchmark, predict

RDLogger.DisableLog("rdApp.*")


def _activity_meta():
    """Snapshot metadata for the archived activity deck every EGFR model trains on.

    Read from the pinned file rather than passed down: the screening route must
    describe the same dataset as the training route, and a caller could otherwise
    hand it a different provenance string.
    """
    import json

    return json.loads(META.read_bytes())

FP_RADIUS = 2
FP_BITS = 2048
DOMAIN_TANIMOTO = 0.4
#: Vote spread above this is reported as high disagreement between the 64 trees.
#: It is a reporting flag, not a decision rule.
SPREAD_FLAG = 0.05
ACTIVE_PIC50 = 6.0
RO5 = {"MW": 500.0, "HBA": 10, "HBD": 5, "LogP": 5.0}
TPSA_LIMIT = 140.0
DEFAULT_MAX_SCREEN = 2000
DEFAULT_TOP_K = 50
# Slot allocation across scaffolds uses n**0.5 rather than n: a chemically rich
# series earns more of the budget without letting it take the whole shortlist.
SCAFFOLD_QUOTA_EXPONENT = 0.5


MAX_LIBRARY_BYTES = 5 * 1024 * 1024


def parse_library(raw, fmt="lines"):
    """Normalise an uploaded compound library to a two-column frame.

    Accepts a plain SMILES-per-line list (what most in-house decks look like) or
    a CSV with a SMILES column and an optional pIC50 column. Labels are optional:
    a researcher's own library usually has no measured activity, and the
    retrospective check is simply skipped in that case rather than faked.
    """
    if len(raw) > MAX_LIBRARY_BYTES:
        raise ValueError(f"化合物库上限为 {MAX_LIBRARY_BYTES // 1024 // 1024} MiB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("化合物库必须是 UTF-8 文本") from exc
    if not text.strip():
        raise ValueError("化合物库为空")

    if fmt == "csv":
        frame = pd.read_csv(io.StringIO(text))
        lower = {str(c).strip().lower(): c for c in frame.columns}
        smi_col = lower.get("smiles") or lower.get("canonical_smiles")
        if smi_col is None:
            raise ValueError("CSV 需要 SMILES 列")
        lab_col = lower.get("pic50")
        out = pd.DataFrame({"SMILES": frame[smi_col].astype(str)})
        if lab_col is not None:
            out["pIC50"] = pd.to_numeric(frame[lab_col], errors="coerce")
            if out.pIC50.isna().any():
                raise ValueError("pIC50 列含非数值")
    elif fmt == "lines":
        smiles = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not smiles:
            raise ValueError("化合物库为空")
        out = pd.DataFrame({"SMILES": smiles})
    else:
        raise ValueError("format 只能是 lines 或 csv")

    out = out[out.SMILES.str.strip().ne("")].drop_duplicates(subset=["SMILES"])
    if out.empty:
        raise ValueError("化合物库没有有效 SMILES 行")
    return out


def load_candidates(project_id, sha):
    """Load an uploaded library from the project store as a source entry."""
    from v3 import store

    raw, meta, actual = store.candidates(project_id, sha)
    if actual != sha:
        raise ValueError("候选库摘要不一致")
    return {"candidates.csv": (raw, {
        "url": f"upload:{meta.get('source', 'unknown')}",
        "method": "upload",
        "params": {"format": meta.get("format")},
        "retrieved_utc": meta.get("created"),
        "sha256": actual,
    })}


def _bounds(options):
    raw_max = options.get("max_screen", DEFAULT_MAX_SCREEN)
    raw_top = options.get("top_k", DEFAULT_TOP_K)
    ro5_only = options.get("ro5_only", True)
    ranking = options.get("ranking", "score")
    if type(raw_max) is not int or not 100 <= raw_max <= 10_000:
        raise ValueError("max_screen 必须是 100–10000 的整数")
    if type(raw_top) is not int or not 10 <= raw_top <= 200:
        raise ValueError("top_k 必须是 10–200 的整数")
    if not isinstance(ro5_only, bool):
        raise ValueError("ro5_only 必须是布尔值")
    # "score" stays the default so archives recorded before this option existed
    # still replay byte-identically; "scaffold" opts into diversity-aware order.
    if ranking not in ("score", "scaffold"):
        raise ValueError("ranking 只能是 score 或 scaffold")
    return raw_max, raw_top, ro5_only, ranking


def _canonical(smiles):
    mol = Chem.MolFromSmiles(smiles) if isinstance(smiles, str) else None
    if mol is None:
        return None, None
    return Chem.MolToSmiles(mol), Chem.MolToInchiKey(mol)


def _properties(mol):
    return {
        "MW": float(Descriptors.ExactMolWt(mol)),
        "HBA": int(Descriptors.NumHAcceptors(mol)),
        "HBD": int(Descriptors.NumHDonors(mol)),
        "LogP": float(Descriptors.MolLogP(mol)),
        "TPSA": float(Descriptors.TPSA(mol)),
        "RotB": int(Descriptors.NumRotatableBonds(mol)),
    }


def _scaffold(smiles):
    return MurckoScaffold.MurckoScaffoldSmiles(smiles=smiles, includeChirality=False) or "<acyclic>"


def _scaffold_quotas(sizes, top_k, exponent=SCAFFOLD_QUOTA_EXPONENT, priority=None):
    """Allocate `top_k` shortlist slots over scaffolds, fairly.

    A plain round-robin treats a one-molecule singleton and a 200-member series
    as equal, so it either starves the large series or lets it dominate depending
    on ordering. This allocates proportionally to ``size ** exponent`` (√n by
    default) with two floors that keep the result defensible:

    * every scaffold gets one slot before any scaffold gets a second one, so a
      singleton chemotype is never silently dropped while analogues of one series
      fill the list;
    * a scaffold never receives more slots than it has molecules.

    Slots a scaffold cannot use flow back to the rest, so the sum equals
    ``min(top_k, total molecules)``. When the budget is smaller than the number
    of scaffolds, the best-scoring scaffolds get the single slots (``priority``).
    Deterministic: ties break on scaffold key.
    """
    keys = sorted(k for k in sizes if sizes[k] > 0)
    budget = min(int(top_k), sum(sizes[k] for k in keys))
    quota = {k: 0 for k in keys}
    if budget <= 0 or not keys:
        return quota

    if budget >= len(keys):
        seed = keys
    else:
        ordered = sorted(
            keys, key=lambda k: (-(priority or {}).get(k, float("-inf")), k)
        )
        seed = ordered[:budget]
    for k in seed:
        quota[k] = 1
    remaining = budget - len(seed)

    while remaining > 0:
        open_keys = [k for k in keys if quota[k] < sizes[k]]
        if not open_keys:
            break
        weights = {k: float(sizes[k]) ** exponent for k in open_keys}
        total = sum(weights.values())
        exact, granted = {}, 0
        for k in open_keys:
            share = remaining * weights[k] / total
            exact[k] = share
            add = min(int(math.floor(share)), sizes[k] - quota[k])
            quota[k] += add
            granted += add
        remaining -= granted
        if granted:
            continue
        # Largest-remainder step: every open scaffold had room but no exact
        # share reached 1, so hand out the leftover slots one at a time.
        for k in sorted(open_keys, key=lambda k: (-(exact[k] % 1.0), k)):
            if remaining <= 0:
                break
            if quota[k] < sizes[k]:
                quota[k] += 1
                remaining -= 1
    return quota


def select_shortlist(pool, top_k, ranking, diag=None):
    """Pick `top_k` molecules from `pool` (already filtered, unsorted).

    "score"       pure descending score.
    "scaffold"    quota-aware diversity order. Each Bemis-Murcko scaffold gets a
                  fair slot quota (see `_scaffold_quotas`); molecules are taken
                  round-robin inside those quotas, best-scoring first. Compared
                  with unweighted round-robin this keeps the large series from
                  being starved of slots while still reserving one slot for every
                  distinct chemotype.

    `diag`, when a dict is supplied, is filled with the allocation facts the
    report needs (quotas, scaffold counts, score cost). It never alters the
    returned frame.
    """
    pool = pool.copy()
    pool["scaffold"] = pool["smiles"].map(_scaffold)
    if ranking == "score":
        shortlist = pool.sort_values(
            ["score", "smiles"], ascending=[False, True]
        ).head(top_k)
        if diag is not None:
            diag.update(
                {
                    "mode": "score",
                    "scaffolds_available": int(pool["scaffold"].nunique()),
                    "scaffolds_selected": int(shortlist["scaffold"].nunique()),
                    "quota_exponent": None,
                    "largest_quota": None,
                }
            )
        return shortlist

    buckets = {}
    for idx, row in pool.iterrows():
        buckets.setdefault(row["scaffold"], []).append(idx)
    # Sorted scaffold keys keep the traversal deterministic across runs.
    keys = sorted(buckets)
    for key in keys:
        buckets[key].sort(key=lambda i: (-pool.at[i, "score"], pool.at[i, "smiles"]))
    sizes = {k: len(v) for k, v in buckets.items()}
    best = {k: pool.at[buckets[k][0], "score"] for k in keys}
    quotas = _scaffold_quotas(sizes, top_k, priority=best)

    ordered, depth = [], 0
    while len(ordered) < top_k and any(
        depth < quotas[k] and len(buckets[k]) > depth for k in keys
    ):
        for key in keys:
            if depth < quotas[key] and len(buckets[key]) > depth:
                ordered.append(buckets[key][depth])
                if len(ordered) >= top_k:
                    break
        depth += 1

    # Only reachable when the filtered pool holds fewer molecules than top_k;
    # the quota sum then equals the pool size and there is nothing left to take.
    if len(ordered) < top_k:
        taken = set(ordered)
        for idx in pool.sort_values(
            ["score", "smiles"], ascending=[False, True]
        ).index:
            if len(ordered) >= top_k:
                break
            if idx not in taken:
                ordered.append(idx)
                taken.add(idx)

    if diag is not None:
        selected = [k for k in keys if quotas[k] > 0]
        diag.update(
            {
                "mode": "scaffold",
                "scaffolds_available": len(keys),
                "scaffolds_selected": len(selected),
                "quota_exponent": SCAFFOLD_QUOTA_EXPONENT,
                "largest_quota": max(quotas.values()) if quotas else 0,
                "quotas": {k: quotas[k] for k in selected},
            }
        )
    return pool.loc[ordered]


def _ro5(props):
    return (
        props["MW"] <= RO5["MW"]
        and props["HBA"] <= RO5["HBA"]
        and props["HBD"] <= RO5["HBD"]
        and props["LogP"] <= RO5["LogP"]
    )


def _bootstrap_ci(values, n=2000, seed=7):
    """Percentile bootstrap over per-molecule 0/1 hits. Deterministic."""
    if not values:
        return None
    rng = np.random.default_rng(seed)
    arr = np.asarray(values, dtype=float)
    idx = rng.integers(0, len(arr), size=(n, len(arr)))
    means = arr[idx].mean(axis=1)
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))]


def analyze(state, csv, options, progress, encoded, captures=None):
    max_screen, top_k, ro5_only, ranking = _bounds(options or {})

    progress("用存档活性数据在骨架留出划分上训练 EGFR 专属模型")
    card, membership, metrics = benchmark(csv)
    model_id = digest(encoded(card))

    progress("载入候选化合物集并排除与训练集重叠的结构")
    raw = state["sources"]["candidates.csv"][0]
    meta = state["sources"]["candidates.csv"][1]
    fmt = (meta.get("params") or {}).get("format")
    # Uploaded libraries may be a bare SMILES list; the archived deck is CSV.
    # Only normalise when the format is declared, so the built-in snapshot keeps
    # the exact parse it had when earlier archives were written.
    frame = parse_library(raw, fmt) if fmt else pd.read_csv(BytesIO(raw))
    cols = list(frame.columns)
    if cols not in (["SMILES"], ["SMILES", "pIC50"]):
        raise ValueError("候选集表头应为 SMILES 或 SMILES,pIC50")
    has_labels = "pIC50" in cols

    train_keys, train_fps = set(), []
    for smiles in membership.smiles:
        canon, key = _canonical(smiles)
        if canon:
            train_keys.add(("canon", canon))
        if key:
            train_keys.add(("inchikey", key))
        mol = Chem.MolFromSmiles(smiles) if isinstance(smiles, str) else None
        if mol is not None:
            train_fps.append(AllChem.GetMorganFingerprintAsBitVect(mol, FP_RADIUS, nBits=FP_BITS))

    seen, rows = set(), []
    dropped_invalid = dropped_overlap = dropped_duplicate = 0
    labels = frame["pIC50"] if has_labels else pd.Series([float("nan")] * len(frame))
    for smiles, pic50 in zip(frame.SMILES, labels):
        mol = Chem.MolFromSmiles(smiles) if isinstance(smiles, str) else None
        if mol is None:
            dropped_invalid += 1
            continue
        canon, key = Chem.MolToSmiles(mol), Chem.MolToInchiKey(mol)
        if ("canon", canon) in train_keys or ("inchikey", key) in train_keys:
            dropped_overlap += 1
            continue
        if canon in seen:
            dropped_duplicate += 1
            continue
        seen.add(canon)
        rows.append({"smiles": canon, "measured_pIC50": float(pic50), "mol": mol})
    if not rows:
        raise ValueError("候选集在排除训练重叠后为空")

    # Deterministic slice: sorting by canonical SMILES removes any dependence on
    # file order, so the same archive always screens the same subset.
    rows.sort(key=lambda r: r["smiles"])
    truncated = max(0, len(rows) - max_screen)
    rows = rows[:max_screen]
    progress(f"对 {len(rows)} 个未见分子打分为并判定适用域")

    records = []
    alert_scans = []
    for row in rows:
        mol, smiles = row["mol"], row["smiles"]
        try:
            out = predict(card, "CHEMBL203", smiles)
        except ValueError:
            continue
        fp = AllChem.GetMorganFingerprintAsBitVect(mol, FP_RADIUS, nBits=FP_BITS)
        max_sim = float(max(DataStructs.BulkTanimotoSimilarity(fp, train_fps))) if train_fps else 0.0
        props = _properties(mol)
        alert_scan = structural_alerts.scan(smiles)
        in_domain = bool(not out["outside_training_ranges"] and max_sim >= DOMAIN_TANIMOTO)
        records.append({
            "smiles": smiles,
            "score": out["p_class_1"],
            "in_domain": in_domain,
            "max_train_tanimoto": round(max_sim, 6),
            "outside_features": "|".join(out["outside_training_ranges"]),
            "ro5_pass": _ro5(props),
            "alert_count": alert_scan["alert_count"],
            "alerts": structural_alerts.annotate(alert_scan),
            "measured_pIC50": row["measured_pIC50"],
            **{k: round(v, 4) if isinstance(v, float) else v for k, v in props.items()},
        })
        alert_scans.append(alert_scan)
    if not records:
        raise ValueError("所有候选分子均无法预测")
    scored = pd.DataFrame(records)

    pool = scored[scored.ro5_pass] if ro5_only else scored
    if pool.empty:
        raise ValueError("Lipinski 过滤后无候选，请放宽 ro5_only")
    diversity = {}
    shortlist = select_shortlist(pool, top_k, ranking, diag=diversity)
    if ranking != "scaffold":
        # Keep the score-mode table identical to earlier archives.
        shortlist = shortlist.drop(columns=["scaffold"])
    # What diversity costs in ranking signal. Reported, not hidden: a diversity
    # order that also raises the mean score would be a sign the comparison is
    # wrong, so both numbers are emitted.
    score_only = pool.sort_values(["score", "smiles"], ascending=[False, True]).head(
        top_k
    )
    mean_score = float(shortlist["score"].mean())
    score_only_mean = float(score_only["score"].mean())
    shortlist = shortlist.reset_index(drop=True)
    shortlist.insert(0, "rank", range(1, len(shortlist) + 1))

    # Are the hits actually different molecules? A "top 20" from twelve 2-D
    # descriptors is often a few scaffolds; clustering, the common core and the
    # pharmacophore profile answer that with structure rather than opinion.
    from v3 import cheminformatics as chem

    progress("对候选清单做骨架聚类、公共子结构与药效团特征统计")
    shortlist_smiles = shortlist.smiles.tolist()
    clusters = chem.butina_clusters(shortlist_smiles) if len(shortlist_smiles) >= 2 else None
    common = chem.mcs(shortlist_smiles) if len(shortlist_smiles) >= 2 else None
    features = chem.pharmacophore_profile(shortlist_smiles)

    # Retrospective check — labelled as such everywhere it appears. When the
    # library carries no measurements we skip it outright: treating NaN as
    # "inactive" would fabricate a baseline of zero.
    scored["is_active"] = (
        scored["measured_pIC50"] >= ACTIVE_PIC50 if has_labels else pd.NA
    )
    # nlargest returns a copy, so it must be taken after is_active exists.
    top_block = scored.nlargest(min(100, len(scored)), "score")
    if has_labels:
        baseline_rate = float(scored.is_active.mean())
        top_active = int(top_block.is_active.sum())
        top_rate = top_active / len(top_block) if len(top_block) else float("nan")
        in_domain = scored[scored.in_domain]
        domain_rate = float(in_domain.is_active.mean()) if len(in_domain) else None
        out_domain = scored[~scored.in_domain]
        outside_rate = float(out_domain.is_active.mean()) if len(out_domain) else None
        retrospective = {
            "available": True,
            "labelled": "回溯核对，非前瞻验证；候选集带有存档测定值，未用于任何调参",
            "active_definition": f"measured pIC50 >= {ACTIVE_PIC50}",
            "baseline_active_rate": round(baseline_rate, 6),
            "top100_active_rate": round(top_rate, 6),
            "top100_active_count": top_active,
            "top100_ci95": _bootstrap_ci(top_block.is_active.tolist()),
            "in_domain_active_rate": None if domain_rate is None else round(domain_rate, 6),
            "outside_domain_active_rate": None if outside_rate is None else round(outside_rate, 6),
        }
    else:
        baseline_rate = top_rate = domain_rate = outside_rate = None
        top_active = 0
        retrospective = {
            "available": False,
            "reason": "候选库未提供测定值（用户自有库），跳过回溯核对；"
                      "筛选排序本身仍然有效，但本次没有任何性能证据",
        }

    summary = {
        "route": "screen",
        "target": "CHEMBL203",
        "model_id": model_id,
        "train_n": metrics["n_train"],
        "model_roc_auc": metrics["roc_auc"],
        "model_balanced_accuracy": metrics["balanced_accuracy"],
        "candidates_total": int(len(frame)),
        "dropped_invalid": dropped_invalid,
        "dropped_overlap_with_training": dropped_overlap,
        "dropped_duplicate": dropped_duplicate,
        "screened": int(len(scored)),
        "not_screened_due_to_cap": truncated,
        "max_screen": max_screen,
        "top_k": top_k,
        "ro5_only": ro5_only,
        "ranking": ranking,
        "shortlist_n": int(len(shortlist)),
        "in_domain": int(scored.in_domain.sum()),
        "in_domain_ratio": round(float(scored.in_domain.mean()), 6),
        "domain_rule": f"all descriptors within training ranges and max Tanimoto >= {DOMAIN_TANIMOTO}",
        "threshold": 0.5,
        "retrospective": retrospective,
        "candidate_has_labels": has_labels,
        # PAINS / Brenk are annotations, not a filter: nothing is dropped here,
        # and the count of structures that could not be parsed is kept apart
        # from the count of clean ones.
        "structural_alerts": structural_alerts.summarise(alert_scans),
        "cheminformatics": {
            "clusters": None if clusters is None else {
                key: clusters[key]
                for key in (
                    "method", "cutoff", "n_molecules", "n_clusters", "n_singletons",
                    "largest_cluster", "largest_cluster_share", "rejected",
                )
            },
            "common_substructure": None if common is None else {
                key: common[key]
                for key in (
                    "method", "smarts", "n_atoms", "n_bonds", "n_input", "coverage",
                    "truncated_to", "rejected", "note",
                )
            },
            "pharmacophore": {
                "method": features["method"],
                "n_molecules": features["n_molecules"],
                "totals": features["totals"],
                "rejected": features["rejected"],
                "note": features["note"],
            },
        },
    }

    summary["candidate_set_note"] = (
        f"候选集基线活性率 {baseline_rate:.1%}，属活性富集集合而非随机化学空间；"
        "本题内的富集幅度不可外推为真实命中率"
        if has_labels
        else "候选库由用户上传，未提供测定值；本次不产生任何性能证据"
    )
    # Diversity of the shortlist: analogues and positional isomers can tie exactly
    # because twelve 2-D descriptors cannot separate them, so a "top 20" may be far
    # fewer distinct scaffolds than 20. Report it rather than let the reader assume.
    scaffolds = {
        MurckoScaffold.MurckoScaffoldSmiles(smiles=s, includeChirality=False) or "<acyclic>"
        for s in shortlist.smiles
    }
    inchikeys = {Chem.MolToInchiKey(Chem.MolFromSmiles(s)) for s in shortlist.smiles}
    scaffold_counts = shortlist.smiles.map(_scaffold).value_counts()
    max_share = (
        round(float(scaffold_counts.iloc[0]) / len(shortlist), 6)
        if len(shortlist)
        else None
    )
    summary["shortlist_diversity"] = {
        "unique_inchikey": len(inchikeys),
        "unique_murcko_scaffold": len(scaffolds),
        "scaffold_coverage": (
            round(len(scaffolds) / len(shortlist), 6) if len(shortlist) else None
        ),
        "max_single_scaffold_share": max_share,
        "scaffolds_available_in_pool": diversity.get("scaffolds_available"),
        "scaffolds_selected_with_quota": diversity.get("scaffolds_selected"),
        "quota_exponent": diversity.get("quota_exponent"),
        "mean_score": round(mean_score, 6),
        "mean_score_if_pure_score_ranking": round(score_only_mean, 6),
        "score_cost": round(mean_score - score_only_mean, 6),
        "ranking": ranking,
        "note": (
            "已按骨架配额排序：每个骨架先保底 1 个名额，其余按 n^0.5 加权分配，"
            "组内按分数降序取；score_cost 为相对纯分数排序的平均分代价"
            if ranking == "scaffold"
            else "按分数排序；位置异构体与同系物常同分，唯一骨架数可能显著少于 K；"
                 "如需多样性请改用 ranking=scaffold"
        ),
    }

    outputs = {}
    table = {
        "screen_predictions": scored.drop(columns=["is_active"]),
        "screen_shortlist": shortlist,
        "screen_flow": pd.DataFrame([
            {"stage": "候选集原始记录", "n": int(len(frame))},
            {"stage": "结构无效", "n": dropped_invalid},
            {"stage": "与训练集重叠（canonical SMILES 或 InChIKey）", "n": dropped_overlap},
            {"stage": "重复结构", "n": dropped_duplicate},
            {"stage": "超出 max_screen 未筛", "n": truncated},
            {"stage": "实际打分", "n": int(len(scored))},
            {"stage": "适用域内", "n": int(scored.in_domain.sum())},
            {"stage": "Lipinski 通过", "n": int(scored.ro5_pass.sum())},
            {"stage": "进入候选清单", "n": int(len(shortlist))},
        ]),
    }
    if clusters is not None:
        table["shortlist_clusters"] = pd.DataFrame(clusters["assignments"])
    if len(scored) >= 3:
        space = chem.chemical_space(
            scored.smiles.tolist(),
            highlight=set(shortlist_smiles),
            projection=(options or {}).get("projection", "pca"),
        )
        table["screen_space"] = pd.DataFrame(space["points"])
        summary["cheminformatics"]["chemical_space"] = {
            key: space[key]
            for key in (
                "requested", "method_id", "method", "note", "axis_labels",
                "projection", "n_molecules", "explained_variance_ratio",
                "truncated_to", "rejected",
            )
        }
    else:
        # Three molecules cannot define a plane; saying so beats drawing two points.
        summary["cheminformatics"]["chemical_space"] = {
            "available": False,
            "reason": f"实际打分分子只有 {len(scored)} 个，不足以做二维投影",
        }

    # Why did the frozen model rank these first? Attribution of the model's own
    # arithmetic against a training background, not a mechanism claim.
    from v3 import explain as explainer

    progress("对候选清单前几位做 SHAP 归因")
    top_rows = shortlist.head(3)
    try:
        explanation = explainer.explain(
            card,
            [{"id": f"rank-{int(row.rank)}", "smiles": row.smiles} for row in top_rows.itertuples()],
            membership[membership.split == "train"].smiles.tolist(),
        )
    except explainer.ExplainError as exc:
        explanation = {"available": False, "reason": str(exc)}
    if explanation.get("available") is False:
        summary["model_explanations"] = explanation
    else:
        table["shap_contributions"] = pd.DataFrame(explainer.table_rows(explanation))
        summary["model_explanations"] = {
            "method": explanation["method"],
            "library": explanation["library"],
            "max_additivity_residual": explanation["max_additivity_residual"],
            "note": explanation["note"],
            "molecules": [
                {
                    "id": entry["id"],
                    "score": entry["score"],
                    "base_value": entry["base_value"],
                    "top": entry["contributions"][:5],
                }
                for entry in explanation["explanations"]
            ],
        }
    # How much do the 64 trees disagree about each shortlisted molecule? A new
    # table keeps this out of the archived prediction table, so older archives
    # keep replaying byte-for-byte.
    progress("统计候选清单的森林内分歧")
    from v3.model import vote_stats

    spread_rows = []
    for row in shortlist.itertuples():
        try:
            stats = vote_stats(card, row.smiles)
        except ValueError:
            continue
        spread_rows.append({
            "rank": int(row.rank),
            "smiles": row.smiles,
            "score": round(stats["mean"], 6),
            "vote_std": round(stats["std"], 6),
            "vote_p05": round(stats["p05"], 6),
            "vote_p95": round(stats["p95"], 6),
            "n_trees": stats["n_trees"],
            "max_train_tanimoto": getattr(row, "max_train_tanimoto", None),
            "in_domain": bool(getattr(row, "in_domain", False)),
        })
    if spread_rows:
        table["screen_uncertainty"] = pd.DataFrame(spread_rows)
        flagged = [r for r in spread_rows if r["vote_std"] >= SPREAD_FLAG]
        summary["model_uncertainty"] = {
            "method": "森林内 64 棵树叶子概率的离散度",
            "n_trees": spread_rows[0]["n_trees"],
            "flag_threshold_std": SPREAD_FLAG,
            "n_measured": len(spread_rows),
            "n_flagged": len(flagged),
            "highest_spread": max(spread_rows, key=lambda r: r["vote_std"])["smiles"],
            "highest_spread_std": round(max(r["vote_std"] for r in spread_rows), 6),
            "note": (
                "这是集成内部的分歧，不是抽样置信区间，也未校准；"
                "分歧小只说明这组树彼此一致，不说明预测正确。"
                "绝对分数仍未校准，请勿把它当概率使用。"
            ),
        }
    else:
        summary["model_uncertainty"] = {
            "available": False,
            "reason": "候选清单没有可解析分子，未统计分歧",
        }
    for name, frame_ in table.items():
        outputs[f"tables/{name}.csv"] = frame_.to_csv(index=False, lineterminator="\n").encode()
    # The screening route trains its own model, so it publishes the same card pair
    # the training route does. A score without its target, snapshot and split is
    # not reviewable, and the card digests are recorded in the summary before it
    # is encoded so replay sees the same bytes.
    from v3.science import attach_training_cards

    attach_training_cards(
        outputs, summary, card=card, metrics=metrics, meta=_activity_meta(),
        model_id=model_id, route="screen",
    )
    outputs["summary.json"] = encoded(summary)

    retro = summary["retrospective"]
    if has_labels:
        # The candidate export is itself enriched for active molecules (its own
        # baseline is far above a real screening deck), so a lift measured inside
        # it describes internal ordering only and must not be quoted as a hit rate.
        bias_note = (
            f"候选集自身的活性比例已达 {baseline_rate:.1%}，远高于真实筛选库（通常远低于 1%）。"
            "本次富集幅度只描述该集合内部的排序差异，不能外推为真实命中率或筛选成功率。"
        )
        retro_line = (
            f"**回溯核对（非前瞻验证）**：{retro['labelled']}。"
            f"全体活性比例 {baseline_rate:.1%}；分数最高的 {len(top_block)} 个中 {top_active} 个达到 "
            f"pIC50 ≥ {ACTIVE_PIC50}（{top_rate:.1%}）。"
            + (
                f"域内 {domain_rate:.1%}（n={len(in_domain)}），"
                f"域外 {outside_rate:.1%}（n={len(out_domain)}）。"
                if domain_rate is not None and outside_rate is not None
                else ""
            )
        )
    else:
        bias_note = ""
        retro_line = (
            "**无回溯核对**：" + retro["reason"] + "。"
            "候选清单仅代表模型在该库内部的相对排序，不代表命中率。"
        )
    lines = [
        "# EGFR 候选分子筛选 · 待作者审核",
        "",
        f"模型为本次现场训练的骨架留出随机森林（训练 {metrics['n_train']} 个分子，"
        f"骨架留出 ROC-AUC {metrics['roc_auc']:.4f}，平衡准确率 {metrics['balanced_accuracy']:.4f}，"
        f"模型 SHA-256 {model_id}）。",
        f"候选集原始 {len(frame)} 条，剔除无效结构 {dropped_invalid} 条、"
        f"与训练集重叠 {dropped_overlap} 条、重复 {dropped_duplicate} 条；"
        f"本次实际打分 {len(scored)} 个未见分子"
        + (f"（超出上限 {truncated} 条未筛）" if truncated else "") + "。",
        f"适用域内 {int(scored.in_domain.sum())} 个（{scored.in_domain.mean():.1%}），"
        f"判据为全部描述符落在训练范围且与最近训练分子 Tanimoto ≥ {DOMAIN_TANIMOTO}。",
        f"Lipinski 通过 {int(scored.ro5_pass.sum())} 个；"
        + (
            f"按骨架配额排序（每骨架保底 1 个、其余按 n^0.5 加权）取前 {len(shortlist)} 个进入候选清单"
            if ranking == "scaffold"
            else f"按分数降序取前 {len(shortlist)} 个进入候选清单"
        )
        + f"（唯一 InChIKey {len(inchikeys)} 个、唯一 Murcko 骨架 {len(scaffolds)} 个）。"
        + (
            f"相对纯分数排序，候选清单平均分变化 {summary['shortlist_diversity']['score_cost']:+.4f}，"
            f"单骨架最大占比 {max_share:.1%}。"
            if ranking == "scaffold"
            else ""
        ),
        (
            "注意：候选清单的骨架数少于条数属正常——12 个二维描述符无法区分位置异构体与同系物，"
            "这类分子会得到完全相同的分数。若需要结构多样性，应按骨架分组后再排序。"
            if ranking != "scaffold" and len(scaffolds) < len(shortlist)
            else ""
        ),
        "",
        retro_line,
        (
            f"结构警报（PAINS / Brenk）：已筛查 {summary['structural_alerts']['scanned']} 个结构，"
            f"命中 {summary['structural_alerts']['flagged']} 个，"
            f"无法解析 {summary['structural_alerts']['unparsed']} 个。"
            if summary["structural_alerts"]["structures"]
            else ""
        ),
        summary["structural_alerts"]["interpretation"],
        bias_note,
        "",
        "分数是排序信号，不是活性预测或疗效结论。该冻结模型在独立阴性压力组上特异度为 0，"
        "不得用于自动决策。对接与实验验证须另行进行。",
    ]
    outputs["report.md"] = "\n".join(x for x in lines if x).encode()
    doc = _handoff(outputs, summary, shortlist)
    ho.attach_levels(outputs, doc)
    outputs["handoff.json"] = encoded(doc)

    if captures is not None:
        from v3 import figures
        captures.update(figures.render("screen", outputs))
    return outputs


def _handoff(outputs, summary, shortlist):
    top = shortlist.head(3)
    names = "、".join(f"rank {r['rank']}（score {r['score']:.3f}）" for _, r in top.iterrows())
    return ho.build(
        "screen",
        {k: v for k, v in outputs.items() if k.endswith((".json", ".csv"))},
        [
            ho.proposition(
                "H1",
                (
                    f"本次排名靠前的候选（{names}）在体外 EGFR 活性测定中显著优于随机抽取的同批分子"
                    f"（回溯基线 {summary['retrospective']['baseline_active_rate']:.1%}）。"
                    if summary["candidate_has_labels"]
                    else f"本次排名靠前的候选（{names}）在体外 EGFR 活性测定中活性比例显著高于"
                         "从同一化合物库随机抽取的分子。"
                ),
                (
                    "若体外测定的活性比例与回溯基线无差异，则模型的排序价值未被证实，本命题被否定。"
                    if summary["candidate_has_labels"]
                    else "若候选与该库随机抽样的活性比例无差异，则模型的排序价值未被证实，本命题被否定。"
                ),
                "tables/screen_shortlist.csv",
                levels=["ml_prediction", "database"],
            ),
            ho.proposition(
                "H2",
                f"适用域判定（Tanimoto ≥ {DOMAIN_TANIMOTO} 且描述符在训练范围内）能富集真实活性分子；"
                f"本次域内覆盖率 {summary['in_domain_ratio']:.1%}。",
                "若域内外分子的实测活性比例无差别，则适用域没有筛选价值，本命题被否定。",
                "tables/screen_predictions.csv",
                levels=["ml_prediction"],
            ),
            ho.proposition(
                "H3",
                f"通过 Lipinski 过滤的 {summary['shortlist_n']} 个候选在保持活性的同时具备可接受的成药性。",
                "若实测显示这些分子存在严重渗透性或代谢问题，则成药性判断不成立，本命题被否定。",
                "tables/screen_shortlist.csv",
                levels=["ml_prediction"],
            ),
        ],
        [
            ho.assay_with_design(
                "体外酶活性 / 激酶活性测定",
                "检验 H1：模型排序能否被真实活性支持",
                "剂量-反应曲线与 IC50 区间，含已知阳性与阴性对照",
            ),
            ho.assay_with_design(
                "细胞活性（viability / proliferation）",
                "检验活性是否转化为细胞效应并评估脱靶",
                "细胞活力 IC50 与对照细胞系比值",
            ),
            ho.assay_with_design(
                "细胞活性（viability / proliferation）",
                "检验 H3：计算属性是否与实测一致",
                "溶解度、Caco-2 或 PAMPA 渗透性、微粒体半衰期",
            ),
        ],
        [
            "核对候选集导出日期与 ChEMBL release，确认与训练数据不是同一批次",
            "确认训练/候选的重叠排除同时覆盖 canonical SMILES 与 InChIKey",
            "审查 max_screen 截断是否引入选择偏倚（按 canonical SMILES 排序）",
            "回溯核对不得表述为前瞻性能；独立前瞻样本须另行注册",
            "登记失败候选与阴性结果，不得只报告排名靠前者",
        ],
        f"本次筛选限于该候选导出（{summary['candidates_total']} 条）与本次训练快照。"
        f"模型未作概率校准，适用域仅由描述符范围与指纹相似度提示。"
        f"回溯核对使用候选集自带测定值，未用于任何调参。",
        does_not_establish=[
            "平台不具备实验设备，未执行任何测量",
            "模型分数不是活性预测，更不是疗效结论；该模型在独立阴性组特异度为 0",
            "回溯核对不等于前瞻性筛选性能",
        ],
        context={
            "model_id": summary["model_id"],
            "screened": summary["screened"],
            "in_domain": summary["in_domain"],
            "shortlist_n": summary["shortlist_n"],
            "top100_active_rate": summary["retrospective"].get("top100_active_rate"),
            "baseline_active_rate": summary["retrospective"].get("baseline_active_rate"),
        },
    )
