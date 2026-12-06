"""Human licorice–T2D STRING and gene-set evidence using the pinned Pharm-Lab engine."""

import pandas as pd
from lab import analysis, research


def analyze(state, settings, progress, encoded, captures=None):
    threshold = settings.get("ppi_min", 700)
    background = settings.get("background", "library")
    if (
        type(threshold) is not int
        or not 150 <= threshold <= 1000
        or background not in ("library", "drug")
    ):
        raise ValueError("STRING 阈值或富集背景无效")
    progress("读取人类蛋白映射、甘草与 DOID:9352 疾病关联")
    raw = research.components(state)
    state["compounds"] = raw[raw.passed.eq(1)].copy()
    drug, drug_audit = research.drug_evidence(state)
    disease, disease_audit = research.disease_evidence(state)
    shared = analysis.overlap(drug, disease)["shared"]
    progress("解析 STRING 人类标识并计算功能关联网络")
    mapping, unfiltered = research.string_network(state, shared)
    graph, edges = analysis.ppi_graph(shared, unfiltered[unfiltered.score >= threshold])
    ranking = analysis.rank_nodes(graph)
    progress("计算 GO 和 KEGG 单侧超几何检验及分库 BH 校正")
    annotations = research.annotations(state)
    if background == "drug":
        annotations = annotations[annotations.gene.isin(drug.gene)]
    enrichment = analysis.enrichment(shared, annotations)
    tables = {
        "raw": raw,
        "compounds": state["compounds"],
        "drug": drug,
        "drug_audit": drug_audit,
        "disease": disease,
        "disease_audit": disease_audit,
        "intersection": pd.DataFrame({"gene": shared}),
        "target_sets": _target_sets(drug, disease),
        "string_mapping": mapping,
        "ppi_edges": edges,
        "ranking": ranking,
        "background_genes": annotations[["collection", "gene"]].drop_duplicates(),
        "enrichment": enrichment,
    }
    outputs = {
        f"tables/{name}.csv": df.to_csv(index=False, lineterminator="\n").encode()
        for name, df in tables.items()
    }
    groups = {}
    for name, rows in enrichment.groupby("collection"):
        groups[name] = {
            "tested": len(rows),
            "q_lt_005": int((rows.q_value < 0.05).sum()),
            "background_n": int(rows.N.iloc[0]),
            "annotated_input": int(rows.n.iloc[0]),
        }
    summary = {
        "route": "network",
        "herb": "甘草",
        "doid": "DOID:9352",
        "input_genes": len(shared),
        "mapped": int(mapping.status.eq("matched").sum()),
        "edges": len(edges),
        "isolated": sum(d == 0 for _, d in graph.degree()),
        "ppi_min": threshold,
        "background": background,
        "collections": groups,
    }
    outputs["experiment.json"] = encoded(
        {
            **state["case"],
            "dataset": "public-human-v1",
            "pipeline_version": 2,
            "taxon": 9606,
            "ppi_min_0_1000": threshold,
            "background_mode": background,
            "string_network_type": "functional",
            "correction": "BH within each library",
            "sources": {name: m for name, (_, m) in state["sources"].items()},
        }
    )
    outputs["summary.json"] = encoded(summary)
    report = [
        f"# 甘草与 2 型糖尿病 · 网络与富集\n",
        f"{len(shared)} 个交集基因中有 {summary['mapped']} 个通过 STRING 身份核对。阈值 {threshold}/1000 下有 {len(edges)} 条功能关联边，保留 {summary['isolated']} 个孤立节点。",
        "按节点度、介数和接近中心性的平均名次排序。功能关联可包含间接关系。",
        "背景为各库全部注释基因。"
        if background == "library"
        else "背景限于入选成分的可映射靶点与各库注释的交集。",
    ]
    for name, g in groups.items():
        report.append(
            f"{name} 检验 {g['tested']} 项，背景 {g['background_n']} 个基因，纳入交集 {g['annotated_input']} 个，分库 BH q < 0.05 共 {g['q_lt_005']} 项。"
        )
    report.append(
        "校正纳入零命中条目。富集提示值得复核的功能关联，不能确定因果或疗效。"
    )
    outputs["report.md"] = "\n\n".join(report).encode()
    from v3 import handoff as ho

    doc = network_handoff(outputs, summary, ranking, enrichment, groups)
    ho.attach_levels(outputs, doc)
    outputs["handoff.json"] = encoded(doc)
    if captures is not None:
        from v3 import figures

        captures.update(figures.render("network", outputs))
    return outputs


