"""The literature route: search, check the identifiers, hand off what was found.

This route answers the first step of the research mainline — *what is already
known, and how confident can we be about that?* It deliberately stops at the
level the platform can actually support:

* it retrieves **bibliographic records and abstracts** from Europe PMC;
* it verifies every identifier against the response it came from;
* it labels each citation by the kind of claim it can support;
* it states, in the report and in the handoff, that **no full text was read**.

It does not claim a research gap exists. A gap is a judgement about what is
missing, and the platform has no basis for one from a title list; what it can
offer is the retrieved set with its boundaries visible, so a researcher can
make that judgement themselves.
"""

import csv
import io
import json

from v3 import handoff as ho
from v3 import rag


def load_papers(project_id):
    """Load every uploaded paper for the literature route, content-addressed."""
    import json as _json

    from v3 import store
    from v3.science import digest

    papers = []
    for raw, meta, sha in store.uploads(project_id, "paper"):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        papers.append({"name": meta.get("name") or sha[:12], "text": text,
                       "pmid": meta.get("pmid"), "doi": meta.get("doi")})
    if not papers:
        return {}
    payload = _json.dumps(papers, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {
        "papers.json": (
            payload,
            {
                "url": "upload:local-papers",
                "method": "upload",
                "params": {"count": len(papers)},
                "retrieved_utc": None,
                "sha256": digest(payload),
            },
        )
    }


def analyze(state, options, progress, encoded):
    """Retrieve literature for the research question and package it.

    `options` may carry `search_term` (defaults to the question) and
    `page_size` (defaults to 25, capped at 50).
    """
    question = state.get("question") or state.get("case", {}).get("question") or ""
    term = (options or {}).get("search_term") or question
    page_size = int((options or {}).get("page_size", 25))

    progress("按研究问题检索 Europe PMC 题录")
    url = rag.query(term, page_size=page_size)
    raw, meta = state["fetcher"](url)

    # The raw bytes are the evidence. Keep them under a stable name so the
    # archive can hash them and a reviewer can re-derive the citation list.
    sources = state.setdefault("sources", {})
    sources["europepmc.json"] = (raw, meta)

    payload = json.loads(raw.decode("utf-8"))
    records = (payload.get("resultList") or {}).get("result") or []
    citations = rag.parse_response(raw)
    # Every citation must be traceable to this response.
    rag.verify(citations, records)

    progress(f"核对 {len(citations)} 条引用的 PMID / DOI")
    summary = rag.summarise(citations)

    # Uploaded papers are indexed locally. Ranking fuses BM25 with LSA over the
    # same tokens, so the labels say "LSA" and never "neural embedding".
    from v3 import rag_index, semantic

    local = None
    passages = []
    papers_raw = state["sources"].get("papers.json")
    if papers_raw:
        papers = json.loads(papers_raw[0].decode("utf-8"))
        progress(f"为用户上传的 {len(papers)} 篇文献建立本地索引（BM25 + LSA）")
        try:
            index = rag_index.build(papers)
            ranked = semantic.rank(index, term, k=rag_index.DEFAULT_K)
            passages = ranked["hits"]
            local = {**rag_index.summarise(index), "query": term[: rag.MAX_QUERY],
                     "n_hits": len(passages), "ranking": ranked["ranking"]}
        except (rag_index.RagError, semantic.SemanticError) as exc:
            local = {"available": False, "reason": str(exc)}

    rows = [
        {
            "index": c["index"],
            "pmid": c["pmid"] or "",
            "doi": c["doi"] or "",
            "title": c["title"],
            "authors": c["authors"],
            "journal": c["journal"],
            "year": c["year"],
            "claim_type": c["claim_type"],
            "evidence_level": c["evidence_level"],
            "abstract_available": c["abstract_available"],
            "open_access": c["open_access"],
            "url": c["url"] or "",
        }
        for c in citations
    ]

    outputs = {
        "summary.json": encoded(
            {
                "route": "literature",
                "search_term": term[: rag.MAX_QUERY],
                "query_url": url,
                "source": "Europe PMC REST search",
                "retrieved_utc": meta.get("retrieved_utc"),
                "source_sha256": meta.get("sha256"),
                "n_citations": len(citations),
                "by_claim_type": summary["by_claim_type"],
                "with_abstract": summary["with_abstract"],
                "open_access": summary["open_access"],
                "retracted_or_corrected": summary["retracted_or_corrected"],
                "full_text_obtained": False,
                "evidence_level": rag.EVIDENCE_LEVEL,
                "note": summary["note"],
                "local_literature_index": local,
            }
        ),
        "tables/citations.csv": _csv(rows),
        **(
            {"tables/passages.csv": _passages_csv(passages)}
            if passages
            else {}
        ),
        "report.md": _report(term, url, citations, summary, meta).encode("utf-8"),
    }
    if local and passages:
        heading = chr(10) + '## 本地文献（用户上传）' + chr(10) + chr(10)
        outputs['report.md'] += heading.encode('utf-8')
        mode = (local.get("ranking") or {}).get("effective", "lexical")
        tail = (
            f"对 {local['n_documents']} 篇上传文献建立本地索引（BM25 + LSA，本次生效 {mode}），"
            f"命中 {len(passages)} 段。LSA 是词分布语义，**不是神经语义检索**，"
            "更不是神经嵌入：同义改写只能部分召回。每条命中都带 chunk_id 与来源文件，"
            "可在 tables/passages.csv 回溯原文段落。" + chr(10)
        )
        outputs['report.md'] += tail.encode('utf-8')
    outputs["handoff.json"] = encoded(_handoff(outputs, citations, summary))
    return outputs


def _passages_csv(passages):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(("rank", "score", "chunk_id", "source", "text"))
    for passage in passages:
        writer.writerow(
            (passage["rank"], passage["score"], passage["chunk_id"],
             passage["source"], passage["text"])
        )
    return buf.getvalue().encode("utf-8")


def _csv(rows):
    """Write the citation table with the stdlib writer.

    Titles and abstracts contain commas, quotes and HTML entities; hand-built
    CSV would corrupt them, so the stdlib writer does the quoting.
    """
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(_HEADER)
    for row in rows:
        writer.writerow([row[h] for h in _HEADER])
    return buf.getvalue().encode("utf-8")


_HEADER = (
    "index",
    "pmid",
    "doi",
    "title",
    "authors",
    "journal",
    "year",
    "claim_type",
    "evidence_level",
    "abstract_available",
    "open_access",
    "url",
)


def _report(term, url, citations, summary, meta):
    lines = [
        "# 文献检索结果 · 待作者审核",
        "",
        f"检索词：{term[: rag.MAX_QUERY]}",
        f"来源：Europe PMC REST search（{url}）",
        f"抓取时间：{meta.get('retrieved_utc', '未记录')}；原始响应 SHA-256 {meta.get('sha256', '未记录')}",
        "",
        f"本次取得 {summary['n']} 条题录，其中 {summary['with_abstract']} 条带摘要、"
        f"{summary['open_access']} 条开放获取、{summary['retracted_or_corrected']} 条带撤稿或更正标记。",
        "按声明类型：" + "、".join(
            f"{k} {v} 条" for k, v in sorted(summary["by_claim_type"].items())
        ) or "按声明类型：无",
        "",
        "**边界**：本次只取得题录与摘要元数据，未获取任何全文；不得表述为已读全文。"
        "每条引用的 PMID / DOI 均来自本次响应，可用 tables/citations.csv 逐条核对。",
        "**本结果不判断研究空白**——空白与否取决于研究者的领域判断，平台只提供可核查的检索集合。",
    ]
    if citations:
        lines += ["", "## 前 10 条", ""]
        for c in citations[:10]:
            ident = f"PMID {c['pmid']}" if c["pmid"] else f"DOI {c['doi']}"
            lines.append(f"{c['index']}. [{c['claim_type']}] {c['title']} — {ident}")
    return "\n".join(lines)


def _handoff(outputs, citations, summary):
    """Hand off the retrieved set with its literature evidence level."""
    from v3.science import digest

    evidence = {k: v for k, v in outputs.items() if k.endswith((".json", ".csv"))}
    top = citations[:3]
    names = "；".join(
        f"{c['title'][:60]}（PMID {c['pmid'] or '无'} / {c['claim_type']}）" for c in top
    )
    return ho.build(
        "literature",
        evidence,
        [
            ho.proposition(
                "H1",
                (
                    f"本次检索到的代表性文献（{names}）所述的研究结论适用于本研究问题"
                    if names
                    else "本次检索未取得可引用的文献记录"
                ),
                (
                    "若阅读全文后发现这些文献的研究对象、终点或物种与本研究问题不一致，"
                    "则该命题被否定。"
                ),
                "tables/citations.csv",
                levels=[rag.EVIDENCE_LEVEL],
            ),
            ho.proposition(
                "H2",
                (
                    f"本次检索覆盖了该问题的 {summary['n']} 条题录，"
                    "其中撤稿或更正记录占 "
                    f"{summary['retracted_or_corrected']} 条"
                ),
                "若存在覆盖本研究问题但未被本次检索式命中的关键文献，则检索覆盖不足，本命题被否定。",
                "tables/citations.csv",
                levels=[rag.EVIDENCE_LEVEL],
            ),
        ],
        [
            ho.assay_with_design(
                "研究者人工阅读与甄别（题录 → 全文）",
                "检验 H1/H2：检索集合是否覆盖本研究问题相关的文献",
                "研究者标注的纳入/排除理由与页码级引用",
            ),
        ],
        [
            "核对检索式是否覆盖领域常用同义词与旧称",
            "逐条打开全文确认本次仅取得题录，未以摘要代替全文结论",
            "检查撤稿与更正记录，必要时在结论中排除",
            "确认检索日期与 Europe PMC 快照版本，记录本次响应 SHA-256",
        ],
        (
            f"本次仅检索到 {summary['n']} 条题录与摘要，未获取全文；"
            "引用可按 PMID / DOI 逐条核对，但引用本身不构成对该文献结论的独立验证。"
        ),
        does_not_establish=[
            "平台未获取任何文献全文，不得表述为已读全文",
            "检索集合不等于研究空白；空白判断属研究者领域判断",
            "文献证据不得与本平台的计算结果相加为单一结论",
        ],
        context={
            "n_citations": summary["n"],
            "with_abstract": summary["with_abstract"],
            "retracted_or_corrected": summary["retracted_or_corrected"],
            "source_sha256": digest(evidence["tables/citations.csv"]),
        },
    )
