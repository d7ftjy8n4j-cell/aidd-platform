"""Measure what the two ranking strategies actually retrieve.

The platform claims BM25 + LSA fusion, and says plainly that LSA is **not** a
neural embedding. That claim deserves a number instead of an adjective, so this
module runs a labelled retrieval benchmark over a corpus whose relevance is known
**by construction**: each query has exactly one correct passage, because the corpus
was written to make it so.

What that measures, and what it does not:

* it measures **ranking mechanics** — does the right passage come back first when
  the query shares vocabulary, and does it come back at all when the query is a
  paraphrase that shares none of the key terms;
* it does **not** measure scientific retrieval quality. A constructed corpus has no
  annotation noise, no long tail and no domain jargon drift. Any number here is an
  upper bound on a clean problem, and the document says so.

Two query families are deliberate. ``verbatim`` queries reuse the passage's own
words, which BM25 is built for. ``paraphrase`` queries deliberately avoid the key
term and use a synonym, which is where a lexical index is expected to fail and a
co-occurrence factorisation may claw something back. Reporting the two families
separately is the whole point: one blended number would hide exactly the effect
worth knowing.
"""

import json

from v3 import rag_index, semantic

SCHEMA = "ycg.retrieval-eval.v1"

#: ``(name, text)`` pairs. Each passage is about one topic and repeats its own
#: vocabulary, which is what gives LSA something to factorise.
CORPUS = [
    (
        "egfr-resistance.txt",
        "Acquired resistance to first generation EGFR tyrosine kinase inhibitors "
        "is frequently caused by the T790M gatekeeper substitution in the kinase "
        "domain. Osimertinib, a third generation irreversible inhibitor, retains "
        "activity against T790M positive tumours. Resistance to osimertinib itself "
        "is often mediated by the C797S cysteine substitution, which removes the "
        "covalent anchor. Basket trials reported objective response rates that "
        "varied with the allelic context of the resistance mutation.",
    ),
    (
        "herb-licorice.txt",
        "Licorice root contains glycyrrhizin and the flavonoid liquiritin. "
        "Network pharmacology studies link licorice constituents to inflammatory "
        "bowel disease targets through COX-2 and PPARG. Oral bioavailability of "
        "glycyrrhizin is low, and the compound is largely hydrolysed by gut "
        "bacteria before absorption. Excess intake causes pseudohyperaldosteronism "
        "with hypertension and hypokalaemia.",
    ),
    (
        "docking-basics.txt",
        "Molecular docking searches a receptor binding site for favourable ligand "
        "poses and scores each pose with an empirical function. The search box must "
        "contain the pocket, and receptor protonation must match the intended "
        "physiological state. AutoDock Vina reports a score in kilocalories per "
        "mole that ranks poses within one run; it is not a measured binding "
        "affinity, and it does not transfer across receptors or scoring functions.",
    ),
    (
        "md-stability.txt",
        "A short molecular dynamics simulation solvates the complex, minimises "
        "steric clashes and integrates Newton's equations for a few nanoseconds. "
        "Backbone root mean square deviation indicates whether the fold drifted, "
        "while per residue fluctuation shows which loops moved. A single short "
        "trajectory cannot establish thermodynamic stability, and the radius of "
        "gyration only describes compactness.",
    ),
    (
        "batch-effect.txt",
        "Expression studies processed in more than one batch carry a technical "
        "offset that can dominate the biological contrast. Correcting the offset "
        "requires either balanced design or an explicit model of the batch effect. "
        "Subtracting a per cell mean erases the group difference together with the "
        "offset, which is why the displacement must be estimated against the "
        "group's cross-batch mean instead.",
    ),
    (
        "calibration.txt",
        "A classifier that ranks molecules well may still report probabilities "
        "that no frequency supports. Calibration curves compare predicted "
        "probability against observed frequency across bins; a Brier score "
        "aggregates both sharpness and reliability. Only a held out scaffold split "
        "measures extrapolation to chemotypes absent from training, and a random "
        "split overstates predictive performance.",
    ),
    (
        "screening-alerts.txt",
        "Structural alerts flag substructures associated with assay interference. "
        "PAINS motifs such as rhodanines and catechols frequently act through "
        "aggregation or redox cycling rather than target engagement. A hit that "
        "carries an alert is a reason to re-examine the assay, not proof of an "
        "artefact, and alert filters should never delete a compound silently.",
    ),
    (
        "admet-basics.txt",
        "Oral absorption depends on solubility, permeability and efflux. Lipinski "
        "descriptors count hydrogen bond donors and acceptors, molecular weight and "
        "lipophilicity, and a violation is a caution rather than a rejection. "
        "Clearance and half life determine dosing interval, and plasma protein "
        "binding reduces the free fraction available at the target.",
    ),
]

