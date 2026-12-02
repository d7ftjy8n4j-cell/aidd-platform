"""Omics-Lab: expression-matrix QC, PCA, differential analysis, target cross.

What this module does:

* reads an expression matrix (genes × samples) and a sample-group table;
* runs quality control and reports what it found rather than silently
  cleaning;
* normalises the data according to what the data **is** — a count matrix and
  a log-scale matrix are handled differently, and a count matrix is not fed to
  a t-test;
* projects the samples with PCA;
* tests for differential expression with a test that matches the data type,
  with Benjamini-Hochberg correction;
* draws a volcano plot and a heatmap;
* crosses the differential genes with the network-pharmacology target set.

What it deliberately does not do:

* it does not download data from GEO or Expression Atlas. The researcher
  uploads the matrix; the platform records its digest and treats it as the
  evidence;
* it does not apply a t-test to raw counts. Counts need a negative-binomial
  model; the platform does not ship one, so it refuses the analysis and says
  so rather than producing a p-value that means nothing;
* it does not drop genes without saying so — every filter is counted and
  reported.

Batch and covariate handling is recorded, not modelled: the summary states
the batches present and warns that uncorrected batch structure can inflate
false positives.
"""

import csv
import io
import math
import re

import numpy as np
import pandas as pd
from scipy import stats

#: Minimum fraction of samples that must carry a value for a gene to be kept.
MIN_COMPLETENESS = 0.8

#: A sample is flagged as an outlier when its total signal deviates from the
#: cohort median by more than this many median absolute deviations.
SAMPLE_OUTLIER_MAD = 3.0

#: Genes whose variance across samples is below this fraction of the mean are
#: treated as uninformative.
MIN_RELATIVE_VARIANCE = 1e-6

#: Significance threshold after BH correction.
FDR = 0.05

#: Log2 fold-change threshold for calling a gene differential.
LFC = 1.0


class OmicsError(ValueError):
    """The expression data cannot be analysed honestly."""


# ---------------------------------------------------------------- parsing


def parse_matrix(raw):
    """Read the expression matrix.

    The first column holds the feature identifiers (gene symbols or probe
    ids); the remaining columns are samples. Delimiter is inferred from the
    header so both CSV and TSV work.
    """
    text = raw.decode("utf-8-sig")
    sample_lines = [ln for ln in text.splitlines() if ln.strip()]
    if not sample_lines:
        raise OmicsError("表达矩阵为空")
    header = sample_lines[0]
    delimiter = "\t" if header.count("\t") >= header.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise OmicsError("表达矩阵至少需要表头与一行数据")
    header_cells = [c.strip() for c in rows[0]]
    if len(header_cells) < 2:
        raise OmicsError("表达矩阵至少需要特征列与一个样本列")
    feature_col = header_cells[0]
    samples = header_cells[1:]
    if len(set(samples)) != len(samples):
        raise OmicsError("表达矩阵存在重名样本列")
    records = {}
    order = []
    for index, row in enumerate(rows[1:], start=2):
        if len(row) != len(header_cells):
            raise OmicsError(f"第 {index} 行列数与表头不一致")
        feature = row[0].strip()
        if not feature:
            raise OmicsError(f"第 {index} 行缺少特征标识")
        if feature in records:
            raise OmicsError(f"第 {index} 行特征标识重复：{feature}")
        values = []
        for cell in row[1:]:
            cell = cell.strip()
            if cell == "":
                values.append(np.nan)
                continue
            try:
                values.append(float(cell))
            except ValueError as exc:
                raise OmicsError(f"第 {index} 行数值无法解析：{cell!r}") from exc
        records[feature] = values
        order.append(feature)
    frame = pd.DataFrame.from_dict(records, orient="index")
    frame = frame.reindex(order)
    frame.columns = samples
    frame.index.name = feature_col
    return frame


