"""Semantic retrieval that actually runs offline.

Why LSA and not a neural encoder
--------------------------------
The directive asks for semantic retrieval. It does not ask for a specific model,
and the honest constraints here are: no `sentence-transformers` installed, and
`huggingface.co` unreachable from this machine (probed 2026-12-03, request
timeout). Shipping a "semantic" toggle that silently degrades to BM25 would be a
fake feature; shipping nothing would leave the gap.

So this module does latent semantic analysis: TF-IDF → truncated SVD, cosine in
the reduced space, fused with BM25 by reciprocal rank fusion. LSA captures
co-occurrence structure (words that appear in the same contexts land near each
other), which BM25 cannot. It is **not** a neural embedding, it does not
understand paraphrase the way a transformer does, and every surface here says so.

If a neural encoder becomes available, :func:`neural_status` starts reporting it
and the fusion keeps working unchanged — the swap point is one function.

Determinism: the SVD seed is fixed, the vocabulary comes from the same tokeniser
BM25 uses, and fusion is rank-based, so the same corpus and query always produce
the same order.
"""

from __future__ import annotations

import hashlib
import math

from v3 import rag_index

SCHEMA = "ycg-semantic-index/1"
RRF_K = 60  #: standard reciprocal-rank-fusion dampening
MIN_DOCUMENTS = 4  #: below this, an SVD factorisation is noise rather than structure

NEURAL_NOTE = (
    "未安装 sentence-transformers，且 huggingface.co 在本机不可达"
    "（2026-12-03 探测为超时），因此未接入神经嵌入"
)


class SemanticError(ValueError):
    """A ranking mode was requested that this installation cannot honour."""


def neural_status() -> dict:
    """Whether a neural encoder is usable here, and why not when it is not."""
    try:
        import sentence_transformers  # noqa: F401
    except Exception:
        return {"available": False, "reason": NEURAL_NOTE, "install": "pip install sentence-transformers"}
    return {"available": True, "reason": None, "install": None}


def available() -> dict:
    """What this module can do here, stated plainly."""
    return {
        "lexical": {"backend": "BM25", "note": "词法检索，词形不同即可能漏检"},
        "semantic": {
            "backend": "LSA（TF-IDF + TruncatedSVD）",
            "neural": False,
            "note": (
                "LSA 是词分布语义，不是神经嵌入：同义改写能部分召回，"
                "但不能与 transformer 嵌入等价。"
            ),
        },
        "neural": neural_status(),
    }


def _ranks(scores: list[float]) -> dict[int, int]:
    order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
    return {index: position for position, index in enumerate(order, start=1)}


def _cosine_rows(matrix, vector) -> list[float]:
    import numpy as np

    matrix = np.asarray(matrix, dtype=float)
    vector = np.asarray(vector, dtype=float).reshape(-1)
    matrix_norms = np.linalg.norm(matrix, axis=1)
    vector_norm = float(np.linalg.norm(vector))
    if vector_norm == 0.0:
        return [0.0] * matrix.shape[0]
    with np.errstate(divide="ignore", invalid="ignore"):
        sims = matrix @ vector / (matrix_norms * vector_norm)
    return [0.0 if not math.isfinite(float(v)) else float(v) for v in sims]


def lsa_scores(documents, query: str, *, components: int = 64, seed: int = 7):
    """Cosine similarity in the LSA space, plus a record of what was done.

    Returns ``(scores, meta)`` where ``scores`` is ``None`` when the factorisation
    cannot be trusted — too few chunks, or an empty vocabulary after tokenising.
    A caller never has to guess whether the semantic half participated.
    """
    texts = [document["text"] for document in documents]
    count = len(texts)
    if count < MIN_DOCUMENTS:
        return None, {
            "available": False,
            "reason": f"只有 {count} 个段落，LSA 至少需要 {MIN_DOCUMENTS} 个才不是噪声",
        }
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import TfidfVectorizer

    vectoriser = TfidfVectorizer(
        tokenizer=rag_index.tokenise,
        lowercase=False,
        token_pattern=None,
    )
    try:
        matrix = vectoriser.fit_transform(texts)
    except ValueError as exc:  # empty vocabulary
        return None, {"available": False, "reason": f"词表为空：{exc}"}
    usable = min(components, count - 1, matrix.shape[1] - 1)
    if usable < 2:
        return None, {"available": False, "reason": f"可用维度只有 {usable}，不足以做 LSA"}
    svd = TruncatedSVD(n_components=usable, random_state=seed)
    reduced = svd.fit_transform(matrix)
    projected = svd.transform(vectoriser.transform([query]))
    scores = _cosine_rows(reduced, projected[0])
    return scores, {
        "available": True,
        "backend": "LSA",
        "components": int(usable),
        "vocabulary": int(matrix.shape[1]),
        "explained_variance": round(float(svd.explained_variance_ratio_.sum()), 6),
        "seed": seed,
        "note": "LSA 捕捉共现结构，不是神经嵌入；同义改写只能部分召回。",
    }


