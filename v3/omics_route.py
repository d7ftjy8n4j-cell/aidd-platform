"""The omics route: expression matrix in, evidence out.

The researcher uploads two files: the expression matrix and the sample-group
table. The platform records both with their digests, runs the analysis that
matches the data type, and hands off what it found with the omics evidence
level.

The route refuses the analysis it cannot do honestly. A count matrix needs a
negative-binomial model for differential expression; the platform does not ship
one, so it says so instead of reporting a t-test p-value that means nothing
on that scale.
"""

import json

from v3 import handoff as ho
from v3 import omics as om


def analyze(state, options, progress, encoded, captures=None):
    """Run the omics analysis over the uploaded matrix and group table."""
    sources = state.setdefault("sources", {})

    matrix_raw, matrix_meta = _require(sources, "expression.csv")
    groups_raw, groups_meta = _require(sources, "samples.csv")

    progress("读取表达矩阵与样本分组")
    frame = om.parse_matrix(matrix_raw)
    groups, batches = om.parse_groups(groups_raw, list(frame.columns))
    data_type = om.detect_data_type(frame)

    progress("数据质量检查（只报告不删除）")
    qc = om.quality_control(frame, groups)
    normalised = om.normalise(frame, data_type)

    batch_report = None
    uncorrected = normalised.copy()
    if (options or {}).get("batch_adjust"):
        progress("按批次去加性偏移（不是 ComBat，诊断写入结果）")
        normalised, batch_report = om.batch_center(normalised, batches, groups)

    progress("主成分分析")
    pca_result = om.pca(normalised)
    # Both states are kept when a correction ran: a reviewer has to be able to
    # see what the correction moved, not just the post-correction picture.
    pca_before = om.pca(uncorrected) if batch_report else None

    progress("差异表达检验" + ("（计数矩阵将被拒绝）" if data_type == "counts" else ""))
    table = om.differential(normalised, groups, data_type)

    gsea_table, gsea_meta = None, {
        "available": False,
        "reason": "未提供 GMT 基因集，未做 GSEA；平台不自带基因集库",
    }
    if "genesets.gmt" in sources:
        progress("按研究者提供的 GMT 基因集做 preranked GSEA")
        sets = om.parse_gmt(sources["genesets.gmt"][0])
        gsea_table, gsea_meta = om.gsea(table, sets)
        gsea_meta["available"] = True
        gsea_meta["source_sha256"] = sources["genesets.gmt"][1].get("sha256")

    progress("与网络药理学靶点集合交叉")
    targets = (options or {}).get("targets") or []
    cross = om.cross_with_targets(table, targets)

    summary = {
        "route": "omics",
        "data_type": data_type,
        "n_features": int(frame.shape[0]),
        "n_samples": int(frame.shape[1]),
        "groups": qc["groups"],
        "batches": sorted({b for b in batches.values() if b}),
        "quality_control": qc,
        "pca": {
            "explained_variance_ratio": pca_result["explained_variance_ratio"],
            "n_components": pca_result["n_components"],
            "state": "after_batch_adjustment" if pca_before else "as_uploaded",
            "before_adjustment": (
                {
                    "explained_variance_ratio": pca_before["explained_variance_ratio"],
                    "n_components": pca_before["n_components"],
                }
                if pca_before
                else None
            ),
        },
        "differential": {
            "n_tested": int(len(table)),
            "n_significant": int(table["significant"].sum()),
            "fdr": om.FDR,
            "log2_fold_change_threshold": om.LFC,
            "test": "Welch t（两组，等方差不假定）",
        },
        "target_cross": cross,
        "batch_adjustment": batch_report,
        "gsea": gsea_meta,
        "source_sha256": {
            "expression.csv": matrix_meta.get("sha256"),
            "samples.csv": groups_meta.get("sha256"),
            "genesets.gmt": (sources.get("genesets.gmt") or (None, {}))[1].get("sha256"),
        },
        "evidence_level": "omics",
        "limitations": [
            (
                "已做批次位移校正（见 batch_adjustment），但**不是 ComBat**："
                "未做方差/尺度校正，未建模协变量，分组只存在于单一批次的样本未校正"
                if batch_report
                else "单次切片分析，未做批次校正；批次名称已记录，"
                "未校正的批次结构可能抬高假阳性"
            ),
            "只有两组比较；多组设计需另行设计",
            "不下载 GEO / Expression Atlas，矩阵由研究者上传",
        ],
    }

    outputs = {}
    if gsea_table is not None:
        outputs["tables/gsea.csv"] = gsea_table.to_csv(
            index=False, lineterminator=chr(10)
        ).encode()
    outputs.update({
        "summary.json": encoded(summary),
        "tables/differential.csv": table.to_csv(index=False, lineterminator="\n").encode(),
        "tables/pca.csv": (
            "\n".join(
                ["sample,pc1,pc2"]
                + [
                    f"{row['sample']},{row['pc1']:.10g},{row['pc2']:.10g}"
                    for row in pca_result["coordinates"]
                ]
            )
            + "\n"
        ).encode(),
        "tables/qc.csv": (
            "\n".join(
                ["item,value"]
                + [
                    f"n_features,{qc['n_features']}",
                    f"n_samples,{qc['n_samples']}",
                    f"features_dropped_incomplete,{qc['features_dropped_incomplete']}",
                    f"features_dropped_low_variance,{qc['features_dropped_low_variance']}",
                    f"missing_fraction,{qc['missing_fraction']}",
                    f"sample_outliers,{len(qc['sample_outliers'])}",
                    f"small_groups,{'|'.join(qc['small_groups'])}",
                ]
            )
            + "\n"
        ).encode(),
        "report.md": _report(summary, table, cross).encode("utf-8"),
    })
    if batch_report:
        # The uncorrected projection and the per-cell offsets sit next to the
        # corrected ones, so "what did the correction do" is answerable from the
        # archive alone.
        outputs["tables/pca_uncorrected.csv"] = _pca_csv(pca_before)
        outputs["tables/batch_cells.csv"] = _batch_cells_csv(batch_report)
    doc = _handoff(outputs, summary, table, cross)
    outputs["handoff.json"] = encoded(doc)

    if captures is not None:
        from v3 import figures

        captures.update(figures.render_omics(table))
        if gsea_table is not None:
            captures.update(figures.gsea(outputs))
    return outputs


