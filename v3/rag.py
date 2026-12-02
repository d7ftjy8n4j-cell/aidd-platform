"""Literature retrieval with verifiable identifiers.

What this module does:

* queries Europe PMC for records matching a research question;
* keeps the **raw response bytes** so a reviewer can re-derive the result;
* normalises each record into a citation with a PMID or DOI that can be checked
  against the source record;
* labels every citation by what kind of claim it can support.

What it deliberately does not do:

* it does not read full texts it did not fetch. `full_text_available` says
  whether the record's abstract and metadata are in hand — never that the
  paper "was read";
* it does not generate citations. Every PMID in the output came back from
  Europe PMC in this run; a citation whose identifier is absent from the
  response is refused;
* it does not blend sources. A citation carries one `claim_type` and one
  `evidence_level`, and the two are related but distinct: a review article can
  be `literature` evidence while only stating a `review` claim type.

The claim types map onto the distinction the platform needs between what a
paper *reports*, what a paper *suggests*, and what the platform *computes*:

===============  ==========================================================
`reported`       the paper states the finding as a result
`suggested`      the paper proposes an interpretation or hypothesis
`review`        the paper synthesises other people's work
`method`        the paper describes a method or protocol
`retracted`     the record carries a retraction or correction notice
===============  ==========================================================

Retraction and correction status is surfaced, never silently dropped: a
retracted record may still be cited, but it is labelled and the report says so.
"""

import json
import re

PMID = re.compile(r"^[0-9]{6,9}$")
DOI = re.compile(r"^10\.[0-9]{4,9}/[^\s]+$")

CLAIM_TYPES = ("reported", "suggested", "review", "method", "retracted")
#: Claim types that describe a statement of fact the literature itself makes.
FACTUAL_CLAIM_TYPES = frozenset({"reported", "review"})

EVIDENCE_LEVEL = "literature"

MAX_RESULTS = 50
MAX_QUERY = 500
MAX_ABSTRACT = 4000

ENDPOINT = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


class RetrievalError(ValueError):
    """The literature query cannot be turned into a verifiable citation set."""


def _text(value, limit, field):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise RetrievalError(f"{field} 必须是字符串")
    return value.strip()[:limit]


def _identifiers(record):
    """The identifiers a reviewer can check, in priority order."""
    pmid = _text(record.get("pmid"), 32, "pmid").strip()
    doi = _text(record.get("doi"), 200, "doi").strip()
    if pmid and not PMID.match(pmid):
        pmid = ""
    if doi and not DOI.match(doi):
        doi = ""
    source = _text(record.get("source"), 16, "source")
    if not pmid and not doi:
        return None
    return {
        "pmid": pmid or None,
        "doi": doi or None,
        "source": source or ("MED" if pmid else None),
    }


def _claim_type(record):
    """Classify the record from its own metadata, not from the text.

    The classification is deliberately conservative: an abstract that reads
    like a hypothesis is still labelled `reported` unless the record's own
    publication types say otherwise, because guessing the authors' intent
    from wording would be an inference the platform has no business making.
    """
    types = record.get("pubTypeList") or {}
    names = [str(t).lower() for t in (types.get("pubType") or [])]
    if any("retract" in n or "correct" in n or "expression of concern" in n
           for n in names):
        return "retracted"
    if any("review" in n or "systematic" in n or "meta-analysis" in n
           for n in names):
        return "review"
    if any("method" in n or "protocol" in n for n in names):
        return "method"
    return "reported"


def citation(record, index):
    """Normalise one Europe PMC record into a verifiable citation."""
    if not isinstance(record, dict):
        raise RetrievalError("检索结果条目不是对象")
    identifiers = _identifiers(record)
    if identifiers is None:
        raise RetrievalError("检索结果缺少可校验的 PMID 或 DOI")
    abstract = _text(record.get("abstractText"), MAX_ABSTRACT, "abstractText")
    pub_types = (record.get("pubTypeList") or {}).get("pubType") or []
    return {
        "index": index,
        "pmid": identifiers["pmid"],
        "doi": identifiers["doi"],
        "source": identifiers["source"],
        "title": _text(record.get("title"), 600, "title"),
        "authors": _text(record.get("authorString"), 400, "authorString"),
        "journal": _text(record.get("journalTitle"), 300, "journalTitle"),
        "year": _text(record.get("pubYear"), 8, "pubYear"),
        "publication_types": [str(t) for t in pub_types],
        "abstract": abstract,
        "abstract_available": bool(abstract),
        "full_text_available": False,
        "open_access": _text(record.get("isOpenAccess"), 4, "isOpenAccess") == "Y",
        "in_epmc": _text(record.get("inEPMC"), 4, "inEPMC") == "Y",
        "claim_type": _claim_type(record),
        "evidence_level": EVIDENCE_LEVEL,
        "url": _citation_url(identifiers),
    }