#: ``(query, expected source, family)``. The verbatim family reuses the passage's
#: own words; the paraphrase family avoids them on purpose.
QUERIES = [
    ("gatekeeper substitution kinase domain irreversible inhibitor", "egfr-resistance.txt", "verbatim"),
    ("glycyrrhizin hydrolysed by gut bacteria before absorption", "herb-licorice.txt", "verbatim"),
    ("search box must contain the pocket empirical function", "docking-basics.txt", "verbatim"),
    ("radius of gyration describes compactness trajectory", "md-stability.txt", "verbatim"),
    ("altered protein shape from a point change blocks drug binding", "egfr-resistance.txt", "paraphrase"),
    ("sweet root compound causing high blood pressure and low potassium", "herb-licorice.txt", "paraphrase"),
    ("shape complementarity scoring places a small molecule in a cavity", "docking-basics.txt", "paraphrase"),
    ("technical shift between processing runs overwhelms the biological signal", "batch-effect.txt", "paraphrase"),
    ("predicted probability versus observed frequency agreement", "calibration.txt", "paraphrase"),
    ("assay interference caused by compound aggregation", "screening-alerts.txt", "paraphrase"),
]

MODES = ("lexical", "hybrid")


def build_corpus():
    """Index the fixture; returned object is what :func:`semantic.rank` expects."""
    return rag_index.build(
        [{"name": name, "text": text} for name, text in CORPUS]
    )


def _first_relevant_rank(hits, expected_source):
    for hit in hits:
        if hit["source"] == expected_source:
            return hit["rank"]
    return None


def evaluate(k=5, modes=MODES):
    """Recall@1/3/5 and MRR per mode, split by query family.

    A query whose passage never appears in the top ``k`` counts as a miss for the
    recall figures and contributes ``1/(k+1)`` to the average reciprocal rank, so a
    miss cannot quietly improve MRR by being dropped.
    """
    index = build_corpus()
    per_query = []
    semantic_meta = None
    for query, expected, family in QUERIES:
        row = {"query": query, "expected": expected, "family": family, "modes": {}}
        for mode in modes:
            result = semantic.rank(index, query, k=k, mode=mode)
            rank = _first_relevant_rank(result["hits"], expected)
            row["modes"][mode] = {
                "rank": rank,
                "reciprocal_rank": 0.0 if rank is None else round(1.0 / rank, 6),
                "effective": result["ranking"]["effective"],
                "top_source": result["hits"][0]["source"] if result["hits"] else None,
            }
            if mode == "hybrid" and semantic_meta is None:
                semantic_meta = result["ranking"].get("semantic")
        per_query.append(row)

    summary = {}
    for mode in modes:
        for family in ("verbatim", "paraphrase", "all"):
            rows = [
                row["modes"][mode]
                for row in per_query
                if family == "all" or row["family"] == family
            ]
            n = len(rows)
            summary[f"{mode}:{family}"] = {
                "n": n,
                "recall@1": round(sum(1 for r in rows if r["rank"] == 1) / n, 4),
                "recall@3": round(
                    sum(1 for r in rows if r["rank"] is not None and r["rank"] <= 3) / n, 4
                ),
                "recall@5": round(
                    sum(1 for r in rows if r["rank"] is not None and r["rank"] <= 5) / n, 4
                ),
                "mrr": round(sum(r["reciprocal_rank"] for r in rows) / n, 4),
            }

    # Diagnosis, so a tie can be explained instead of being shrugged at.
    top1_same = sum(
        1
        for row in per_query
        if row["modes"]["lexical"]["top_source"] == row["modes"]["hybrid"]["top_source"]
    )
    misses = [
        {
            "query": row["query"],
            "family": row["family"],
            "expected": row["expected"],
            "lexical_rank": row["modes"]["lexical"]["rank"],
            "hybrid_rank": row["modes"]["hybrid"]["rank"],
        }
        for row in per_query
        if row["modes"]["lexical"]["rank"] is None
        or row["modes"]["hybrid"]["rank"] is None
    ]
    return {
        "schema": SCHEMA,
        "k": k,
        "n_documents": index["n_documents"],
        "n_chunks": index["n_chunks"],
        "n_queries": len(QUERIES),
        "corpus": "constructed fixture; relevance is correct by construction",
        "not_a_claim_about": (
            "真实文献检索质量。构造语料没有标注噪声、长尾与领域黑话偏移，"
            "这里的数字是干净问题上的上界。"
        ),
        "semantic": semantic_meta,
        "diagnosis": {
            "top1_identical": top1_same,
            "top1_identical_of": len(per_query),
            "misses": misses,
            "note": _diagnosis_note(semantic_meta),
        },
        "summary": summary,
        "queries": per_query,
    }


