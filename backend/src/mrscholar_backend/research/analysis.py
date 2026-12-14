"""No-AI analysis of a collection: top authors / venues / institutions, timeline, keywords,
most-cited papers and the citation network among the library's own papers."""

import re
from collections import Counter
from typing import Any

from ..models import Paper
from .ids import normalize_work_id
from .library import author_entries
from .similarity import STOPWORDS

TOP = 20
_TITLE_WORD = re.compile(r"[^\W\d_]{4,}")


def _top(counter: Counter[str], extra: dict[str, dict[str, Any]] | None = None) -> list[dict]:
    out = []
    for name, count in counter.most_common(TOP):
        out.append({"name": name, "papers": count, **((extra or {}).get(name, {}))})
    return out


def analyse(papers: list[Paper], professors: dict[str, int]) -> dict[str, Any]:
    authors: Counter[str] = Counter()
    author_extra: dict[str, dict[str, Any]] = {}
    venues: Counter[str] = Counter()
    insts: Counter[str] = Counter()
    years: Counter[int] = Counter()
    keywords: Counter[str] = Counter()
    for p in papers:
        for a in author_entries(p):
            authors[a["name"]] += 1
            oid = a.get("openalex_id")
            author_extra.setdefault(
                a["name"], {"openalex_id": oid, "professor_id": professors.get(oid or "")}
            )
        if p.venue:
            venues[p.venue] += 1
        for inst in set(p.institutions or []):
            insts[inst] += 1
        if p.year:
            years[p.year] += 1
        for t in set(p.topics or []):
            keywords[t] += 1
        for w in set(_TITLE_WORD.findall(p.title.lower())):
            if w not in STOPWORDS:
                keywords[w] += 1
    by_oa = {
        sid: p.id for p in papers if (sid := normalize_work_id(p.openalex_id)) and p.id is not None
    }
    edges = [
        {"from": p.id, "to": by_oa[ref]}
        for p in papers
        for ref in (p.referenced_works or [])
        if ref in by_oa and by_oa[ref] != p.id
    ]
    cited = sorted((p for p in papers if p.citations), key=lambda p: p.citations or 0, reverse=True)
    return {
        "paper_count": len(papers),
        "top_authors": _top(authors, author_extra),
        "top_venues": _top(venues),
        "top_institutions": _top(insts),
        "timeline": [{"year": y, "papers": c} for y, c in sorted(years.items())],
        "keywords": _top(keywords),
        "most_cited": [
            {"paper_id": p.id, "title": p.title, "year": p.year, "citations": p.citations}
            for p in cited[:10]
        ],
        "network": {
            "nodes": [{"paper_id": p.id, "title": p.title, "year": p.year} for p in papers],
            "edges": edges,
        },
    }
