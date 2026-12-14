"""Search, DOI lookup and "more like this" over OpenAlex; Crossref lookups for the checker."""

import math
import re
from typing import Any

from ..professors.openalex import OpenAlexClient, OpenAlexError, short_id
from .external import blank_work
from .ids import (
    arxiv_from_doi,
    full_work_id,
    normalize_author_id,
    normalize_doi,
    normalize_work_id,
)

WORK_FIELDS = (
    "id,doi,title,publication_year,cited_by_count,authorships,primary_location,"
    "open_access,best_oa_location,type,abstract_inverted_index,referenced_works,topics,keywords"
)
_TYPE = re.compile(r"[a-z][a-z-]{2,29}")
SORTS = {
    "relevance": None,
    "citations": "cited_by_count:desc",
    "newest": "publication_date:desc",
}
MAX_ABSTRACT_WORDS = 3000


def _s(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    v = value.replace("\x00", "").strip()
    return v[:limit] or None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def abstract_text(index: Any) -> str | None:
    """Rebuild an abstract from OpenAlex's inverted index (bounded)."""
    if not isinstance(index, dict):
        return None
    slots: dict[int, str] = {}
    for word, positions in index.items():
        if not isinstance(word, str) or not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int) and 0 <= pos < MAX_ABSTRACT_WORDS:
                slots[pos] = word[:60]
    return " ".join(slots[k] for k in sorted(slots)) or None


def normalize_work(w: dict[str, Any]) -> dict[str, Any] | None:
    """OpenAlex work -> flat dict used everywhere in this package. None when unusable."""
    wid = short_id(w.get("id"))
    title = _s(w.get("title"), 500)
    if not wid or not title:
        return None
    loc = _dict(w.get("primary_location"))
    oa = _dict(w.get("open_access"))
    authors: list[dict[str, Any]] = []
    institutions: list[str] = []
    for au in (w.get("authorships") or [])[:50]:
        if not isinstance(au, dict):
            continue
        a = _dict(au.get("author"))
        name = _s(a.get("display_name"), 200)
        if name:
            authors.append({"name": name, "openalex_id": short_id(a.get("id"))})
        for inst in (au.get("institutions") or [])[:5]:
            n = _s(_dict(inst).get("display_name"), 300)
            if n and n not in institutions:
                institutions.append(n)
    topics: list[str] = []
    topic_ids: list[str] = []
    for t in (w.get("topics") or [])[:10]:
        n = _s(_dict(t).get("display_name"), 200)
        if n and n not in topics:
            topics.append(n)
        tid = short_id(_dict(t).get("id"))
        if tid and tid not in topic_ids:
            topic_ids.append(tid)
    for k in (w.get("keywords") or [])[:10]:
        n = _s(_dict(k).get("display_name"), 200)
        if n and n not in topics:
            topics.append(n)
    refs = [r for r in (short_id(x) for x in (w.get("referenced_works") or [])[:1000]) if r]
    cites = w.get("cited_by_count")
    year = w.get("publication_year")
    url = oa.get("oa_url")
    pdf = _dict(w.get("best_oa_location")).get("pdf_url")
    pdf_url = (
        pdf if isinstance(pdf, str) and pdf.startswith("https://") and len(pdf) <= 2048 else None
    )
    doi = normalize_doi(w.get("doi"))
    return blank_work(
        "openalex",
        title,
        openalex_id=full_work_id(wid),
        doi=doi,
        arxiv_id=arxiv_from_doi(doi),
        year=year if isinstance(year, int) and 1500 <= year <= 2200 else None,
        venue=_s(_dict(loc.get("source")).get("display_name"), 300),
        authors=authors,
        institutions=institutions[:100],
        citations=cites if isinstance(cites, int) and cites >= 0 else None,
        oa_url=url
        if isinstance(url, str) and url.startswith("https://") and len(url) <= 2048
        else None,
        pdf_url=pdf_url,
        is_oa=bool(oa.get("is_oa")),
        work_type=_s(w.get("type"), 64),
        abstract=abstract_text(w.get("abstract_inverted_index")),
        topics=topics[:20],
        topic_ids=topic_ids,
        referenced_works=refs,
    )


