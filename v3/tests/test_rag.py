"""Literature retrieval must produce citations a reviewer can check.

The failure this module exists to prevent is a plausible-looking reference that
does not exist. Every citation must carry an identifier that came back in the
same response, and the module must refuse to pretend it read full texts.
"""

import json

import pytest

from v3 import rag

RECORD = {
    "id": "42883206",
    "source": "MED",
    "pmid": "42883206",
    "doi": "10.3390/molecules31193440",
    "title": "Novel 2,4-Pyrimidinediamine Derivative as Potent EGFR Inhibitor.",
    "authorString": "Doe J, Roe R.",
    "journalTitle": "Molecules",
    "pubYear": "2026",
    "abstractText": "A short abstract.",
    "isOpenAccess": "Y",
    "inEPMC": "Y",
    "pubTypeList": {"pubType": ["research-article", "Journal Article"]},
}

REVIEW_RECORD = dict(RECORD, pmid="30000001", doi="10.1000/rev",
                      pubTypeList={"pubType": ["review", "Journal Article"]})

RETRACTED_RECORD = dict(RECORD, pmid="30000002", doi="10.1000/ret",
                         pubTypeList={"pubType": ["retracted publication"]})


def payload(*records):
    return json.dumps({"resultList": {"result": list(records)}}).encode()


# ------------------------------------------------------------------ query


def test_query_builds_a_europepmc_url():
    url = rag.query("EGFR inhibitor", page_size=10)
    assert url.startswith(rag.ENDPOINT)
    assert "query=EGFR+inhibitor" in url
    assert "pageSize=10" in url
    assert "resultType=core" in url


def test_query_rejects_an_empty_term():
    for bad in ("", "   ", None):
        with pytest.raises(rag.RetrievalError):
            rag.query(bad)


def test_query_caps_the_page_size():
    assert "pageSize=50" in rag.query("x", page_size=9999)


def test_query_truncates_a_long_term():
    url = rag.query("a" * 2000)
    assert "a" * 500 in url
    assert "a" * 501 not in url


# --------------------------------------------------------------- citations


def test_citation_keeps_the_identifiers():
    item = rag.citation(RECORD, 1)
    assert item["pmid"] == "42883206"
    assert item["doi"] == "10.3390/molecules31193440"
    assert item["url"] == "https://pubmed.ncbi.nlm.nih.gov/42883206/"
    assert item["evidence_level"] == "literature"
    assert item["claim_type"] == "reported"


def test_citation_never_claims_a_full_text_was_read():
    item = rag.citation(RECORD, 1)
    assert item["full_text_available"] is False
    assert item["abstract_available"] is True


def test_citation_rejects_a_record_without_a_checkable_identifier():
    with pytest.raises(rag.RetrievalError):
        rag.citation({"title": "no identifier"}, 1)


def test_citation_drops_a_malformed_identifier():
    item = rag.citation(dict(RECORD, pmid="not-a-pmid"), 1)
    assert item["pmid"] is None
    assert item["doi"] == "10.3390/molecules31193440"


def test_citation_classifies_review_and_retracted_records():
    assert rag.citation(REVIEW_RECORD, 1)["claim_type"] == "review"
    assert rag.citation(RETRACTED_RECORD, 1)["claim_type"] == "retracted"


def test_citation_doi_only_record_gets_a_doi_url():
    item = rag.citation(dict(RECORD, pmid="", source=""), 1)
    assert item["pmid"] is None
    assert item["url"] == "https://doi.org/10.3390/molecules31193440"


# ------------------------------------------------------------------ parsing


def test_parse_response_normalises_records():
    citations = rag.parse_response(payload(RECORD, REVIEW_RECORD))
    assert len(citations) == 2
    assert [c["index"] for c in citations] == [1, 2]
    assert citations[1]["claim_type"] == "review"


def test_parse_response_rejects_non_json():
    with pytest.raises(rag.RetrievalError):
        rag.parse_response(b"not json at all")


def test_parse_response_drops_records_without_identifiers():
    """A record without a checkable identifier must not become a citation."""
    citations = rag.parse_response(payload(RECORD, {"title": "anonymous"}))
    assert len(citations) == 1


def test_parse_response_handles_an_empty_result_set():
    assert rag.parse_response(payload()) == []


# -------------------------------------------------------------- verification


def test_verify_accepts_citations_from_the_same_response():
    raw = payload(RECORD, REVIEW_RECORD)
    citations = rag.parse_response(raw)
    records = json.loads(raw.decode())["resultList"]["result"]
    assert rag.verify(citations, records) is True


def test_verify_rejects_a_fabricated_reference():
    """The core check: an identifier that was not in the response is refused."""
    citations = [rag.citation(RECORD, 1)]
    citations[0]["pmid"] = "99999999"
    with pytest.raises(rag.RetrievalError) as exc:
        rag.verify(citations, [RECORD])
    assert "不在本次检索结果" in str(exc.value)


def test_verify_rejects_a_citation_with_no_identifier():
    citations = [rag.citation(RECORD, 1)]
    citations[0]["pmid"] = None
    citations[0]["doi"] = None
    with pytest.raises(rag.RetrievalError):
        rag.verify(citations, [RECORD])


def test_verify_matches_on_either_identifier():
    """A DOI-only citation is traceable when its DOI is in the response."""
    citations = [rag.citation(dict(RECORD, pmid="", source=""), 1)]
    assert citations[0]["pmid"] is None
    assert rag.verify(citations, [RECORD]) is True


def test_verify_rejects_a_citation_that_mixes_a_real_doi_and_a_fake_pmid():
    """A real DOI does not excuse a fabricated PMID.

    Matching on "any identifier" would let a citation assert an identifier the
    response never returned as long as it also carried a real DOI. The rule is
    that every identifier a citation states must be present.
    """
    citations = [rag.citation(RECORD, 1)]
    citations[0]["pmid"] = "99999999"
    with pytest.raises(rag.RetrievalError):
        rag.verify(citations, [RECORD])


# ---------------------------------------------------------------- summary


def test_summary_counts_claim_types():
    citations = rag.parse_response(payload(RECORD, REVIEW_RECORD, RETRACTED_RECORD))
    summary = rag.summarise(citations)
    assert summary["n"] == 3
    assert summary["by_claim_type"]["review"] == 1
    assert summary["retracted_or_corrected"] == 1
    assert summary["evidence_level"] == "literature"
    assert "未获取全文" in summary["note"]


def test_summary_says_full_text_was_not_obtained():
    citations = rag.parse_response(payload(RECORD))
    assert "不得表述为已读全文" in rag.summarise(citations)["note"]
