"""Similarity self-check: draft text vs. abstracts and notes of library papers.

Two signals, both pure Python: exact word 8-gram shingle overlap (copied wording) and a
TF-IDF cosine over whole documents (shared meaning/topic). This is a self-check, not a
replacement for an official plagiarism tool.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

SHINGLE = 8
MAX_PASSAGES = 100
MAX_DOCS = 2000
_WORD = re.compile(r"\w+")
STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the this to was "
    "were will with we our not can which these those their than also into more such".split()
)


@dataclass
class Doc:
    paper_id: int
    title: str
    year: int | None
    text: str


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _vector(words: list[str], idf: dict[str, float]) -> dict[str, float]:
    counts = Counter(w for w in words if w not in STOPWORDS and w in idf)
    return {w: (1 + math.log(c)) * idf[w] for w, c in counts.items()}


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _suggestion(length: int, doc: Doc) -> str:
    ref = f"{doc.title}" + (f" ({doc.year})" if doc.year else "")
    if length >= 25:
        return f"Long verbatim overlap: rewrite in your own words, or quote it and cite {ref}."
    return f"Wording is very close to {ref}: paraphrase it or add a quotation and a citation."


def check_similarity(draft: str, docs: list[Doc], threshold: float = 0.25) -> dict:
    docs = docs[:MAX_DOCS]
    spans = [(m.start(), m.end()) for m in _WORD.finditer(draft)]
    words = [draft[a:b].lower() for a, b in spans]
    doc_words = [_words(d.text) for d in docs]

    index: dict[int, int] = {}  # shingle hash -> first doc that has it
    for di, dw in enumerate(doc_words):
        for i in range(len(dw) - SHINGLE + 1):
            index.setdefault(hash(tuple(dw[i : i + SHINGLE])), di)

    hit: list[int | None] = [None] * max(0, len(words) - SHINGLE + 1)
    for i in range(len(hit)):
        hit[i] = index.get(hash(tuple(words[i : i + SHINGLE])))

    passages = []
    covered = [False] * len(words)
    i = 0
    while i < len(hit):
        di = hit[i]
        if di is None:
            i += 1
            continue
        j = i
        while j + 1 < len(hit) and hit[j + 1] == di:
            j += 1
        start, end = i, j + SHINGLE  # word indexes, end exclusive
        for k in range(start, end):
            covered[k] = True
        if len(passages) < MAX_PASSAGES:
            doc = docs[di]
            passages.append(
                {
                    "start": spans[start][0],
                    "end": spans[end - 1][1],
                    "text": draft[spans[start][0] : spans[end - 1][1]][:1000],
                    "word_count": end - start,
                    "paper_id": doc.paper_id,
                    "paper_title": doc.title,
                    "suggestion": _suggestion(end - start, doc),
                }
            )
        i = j + 1

    df: Counter[str] = Counter()
    for dw in doc_words:
        df.update({w for w in dw if w not in STOPWORDS})
    df.update({w for w in words if w not in STOPWORDS})
    n = len(docs) + 1
    idf = {w: math.log((n + 1) / (c + 1)) + 1 for w, c in df.items()}
    dv = _vector(words, idf)
    papers = []
    for doc, dw in zip(docs, doc_words, strict=True):
        cos = _cosine(dv, _vector(dw, idf))
        overlapping = sum(1 for p in passages if p["paper_id"] == doc.paper_id)
        if cos >= threshold or overlapping:
            papers.append(
                {
                    "paper_id": doc.paper_id,
                    "title": doc.title,
                    "cosine": round(cos, 3),
                    "flagged": cos >= threshold,
                    "overlapping_passages": overlapping,
                }
            )
    papers.sort(key=lambda p: (p["cosine"], p["overlapping_passages"]), reverse=True)
    total = len(words)
    return {
        "word_count": total,
        "overlap_ratio": round(sum(covered) / total, 4) if total else 0.0,
        "threshold": threshold,
        "passages": passages,
        "papers": papers,
        "note": "Self-check only. It does not replace your university's plagiarism tool.",
    }