def parse_groups(raw, samples=None):
    """Read the sample-group table: `sample,group[,batch]`.

    `samples` is the set of samples the matrix declares. When it is given,
    the table must cover exactly those samples; when it is ``None`` the table
    is only checked for its own shape, which is what an upload can know
    before the matrix arrives.
    """
    text = raw.decode("utf-8-sig")
    delimiter = "\t" if text.splitlines()[0].count("\t") >= text.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    fields = [f.strip() for f in (reader.fieldnames or [])]
    if "sample" not in fields or "group" not in fields:
        raise OmicsError("分组表须含 sample 与 group 两列（可另加 batch）")
    groups = {}
    batches = {}
    for row in reader:
        sample = (row.get("sample") or "").strip()
        group = (row.get("group") or "").strip()
        if not sample or not group:
            raise OmicsError("分组表存在缺少 sample 或 group 的行")
        if sample in groups:
            raise OmicsError(f"分组表存在重复样本：{sample}")
        groups[sample] = group
        batches[sample] = (row.get("batch") or "").strip()
    if samples is None:
        return groups, batches
    missing = [s for s in samples if s not in groups]
    if missing:
        raise OmicsError(f"分组表缺少 {len(missing)} 个矩阵中的样本")
    extra = [s for s in groups if s not in samples]
    if extra:
        raise OmicsError(f"分组表含矩阵中不存在的样本：{extra[:5]}")
    return groups, batches


def detect_data_type(frame):
    """Decide whether the matrix holds counts or log-scale values.

    Counts are non-negative integers; a log-scale matrix has values that are
    not all integers, or that go below zero. The distinction decides which
    normalisation and which test are legitimate.
    """
    values = frame.to_numpy(dtype=float)
    finite = values[np.isfinite(values)]
    if finite.size == 0:
        raise OmicsError("表达矩阵没有任何有效数值")
    if finite.min() < 0:
        raise OmicsError("表达矩阵含负值，无法判定为计数或对数尺度")
    if np.all(finite == np.floor(finite)):
        return "counts"
    return "log"


# --------------------------------------------------------------------- QC