def _works(client: OpenAlexClient, params: dict[str, str]) -> tuple[list[dict[str, Any]], int]:
    params = {"select": WORK_FIELDS, **params}
    data = client.get("works", params)
    res = data.get("results")
    if not isinstance(res, list):
        raise OpenAlexError("OpenAlex returned an unexpected document")
    items = [n for n in (normalize_work(r) for r in res if isinstance(r, dict)) if n]
    count = _dict(data.get("meta")).get("count")
    return items, count if isinstance(count, int) else len(items)


def search_works(
    client: OpenAlexClient,
    *,
    q: str,
    year_from: int | None = None,
    year_to: int | None = None,
    open_access: bool | None = None,
    min_citations: int | None = None,
    work_type: str | None = None,
    sort: str = "relevance",
    limit: int = 25,
    page: int = 1,
    author_ids: list[str] | None = None,
    field_ids: list[str] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    filters: list[str] = []
    fids = [f for f in (field_ids or []) if f.isdigit()]
    if fids:
        filters.append("primary_topic.field.id:" + "|".join(fids))
    ids = [a for a in (normalize_author_id(x) for x in author_ids or []) if a]
    if ids:
        filters.append("author.id:" + "|".join(ids))
    if year_from is not None or year_to is not None:
        filters.append(f"publication_year:{year_from or 1500}-{year_to or 2200}")
    if open_access is not None:
        filters.append(f"is_oa:{'true' if open_access else 'false'}")
    if min_citations:
        filters.append(f"cited_by_count:>{int(min_citations) - 1}")
    if work_type:
        if not _TYPE.fullmatch(work_type):
            raise ValueError("bad work type")
        filters.append(f"type:{work_type}")
    params = {"per_page": str(limit), "page": str(page)}
    if q:
        params["search"] = q
    if filters:
        params["filter"] = ",".join(filters)
    if SORTS.get(sort):
        params["sort"] = SORTS[sort] or ""
    return _works(client, params)


def search_authors(
    client: OpenAlexClient, *, name: str, limit: int = 10, page: int = 1
) -> tuple[list[dict[str, Any]], int]:
    """OpenAlex authors matching ``name``: id, institution, works count, citations."""
    data = client.get(
        "authors",
        {
            "search": name,
            "per_page": str(limit),
            "page": str(page),
            "select": "id,display_name,orcid,works_count,cited_by_count,last_known_institutions",
        },
    )
    res = data.get("results")
    if not isinstance(res, list):
        raise OpenAlexError("OpenAlex returned an unexpected document")
    items: list[dict[str, Any]] = []
    for r in res:
        if not isinstance(r, dict):
            continue
        aid = short_id(r.get("id"))
        display = _s(r.get("display_name"), 200)
        if not aid or not display:
            continue
        insts = [i for i in (r.get("last_known_institutions") or [])[:3] if isinstance(i, dict)]
        first = insts[0] if insts else {}
        works, cites = r.get("works_count"), r.get("cited_by_count")
        orcid = r.get("orcid")
        items.append(
            {
                "openalex_id": "https://openalex.org/" + aid,
                "name": display,
                "orcid": orcid if isinstance(orcid, str) and orcid.startswith("https://") else None,
                "institution": _s(first.get("display_name"), 300),
                "institution_country": _s(first.get("country_code"), 8),
                "institutions": [n for n in (_s(i.get("display_name"), 300) for i in insts) if n],
                "works_count": works if isinstance(works, int) and works >= 0 else None,
                "citations": cites if isinstance(cites, int) and cites >= 0 else None,
            }
        )
    count = _dict(data.get("meta")).get("count")
    return items, count if isinstance(count, int) else len(items)


def works_by_doi(client: OpenAlexClient, dois: list[str]) -> list[dict[str, Any]]:
    clean = [d for d in (normalize_doi(x) for x in dois) if d]
    if not clean:
        return []
    items, _ = _works(client, {"filter": "doi:" + "|".join(clean), "per_page": str(len(clean))})
    return items


def works_by_ids(client: OpenAlexClient, ids: list[str]) -> list[dict[str, Any]]:
    clean = [i for i in (normalize_work_id(x) for x in ids) if i]
    out: list[dict[str, Any]] = []
    for start in range(0, len(clean), 50):
        chunk = clean[start : start + 50]
        items, _ = _works(
            client, {"filter": "openalex:" + "|".join(chunk), "per_page": str(len(chunk))}
        )
        out.extend(items)
    return out


# ---------------------------------------------------------------- more like this

W_CITES_SEED = 3.0  # a paper that cites the seed
W_CITED_BY_SEED = 2.0  # a paper the seed cites
W_AUTHOR = 2.0
W_TOPIC = 1.0
MAX_SEEDS = 5


def similar_works(
    client: OpenAlexClient, seeds: list[dict[str, Any]], *, limit: int = 20
) -> list[dict[str, Any]]:
    """Candidates related to ``seeds`` ranked by score; each carries a ``reasons`` list."""
    seeds = seeds[:MAX_SEEDS]
    seed_ids = {normalize_work_id(s["openalex_id"]) for s in seeds}
    cands: dict[str, dict[str, Any]] = {}

    def add(work: dict[str, Any], weight: float, reason: str) -> None:
        wid = normalize_work_id(work["openalex_id"])
        if wid is None or wid in seed_ids:
            return
        c = cands.setdefault(wid, {"work": work, "score": 0.0, "reasons": []})
        if reason not in c["reasons"]:
            c["score"] += weight
            c["reasons"].append(reason)

    for seed in seeds:
        sid = normalize_work_id(seed["openalex_id"]) or ""
        label = seed["title"][:80]
        refs = seed["referenced_works"][:50]
        for w in works_by_ids(client, refs):
            add(w, W_CITED_BY_SEED, f"cited by seed '{label}'")
        citing, _ = _works(
            client, {"filter": f"cites:{sid}", "sort": "cited_by_count:desc", "per_page": "25"}
        )
        for w in citing:
            add(w, W_CITES_SEED, f"cites seed '{label}'")
        author_ids = [a["openalex_id"] for a in seed["authors"] if a.get("openalex_id")][:3]
        if author_ids:
            same, _ = _works(
                client,
                {
                    "filter": "author.id:" + "|".join(author_ids),
                    "sort": "cited_by_count:desc",
                    "per_page": "15",
                },
            )
            for w in same:
                shared = [a["name"] for a in w["authors"] if a.get("openalex_id") in author_ids]
                if shared:
                    add(w, W_AUTHOR, f"shared author {shared[0]}")
        if seed["topic_ids"]:
            tid = seed["topic_ids"][0]
            topical, _ = _works(
                client,
                {
                    "filter": f"topics.id:{tid}",
                    "sort": "cited_by_count:desc",
                    "per_page": "15",
                },
            )
            for w in topical:
                shared_topics = [t for t in w["topics"] if t in seed["topics"]]
                if shared_topics:
                    add(w, W_TOPIC, f"shared topic {shared_topics[0]}")
    ranked = sorted(
        cands.values(),
        key=lambda c: (c["score"], math.log1p(c["work"]["citations"] or 0)),
        reverse=True,
    )
    return [
        {**c["work"], "score": round(c["score"], 2), "reasons": c["reasons"]}
        for c in ranked[:limit]
    ]


# ---------------------------------------------------------------- Crossref


def crossref_items(client: OpenAlexClient, params: dict[str, str]) -> list[dict[str, Any]]:
    data = client.get("works", params)
    message = _dict(data.get("message"))
    items = message.get("items")
    if not isinstance(items, list):
        raise OpenAlexError("Crossref returned an unexpected document")
    return [i for i in items if isinstance(i, dict)]


def normalize_crossref(item: dict[str, Any]) -> dict[str, Any]:
    title = item.get("title")
    title = title[0] if isinstance(title, list) and title else None
    year = None
    for key in ("issued", "published", "published-print", "published-online"):
        parts = _dict(item.get(key)).get("date-parts")
        if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
            if isinstance(parts[0][0], int):
                year = parts[0][0]
                break
    return {
        "doi": normalize_doi(item.get("DOI")),
        "title": _s(title, 500) or "",
        "year": year,
        "source": "crossref",
    }