def _diagnosis_note(semantic_meta):
    """Explain the measured behaviour in terms of the factorisation, not opinion."""
    if not semantic_meta or not semantic_meta.get("available"):
        return "LSA 未参与（见 semantic.reason），本轮只比较词法与退化行为。"
    components = semantic_meta.get("components")
    variance = semantic_meta.get("explained_variance")
    if isinstance(variance, float) and variance > 0.999:
        return (
            f"LSA 用了 {components} 维、解释方差 {variance:.3f}，接近满秩："
            "在这么小的语料上，'语义'视图几乎是精确词项空间的旋转，"
            "没有留给同义泛化的余地。因此本轮的并列是**测量规模的结果**，"
            "不能据此断言 LSA 无用，也不能断言它有用——要下结论需要更大的语料与人工标注。"
        )
    return (
        f"LSA 用了 {components} 维、解释方差 {variance}；"
        "两族差异见上表，未做进一步推断。"
    )


def as_markdown(report):
    """Render the report as the table a reader can check against the schema."""
    lines = [
        "# 检索评估（BM25 vs BM25+LSA 融合）",
        "",
        f"- 语料：{report['n_documents']} 篇 / {report['n_chunks']} 段（{report['corpus']}）",
        f"- 查询：{report['n_queries']} 条，分 verbatim 与 paraphrase 两族，k={report['k']}",
        f"- 口径限制：{report['not_a_claim_about']}",
        "",
        "| 模式:族 | n | recall@1 | recall@3 | recall@5 | MRR |",
        "|---|---|---|---|---|---|",
    ]
    for key, row in report["summary"].items():
        lines.append(
            f"| {key} | {row['n']} | {row['recall@1']:.2f} | {row['recall@3']:.2f} "
            f"| {row['recall@5']:.2f} | {row['mrr']:.3f} |"
        )
    lines += ["", "## 逐条", "", "| 族 | 期望来源 | 查询 | lexical 名次 | hybrid 名次 |", "|---|---|---|---|---|"]
    for row in report["queries"]:
        lines.append(
            f"| {row['family']} | {row['expected']} | {row['query']} "
            f"| {_rank_text(row['modes']['lexical']['rank'])} "
            f"| {_rank_text(row['modes']['hybrid']['rank'])} |"
        )
    diagnosis = report["diagnosis"]
    lines += [
        "",
        "## 诊断",
        "",
        f"- top-1 完全一致：{diagnosis['top1_identical']}/{diagnosis['top1_identical_of']}",
        f"- 两族都检不回的查询：{len(diagnosis['misses'])} 条",
        f"- {diagnosis['note']}",
    ]
    semantic_meta = report.get("semantic") or {}
    if semantic_meta:
        lines.append(
            f"- LSA 记录：backend={semantic_meta.get('backend')} "
            f"components={semantic_meta.get('components')} "
            f"vocabulary={semantic_meta.get('vocabulary')} "
            f"explained_variance={semantic_meta.get('explained_variance')}"
        )
    return "\n".join(lines) + "\n"


def _rank_text(rank):
    return "未检回" if rank is None else str(rank)


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="检索评估：BM25 vs 融合")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--json", action="store_true", help="输出 JSON 而不是 Markdown")
    args = parser.parse_args(argv)
    report = evaluate(k=args.k)
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else as_markdown(report))


if __name__ == "__main__":
    main()
