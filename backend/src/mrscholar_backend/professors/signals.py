"""Lab-page scanner: finds "taking students" phrases and keeps the quoted sentence as evidence.

The label is never guessed: no matching sentence means ``unknown``; a page that says both
yes and no also means ``unknown`` (the evidence is kept for the user to read).
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from selectolax.lexbor import LexborHTMLParser
from sqlmodel import Session, select

from ..collect.fetcher import Fetcher, FetchError
from ..collect.htmlutil import body_text
from ..models import Professor, ProfessorSignal
from .discovery import need_id

MAX_QUOTE = 300
MAX_SIGNALS = 12

_STUDENTS = r"(?:ph\.?d\.?|doctoral|graduate|masters?|msc|prospective|new|research|summer)?\s*"
_NEG = [
    re.compile(
        r"\b(?:not|n't|no longer|unable to)\s+(?:\w+\s+){0,2}?"
        r"(?:accepting|taking|admitting|recruiting|looking for|seeking|hiring)\b[^.]{0,60}"
        r"\b(?:students?|applicants?|phd|postdocs?)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:no|without any|do not have any|don't have any)\s+(?:\w+\s+){0,2}?"
        r"(?:open positions?|openings?|vacancies|positions? available)\b",
        re.I,
    ),
    re.compile(r"\bnot\s+(?:currently\s+)?hiring\b", re.I),
    re.compile(r"\b(?:full|at capacity)\b[^.]{0,30}\bstudents?\b", re.I),
]
_POS = [
    re.compile(
        r"\b(?:accepting|taking|admitting|recruiting|looking for|seeking|welcome)\s+"
        r"(?:new\s+|more\s+|several\s+|\d+\s+)?" + _STUDENTS + r"(?:students?|applicants?)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:phd|doctoral|graduate)\s+(?:positions?|openings?)\s+(?:are\s+)?available\b", re.I
    ),
    re.compile(
        r"\b(?:open|available)\s+(?:phd\s+|postdoc\s+|research\s+)?(?:positions?|openings?)\b", re.I
    ),
    re.compile(r"\bwe\s+(?:are|'re)\s+hiring\b|\bprospective\s+students?\b", re.I),
    re.compile(r"\bpositions?\s+available\b", re.I),
]
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\s{2,}|\n+")


@dataclass
class Finding:
    kind: str  # accepting_students | not_accepting
    quote: str


def extract_text(html: str) -> str:
    return body_text(LexborHTMLParser(html))


def find_signals(text: str) -> list[Finding]:
    out: list[Finding] = []
    seen: set[str] = set()
    for raw in _SENTENCE.split(text):
        sentence = " ".join(raw.split())
        if len(sentence) < 8 or sentence in seen:
            continue
        kind = None
        if any(p.search(sentence) for p in _NEG):
            kind = "not_accepting"
        elif any(p.search(sentence) for p in _POS):
            kind = "accepting_students"
        if kind:
            seen.add(sentence)
            out.append(Finding(kind, _quote(sentence)))
            if len(out) >= MAX_SIGNALS:
                break
    return out


def _quote(sentence: str) -> str:
    return sentence if len(sentence) <= MAX_QUOTE else sentence[: MAX_QUOTE - 1] + "…"


def label_for(findings: list[Finding]) -> str:
    """Return the ``accepting_status`` value for these findings."""
    kinds = {f.kind for f in findings}
    if kinds == {"accepting_students"}:
        return "accepting"
    if kinds == {"not_accepting"}:
        return "not_accepting"
    return "unknown"


def scan_url(
    session: Session, fetcher: Fetcher, professor: Professor, url: str, now: datetime | None = None
) -> tuple[str, list[ProfessorSignal]]:
    """Fetch ``url`` (SSRF guard, robots, size cap via the shared fetcher), store new signals,
    set the label. Raises ``FetchError`` when the page cannot be fetched."""
    result = fetcher.fetch(url)
    if result.status != 200:
        raise FetchError(f"page answered http {result.status}")
    findings = find_signals(extract_text(result.text()))
    now = (now or datetime.now(UTC)).replace(tzinfo=None)
    existing = {
        (s.kind, s.text, s.source_url)
        for s in session.exec(
            select(ProfessorSignal).where(ProfessorSignal.professor_id == professor.id)
        )
    }
    added: list[ProfessorSignal] = []
    for f in findings:
        if (f.kind, f.quote, result.url) in existing:
            continue
        sig = ProfessorSignal(
            professor_id=need_id(professor.id),
            kind=f.kind,
            text=f.quote,
            source_url=result.url,
            observed_at=now,
        )
        session.add(sig)
        added.append(sig)
    label = label_for(findings)
    professor.accepting_status = label
    session.add(professor)
    session.commit()
    for sig in added:
        session.refresh(sig)
    return label, added