def _citation_url(identifiers):
    if identifiers["pmid"]:
        return f"https://pubmed.ncbi.nlm.nih.gov/{identifiers['pmid']}/"
    if identifiers["doi"]:
        return f"https://doi.org/{identifiers['doi']}"
    return None


def parse_response(raw: bytes):
    """Turn the raw Europe PMC response into a citation list.

    The raw bytes are kept by the caller; this function only decodes and
    normalises, and refuses anything whose identifier it cannot check.
    """
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RetrievalError(f"Europe PMC 响应不是合法 JSON：{exc}") from exc
    results = (payload.get("resultList") or {}).get("result") or []
    citations = []
    for record in results:
        try:
            citations.append(citation(record, len(citations) + 1))
        except RetrievalError:
            # A record without a checkable identifier cannot be cited. Dropping
            # it is the honest move; inventing an identifier is not.
            continue
    return citations


def query(term, *, page_size=25, result_type="core"):
    """Build the Europe PMC query URL for a search term.

    The URL is returned rather than fetched so the caller can route the fetch
    through the platform's timeout/retry policy and record the raw bytes.
    """
    if not isinstance(term, str) or not term.strip():
        raise RetrievalError("检索词不能为空")
    cleaned = term.strip()[:MAX_QUERY]
    params = {
        "query": cleaned,
        "format": "json",
        "pageSize": str(max(1, min(int(page_size), MAX_RESULTS))),
        "resultType": result_type,
    }
    from urllib.parse import urlencode

    return f"{ENDPOINT}?{urlencode(params)}"


def verify(citations, source_records):
    """Check every citation against the identifiers that came back.

    `source_records` is the raw result list from the same response. Every
    identifier a citation asserts must be present there. The rule is "all",
    not "any": a citation that carries a PMID the response never returned has
    a fabricated half, and a real DOI does not excuse it.
    """
    available = set()
    for record in source_records:
        if not isinstance(record, dict):
            continue
        pmid = _text(record.get("pmid"), 32, "pmid").strip()
        doi = _text(record.get("doi"), 200, "doi").strip()
        if pmid:
            available.add(("pmid", pmid))
        if doi:
            available.add(("doi", doi))
    for item in citations:
        keys = []
        if item["pmid"]:
            keys.append(("pmid", item["pmid"]))
        if item["doi"]:
            keys.append(("doi", item["doi"]))
        if not keys:
            raise RetrievalError(f"引用 {item['index']} 缺少可校验标识")
        missing = [key for key in keys if key not in available]
        if missing:
            raise RetrievalError(
                f"引用 {item['index']} 的标识不在本次检索结果中，拒绝生成：{missing}"
            )
    return True


def summarise(citations):
    """Counts a reviewer can check against the response."""
    by_type = {}
    for item in citations:
        by_type[item["claim_type"]] = by_type.get(item["claim_type"], 0) + 1
    return {
        "n": len(citations),
        "by_claim_type": by_type,
        "with_abstract": sum(1 for c in citations if c["abstract_available"]),
        "open_access": sum(1 for c in citations if c["open_access"]),
        "retracted_or_corrected": sum(
            1 for c in citations if c["claim_type"] == "retracted"
        ),
        "evidence_level": EVIDENCE_LEVEL,
        "note": (
            "本结果只包含 Europe PMC 的题录与摘要元数据，未获取全文；"
            "不得表述为已读全文。所有引用的 PMID/DOI 均来自本次检索响应，"
            "可用 verify() 逐条核对。"
        ),
    }
