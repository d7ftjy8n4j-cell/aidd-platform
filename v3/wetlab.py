"""Extended wet-lab measurement analysis: multi-group, dose-response, effect sizes.

The paired-comparison module (`v3/feedback.py`) covers one shape of experiment:
two conditions, paired subjects, one measurement each. Real wet-lab results
have more shapes than that, and this module handles the common ones:

* **multi-group** — more than two conditions, compared pairwise;
* **dose-response** — a concentration series fitted with a four-parameter
  logistic (4PL), which is the standard model for an inhibitor curve;
* **effect sizes** — Hedges' g with a bootstrap interval, next to the
  difference, because a difference without a standardised size is hard to
  compare across endpoints;
* **multiplicity** — Benjamini-Hochberg across the endpoint comparisons, so a
  screen of many endpoints does not silently inflate the false-positive rate.

What it will not do:

* it never deletes or drops an outlier. Outliers are **flagged** by a stated
  rule and the analysis is reported with and without them, so a researcher
  decides rather than the software;
* it never fabricates replicates. Every row is one measurement; the replicate
  count is what the file says;
* it never converts between units. The file declares one unit and every row
  must agree, exactly as in the paired module.

The input is a long table:

====================  ====================================================
`sample_id`           the subject or well
`condition`           the group or treatment
`dose`                concentration; blank for a non-dose experiment
`value`               the measurement
`unit`                must equal the declared unit
`replicate`           repeat index within sample and condition
`batch`               optional experiment batch
====================  ====================================================
"""

import csv
import math
from collections import defaultdict
from io import StringIO
from statistics import mean, stdev

import numpy as np
from scipy.optimize import curve_fit

#: Fields the long table must carry.
FIELDS = ("sample_id", "condition", "dose", "value", "unit", "replicate", "batch")

#: An effect size below this is what Hedges' g calls negligible.
SMALL_EFFECT = 0.2

#: Rows whose value sits this many robust SDs from the group median.
OUTLIER_MAD_CUTOFF = 5.0


class WetLabError(ValueError):
    """The measurement file cannot be turned into an honest analysis."""


# --------------------------------------------------------------- four-parameter logistic


def four_pl(dose, bottom, top, ec50, hill):
    """The standard sigmoidal dose-response shape.

    The signature is the one SciPy's `curve_fit` expects: the data vector is
    the first argument and the parameters follow.
    """
    return bottom + (top - bottom) / (1.0 + (dose / ec50) ** hill)


