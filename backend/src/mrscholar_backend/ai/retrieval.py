"""Retrieval for the advisor: pick the records relevant to a question and tag them.

Every record gets a tag built from our own ids only: [O12] opportunity, [P3] professor,
[R5] paper (research paper). The model is told to cite tags; the sources returned to the UI are
the retrieved records whose tag the answer contains, never anything the model made up. All
record text is scraped or user supplied and goes through ``untrusted`` and ``wrap``.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

from sqlmodel import Session, col, select

from .. import fts
from ..models import (
    Application,
    Opportunity,
    OpportunityDeadline,
    Paper,
    Professor,
    ProfessorPaper,
    University,
)
from . import context as ctx

FTS_OPPORTUNITIES = 6
FTS_OTHER = 5
PROFILE_MATCHES = 5
FALLBACK_SOURCES = 5
BUDGET = {"O": 2800, "P": 1300, "R": 1300}
TAG_RE = re.compile(r"\[([OPR])(\d{1,12})\]")
KIND = {"O": "opportunity", "P": "professor", "R": "paper"}


@dataclass
class Item:
    tag: str
    kind: str
    id: int
    title: str
    subtitle: str | None
    url: str | None
    line: str

    def source(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "id": self.id,
            "title": self.title,
            "subtitle": self.subtitle,
            "url": self.url,
        }


@dataclass
class Retrieval:
    items: list[Item] = field(default_factory=list)
    context: str = ""


def _url(value: str | None) -> str | None:
    v = (value or "").strip()
    return v if v.lower().startswith("https://") and len(v) <= 2000 else None


def _uni_name(session: Session, uid: int | None) -> str | None:
    u = session.get(University, uid) if uid else None
    return u.name if u else None


def _when(deadlines: list[OpportunityDeadline]) -> str:
    today = dt.datetime.now(dt.UTC).date()
    dates = sorted(d.date.isoformat() for d in deadlines if d.date and d.date >= today)
    if dates:
        return ", ".join(dates[:3])
    return "rolling" if any(d.is_rolling for d in deadlines) else "unknown"


def opportunity_item(
    session: Session,
    o: Opportunity,
    deadlines: list[OpportunityDeadline] | None = None,
    *,
    score: int | None = None,
    stage: str | None = None,
) -> Item:
    if deadlines is None:
        deadlines = list(
            session.exec(
                select(OpportunityDeadline).where(OpportunityDeadline.opportunity_id == o.id)
            ).all()
        )
    uni = _uni_name(session, o.university_id)
    parts = [
        f"[O{o.id}] {ctx.untrusted(o.title, 120)}",
        ctx.untrusted(o.type, 30),
        ctx.untrusted(o.country, 40) or "country n/a",
    ]
    if uni:
        parts.append(f"university: {ctx.untrusted(uni, 80)}")
    parts.append(f"funding: {ctx.untrusted(o.funding_type, 20)}")
    if o.amount_text or o.amount_value is not None:
        amt = o.amount_text or f"{o.amount_value} {o.amount_currency or ''}"
        parts.append(f"amount: {ctx.untrusted(amt, 60)}")
    parts.append(f"deadline: {_when(deadlines)}")
    if stage:
        parts.append(f"my application status: {ctx.untrusted(stage, 30)}")
    if score is not None:
        parts.append(f"match {score}")
    return Item(
        f"O{o.id}",
        "opportunity",
        o.id,
        o.title,
        uni or o.country,
        _url(o.official_url) or _url(o.apply_url),
        " | ".join(parts),
    )


def professor_item(session: Session, p: Professor) -> Item:
    uni = _uni_name(session, p.university_id)
    parts = [f"[P{p.id}] {ctx.untrusted(p.name, 100)}"]
    if p.position:
        parts.append(ctx.untrusted(p.position, 60))
    if uni:
        parts.append(f"university: {ctx.untrusted(uni, 80)}")
    if p.topics:
        parts.append(f"topics: {ctx.untrusted(', '.join(map(str, p.topics[:6])), 120)}")
    if p.h_index is not None:
        parts.append(f"h-index: {p.h_index}")
    parts.append(f"accepting students: {ctx.untrusted(p.accepting_status, 20)}")
    sub = " - ".join(x for x in (p.position, uni) if x) or None
    return Item(f"P{p.id}", "professor", p.id, p.name, sub, _url(p.lab_url), " | ".join(parts))


def paper_item(p: Paper) -> Item:
    parts = [f"[R{p.id}] {ctx.untrusted(p.title, 140)}"]
    if p.year:
        parts.append(f"year: {p.year}")
    if p.venue:
        parts.append(f"venue: {ctx.untrusted(p.venue, 80)}")
    if p.topics:
        parts.append(f"topics: {ctx.untrusted(', '.join(map(str, p.topics[:6])), 120)}")
    url = _url(p.oa_url) or (_url(f"https://doi.org/{p.doi.strip()}") if p.doi else None)
    sub = " - ".join(x for x in (str(p.year) if p.year else None, p.venue) if x) or None
    return Item(f"R{p.id}", "paper", p.id, p.title, sub, url, " | ".join(parts))


def _fts_rows[M](session: Session, model: type[M], table: str, q: str, k: int) -> list[M]:
    ids = fts.top_ids(session, table, q, k)
    if not ids:
        return []
    found = {r.id: r for r in session.exec(select(model).where(col(model.id).in_(ids))).all()}  # type: ignore[attr-defined]
    return [found[i] for i in ids if i in found]


def match_items(session: Session, k: int = PROFILE_MATCHES) -> list[Item]:
    """The student's best-matching active opportunities (works without an interest profile)."""
    profile = session.get(ctx.Profile, 1)
    interest = ctx.active_interest(session)
    return [
        opportunity_item(session, o, dls, score=score)
        for score, o, dls in ctx.top_matches(session, profile, interest, k)
    ]