def network_handoff(outputs, summary, ranking, enrichment, groups):
    """Turn the computed network and enrichment evidence into a reviewable handoff.

    Every proposition cites an artifact that ships in the same archive, so the
    reviewer can re-derive the numbers. No protocol, dose or sample size is
    invented here: those require the laboratory's own design.
    """
    from v3 import handoff as ho

    top = [str(g) for g in ranking.gene.head(3)]
    sig_kegg = enrichment[
        (enrichment.collection == "KEGG") & (enrichment.q_value < 0.05)
    ].sort_values("q_value")
    sig_go = enrichment[
        (enrichment.collection == "GO") & (enrichment.q_value < 0.05)
    ].sort_values("q_value")
    lead_pathway = str(sig_kegg.label.iloc[0]) if len(sig_kegg) else None
    lead_go = str(sig_go.label.iloc[0]) if len(sig_go) else None

    propositions = [
        ho.proposition(
            "H1",
            f"在疾病相关体系中，{('、'.join(top))} 等核心靶点的表达或活性相对对照发生改变。"
            if top
            else "在疾病相关体系中，核心靶点的表达或活性相对对照发生改变。",
            "若在预设条件下这些靶点与对照无可重复差异，则本命题被否定。",
            "tables/ranking.csv",
            levels=["database"],
        ),
        ho.proposition(
            "H2",
            f"甘草处理可调节 {lead_pathway} 通路的活性（该通路在本次 KEGG 富集中 q 值最小）。"
            if lead_pathway
            else "甘草处理可调节本次富集最显著的通路活性。",
            "若该通路的读出在预设条件下不受处理影响，则本命题被否定。",
            "tables/enrichment.csv",
            levels=["database"],
        ),
    ]
    if lead_go:
        propositions.append(
            ho.proposition(
                "H3",
                f"本次 GO 富集最显著的过程「{lead_go}」在实验体系中可被观察到相应变化。",
                "若相应过程的功能读出无可重复变化，则本命题被否定。",
                "tables/enrichment.csv",
                levels=["database"],
            )
        )
    propositions.append(
        ho.proposition(
            "H4",
            "本次拓扑排序给出的核心靶点优先级与独立实验证据的优先级一致。",
            "若实验证据给出的优先级与本排序不一致，则本命题被否定。",
            "tables/ranking.csv",
            levels=["database"],
        )
    )

    assays = [
        ho.assay_with_design(
            "靶点表达定量（qPCR / Western blot）",
            "检验 H1：核心靶点在疾病模型与对照间的表达差异",
            "相对表达量与统计区间，含内参与独立重复",
        ),
        ho.assay_with_design(
            "通路活性读出（如磷酸化蛋白或报告基因）",
            "检验 H2/H3：显著富集通路是否受处理调节",
            "通路关键节点的磷酸化或转录活性",
        ),
        ho.assay_with_design(
            "细胞活性（viability / proliferation）",
            "确认处理浓度不以致细胞毒性混淆通路效应",
            "剂量-反应曲线与半数抑制浓度区间",
        ),
    ]

    return ho.build(
        "network",
        {k: v for k, v in outputs.items() if k.endswith((".json", ".csv"))},
        propositions,
        assays,
        [
            "核对药材批次、提取方法与成分含量，确认与 TCMSP 记录的对应关系",
            "确认 STRING 边为功能关联而非直接物理作用，避免过度解释网络拓扑",
            "预先约定主要终点、阳性与溶剂对照、独立重复与区间估计",
            "审核富集背景选择与多重检验范围是否与结论表述一致",
            "登记不符合预期的结果与失败重复，不得只报告显著条目",
        ],
        "交集基因数、网络边数与富集条目均依赖所选数据库版本、阈值与背景。"
        "样本量需依据预实验变异与目标效应另行评估；本文件不提供剂量与分组方案。",
        does_not_establish=[
            "平台不具备实验设备，未执行任何测量",
            "STRING 功能关联、拓扑中心性与超几何富集不能证明物理结合或因果",
            "本交接不是实验方案，样本量、剂量与对照需由研究者设计",
        ],
        context={
            "input_genes": summary["input_genes"],
            "mapped": summary["mapped"],
            "edges": summary["edges"],
            "ppi_min": summary["ppi_min"],
            "background": summary["background"],
            "go_q_lt_005": groups.get("GO", {}).get("q_lt_005"),
            "kegg_q_lt_005": groups.get("KEGG", {}).get("q_lt_005"),
        },
    )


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