def _initial_guess(doses, values):
    bottom = float(min(values))
    top = float(max(values))
    span = top - bottom
    if span <= 0:
        span = abs(top) or 1.0
    # The midpoint dose is a reasonable starting point; the optimiser refines it.
    midpoint = sorted(zip(values, doses))[len(doses) // 2][1]
    return [bottom, top, max(midpoint, 1e-12), 1.0]


def _ec50_interval(doses, values, *, n_boot=200, seed=7):
    """Bootstrap the EC50 by resampling the measured concentrations.

    Nonparametric over the observed points, which is the only resampling the data
    supports: there are no replicates to resample within, and assuming a noise
    model to do it instead would be an assumption the fit does not earn. Returns
    ``(interval, record)``; the interval is None when fewer than half the resamples
    refit successfully, because a percentile from a minority of successes is not an
    interval.
    """
    rng = np.random.default_rng(seed)
    n = len(doses)
    recovered = []
    for _ in range(n_boot):
        index = rng.integers(0, n, n)
        sampled_doses = doses[index]
        sampled_values = values[index]
        if len(np.unique(sampled_doses)) < 4:
            continue
        try:
            popt, _ = curve_fit(
                four_pl,
                sampled_doses,
                sampled_values,
                p0=_initial_guess(sampled_doses, sampled_values),
                maxfev=20000,
            )
        except (RuntimeError, ValueError, TypeError):
            continue
        _bottom, _top, ec50, hill = (float(v) for v in popt)
        if not (np.isfinite(ec50) and np.isfinite(hill)) or ec50 <= 0 or hill <= 0:
            continue
        recovered.append(ec50)
    record = {
        "method": "nonparametric bootstrap over measured concentrations",
        "requested": n_boot,
        "successful": len(recovered),
        "seed": seed,
    }
    if len(recovered) < max(2, n_boot // 2):
        record["reason"] = "成功重拟合次数不足一半，不给区间"
        return None, record
    lower, upper = np.percentile(recovered, [2.5, 97.5])
    return [float(lower), float(upper)], record


def fit_dose_response(doses, values, *, bootstrap=200, seed=7):
    """Fit a 4PL to one condition's dose series.

    Returns the fitted parameters, the fit quality and a bootstrap interval for
    the EC50. A dose series that cannot be fitted — too few distinct
    concentrations, no positive concentrations, or a failed optimisation —
    returns ``None`` for the parameters rather than a made-up curve;
    :func:`explain_dose_failure` says which of those it was.
    """
    doses = np.asarray(doses, dtype=float)
    values = np.asarray(values, dtype=float)
    distinct = np.unique(doses)
    if len(doses) < 4 or len(distinct) < 4:
        return None
    if np.any(doses <= 0):
        return None
    try:
        popt, _ = curve_fit(
            four_pl,
            doses,
            values,
            p0=_initial_guess(doses, values),
            maxfev=20000,
        )
    except (RuntimeError, ValueError, TypeError):
        return None
    bottom, top, ec50, hill = (float(v) for v in popt)
    if not all(math.isfinite(v) for v in (bottom, top, ec50, hill)):
        return None
    if hill <= 0 or ec50 <= 0:
        return None
    # A flat series "fits" a 4PL with top == bottom and an arbitrary EC50: the
    # optimiser is free to put the midpoint anywhere because nothing constrains it.
    # Reporting that curve would be inventing an EC50 for a condition that showed
    # no response, so it is refused instead.
    amplitude = abs(top - bottom)
    scale = max(abs(top), abs(bottom), 1e-12)
    if amplitude / scale < 1e-6:
        return None
    predicted = four_pl(doses, bottom, top, ec50, hill)
    residual = float(np.sum((values - predicted) ** 2))
    total = float(np.sum((values - mean(values)) ** 2))
    r2 = 1.0 - residual / total if total > 0 else float("nan")
    if not math.isfinite(r2):
        return None
    interval, record = _ec50_interval(
        doses, values, n_boot=bootstrap, seed=seed
    )
    return {
        "bottom": bottom,
        "top": top,
        "ec50": ec50,
        "hill": hill,
        "ec50_ci95": interval,
        "bootstrap": record,
        "r_squared": r2,
        "n_points": len(doses),
        "dose_range": [float(doses.min()), float(doses.max())],
    }


def explain_dose_failure(doses, values):
    """Why a dose series could not be fitted, in the caller's terms.

    Returning None from the fit without a reason leaves a reviewer unable to tell
    "this condition has no dose series" from "the optimiser diverged". The three
    causes are named separately.
    """
    doses = np.asarray(doses, dtype=float)
    values = np.asarray(values, dtype=float)
    if len(doses) < 4:
        return f"只有 {len(doses)} 个浓度点，4PL 至少需要 4 个"
    if len(np.unique(doses)) < 4:
        return f"{len(np.unique(doses))} 个不同浓度，4PL 至少需要 4 个"
    if np.any(doses <= 0):
        return "含非正浓度，无法取对数尺度拟合"
    if np.allclose(values, values[0]):
        return "各浓度响应完全一致，曲线不可辨识"
    return "优化未收敛或参数越界（EC50 ≤ 0 / Hill ≤ 0）"


# -------------------------------------------------------------------- effect size


def hedges_g(a, b):
    """Hedges' g with a bias-corrected interval.

    Cohen's d is inflated at small n; Hedges' correction factor J = 1 - 3/(4n-5)
    removes most of that bias, which matters here because real wet-lab
    replicates are few.
    """
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if len(a) < 2 or len(b) < 2:
        raise WetLabError("效应量至少需要每组 2 个重复")
    na, nb = len(a), len(b)
    va, vb = float(np.var(a, ddof=1)), float(np.var(b, ddof=1))
    pooled = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
    if pooled <= 0:
        return {"hedges_g": 0.0, "ci95": None, "n_a": na, "n_b": nb,
                "note": "组内方差为 0，标准化效应量无定义，按 0 报告"}
    d = (float(np.mean(b)) - float(np.mean(a))) / math.sqrt(pooled)
    df = na + nb - 2
    j = 1.0 - 3.0 / (4.0 * df - 1.0) if df > 1 else 1.0
    g = d * j
    se = math.sqrt((na + nb) / (na * nb) + g * g / (2.0 * df))
    from scipy.stats import t

    margin = float(t.ppf(0.975, df)) * se
    return {
        "hedges_g": g,
        "ci95": [g - margin, g + margin],
        "n_a": na,
        "n_b": nb,
        "small_effect": abs(g) < SMALL_EFFECT,
    }


def bootstrap_effect(a, b, n_boot=2000, seed=11):
    """Bootstrap interval for the difference in means.

    Deterministic: the seed is fixed, so the same file always gives the same
    interval.
    """
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if len(a) < 2 or len(b) < 2:
        return None
    rng = np.random.default_rng(seed)
    diffs = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        diffs[i] = rng.choice(b, size=len(b), replace=True).mean() - rng.choice(
            a, size=len(a), replace=True
        ).mean()
    return [float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))]


