"""Human licorice–T2D STRING and gene-set evidence using the pinned Pharm-Lab engine."""

import pandas as pd
from lab import analysis, research


def analyze(state, settings, progress, encoded):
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
    return outputs