def rank(
    result: dict,
    query: str,
    k: int = rag_index.DEFAULT_K,
    *,
    weight_lexical: float = 0.5,
    components: int = 64,
    seed: int = 7,
    mode: str = "hybrid",
) -> dict:
    """Rank chunks for ``query``; returns hits plus how they were ranked.

    ``mode="lexical"`` is BM25 alone, ``mode="hybrid"`` fuses BM25 with LSA (and
    degrades to lexical when LSA cannot run, saying why), ``mode="neural"`` is
    refused — this installation has no encoder, and pretending otherwise is the
    failure mode this project exists to avoid.
    """
    if not isinstance(query, str) or not query.strip():
        raise rag_index.RagError("检索词不能为空")
    if mode == "neural":
        status = neural_status()
        raise SemanticError(
            f"本安装不支持神经嵌入检索：{status['reason']}；"
            f"可用模式：lexical / hybrid（LSA）"
        )
    if mode not in {"lexical", "hybrid"}:
        raise SemanticError(f"未知检索模式：{mode!r}")
    if not 0.0 <= weight_lexical <= 1.0:
        raise SemanticError("weight_lexical 必须在 0 与 1 之间")

    documents = result["documents"]
    lexical_scores = result["index"].scores(query)
    lexical_ranks = _ranks(lexical_scores)

    semantic_scores, semantic_meta = (None, {"available": False, "reason": "未请求混合模式"})
    if mode == "hybrid":
        semantic_scores, semantic_meta = lsa_scores(
            documents, query, components=components, seed=seed
        )
    semantic_ranks = _ranks(semantic_scores) if semantic_scores is not None else {}

    fused_lexical = weight_lexical if semantic_ranks else 1.0
    hits = []
    for index, document in enumerate(documents):
        lexical_rank = lexical_ranks.get(index)
        semantic_rank = semantic_ranks.get(index)
        if lexical_scores[index] <= 0 and semantic_rank is None:
            continue
        fused = 0.0
        if lexical_rank is not None:
            fused += fused_lexical / (RRF_K + lexical_rank)
        if semantic_rank is not None:
            fused += (1.0 - weight_lexical) / (RRF_K + semantic_rank)
        if fused <= 0.0:
            continue
        hits.append(
            {
                "score": round(fused, 9),
                "chunk_id": document["chunk_id"],
                "source": document["source"],
                "text": document["text"],
                "lexical_rank": lexical_rank,
                "semantic_rank": semantic_rank,
                "lexical_score": round(float(lexical_scores[index]), 6),
            }
        )
    hits.sort(key=lambda item: (-item["score"], item["lexical_rank"] or 10**6))
    for position, hit in enumerate(hits, start=1):
        hit["rank"] = position

    return {
        "hits": hits[: max(1, int(k))],
        "ranking": summarise(mode, weight_lexical, semantic_meta, hits, query),
    }


def summarise(mode: str, weight_lexical: float, semantic_meta: dict, hits, query: str) -> dict:
    """Serialisable description of one ranking run — no objects, no secrets."""
    effective = "hybrid" if semantic_meta.get("available") else "lexical"
    seen_semantic = any(hit.get("semantic_rank") for hit in hits)
    return {
        "schema": SCHEMA,
        "requested": mode,
        "effective": effective,
        "weights": {"lexical": weight_lexical, "semantic": round(1.0 - weight_lexical, 6)},
        "fusion": "reciprocal rank fusion",
        "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
        "semantic": semantic_meta,
        "semantic_contributed": bool(seen_semantic),
        "note": (
            "lexical_rank / semantic_rank 逐条列出，审核者可看出某条命中是靠词形还是靠共现。"
            "LSA 不是神经嵌入；neural 模式在本机不可用。"
        ),
    }