# -------------------------------------------------------------------- multiplicity


def benjamini_hochberg(pvalues):
    """BH-adjusted q-values, in the input order."""
    values = np.asarray(pvalues, dtype=float)
    n = len(values)
    if n == 0:
        return []
    order = np.argsort(values, kind="stable")
    ranked = values[order]
    adjusted = ranked * n / np.arange(1, n + 1)
    # Enforce monotonicity from the largest p downwards.
    for i in range(n - 2, -1, -1):
        adjusted[i] = min(adjusted[i], adjusted[i + 1])
    adjusted = np.clip(adjusted, 0.0, 1.0)
    out = np.empty(n, dtype=float)
    out[order] = adjusted
    return [float(v) for v in out]


# ------------------------------------------------------------------------ parsing


def parse_long(raw, meta):
    """Parse the long table into records, refusing anything inconsistent."""
    reader = csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise WetLabError("CSV 表头应为 " + ",".join(FIELDS))
    records = []
    seen = set()
    for line, row in enumerate(reader, start=2):
        if None in row or any(v is None for v in row.values()):
            raise WetLabError(f"第 {line} 行字段数错误或含缺失值")
        subject = row["sample_id"].strip()
        condition = row["condition"].strip()
        replicate = row["replicate"].strip()
        dose = row["dose"].strip()
        batch = row["batch"].strip()
        unit = row["unit"].strip()
        # A blank dose means "this condition carries no dose series", which is
        # a legitimate row, so only the identity fields must be present.
        if not subject or not condition or not replicate or not unit:
            raise WetLabError(f"第 {line} 行缺少样本、条件、重复标识或单位")
        key = (subject, condition, replicate, dose)
        if key in seen:
            raise WetLabError(f"第 {line} 行重复标识冲突")
        seen.add(key)
        if unit != meta["unit"]:
            raise WetLabError(f"第 {line} 行单位与声明不一致")
        try:
            value = float(row["value"].strip())
        except ValueError as exc:
            raise WetLabError(f"第 {line} 行数值无法解析") from exc
        if not math.isfinite(value):
            raise WetLabError(f"第 {line} 行含非有限数值")
        dose_value = None
        if dose:
            try:
                dose_value = float(dose)
            except ValueError as exc:
                raise WetLabError(f"第 {line} 行剂量无法解析") from exc
            if not math.isfinite(dose_value) or dose_value <= 0:
                raise WetLabError(f"第 {line} 行剂量必须为正数")
        records.append(
            {
                "sample_id": subject,
                "condition": condition,
                "dose": dose_value,
                "value": value,
                "unit": unit,
                "replicate": replicate,
                "batch": batch,
                "line": line,
            }
        )
    if not records:
        raise WetLabError("实验数据为空")
    return records


# --------------------------------------------------------------------- analysis


def _group_values(records):
    """Condition -> list of raw values."""
    groups = defaultdict(list)
    for record in records:
        groups[record["condition"]].append(record["value"])
    return groups


def _subject_means(records):
    """Condition -> sample_id -> mean over replicates."""
    per = defaultdict(lambda: defaultdict(list))
    for record in records:
        per[record["condition"]][record["sample_id"]].append(record["value"])
    return {
        condition: {sample: mean(values) for sample, values in samples.items()}
        for condition, samples in per.items()
    }


def _flag_outliers(records):
    """Flag rows whose value is far from their group's median.

    Flagged, never dropped: the report carries both analyses.
    """
    by_group = defaultdict(list)
    for record in records:
        by_group[record["condition"]].append(record)
    flagged = []
    for condition, rows in by_group.items():
        values = [r["value"] for r in rows]
        median = float(np.median(values))
        mad = float(np.median([abs(v - median) for v in values]))
        if mad <= 0:
            continue
        for record in rows:
            score = 0.6745 * abs(record["value"] - median) / mad
            if score > OUTLIER_MAD_CUTOFF:
                flagged.append(
                    {
                        "line": record["line"],
                        "sample_id": record["sample_id"],
                        "condition": condition,
                        "value": record["value"],
                        "robust_z": score,
                    }
                )
    return flagged


