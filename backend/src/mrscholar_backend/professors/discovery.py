"""Find professors of one university in given topics via OpenAlex and upsert them.

Heuristics for "senior / faculty": OpenAlex has no job titles, so authors with fewer than
``MIN_WORKS`` works or an h-index below ``MIN_H_INDEX`` (typically students) are dropped, the
rest are ordered by h-index. Position is left empty: it is never guessed.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlmodel import Session, col, select

from ..models import Paper, Professor, ProfessorPaper, University
from .openalex import OpenAlexClient, short_id

MIN_WORKS = 10
MIN_H_INDEX = 5
RECENT_PAPERS = 5
MAX_TOPICS_STORED = 8
AUTHOR_CHUNK = 20
ROR_RE = re.compile(r"https://ror\.org/[0-9a-z]{9}")
_ORCID = re.compile(r"([0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X])")


def need_id(value: int | None) -> int:
    """A saved row always has an id; fail loudly if it does not."""
    if value is None:
        raise RuntimeError("row has no id")
    return value


class DiscoveryError(Exception):
    """The request cannot be run (for example the university has no ROR id)."""


@dataclass
class DiscoveryResult:
    authors_seen: int = 0
    created: int = 0
    updated: int = 0
    papers_created: int = 0
    papers_linked: int = 0
    professor_ids: list[int] = field(default_factory=list)


def normalize_orcid(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    m = _ORCID.search(value)
    return m.group(1) if m else None


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _clip(value: Any, n: int) -> str | None:
    if not isinstance(value, str):
        return None
    v = " ".join(value.replace("\x00", " ").split())
    return v[:n] or None


def _doi(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    v = re.sub(r"^https?://(dx\.)?doi\.org/", "", value.strip(), flags=re.I).lower()
    return v[:200] or None


def _author_topics(author: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for t in author.get("topics") or []:
        name = _clip(t.get("display_name"), 120) if isinstance(t, dict) else None
        if name and name not in out:
            out.append(name)
        if len(out) >= MAX_TOPICS_STORED:
            break
    return out


COUNTRY_RE = re.compile(r"[A-Z]{2}")


def author_country(author: dict[str, Any]) -> str | None:
    """Country code of the author's last known institution (two upper-case letters), if any."""
    for inst in author.get("last_known_institutions") or []:
        code = inst.get("country_code") if isinstance(inst, dict) else None
        if isinstance(code, str) and COUNTRY_RE.fullmatch(code.upper()):
            return code.upper()
    return None


def uni_country(uni: University) -> str | None:
    code = (uni.country or "").strip().upper()
    return code if COUNTRY_RE.fullmatch(code) else None


def _is_senior(author: dict[str, Any]) -> bool:
    stats = author.get("summary_stats")
    h = _int(stats.get("h_index")) if isinstance(stats, dict) else None
    works = _int(author.get("works_count")) or 0
    return works >= MIN_WORKS and (h or 0) >= MIN_H_INDEX


def discover(
    session: Session,
    client: OpenAlexClient,
    university: University,
    topics: list[str],
    *,
    years: int = 5,
    max_authors: int = 25,
    now: datetime | None = None,
) -> DiscoveryResult:
    if not university.ror_id or not ROR_RE.fullmatch(university.ror_id):
        raise DiscoveryError("this university has no valid ROR id")
    now = now or datetime.now(UTC)
    from_year = now.year - years + 1

    topic_ids: list[str] = []
    for t in topics:
        for tid in client.topic_ids(t):
            if tid not in topic_ids:
                topic_ids.append(tid)
    if not topic_ids:
        return DiscoveryResult()

    raw = client.authors(university.ror_id, topic_ids, per_page=min(max_authors * 3, 100))
    authors = [a for a in raw if short_id(a.get("id")) and _is_senior(a)]
    authors.sort(key=lambda a: -(_int(a["summary_stats"].get("h_index")) or 0))
    authors = authors[:max_authors]
    result = DiscoveryResult(authors_seen=len(raw))
    if not authors:
        return result

    # works per author (most recent first), one call per chunk of authors
    by_author: dict[str, list[dict[str, Any]]] = {}
    for i in range(0, len(authors), AUTHOR_CHUNK):
        chunk = {x for a in authors[i : i + AUTHOR_CHUNK] if (x := short_id(a["id"])) is not None}
        for w in client.works_of(sorted(chunk), from_year):
            for au in w.get("authorships") or []:
                aid = short_id((au.get("author") or {}).get("id")) if isinstance(au, dict) else None
                if aid is not None and aid in chunk:
                    by_author.setdefault(aid, []).append(w)

    papers_cache: dict[str, Paper] = {}
    for a in authors:
        aid = short_id(a["id"])
        works = by_author.get(aid or "", [])
        if not works:
            continue  # not active in the window
        prof, created = _upsert_professor(session, a, university, now)
        result.created += created
        result.updated += 0 if created else 1
        result.professor_ids.append(need_id(prof.id))
        for w in sorted(works, key=lambda w: -(_int(w.get("publication_year")) or 0))[
            :RECENT_PAPERS
        ]:
            paper, new = _upsert_paper(session, w, papers_cache)
            if paper is None:
                continue
            result.papers_created += new
            if session.get(ProfessorPaper, (prof.id, paper.id)) is None:
                session.add(ProfessorPaper(professor_id=prof.id, paper_id=paper.id))
                session.flush()
                result.papers_linked += 1
    session.commit()
    return result