def _pca_csv(pca_result):
    """Same layout as ``tables/pca.csv``, for the other state of the matrix."""
    lines = ["sample,pc1,pc2"]
    lines += [
        f"{row['sample']},{row['pc1']:.10g},{row['pc2']:.10g}"
        for row in pca_result["coordinates"]
    ]
    return ("\n".join(lines) + "\n").encode()


def _batch_cells_csv(batch_report):
    """One row per batch × group cell: what was corrected, against what."""
    lines = ["batch,group,n_samples,corrected,reference_batches,mean_abs_offset"]
    offsets = batch_report.get("mean_abs_offset_per_batch") or {}
    for cell in batch_report.get("cells") or []:
        key = (
            f"{cell['batch']}|{cell['group']}"
            if cell.get("group")
            else str(cell["batch"])
        )
        offset = offsets.get(key)
        lines.append(
            ",".join(
                [
                    str(cell["batch"]),
                    str(cell.get("group") or ""),
                    str(cell["n_samples"]),
                    "true" if cell.get("corrected") else "false",
                    "|".join(cell.get("reference_batches") or []),
                    "" if offset is None else f"{float(offset):.6g}",
                ]
            )
        )
    return ("\n".join(lines) + "\n").encode()


def _require(sources, name):
    if name not in sources:
        raise ValueError(f"组学路线需要上传 {name}")
    return sources[name]


def load_uploads(project_id):
    """Load the two uploaded files for the omics route from the project store.

    The expression matrix and the group table are stored content-addressed, so
    the archive can pin the exact bytes that were analysed.
    """
    from v3 import store

    sources = {}
    for name, kind, required in (
        ("expression.csv", "expression", True),
        ("samples.csv", "samples", True),
        # Gene sets are optional: without them the route reports that GSEA was
        # not run instead of substituting a library it does not own.
        ("genesets.gmt", "genesets", False),
    ):
        try:
            raw, meta, sha = store.upload(project_id, kind)
        except ValueError:
            if required:
                raise
            continue
        sources[name] = (
            raw,
            {
                "url": f"upload:{meta.get('source', 'unknown')}",
                "method": "upload",
                "params": {},
                "retrieved_utc": meta.get("created"),
                "sha256": sha,
            },
        )
    return sources