def _dose_curves(records):
    """Fit a 4PL per condition when the condition carries a dose series.

    Returns ``(curves, points, failures)``: the fits, the aggregated measurements
    the fits were computed from (so a figure can be drawn from the same numbers),
    and — for every condition with a dose series that could not be fitted — the
    reason. A condition with no dose column at all appears in none of the three.
    """
    by_condition = defaultdict(lambda: defaultdict(list))
    for record in records:
        if record["dose"] is None:
            continue
        by_condition[record["condition"]][record["dose"]].append(record["value"])
    curves = {}
    points = []
    failures = {}
    for condition, doses in by_condition.items():
        series = []
        for dose, values in doses.items():
            series.append((dose, mean(values), len(values)))
        series.sort()
        points.extend(
            {
                "condition": condition,
                "dose": float(dose),
                "mean": float(value),
                "n": int(count),
            }
            for dose, value, count in series
        )
        fit = fit_dose_response([p[0] for p in series], [p[1] for p in series])
        if fit is not None:
            curves[condition] = fit
        else:
            failures[condition] = explain_dose_failure(
                [p[0] for p in series], [p[1] for p in series]
            )
    return curves, points, failures


def _pairwise(conditions, subject_means, records):
    """Every pair of conditions, with a test, an effect size and an interval."""
    from scipy.stats import ttest_ind, mannwhitneyu

    comparisons = []
    raw_groups = _group_values(records)
    for i, a in enumerate(conditions):
        for b in conditions[i + 1:]:
            va = raw_groups[a]
            vb = raw_groups[b]
            if len(va) < 2 or len(vb) < 2:
                continue
            t_stat, p_value = ttest_ind(va, vb, equal_var=False)
            try:
                u_stat, u_p = mannwhitneyu(va, vb, alternative="two-sided")
            except ValueError:
                u_stat, u_p = float("nan"), float("nan")
            effect = hedges_g(va, vb)
            interval = bootstrap_effect(va, vb)
            comparisons.append(
                {
                    "a": a,
                    "b": b,
                    "n_a": len(va),
                    "n_b": len(vb),
                    "mean_a": float(np.mean(va)),
                    "mean_b": float(np.mean(vb)),
                    "difference": float(np.mean(vb) - np.mean(va)),
                    "difference_ci95": interval,
                    "welch_t": float(t_stat),
                    "p_value": float(p_value),
                    "mannwhitney_u": float(u_stat),
                    "mannwhitney_p": float(u_p),
                    "hedges_g": effect["hedges_g"],
                    "hedges_g_ci95": effect["ci95"],
                    "small_effect": effect.get("small_effect"),
                    "significant_after_bh": None,
                }
            )
    if comparisons:
        qvalues = benjamini_hochberg([c["p_value"] for c in comparisons])
        for comparison, q in zip(comparisons, qvalues):
            comparison["q_value"] = q
            comparison["significant_after_bh"] = bool(q < 0.05)
    return comparisons


def analyse(raw, meta):
    """Analyse a long wet-lab table."""
    records = parse_long(raw, meta)
    conditions = sorted({r["condition"] for r in records})
    if len(conditions) < 2:
        raise WetLabError("至少需要两个条件")
    subject_means = _subject_means(records)
    comparisons = _pairwise(conditions, subject_means, records)
    if not comparisons:
        raise WetLabError("条件不足，无法比较")
    flagged = _flag_outliers(records)
    curves, dose_points, dose_failures = _dose_curves(records)
    summary = {
        "schema": "ycg.wetlab-analysis.v1",
        "n_rows": len(records),
        "n_conditions": len(conditions),
        "conditions": conditions,
        "unit": meta["unit"],
        "endpoint": meta.get("endpoint"),
        "layout": "long_csv",
        "comparisons": comparisons,
        "dose_response": curves,
        "dose_curve": dose_points,
        "dose_response_failures": dose_failures,
        "outliers_flagged": flagged,
        "outliers_removed": 0,
        "note": (
            "异常值只标记不删除：outliers_flagged 列出被标记的行，"
            "outliers_removed 恒为 0。上表按全部数据计算。"
        ),
    }
    if flagged:
        # Recompute with the flagged rows excluded, so the reviewer can see
        # whether the conclusion depends on them.
        keep = {f["line"] for f in flagged}
        kept = [r for r in records if r["line"] not in keep]
        if kept:
            kept_groups = _group_values(kept)
            kept_comparisons = _pairwise(conditions, subject_means, kept)
            summary["comparisons_excluding_flagged"] = kept_comparisons
            summary["note"] += (
                " comparisons_excluding_flagged 给出剔除被标记行后的同口径结果，"
                "供研究者判断结论是否依赖这些行；平台不替研究者决定是否剔除。"
            )
    import json

    json.dumps(summary, allow_nan=False)
    return summary