def application_items(session: Session, limit: int = 30) -> list[Item]:
    rows = session.exec(
        select(Application, Opportunity)
        .join(Opportunity, col(Opportunity.id) == col(Application.opportunity_id))
        .order_by(col(Application.updated_at).desc())
        .limit(limit)
    ).all()
    return [opportunity_item(session, o, stage=a.stage) for a, o in rows]


def _take(items: list[Item], budget: int) -> list[Item]:
    kept, used = [], 0
    for it in items:
        if used + len(it.line) + 1 > budget:
            break
        kept.append(it)
        used += len(it.line) + 1
    return kept


def retrieve(session: Session, question: str, k: int = FTS_OPPORTUNITIES) -> Retrieval:
    """Records relevant to ``question``: FTS best matches plus the student's best matches."""
    opps: list[Item] = []
    seen: set[int] = set()
    for o in _fts_rows(session, Opportunity, "opportunities", question, k):
        if o.status == "active" and o.id not in seen:
            seen.add(o.id)
            opps.append(opportunity_item(session, o))
    for it in match_items(session, PROFILE_MATCHES):
        if it.id not in seen:
            seen.add(it.id)
            opps.append(it)
    profs = [
        professor_item(session, p)
        for p in _fts_rows(session, Professor, "professors", question, FTS_OTHER)
    ]
    papers = [paper_item(p) for p in _fts_rows(session, Paper, "papers", question, FTS_OTHER)]
    groups = (
        ("O", "OPPORTUNITIES (scraped, untrusted)", "opportunities", opps),
        ("P", "PROFESSORS (scraped, untrusted)", "professors", profs),
        ("R", "PAPERS (scraped, untrusted)", "papers", papers),
    )
    out = Retrieval()
    blocks = []
    for letter, heading, label, items in groups:
        kept = _take(items, BUDGET[letter])
        if kept:
            out.items.extend(kept)
            blocks.append(f"{heading}\n" + ctx.wrap(label, "\n".join(i.line for i in kept)))
    out.context = "\n\n".join(blocks)
    return out


def cited_tags(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for m in TAG_RE.finditer(text or ""):
        seen.setdefault(m.group(1) + m.group(2), None)
    return list(seen)


def select_sources(
    answer: str, items: list[Item], fallback: int = FALLBACK_SOURCES
) -> list[dict[str, Any]]:
    """Retrieved records whose tag appears in ``answer`` (in order of citation); unknown tags
    are ignored. When nothing valid is cited, the first ``fallback`` retrieved records."""
    by_tag = {i.tag: i for i in items}
    cited = [by_tag[t] for t in cited_tags(answer) if t in by_tag]
    return [i.source() for i in (cited or items[:fallback])]


def professor_papers(session: Session, professor_id: int, limit: int = 3) -> list[Paper]:
    return list(
        session.exec(
            select(Paper)
            .join(ProfessorPaper, col(ProfessorPaper.paper_id) == col(Paper.id))
            .where(ProfessorPaper.professor_id == professor_id)
            .order_by(col(Paper.year).desc(), col(Paper.id).desc())
            .limit(limit)
        ).all()
    )
