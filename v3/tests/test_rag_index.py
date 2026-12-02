"""Local literature index: chunking, BM25 retrieval, dedupe, and honest labels."""

import pytest

from v3 import rag_index

PAPER_A = (
    "EGFR 抑制剂耐药机制包括 T790M 突变与 MET 扩增。\n\n"
    "Third-generation inhibitors covalently bind Cys797 and were designed for T790M.\n\n"
    "Resistance to osimertinib can arise through C797S mutation, MET amplification "
    "or histological transformation to small-cell lung cancer, and combination "
    "strategies are under clinical evaluation."
)


def test_tokeniser_handles_both_scripts():
    tokens = rag_index.tokenise("EGFR 抑制剂耐药")
    assert "egfr" in tokens
    assert "抑制" in tokens and "制剂" in tokens  # CJK bigrams
    assert all(token == token.lower() for token in tokens)


def test_paragraphs_become_chunks_and_short_ones_survive():
    chunks = rag_index.split_text(PAPER_A, max_chars=200)
    assert len(chunks) >= 2
    # The one-sentence paragraph carries the answer to a T790M question and must
    # not be dropped for being short.
    assert any("T790M" in chunk["text"] for chunk in chunks)


def test_long_paragraph_is_cut_at_a_sentence_boundary():
    text = ("句子一。" * 60).strip()
    chunks = rag_index.split_text(text, max_chars=100)
    assert len(chunks) > 1
    assert all(len(chunk["text"]) <= 100 for chunk in chunks)
    assert all(chunk["text"].endswith("。") for chunk in chunks if not chunk["hard_cut"])


def test_bm25_finds_the_relevant_paragraph():
    index = rag_index.build([
        {"name": "resistance.txt", "text": PAPER_A},
        {"name": "chemistry.txt", "text": "Aromatic ring geometry and docking scores.\n\n"
                                          "Ligand efficiency varies with molecular weight."},
    ])
    hits = rag_index.search(index, "T790M 耐药", k=3)
    assert hits
    assert hits[0]["source"] == "resistance.txt"
    assert hits[0]["chunk_id"].startswith("resistance.txt#")
    assert hits[0]["score"] > 0


def test_empty_query_and_empty_corpus_are_refused():
    with pytest.raises(rag_index.RagError, match="检索词"):
        rag_index.search(rag_index.build([{"name": "a", "text": PAPER_A}]), "   ")
    with pytest.raises(rag_index.RagError, match="没有可用正文"):
        rag_index.build([])


def test_duplicate_papers_merge_and_report_their_sources():
    records = [
        {"title": "EGFR inhibitors: a review", "doi": "10.1000/REV", "source": "europepmc"},
        {"title": "EGFR inhibitors—a review.", "doi": "10.1000/rev", "source": "upload"},
        {"title": "Different paper", "pmid": "30000001", "source": "europepmc"},
    ]
    kept, merged = rag_index.dedupe(records)
    assert merged == 1
    assert len(kept) == 2
    review = next(record for record in kept if record["doi"] == "10.1000/REV")
    assert set(review["merged_from"]) == {"europepmc", "upload"}


def test_titles_normalise_to_the_same_key():
    assert rag_index.normalise_title("EGFR inhibitors: a review") == \
        rag_index.normalise_title("EGFR Inhibitors — A Review")


def test_the_index_says_it_is_lexical():
    summary = rag_index.summarise(rag_index.build([{"name": "a", "text": PAPER_A}]))
    assert "词法检索" in summary["method"]
    assert "不是神经语义检索" in summary["method"]
    assert "没有引入 embedding 模型" in summary["note"]
    assert summary["n_chunks"] >= 2
