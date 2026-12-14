"""Search arXiv, Semantic Scholar and CORE; map their records to the shape ``sources`` uses
for OpenAlex works; merge the same paper found in several sources."""

import re
from typing import Any

import feedparser

from .clients import ArxivClient, CoreClient, SemanticScholarClient, SourceError
from .ids import (
    arxiv_from_doi,
    normalize_arxiv_id,
    normalize_core_id,
    normalize_doi,
    normalize_s2_id,
    normalize_title,
)

MAX_ABSTRACT = 20_000
_OPERATORS = frozenset({"AND", "OR", "NOT", "ANDNOT", "TO"})
_WORD = re.compile(r"[^\W_][\w'.-]*")


def _s(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    v = " ".join(value.replace("\x00", "").split())
    return v[:limit] or None


def _year(value: Any) -> int | None:
    return value if isinstance(value, int) and 1500 <= value <= 2200 else None


def _https(value: Any) -> str | None:
    return (
        value
        if isinstance(value, str) and value.startswith("https://") and len(value) <= 2048
        else None
    )


def blank_work(source: str, title: str, **fields: Any) -> dict[str, Any]:
    """A work dict with every key the rest of the package reads (OpenAlex-compatible)."""
    work: dict[str, Any] = {
        "openalex_id": None,
        "doi": None,
        "arxiv_id": None,
        "semantic_scholar_id": None,
        "core_id": None,
        "title": title,
        "year": None,
        "venue": None,
        "authors": [],
        "institutions": [],
        "citations": None,
        "oa_url": None,
        "pdf_url": None,
        "is_oa": False,
        "work_type": None,
        "abstract": None,
        "topics": [],
        "topic_ids": [],
        "referenced_works": [],
        "sources": [source],
    }
    work.update(fields)
    return work


def terms(text: str, limit: int = 12) -> list[str]:
    """Plain words of a user query. Operators, quotes and brackets are dropped, so the text can
    never change the structure of an arXiv or CORE query."""
    words = (w.strip(".'-") for w in _WORD.findall(text))
    return [w for w in words if w and w not in _OPERATORS][:limit]


def names_match(name: str, wanted: str) -> bool:
    """Every word of ``wanted`` appears among the words of ``name`` (case-insensitive)."""
    have = {w.lower() for w in terms(name, 20)}
    want = [w.lower() for w in terms(wanted, 6)]
    return bool(want) and all(w in have for w in want)


# ---------------------------------------------------------------- arXiv


def normalize_arxiv_entry(e: Any) -> dict[str, Any] | None:
    aid = normalize_arxiv_id(e.get("id") if hasattr(e, "get") else None)
    title = _s(e.get("title"), 500)
    if not aid or not title:
        return None
    authors = [
        {"name": n, "openalex_id": None}
        for n in (_s(a.get("name"), 200) for a in (e.get("authors") or [])[:50])
        if n
    ]
    published = e.get("published") or ""
    year = _year(int(published[:4])) if published[:4].isdigit() else None
    tags = [t.get("term") for t in (e.get("tags") or [])[:10] if isinstance(t, dict)]
    return blank_work(
        "arxiv",
        title,
        arxiv_id=aid,
        doi=normalize_doi(e.get("arxiv_doi")) or arxiv_from_doi("10.48550/arxiv." + aid),
        year=year,
        venue=_s(e.get("arxiv_journal_ref"), 300) or "arXiv",
        authors=authors,
        oa_url=f"https://arxiv.org/abs/{aid}",
        pdf_url=f"https://arxiv.org/pdf/{aid}",
        is_oa=True,
        work_type="preprint",
        abstract=_s(e.get("summary"), MAX_ABSTRACT),
        topics=[t for t in (_s(x, 100) for x in tags) if t][:10],
    )


def parse_arxiv(body: bytes) -> tuple[list[dict[str, Any]], int]:
    """Atom feed bytes -> (works, total). ``body`` is bytes, so feedparser never fetches."""
    feed = feedparser.parse(body)
    entries = feed.get("entries")
    if not isinstance(entries, list) or (feed.get("bozo") and not entries and not feed.get("feed")):
        raise SourceError("arXiv returned an unexpected document")
    works = [w for w in (normalize_arxiv_entry(e) for e in entries) if w]
    total = feed.get("feed", {}).get("opensearch_totalresults")
    return works, int(total) if isinstance(total, str) and total.isdigit() else len(works)


def arxiv_query(
    *,
    q: str | None,
    author: str | None,
    year_from: int | None,
    year_to: int | None,
) -> str:
    parts = [f"all:{w}" for w in terms(q or "")]
    parts += [f"au:{w}" for w in terms(author or "", 6)]
    if year_from is not None or year_to is not None:
        parts.append(f"submittedDate:[{year_from or 1991}01010000 TO {year_to or 2200}12312359]")
    return " AND ".join(parts)


def search_arxiv(
    client: ArxivClient,
    *,
    q: str | None,
    author: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    sort: str = "relevance",
    limit: int = 25,
    page: int = 1,
) -> tuple[list[dict[str, Any]], int]:
    query = arxiv_query(q=q, author=author, year_from=year_from, year_to=year_to)
    if not query:
        return [], 0
    params = {
        "search_query": query,
        "start": str((page - 1) * limit),
        "max_results": str(limit),
        "sortBy": "submittedDate" if sort == "newest" else "relevance",
        "sortOrder": "descending",
    }
    return parse_arxiv(client.query(params))


def arxiv_by_ids(client: ArxivClient, ids: list[str]) -> list[dict[str, Any]]:
    clean = [i for i in (normalize_arxiv_id(x) for x in ids) if i][:50]
    if not clean:
        return []
    works, _ = parse_arxiv(
        client.query({"id_list": ",".join(clean), "max_results": str(len(clean))})
    )
    return works


# ---------------------------------------------------------------- Semantic Scholar

S2_FIELDS = (
    "paperId,externalIds,title,abstract,year,venue,authors,citationCount,"
    "openAccessPdf,isOpenAccess,publicationTypes"
)


def normalize_s2(p: dict[str, Any]) -> dict[str, Any] | None:
    pid = normalize_s2_id(p.get("paperId"))
    title = _s(p.get("title"), 500)
    if not pid or not title:
        return None
    ext = p.get("externalIds") if isinstance(p.get("externalIds"), dict) else {}
    authors = [
        {"name": n, "openalex_id": None}
        for n in (
            _s(a.get("name"), 200) for a in (p.get("authors") or [])[:50] if isinstance(a, dict)
        )
        if n
    ]
    pdf = p.get("openAccessPdf") if isinstance(p.get("openAccessPdf"), dict) else {}
    cites = p.get("citationCount")
    types = p.get("publicationTypes")
    arxiv = normalize_arxiv_id(ext.get("ArXiv")) or arxiv_from_doi(ext.get("DOI"))
    pdf_url = _https(pdf.get("url"))
    return blank_work(
        "semantic_scholar",
        title,
        semantic_scholar_id=pid,
        doi=normalize_doi(ext.get("DOI")),
        arxiv_id=arxiv,
        year=_year(p.get("year")),
        venue=_s(p.get("venue"), 300),
        authors=authors,
        citations=cites if isinstance(cites, int) and cites >= 0 else None,
        oa_url=pdf_url,
        pdf_url=pdf_url,
        is_oa=bool(p.get("isOpenAccess")),
        work_type=_s(types[0].lower(), 64)
        if isinstance(types, list) and types and isinstance(types[0], str)
        else None,
        abstract=_s(p.get("abstract"), MAX_ABSTRACT),
    )


def search_semantic_scholar(
    client: SemanticScholarClient,
    *,
    q: str | None,
    author: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    open_access: bool | None = None,
    min_citations: int | None = None,
    limit: int = 25,
    page: int = 1,
) -> tuple[list[dict[str, Any]], int]:
    words = terms(q or "") + (terms(author or "", 6) if author else [])
    if not words:
        return [], 0
    params = {
        "query": " ".join(words),
        "fields": S2_FIELDS,
        "offset": str((page - 1) * limit),
        "limit": str(limit),
    }
    if year_from is not None or year_to is not None:
        params["year"] = f"{year_from or ''}-{year_to or ''}"
    if open_access:
        params["openAccessPdf"] = ""
    if min_citations:
        params["minCitationCount"] = str(int(min_citations))
    data = client.search(params)
    rows = data.get("data")
    if not isinstance(rows, list):
        raise SourceError("Semantic Scholar returned an unexpected document")
    works = [w for w in (normalize_s2(r) for r in rows if isinstance(r, dict)) if w]
    if author:
        works = [w for w in works if any(names_match(a["name"], author) for a in w["authors"])]
    total = data.get("total")
    return works, total if isinstance(total, int) and total >= 0 else len(works)


# ---------------------------------------------------------------- CORE


def normalize_core(r: dict[str, Any]) -> dict[str, Any] | None:
    cid = normalize_core_id(r.get("id"))
    title = _s(r.get("title"), 500)
    if not cid or not title:
        return None
    authors = [
        {"name": n, "openalex_id": None}
        for n in (
            _s(a.get("name"), 200) for a in (r.get("authors") or [])[:50] if isinstance(a, dict)
        )
        if n
    ]
    year = r.get("yearPublished")
    cites = r.get("citationCount")
    download = _https(r.get("downloadUrl"))
    doi = normalize_doi(r.get("doi"))
    journals = r.get("journals")
    venue = None
    if isinstance(journals, list) and journals and isinstance(journals[0], dict):
        venue = _s(journals[0].get("title"), 300)
    return blank_work(
        "core",
        title,
        core_id=cid,
        doi=doi,
        arxiv_id=arxiv_from_doi(doi),
        year=_year(year),
        venue=venue or _s(r.get("publisher"), 300),
        authors=authors,
        citations=cites if isinstance(cites, int) and cites >= 0 else None,
        oa_url=download,
        pdf_url=download,
        is_oa=True,
        work_type=_s(str(r.get("documentType") or "").lower(), 64),
        abstract=_s(r.get("abstract"), MAX_ABSTRACT),
    )


def core_query(
    q: str | None, author: str | None, year_from: int | None, year_to: int | None
) -> str:
    parts = []
    words = terms(q or "")
    if words:
        parts.append("(" + " AND ".join(words) + ")")
    names = terms(author or "", 6)
    if names:
        parts.append('authors:"' + " ".join(names) + '"')
    if year_from is not None or year_to is not None:
        parts.append(f"yearPublished>={year_from or 1500} AND yearPublished<={year_to or 2200}")
    return " AND ".join(parts)


def search_core(
    client: CoreClient,
    *,
    q: str | None,
    author: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    limit: int = 25,
    page: int = 1,
) -> tuple[list[dict[str, Any]], int]:
    query = core_query(q, author, year_from, year_to)
    if not query:
        return [], 0
    data = client.search({"q": query, "limit": str(limit), "offset": str((page - 1) * limit)})
    rows = data.get("results")
    if not isinstance(rows, list):
        raise SourceError("CORE returned an unexpected document")
    works = [w for w in (normalize_core(r) for r in rows if isinstance(r, dict)) if w]
    total = data.get("totalHits")
    return works, total if isinstance(total, int) and total >= 0 else len(works)


def core_pdf_for_doi(client: CoreClient, doi: str) -> str | None:
    """The CORE download link of the work with this DOI, if CORE has one."""
    clean = normalize_doi(doi)
    if not clean:
        return None
    data = client.search({"q": f'doi:"{clean}"', "limit": "1"})
    rows = data.get("results")
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        return None
    work = normalize_core(rows[0])
    return work["pdf_url"] if work and work["doi"] == clean else None


# ---------------------------------------------------------------- merging

_FILL = (
    "doi",
    "arxiv_id",
    "semantic_scholar_id",
    "core_id",
    "openalex_id",
    "abstract",
    "year",
    "venue",
    "citations",
    "oa_url",
    "pdf_url",
    "work_type",
)


def _keys(w: dict[str, Any]) -> list[str]:
    keys = []
    if w.get("doi"):
        keys.append("doi:" + w["doi"])
    if w.get("arxiv_id"):
        keys.append("arxiv:" + w["arxiv_id"])
    t = normalize_title(w["title"])
    if len(t) >= 12:
        keys.append("title:" + t)
    return keys


def merge_works(groups: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Merge works found in several sources. Same DOI, arXiv id or normalised title = same
    paper; the first source listed wins, later ones only fill gaps and add themselves to
    ``sources``."""
    merged: list[dict[str, Any]] = []
    index: dict[str, dict[str, Any]] = {}
    for group in groups:
        for w in group:
            keys = _keys(w)
            target = next((index[k] for k in keys if k in index), None)
            if target is None:
                target = {**w, "sources": list(w["sources"])}
                merged.append(target)
            else:
                for src in w["sources"]:
                    if src not in target["sources"]:
                        target["sources"].append(src)
                for f in _FILL:
                    if target.get(f) is None and w.get(f) is not None:
                        target[f] = w[f]
                if not target["authors"] and w["authors"]:
                    target["authors"] = w["authors"]
                target["is_oa"] = bool(target["is_oa"] or w["is_oa"])
            for k in _keys(target):
                index.setdefault(k, target)
    return merged
