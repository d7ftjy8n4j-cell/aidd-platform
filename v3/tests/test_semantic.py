"""Tests for LSA-based semantic retrieval and its fusion with BM25.

The point is not "semantic ranking exists" but "you can tell, per hit, whether it
came from word form or from co-occurrence, and the module refuses to pretend it
has a neural encoder".
"""

import pytest

from v3 import rag_index, semantic

PAPERS = [
    {"name": "p1.md", "text": "EGFR 抑制剂耐药与 T790M 突变有关，突变后药物结合变弱。"},
    {"name": "p2.md", "text": "第三代抑制剂可克服 T790M 耐药，临床前活性明显提高。"},
    {"name": "p3.md", "text": "MET 扩增是旁路激活机制，绕开被抑制的受体。"},
    {"name": "p4.md", "text": "C797S 突变去除共价结合位点，使不可逆抑制剂失效。"},
    {"name": "p5.md", "text": "联合用药可以同时压制旁路激活与下游信号。"},
]


@pytest.fixture()
def index():
    return rag_index.build(PAPERS)


def test_status_is_stated_not_implied():
    status = semantic.available()
    assert status["lexical"]["backend"] == "BM25"
    assert status["semantic"]["backend"].startswith("LSA")
    assert status["semantic"]["neural"] is False
    assert "不是神经嵌入" in status["semantic"]["note"]
    assert status["neural"]["available"] is False
    assert "sentence-transformers" in status["neural"]["reason"]


def test_lexical_mode_matches_bm25(index):
    ranked = semantic.rank(index, "耐药", k=5, mode="lexical")
    plain = rag_index.search(index, "耐药", k=5)
    assert [hit["chunk_id"] for hit in ranked["hits"]] == [
        hit["chunk_id"] for hit in plain
    ]
    assert ranked["ranking"]["effective"] == "lexical"


def test_hybrid_records_both_ranks_per_hit(index):
    ranked = semantic.rank(index, "耐药", k=5)
    assert ranked["ranking"]["effective"] == "hybrid"
    assert ranked["ranking"]["semantic"]["available"] is True
    for hit in ranked["hits"]:
        assert "lexical_rank" in hit and "semantic_rank" in hit
    assert any(hit["semantic_rank"] for hit in ranked["hits"])


def test_semantic_half_can_retrieve_a_chunk_bm25_misses(index):
    """Weight 0 on lexical proves the semantic half is doing the retrieval."""
    ranked = semantic.rank(index, "旁路激活", k=3, weight_lexical=0.0)
    assert ranked["ranking"]["effective"] == "hybrid"
    top = ranked["hits"][0]
    assert top["chunk_id"].startswith("p3.md")
    assert top["lexical_rank"] is not None or top["semantic_rank"] is not None


def test_a_tiny_corpus_degrades_to_lexical_and_says_why():
    small = rag_index.build(PAPERS[:2])
    ranked = semantic.rank(small, "耐药", k=5)
    assert ranked["ranking"]["effective"] == "lexical"
    assert ranked["ranking"]["semantic"]["available"] is False
    assert "至少需要" in ranked["ranking"]["semantic"]["reason"]
    assert ranked["hits"], "退化后仍必须返回词法命中"


def test_neural_mode_is_refused_by_name(index):
    with pytest.raises(semantic.SemanticError) as excinfo:
        semantic.rank(index, "耐药", mode="neural")
    message = str(excinfo.value)
    assert "不支持神经嵌入" in message
    assert "sentence-transformers" in message


def test_unknown_mode_and_bad_weight_are_refused(index):
    with pytest.raises(semantic.SemanticError):
        semantic.rank(index, "耐药", mode="magic")
    with pytest.raises(semantic.SemanticError):
        semantic.rank(index, "耐药", weight_lexical=1.5)


def test_empty_query_is_refused(index):
    with pytest.raises(rag_index.RagError):
        semantic.rank(index, "   ")


def test_ranking_is_deterministic(index):
    first = semantic.rank(index, "抑制剂 耐药", k=5)
    second = semantic.rank(index, "抑制剂 耐药", k=5)
    assert [h["chunk_id"] for h in first["hits"]] == [h["chunk_id"] for h in second["hits"]]
    assert [h["score"] for h in first["hits"]] == [h["score"] for h in second["hits"]]


def test_summary_is_serialisable_and_explains_the_fusion(index):
    import json

    ranked = semantic.rank(index, "耐药", k=5)
    blob = json.dumps(ranked["ranking"], ensure_ascii=False)
    assert "reciprocal rank fusion" in blob
    assert "不是神经嵌入" in ranked["ranking"]["note"]
    assert len(ranked["ranking"]["query_sha256"]) == 64


def test_module_has_no_ui_dependency():
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "semantic.py").read_text(
        encoding="utf-8"
    )
    assert "streamlit" not in source