def _upsert_professor(
    session: Session, a: dict[str, Any], uni: University, now: datetime
) -> tuple[Professor, int]:
    oa_id = "https://openalex.org/" + str(short_id(a["id"]))
    orcid = normalize_orcid(a.get("orcid"))
    prof = session.exec(select(Professor).where(Professor.openalex_id == oa_id)).first()
    if prof is None and orcid:
        prof = session.exec(select(Professor).where(Professor.orcid == orcid)).first()
    stats = a.get("summary_stats") if isinstance(a.get("summary_stats"), dict) else {}
    created = 0
    if prof is None:
        prof = Professor(name=_clip(a.get("display_name"), 300) or "Unknown", university_id=uni.id)
        created = 1
    # Fields the user may have edited (email, lab, position, status, name) are kept.
    if prof.openalex_id is None:
        prof.openalex_id = oa_id
    if prof.orcid is None and orcid:
        other = session.exec(select(Professor).where(Professor.orcid == orcid)).first()
        if other is None:
            prof.orcid = orcid
    if prof.university_id is None:
        prof.university_id = uni.id
    prof.topics = _author_topics(a) or prof.topics
    prof.citations = _int(a.get("cited_by_count"))
    prof.h_index = _int(stats.get("h_index"))
    prof.works_count = _int(a.get("works_count")) if "works_count" in a else prof.works_count
    prof.country_code = author_country(a) or prof.country_code or uni_country(uni)
    prof.last_refreshed = now.replace(tzinfo=None)
    session.add(prof)
    session.flush()
    return prof, created


def _upsert_paper(
    session: Session, w: dict[str, Any], cache: dict[str, Paper]
) -> tuple[Paper | None, int]:
    wid = short_id(w.get("id"))
    title = _clip(w.get("title"), 500)
    if not wid or not title:
        return None, 0
    oa_id = "https://openalex.org/" + wid
    if oa_id in cache:
        return cache[oa_id], 0
    doi = _doi(w.get("doi"))
    paper = session.exec(select(Paper).where(Paper.openalex_id == oa_id)).first()
    if paper is None and doi:
        paper = session.exec(select(Paper).where(Paper.doi == doi)).first()
    created = 0
    if paper is None:
        paper = Paper(title=title, openalex_id=oa_id, doi=doi)
        created = 1
    paper.openalex_id = paper.openalex_id or oa_id
    paper.year = _int(w.get("publication_year")) or paper.year
    paper.citations = _int(w.get("cited_by_count"))
    loc = w.get("primary_location") if isinstance(w.get("primary_location"), dict) else {}
    src = loc.get("source") if isinstance(loc.get("source"), dict) else {}
    paper.venue = _clip(src.get("display_name"), 300) or paper.venue
    oa = w.get("open_access") if isinstance(w.get("open_access"), dict) else {}
    url = oa.get("oa_url")
    if isinstance(url, str) and url.startswith(("http://", "https://")) and len(url) <= 2048:
        paper.oa_url = url
    names = []
    for au in (w.get("authorships") or [])[:30]:
        n = (
            _clip((au.get("author") or {}).get("display_name"), 200)
            if isinstance(au, dict)
            else None
        )
        if n:
            names.append(n)
    paper.authors = names or paper.authors
    session.add(paper)
    session.flush()
    cache[oa_id] = paper
    return paper, created


def latest_paper(session: Session, professor_id: int) -> Paper | None:
    return session.exec(
        select(Paper)
        .where(
            col(Paper.id).in_(
                select(ProfessorPaper.paper_id).where(ProfessorPaper.professor_id == professor_id)
            )
        )
        .order_by(col(Paper.year).desc(), col(Paper.id).desc())
        .limit(1)
    ).first()
