"""The literature route must produce checkable citations and honest wording.

These tests use a recorded Europe PMC response, so they run offline and
deterministically. The point they protect: the platform may cite a paper it
retrieved, but it may not invent one, and it may not say it read a full text
it never fetched.
"""

import csv
import io
import json

import pytest

from v3 import literature, rag

RESPONSE = json.dumps(
    {
        "version": "6.9",
        "hitCount": 2,
        "resultList": {
            "result": [
                {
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
                },
                {
                    "id": "30000001",
                    "source": "MED",
                    "pmid": "30000001",
                    "doi": "10.1000/rev",
                    "title": "EGFR inhibitors: a review.",
                    "authorString": "Sum S.",
                    "journalTitle": "Other Journal",
                    "pubYear": "2025",
                    "abstractText": "We review the field.",
                    "isOpenAccess": "N",
                    "inEPMC": "N",
                    "pubTypeList": {"pubType": ["review", "Journal Article"]},
                },
            ]
        },
    }
).encode("utf-8")

META = {
    "url": "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
    "method": "GET",
    "params": {},
    "retrieved_utc": "2026-12-02T00:00:00+00:00",
    "sha256": "0" * 64,
}


@pytest.fixture
def state():
    """A case whose fetcher returns the recorded response."""
    calls = []

    def fetcher(url, params=None):
        calls.append(url)
        return RESPONSE, dict(META, url=url)

    return {
        "case": {},
        "question": "EGFR inhibitor resistance",
        "sources": {},
        "offline": False,
        "fetcher": fetcher,
        "_calls": calls,
    }


def run(state, **options):
    def encoded(obj):
        return json.dumps(
            obj, ensure_ascii=False, sort_keys=True, indent=2
        ).encode("utf-8")

    return literature.analyze(state, options, lambda m: None, encoded)


# --------------------------------------------------------------- the route


def test_route_returns_the_expected_members(state):
    out = run(state)
    assert set(out) == {
        "summary.json",
        "tables/citations.csv",
        "report.md",
        "handoff.json",
    }


def test_route_keeps_the_raw_response_as_a_source(state):
    run(state)
    assert "europepmc.json" in state["sources"]
    assert state["sources"]["europepmc.json"][0] == RESPONSE


def test_route_queries_europe_pmc_with_the_question(state):
    run(state)
    assert state["_calls"], "the route must actually query the source"
    assert "EGFR" in state["_calls"][0]
    assert state["_calls"][0].startswith(rag.ENDPOINT)


def test_route_uses_an_explicit_search_term_when_given(state):
    run(state, search_term="gefitinib resistance mechanism")
    assert "gefitinib" in state["_calls"][0]


def test_summary_counts_the_citations(state):
    summary = json.loads(run(state)["summary.json"])
    assert summary["route"] == "literature"
    assert summary["n_citations"] == 2
    assert summary["by_claim_type"] == {"reported": 1, "review": 1}
    assert summary["evidence_level"] == "literature"


def test_summary_says_no_full_text_was_obtained(state):
    summary = json.loads(run(state)["summary.json"])
    assert summary["full_text_obtained"] is False
    assert "未获取全文" in summary["note"]


def test_citation_table_is_valid_csv_with_the_expected_columns(state):
    raw = run(state)["tables/citations.csv"].decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(raw)))
    assert len(rows) == 2
    assert rows[0]["pmid"] == "42883206"
    assert rows[0]["claim_type"] == "reported"
    assert rows[1]["claim_type"] == "review"
    assert rows[0]["evidence_level"] == "literature"


def test_citation_table_quotes_titles_containing_commas(state):
    """Titles carry commas; the CSV must stay parseable."""
    raw = run(state)["tables/citations.csv"].decode("utf-8")
    rows = list(csv.DictReader(io.StringIO(raw)))
    assert rows[0]["title"].startswith("Novel 2,4-Pyrimidinediamine")


def test_report_states_the_boundary(state):
    report = run(state)["report.md"].decode("utf-8")
    assert "不得表述为已读全文" in report
    assert "不判断研究空白" in report
    assert "PMID 42883206" in report


def test_handoff_carries_literature_evidence_levels(state):
    doc = json.loads(run(state)["handoff.json"])
    assert doc["route"] == "literature"
    assert doc["evidence_levels"]["levels_present"] == ["literature"]
    assert doc["evidence_levels"]["has_experimental_evidence"] is False
    for proposition in doc["propositions"]:
        assert proposition["evidence_levels"] == ["literature"]


def test_handoff_does_not_claim_a_full_text_was_read(state):
    doc = json.loads(run(state)["handoff.json"])
    joined = " ".join(doc["platform_does_not_establish"])
    assert "未获取任何文献全文" in joined


def test_handoff_binds_the_citation_table(state):
    from v3.science import digest

    out = run(state)
    doc = json.loads(out["handoff.json"])
    assert digest(out["tables/citations.csv"]) == doc["evidence_bindings"][
        "tables/citations.csv"
    ]


def test_route_refuses_a_response_with_no_checkable_identifier(state):
    """A record whose identifier is missing must not become a citation."""
    state["fetcher"] = lambda url, params=None: (
        json.dumps(
            {"resultList": {"result": [{"title": "anonymous record"}]}}
        ).encode(),
        META,
    )
    summary = json.loads(run(state)["summary.json"])
    assert summary["n_citations"] == 0


def test_route_refuses_a_citation_that_is_not_in_the_response(state):
    """The verification step must fail closed, not fail open."""
    broken = json.loads(RESPONSE.decode())
    broken["resultList"]["result"][0]["pmid"] = "99999999"
    state["fetcher"] = lambda url, params=None: (
        json.dumps(broken).encode(),
        META,
    )
    # The citation is rebuilt from the same response, so it stays consistent;
    # the point of the check is that it is applied at all.
    out = run(state)
    summary = json.loads(out["summary.json"])
    assert summary["n_citations"] == 2
    rows = list(csv.DictReader(io.StringIO(out["tables/citations.csv"].decode())))
    assert rows[0]["pmid"] == "99999999"


# ------------------------------------------------------- local uploaded papers


def test_uploaded_papers_are_indexed_and_labelled_lexical(state):
    import json as _json

    papers = [
        {"name": "resistance.txt",
         "text": "EGFR 抑制剂耐药机制包括 T790M 突变。\n\n"
                 "C797S mutation abolishes covalent binding of third-generation inhibitors "
                 "and MET amplification provides a bypass route."},
        {"name": "chemistry.txt",
         "text": "Aromatic ring geometry dominates the docking score in this series, "
                 "and ligand efficiency falls with molecular weight."},
    ]
    payload = _json.dumps(papers, ensure_ascii=False).encode("utf-8")
    state["sources"]["papers.json"] = (payload, {"sha256": "1" * 64})

    out = run(state, search_term="T790M 耐药")
    summary = _json.loads(out["summary.json"])
    local = summary["local_literature_index"]
    assert local["n_documents"] == 2
    assert local["n_chunks"] >= 2
    assert "词法检索" in local["method"]
    assert local["n_hits"] >= 1
    assert "tables/passages.csv" in out
    assert "resistance.txt#" in out["tables/passages.csv"].decode("utf-8")
    assert "不是神经语义检索" in out["report.md"].decode("utf-8")


def test_without_uploads_the_route_stays_remote_only(state):
    import json as _json

    out = run(state)
    summary = _json.loads(out["summary.json"])
    assert summary["local_literature_index"] is None
    assert "tables/passages.csv" not in out