def _report(summary, table, cross):
    lines = [
        "# 表达数据分析 · 待作者审核",
        "",
        f"数据类型：{'原始计数' if summary['data_type'] == 'counts' else '对数尺度'}；"
        f"{summary['n_features']} 个特征 × {summary['n_samples']} 个样本；"
        f"分组 {summary['groups']}。",
        f"QC：缺失比例 {summary['quality_control']['missing_fraction']:.2%}，"
        f"因完整度不足未纳入 {summary['quality_control']['features_dropped_incomplete']} 个特征，"
        f"因方差过低未纳入 {summary['quality_control']['features_dropped_low_variance']} 个特征，"
        f"样本离群 {len(summary['quality_control']['sample_outliers'])} 个。**QC 只报告不删除。**",
        f"PCA 前两个主成分解释方差 "
        f"{summary['pca']['explained_variance_ratio'][0]:.1%} / "
        f"{summary['pca']['explained_variance_ratio'][1]:.1%}"
        + (
            "（校正后；校正前为 "
            f"{summary['pca']['before_adjustment']['explained_variance_ratio'][0]:.1%} / "
            f"{summary['pca']['before_adjustment']['explained_variance_ratio'][1]:.1%}，"
            "两套坐标分别见 tables/pca.csv 与 tables/pca_uncorrected.csv）"
            if summary["pca"].get("before_adjustment")
            else "（未做批次校正）"
        )
        + "。",
        f"差异表达：检验 {summary['differential']['n_tested']} 个特征，"
        f"经 BH 校正（q < {summary['differential']['fdr']}）且 |log2FC| ≥ "
        f"{summary['differential']['log2_fold_change_threshold']} 的显著特征 "
        f"{summary['differential']['n_significant']} 个。",
    ]
    if cross["n_targets"]:
        lines.append(
            f"靶点交叉：{cross['n_overlapping_genes']} 个特征出现在靶点集合中，"
            f"其中 {cross['n_significant_overlapping']} 个同时为差异表达特征。"
            + cross["note"]
        )
    else:
        lines.append("靶点交叉：本次未提供靶点集合，无法交叉。")
    lines += [
        "",
        "**限制**：" + "；".join(summary["limitations"]) + "。",
    ]
    batch = summary.get("batch_adjustment")
    if batch:
        lines.append(
            "批次处理："
            + batch["method"]
            + "；"
            + batch["not"]
            + f"；参与批次 {batch['batches_used']}。"
            + batch.get("confounding_note", "")
        )
        if batch.get("not_separable_samples"):
            lines.append(
                "以下样本所属分组只出现在一个批次，位移与生物学无法分离，故原样未改："
                + "、".join(batch["not_separable_samples"])
                + "。"
            )
        if batch.get("group_mean_max_shift") is not None:
            lines.append(
                "分组总均值的最大位移："
                f"{batch['group_mean_max_shift']:.3g}（应为 0，非 0 说明实现有误）。"
                + (
                    "逐单元校正情况见 tables/batch_cells.csv。"
                    if batch.get("cells")
                    else ""
                )
            )
    gsea = summary.get("gsea") or {}
    if gsea.get("available"):
        lines.append(
            f"GSEA（preranked，{gsea['permutations']} 次置换，种子 {gsea['seed']}）："
            f"输入 {gsea['gene_sets_input']} 个基因集，可检验 {gsea['gene_sets_tested']} 个，"
            f"跳过 {gsea['skipped']}。{gsea['note']}"
        )
    else:
        lines.append("GSEA：" + (gsea.get("reason") or "未做"))

    return "\n".join(lines)


def _handoff(outputs, summary, table, cross):
    top = table.head(3)
    names = "、".join(
        f"{row['feature']}（log2FC {row['log2_fold_change']:+.2f}，q {row['q_value']:.3g}）"
        for _, row in top.iterrows()
    )
    return ho.build(
        "omics",
        {k: v for k, v in outputs.items() if k.endswith((".json", ".csv"))},
        [
            ho.proposition(
                "H1",
                (
                    f"本次差异表达最显著的特征（{names}）在独立样本中可重复"
                    if len(top)
                    else "本次未检出达到阈值的差异表达特征"
                ),
                "若独立样本中这些特征的方向与幅度不能重复，则本命题被否定。",
                "tables/differential.csv",
                levels=["omics"],
            ),
            ho.proposition(
                "H2",
                (
                    f"出现在靶点集合中的 {cross['n_overlapping_genes']} 个特征，"
                    "其中显著者与既有靶点优先级一致"
                ),
                "若显著的重叠特征与既有靶点排序不一致，则本命题被否定。",
                "tables/differential.csv",
                levels=["omics", "database"],
            ),
        ],
        [
            ho.assay_with_design(
                "靶点表达定量（qPCR / Western blot）",
                "检验 H1：差异表达结果能否被独立方法重现",
                "相对表达量与统计区间，含内参与独立重复",
            ),
        ],
        [
            "核对表达矩阵的来源版本、平台与注释版本",
            "核对分组表与实验记录，确认样本身份与批次",
            "审查批次结构：若组别与批次混杂，差异表达结论不成立",
            "确认矩阵类型：计数矩阵不得直接套用参数检验",
            "登记未达阈值的特征与阴性结果",
        ],
        (
            "本次为单次切片分析，未建模批次与协变量；差异表达结果只描述本次数据，"
            "不能替代独立样本验证。"
        ),
        does_not_establish=[
            "平台未执行任何湿实验测量",
            "差异表达只说明统计关联，不说明因果或机制",
            "组学证据不得与计算结果相加为单一结论",
        ],
        context={
            "n_features": summary["n_features"],
            "n_samples": summary["n_samples"],
            "n_significant": summary["differential"]["n_significant"],
            "n_overlapping_genes": cross["n_overlapping_genes"],
        },
    )
