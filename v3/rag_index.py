"""Local literature index: chunk uploaded papers, merge duplicates, retrieve passages.

What this is: a BM25 index over paragraphs of papers the researcher uploaded
(or abstracts the platform already holds), with every hit traceable to a chunk
and a source document.

What this is **not**: a neural semantic index. No embedding model is installed,
so a question worded differently from the paper can still miss. The labels
(`method`, `note`) say "lexical" everywhere, and the report does not claim
semantic recall. Closing that gap needs an embedding dependency and a vector
store; until then the honest statement is "lexical retrieval".

Tokenisation handles the two scripts this platform actually sees: Latin words are
lowercased and split on non-alphanumerics, CJK runs are indexed as character
bigrams (which is what makes a Chinese query match a Chinese paragraph at all).
"""

import math
import re
from collections import Counter

SCHEMA = "ycg-rag-index/1"
MAX_CHARS = 1200
#: A paragraph shorter than this is still kept: dropping a one-line paragraph can
#: drop the only sentence in the paper that answers the question.
MIN_CHARS = 1
DEFAULT_K = 8

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\-]*")
_CJK = re.compile(r"[\u4e00-\u9fff]+")


class RagError(ValueError):
    """Raised when the corpus or the query cannot produce a real hit."""


def tokenise(text):
    """Latin words plus CJK bigrams; returns a list, keeping order and repeats."""
    tokens = [word.lower() for word in _WORD.findall(text or "")]
    for run in _CJK.findall(text or ""):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def split_text(text, max_chars=MAX_CHARS, min_chars=MIN_CHARS):
    """Split on paragraph boundaries, then on sentences, never mid-word.

    A paragraph longer than ``max_chars`` is cut at the last sentence end before
    the limit; if it has no sentence end it is hard-cut, and the chunk is marked
    so a reader knows the boundary is arbitrary.
    """
    if not isinstance(text, str):
        raise RagError("文本必须是字符串")
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks = []
    for paragraph in paragraphs:
        if len(paragraph) <= max_chars:
            chunks.append({"text": paragraph, "hard_cut": False})
            continue
        remaining = paragraph
        while len(remaining) > max_chars:
            window = remaining[:max_chars]
            cut = max(window.rfind("。"), window.rfind("."), window.rfind("；"),
                      window.rfind(";"), window.rfind("！"), window.rfind("!"))
            hard = cut <= 0
            piece = remaining[: cut + 1] if not hard else window
            chunks.append({"text": piece.strip(), "hard_cut": hard})
            remaining = remaining[len(piece):].lstrip()
        if remaining.strip():
            chunks.append({"text": remaining.strip(), "hard_cut": False})
    kept = [chunk for chunk in chunks if len(chunk["text"]) >= max(1, min_chars)]
    if kept:
        return kept
    stripped = (text or "").strip()
    return [{"text": stripped[:max_chars], "hard_cut": False}] if stripped else []


def normalise_title(title):
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower()) or None


def dedupe(records):
    """Merge records that are the same paper, keeping the provenance of each.

    Identity is DOI, then PMID, then a normalised title. Two records that agree on
    one of those are merged and the kept record lists every source it came from;
    nothing is dropped silently, and the count of merges is returned.
    """
    kept, index = [], {}
    merged = 0
    for record in records:
        keys = []
        if record.get("doi"):
            keys.append("doi:" + str(record["doi"]).lower())
        if record.get("pmid"):
            keys.append("pmid:" + str(record["pmid"]))
        title_key = normalise_title(record.get("title"))
        if title_key:
            keys.append("title:" + title_key)
        hit = next((index[key] for key in keys if key in index), None)
        if hit is None:
            entry = dict(record)
            entry.setdefault("merged_from", [record.get("source", "unknown")])
            kept.append(entry)
            for key in keys:
                index[key] = entry
            continue
        merged += 1
        origin = record.get("source", "unknown")
        if origin not in hit["merged_from"]:
            hit["merged_from"].append(origin)
        for field in ("pmid", "doi", "abstract", "year"):
            if not hit.get(field) and record.get(field):
                hit[field] = record[field]
        for key in keys:
            index.setdefault(key, hit)
    return kept, merged


