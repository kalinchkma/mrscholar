"""Worldwide professor discovery: any university, or every university of a country.

Authors come from OpenAlex, filtered by ``last_known_institutions`` and paged, most cited (or most
prolific) first. The institution is found by the university's stored ROR id, otherwise by name.
OpenAlex has no job titles, so the "senior" rule of ``discovery`` (enough works and a minimum
h-index) drops students. Every call is bounded by page and university caps.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlmodel import Session, col, select

from ..models import Professor, University
from ..vocab_data import COUNTRIES
from .discovery import (
    ROR_RE,
    DiscoveryResult,
    _is_senior,
    _upsert_professor,
    need_id,
    uni_country,
)
from .openalex import OpenAlexClient, OpenAlexError, short_id

MAX_PAGES = 4
MAX_PER_PAGE = 100
MAX_AUTHORS = 200
MAX_UNIVERSITIES = 25

_NAME_BY_CODE = {c["code"]: c["name"] for c in COUNTRIES}


@dataclass
class WorldResult:
    universities: int = 0
    authors_seen: int = 0
    created: int = 0
    updated: int = 0
    unresolved: int = 0
    professor_ids: list[int] = field(default_factory=list)
    error: str | None = None

    def add(self, r: DiscoveryResult) -> None:
        self.authors_seen += r.authors_seen
        self.created += r.created
        self.updated += r.updated
        self.professor_ids += r.professor_ids


def country_spellings(code: str) -> list[str]:
    """Spellings of a country as stored on universities (the code and the English name)."""
    code = code.upper()
    return [v for v in (code, _NAME_BY_CODE.get(code)) if v]


def institution_ref(client: OpenAlexClient, uni: University) -> str | None:
    """A ROR url or OpenAlex institution id for the university, or None when none is found."""
    if uni.ror_id and ROR_RE.fullmatch(uni.ror_id):
        return uni.ror_id
    hit = client.find_institution(uni.name, uni_country(uni))
    if hit is None:
        return None
    ror = hit.get("ror")
    if isinstance(ror, str) and ROR_RE.fullmatch(ror):
        return ror
    return short_id(hit.get("id"))


def discover_university(
    session: Session,
    client: OpenAlexClient,
    uni: University,
    *,
    max_authors: int = 100,
    sort: str = "citations",
    topics: list[str] | None = None,
    now: datetime | None = None,
) -> DiscoveryResult:
    """Store up to ``max_authors`` senior authors of one university (a few requests)."""
    now = now or datetime.now(UTC)
    max_authors = max(1, min(max_authors, MAX_AUTHORS))
    result = DiscoveryResult()
    topic_ids: list[str] = []
    for t in topics or []:
        for tid in client.topic_ids(t):
            if tid not in topic_ids:
                topic_ids.append(tid)
    if topics and not topic_ids:
        return result
    ref = institution_ref(client, uni)
    if ref is None:
        return result
    per_page = max(10, min(MAX_PER_PAGE, max_authors * 2))
    picked: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        rows = client.institution_authors(
            ref, page=page, per_page=per_page, sort=sort, topic_ids=topic_ids
        )
        result.authors_seen += len(rows)
        picked += [a for a in rows if short_id(a.get("id")) and _is_senior(a)]
        if len(picked) >= max_authors or len(rows) < per_page:
            break
    for a in picked[:max_authors]:
        prof, created = _upsert_professor(session, a, uni, now)
        result.created += created
        result.updated += 0 if created else 1
        result.professor_ids.append(need_id(prof.id))
    session.commit()
    return result


def universities_for_country(session: Session, code: str, limit: int) -> list[University]:
    """Enabled universities of a country; those without any professor yet come first."""
    has = select(Professor.university_id).where(col(Professor.university_id).is_not(None))
    return list(
        session.exec(
            select(University)
            .where(
                col(University.enabled).is_(True),
                col(University.country).in_(country_spellings(code)),
            )
            .order_by(col(University.id).in_(has), col(University.id))
            .limit(limit)
        ).all()
    )


def discover_country(
    session: Session,
    client: OpenAlexClient,
    code: str,
    *,
    max_universities: int = 10,
    max_authors: int = 100,
    sort: str = "citations",
    topics: list[str] | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    now: datetime | None = None,
) -> WorldResult:
    """Discover professors at up to ``max_universities`` universities of one country. An
    OpenAlex failure stops the run and is kept in ``error``; earlier universities stay saved."""
    unis = universities_for_country(session, code, max(1, min(max_universities, MAX_UNIVERSITIES)))
    out = WorldResult()
    for i, uni in enumerate(unis, 1):
        if progress:
            progress(i - 1, len(unis), uni.name)
        try:
            res = discover_university(
                session, client, uni, max_authors=max_authors, sort=sort, topics=topics, now=now
            )
        except OpenAlexError as exc:
            session.rollback()
            out.error = str(exc)[:200]
            break
        out.universities += 1
        out.unresolved += 0 if (res.authors_seen or res.professor_ids) else 1
        out.add(res)
    return out