def quality_control(frame, groups):
    """Report the data's condition before anything is done to it."""
    values = frame.to_numpy(dtype=float)
    per_gene_missing = 1.0 - np.isfinite(values).mean(axis=1)
    keep_completeness = per_gene_missing <= (1.0 - MIN_COMPLETENESS)
    per_gene_mean = np.nanmean(values, axis=1)
    per_gene_std = np.nanstd(values, axis=1, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        relative_variance = np.where(
            np.abs(per_gene_mean) > 0, per_gene_std / np.abs(per_gene_mean), 0.0
        )
    keep_variance = relative_variance > MIN_RELATIVE_VARIANCE

    totals = np.nansum(values, axis=0)
    positive = totals[np.isfinite(totals) & (totals > 0)]
    sample_outliers = []
    if positive.size >= 3:
        median = float(np.median(positive))
        mad = float(np.median(np.abs(positive - median)))
        if mad > 0:
            for index, total in enumerate(totals):
                if not math.isfinite(total):
                    sample_outliers.append(
                        {"sample": frame.columns[index], "reason": "总信号为非有限值"}
                    )
                    continue
                score = 0.6745 * abs(total - median) / mad
                if score > SAMPLE_OUTLIER_MAD:
                    sample_outliers.append(
                        {
                            "sample": frame.columns[index],
                            "reason": "总信号偏离队列中位数过远",
                            "robust_z": score,
                            "total_signal": float(total),
                        }
                    )
    group_sizes = {}
    for group in groups.values():
        group_sizes[group] = group_sizes.get(group, 0) + 1
    small_groups = [g for g, n in group_sizes.items() if n < 3]
    return {
        "n_features": int(frame.shape[0]),
        "n_samples": int(frame.shape[1]),
        "groups": group_sizes,
        "small_groups": small_groups,
        "features_dropped_incomplete": int((~keep_completeness).sum()),
        "features_dropped_low_variance": int((~keep_variance).sum()),
        "missing_fraction": round(float(np.mean(~np.isfinite(values))), 6),
        "sample_outliers": sample_outliers,
        "rules": {
            "min_completeness": MIN_COMPLETENESS,
            "min_relative_variance": MIN_RELATIVE_VARIANCE,
            "sample_outlier_mad": SAMPLE_OUTLIER_MAD,
        },
        "note": (
            "QC 只报告不删除：样本离群与低信息基因均已在计数中给出，"
            "是否剔除由研究者决定。"
        ),
    }


def normalise(frame, data_type):
    """Normalise according to the data type.

    Counts: counts per million with a log2 transform (prior count 1).
    Log-scale: median centring per gene.
    """
    values = frame.to_numpy(dtype=float)
    if data_type == "counts":
        totals = np.nansum(values, axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            cpm = np.where(
                totals[:, None] > 0, values / totals[:, None] * 1e6, np.nan
            )
        return pd.DataFrame(
            np.log2(cpm + 1.0), index=frame.index, columns=frame.columns
        )
    centre = np.nanmedian(values, axis=1, keepdims=True)
    return pd.DataFrame(values - centre, index=frame.index, columns=frame.columns)


# ------------------------------------------------------------------- PCA


def pca(frame, n_components=2):
    """Project the samples and report the explained variance."""
    from sklearn.decomposition import PCA

    values = frame.to_numpy(dtype=float).T  # samples × genes
    columns = list(frame.columns)
    finite = np.isfinite(values).all(axis=1)
    if finite.sum() < 3:
        raise OmicsError("可用于 PCA 的样本不足 3 个")
    values = values[finite]
    columns = [c for c, ok in zip(columns, finite) if ok]
    if values.shape[1] < 2:
        raise OmicsError("可用于 PCA 的基因不足 2 个")
    components = min(n_components, values.shape[0] - 1, values.shape[1])
    model = PCA(n_components=components, random_state=0).fit(values)
    scores = model.transform(values)
    return {
        "samples": columns,
        "coordinates": [
            {"sample": column, "pc1": float(scores[i, 0]),
             "pc2": float(scores[i, 1]) if components > 1 else 0.0}
            for i, column in enumerate(columns)
        ],
        "explained_variance_ratio": [float(v) for v in model.explained_variance_ratio_],
        "n_components": components,
    }


# ---------------------------------------------------------- differential


def differential(frame, groups, data_type):
    """Test for differential expression, with a test that fits the data.

    A count matrix is refused: differential expression on counts needs a
    negative-binomial model, which the platform does not ship. Reporting a
    t-test p-value for counts would be a number without meaning.
    """
    if data_type == "counts":
        raise OmicsError(
            "计数矩阵不能直接套用参数检验：差异表达在计数尺度上需要负二项模型，"
            "本平台未提供该模型。请先转换为对数尺度（如 log2 CPM）后再导入，"
            "或改用具备负二项模型的分析流程。"
        )
    labels = sorted(set(groups.values()))
    if len(labels) != 2:
        raise OmicsError(f"当前只支持两组比较，收到 {len(labels)} 组：{labels}")
    a_label, b_label = labels
    a_cols = [c for c in frame.columns if groups[c] == a_label]
    b_cols = [c for c in frame.columns if groups[c] == b_label]
    if len(a_cols) < 2 or len(b_cols) < 2:
        raise OmicsError("每组至少需要 2 个样本")
    rows = []
    for feature in frame.index:
        a = frame.loc[feature, a_cols].to_numpy(dtype=float)
        b = frame.loc[feature, b_cols].to_numpy(dtype=float)
        if not (np.isfinite(a).all() and np.isfinite(b).all()):
            continue
        mean_a = float(a.mean())
        mean_b = float(b.mean())
        lfc = mean_b - mean_a
        try:
            stat, p_value = stats.ttest_ind(a, b, equal_var=False)
        except ValueError:
            continue
        if not math.isfinite(float(p_value)):
            continue
        rows.append(
            {
                "feature": feature,
                "mean_a": mean_a,
                "mean_b": mean_b,
                "log2_fold_change": lfc,
                "t": float(stat),
                "p_value": float(p_value),
            }
        )
    if not rows:
        raise OmicsError("没有可检验的基因")
    table = pd.DataFrame(rows)
    table["q_value"] = _bh(table["p_value"].to_numpy())
    table["significant"] = (table["q_value"] < FDR) & (
        table["log2_fold_change"].abs() >= LFC
    )
    table = table.sort_values(
        ["q_value", "log2_fold_change"], ascending=[True, False]
    ).reset_index(drop=True)
    return table


def _bh(pvalues):
    """Benjamini-Hochberg adjusted q-values."""
    values = np.asarray(pvalues, dtype=float)
    n = len(values)
    order = np.argsort(values, kind="stable")
    ranked = values[order]
    adjusted = ranked * n / np.arange(1, n + 1)
    for i in range(n - 2, -1, -1):
        adjusted[i] = min(adjusted[i], adjusted[i + 1])
    adjusted = np.clip(adjusted, 0.0, 1.0)
    out = np.empty(n, dtype=float)
    out[order] = adjusted
    return out


def cross_with_targets(table, targets):
    """Cross the differential genes with the network-pharmacology target set."""
    if not targets:
        return {
            "n_targets": 0,
            "n_overlapping_genes": 0,
            "overlapping_genes": [],
            "significant_overlapping_genes": [],
            "note": "本次未提供靶点集合，无法交叉。",
        }
    known = {str(t).strip().upper() for t in targets if str(t).strip()}
    table = table.copy()
    table["in_target_set"] = table["feature"].astype(str).str.upper().isin(known)
    overlapping = table[table["in_target_set"]]
    significant = overlapping[overlapping["significant"]]
    return {
        "n_targets": len(known),
        "n_overlapping_genes": int(len(overlapping)),
        "overlapping_genes": overlapping["feature"].tolist(),
        "n_significant_overlapping": int(len(significant)),
        "significant_overlapping_genes": significant["feature"].tolist(),
        "note": (
            "交叉只说明基因出现在靶点集合中，不说明该基因是靶点；"
            "富集与因果关系须另行检验。"
        ),
    }


# ------------------------------------------------------------------ figures


def volcano(table, fdr=FDR, lfc=LFC):
    """Volcano plot of the differential results."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from v3.figures import PALETTE, apply_style

    apply_style()
    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    q = table["q_value"].clip(lower=1e-300).to_numpy(dtype=float)
    colours = [
        PALETTE["warn"] if row.significant else PALETTE["muted"] for row in table.itertuples()
    ]
    ax.scatter(
        table["log2_fold_change"],
        -np.log10(q),
        c=colours,
        s=16,
        alpha=0.75,
        edgecolor="none",
    )
    ax.axhline(-math.log10(fdr), color=PALETTE["primary"], linestyle="--", linewidth=0.9)
    ax.axvline(-lfc, color=PALETTE["primary"], linestyle=":", linewidth=0.8)
    ax.axvline(lfc, color=PALETTE["primary"], linestyle=":", linewidth=0.8)
    ax.set_xlabel("log2 fold change (B - A)")
    ax.set_ylabel("-log10 BH q")
    ax.set_title(
        f"Differential expression (n={len(table)}, "
        f"significant={int(table['significant'].sum())})"
    )
    return fig


def heatmap(table, n_top=25):
    """Heatmap of the strongest differential features."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import TwoSlopeNorm

    from v3.figures import PALETTE, apply_style

    apply_style()
    top = table.head(n_top).copy()
    if top.empty:
        raise OmicsError("没有可用于热图的特征")
    matrix = top[
        ["log2_fold_change", "p_value", "q_value"]
    ].to_numpy(dtype=float)
    # p and q live on different scales; a signed log makes them comparable.
    matrix[:, 1] = -np.log10(np.clip(matrix[:, 1], 1e-300, None))
    matrix[:, 2] = -np.log10(np.clip(matrix[:, 2], 1e-300, None))
    fig, ax = plt.subplots(figsize=(7.2, 0.28 * len(top) + 1.6))
    image = ax.imshow(matrix, aspect="auto", cmap="RdBu_r")
    ax.set_yticks(range(len(top)))
    ax.set_yticklabels(top["feature"], fontsize=6)
    ax.set_xticks(range(3))
    ax.set_xticklabels(["log2 FC", "-log10 p", "-log10 q"])
    ax.set_title(f"Top {len(top)} features by adjusted p-value")
    ax.grid(False)
    fig.colorbar(image, ax=ax, shrink=0.6)
    return fig