class BM25:
    """Okapi BM25 over chunk tokens; deterministic, no external dependency."""

    def __init__(self, documents, k1=1.5, b=0.75):
        if not documents:
            raise RagError("索引为空，无法检索")
        self.documents = documents
        self.tokens = [tokenise(document["text"]) for document in documents]
        self.k1 = k1
        self.b = b
        self.lengths = [len(tokens) for tokens in self.tokens]
        self.average = sum(self.lengths) / len(self.lengths)
        self.frequencies = [Counter(tokens) for tokens in self.tokens]
        vocabulary = set()
        for counter in self.frequencies:
            vocabulary.update(counter)
        self.idf = {}
        total = len(documents)
        for term in vocabulary:
            seen = sum(1 for counter in self.frequencies if term in counter)
            self.idf[term] = math.log(1 + (total - seen + 0.5) / (seen + 0.5))

    def scores(self, query):
        terms = tokenise(query)
        if not terms:
            raise RagError("检索词没有可用词元")
        scores = []
        for position, counter in enumerate(self.frequencies):
            length = self.lengths[position]
            score = 0.0
            for term in set(terms):
                frequency = counter.get(term, 0)
                if not frequency:
                    continue
                denominator = frequency + self.k1 * (
                    1 - self.b + self.b * length / self.average
                )
                score += self.idf[term] * frequency * (self.k1 + 1) / denominator
            scores.append(score)
        return scores

    def search(self, query, k=DEFAULT_K):
        scores = self.scores(query)
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
        hits = []
        for rank, position in enumerate(order[: max(1, int(k))], start=1):
            if scores[position] <= 0:
                continue
            document = self.documents[position]
            hits.append({
                "rank": rank,
                "score": round(scores[position], 6),
                "chunk_id": document["chunk_id"],
                "source": document["source"],
                "text": document["text"],
            })
        return hits


def build(papers, max_chars=MAX_CHARS):
    """Chunk and index a list of ``{"name", "text", "pmid"?, "doi"?}`` documents."""
    documents, seen, skipped = [], set(), 0
    for paper in papers:
        name = (paper.get("name") or "uploaded").strip()
        text = paper.get("text") or ""
        if not text.strip():
            skipped += 1
            continue
        chunks = split_text(text, max_chars=max_chars)
        for position, chunk in enumerate(chunks, start=1):
            chunk_id = f"{name}#{position}"
            if chunk_id in seen:
                continue
            seen.add(chunk_id)
            documents.append({
                "chunk_id": chunk_id,
                "source": name,
                "pmid": paper.get("pmid"),
                "doi": paper.get("doi"),
                "hard_cut": chunk["hard_cut"],
                "text": chunk["text"],
            })
    if not documents:
        raise RagError("上传的文献没有可用正文（全部为空）")
    return {
        "schema": SCHEMA,
        "method": "BM25（拉丁词 + 中文二元组；词法检索，不是神经语义检索）",
        "note": (
            "没有引入 embedding 模型，所以措辞与原文差异大时可能检不到；"
            "每条命中都带 chunk_id 与来源文件名，可回溯到原文段落。"
        ),
        "n_documents": len({document["source"] for document in documents}),
        "n_chunks": len(documents),
        "skipped_empty": skipped,
        "index": BM25(documents),
        "documents": documents,
    }


def summarise(result):
    """Serialisable description of an index (the BM25 object itself is not)."""
    return {
        "schema": result["schema"],
        "method": result["method"],
        "note": result["note"],
        "n_documents": result["n_documents"],
        "n_chunks": result["n_chunks"],
        "skipped_empty": result["skipped_empty"],
    }


def search(result, query, k=DEFAULT_K):
    if not (query or "").strip():
        raise RagError("检索词不能为空")
    return result["index"].search(query, k=k)
