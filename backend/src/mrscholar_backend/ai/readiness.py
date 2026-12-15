"""How ready the student's profile and collected data are for good advisor answers.

Pure read-only checks over fields that exist in the models; no network, no writes.
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, func, select

from ..models import InterestProfile, Opportunity, Paper, Professor, Profile
from . import context as ctx

MIN_OPPORTUNITIES = 5
MIN_MATCHES = 3
GOOD_MATCH = 40
ENGLISH_TESTS = ("ielts", "toefl", "duolingo", "pte", "cambridge")


def _gap(key: str, label: str, why: str, where: str, weight: int) -> dict[str, Any]:
    return {"key": key, "label": label, "why": why, "where": where, "weight": weight}


def _has(values: Any) -> bool:
    return any(isinstance(v, str) and v.strip() for v in (values or []))


def _has_english(tests: Any) -> bool:
    if not isinstance(tests, dict):
        return False
    return any(
        v not in (None, "", 0) and any(t in str(k).lower() for t in ENGLISH_TESTS)
        for k, v in tests.items()
    )


def _count(session: Session, model: Any) -> int:
    return int(session.exec(select(func.count()).select_from(model)).one())


def _profile_gaps(profile: Profile | None, interest: InterestProfile | None) -> list[dict]:
    p = profile or Profile()
    i = interest
    gaps: list[dict] = []
    if not (p.degree or "").strip():
        gaps.append(
            _gap(
                "degree",
                "Degree level",
                "Eligibility and fit depend on your current or target degree.",
                "profile",
                10,
            )
        )
    if not (i and _has(i.fields)):
        gaps.append(
            _gap(
                "field",
                "Field of study",
                "Without a field, matches and professors cannot be narrowed down.",
                "profile",
                10,
            )
        )
    if p.cgpa is None:
        gaps.append(
            _gap(
                "gpa",
                "GPA or grades",
                "Many scholarships have grade cut-offs.",
                "profile",
                8,
            )
        )
    if not _has_english(p.tests):
        gaps.append(
            _gap(
                "english_test",
                "English test score",
                "Language requirements decide eligibility for many programs.",
                "profile",
                7,
            )
        )
    if not (_has(p.nationalities) or (p.nationality or "").strip()):
        gaps.append(
            _gap(
                "nationality",
                "Nationality",
                "Many awards are limited to certain nationalities.",
                "profile",
                10,
            )
        )
    if not (i and (_has(i.topics))):
        gaps.append(
            _gap(
                "interests",
                "Research interests or topics",
                "Topics are needed to find professors and papers that fit you.",
                "profile",
                8,
            )
        )
    if not (i and _has(i.countries)):
        gaps.append(
            _gap(
                "countries",
                "Target countries",
                "Target countries focus the opportunities that are shown.",
                "profile",
                7,
            )
        )
    if i is None:
        gaps.append(
            _gap(
                "funding",
                "Funding need",
                "Knowing whether you need full funding changes which options are relevant.",
                "profile",
                5,
            )
        )
    if p.experience_years is None and not (p.experience_notes or "").strip():
        gaps.append(
            _gap(
                "experience",
                "Experience or publications",
                "Experience and publications strengthen strategy and statement drafts.",
                "profile",
                5,
            )
        )
    return gaps


def _data_gaps(session: Session, profile: Profile | None, interest: InterestProfile | None):
    gaps: list[dict] = []
    opps = int(
        session.exec(
            select(func.count()).select_from(Opportunity).where(Opportunity.status == "active")
        ).one()
    )
    if opps < MIN_OPPORTUNITIES:
        gaps.append(
            _gap(
                "opportunities",
                "More opportunities",
                f"Only {opps} active opportunities are collected; answers will be thin.",
                "sources",
                8,
            )
        )
    else:
        good = sum(1 for m in ctx.top_matches(session, profile, interest, 10) if m[0] >= GOOD_MATCH)
        if good < MIN_MATCHES:
            gaps.append(
                _gap(
                    "matches",
                    "Better matches",
                    f"Only {good} opportunities match your profile well. Widen your "
                    "interests or collect more sources.",
                    "sources",
                    6,
                )
            )
    if _count(session, Professor) == 0:
        gaps.append(
            _gap(
                "professors",
                "Professors",
                "No professors collected yet: run professor discovery in Sources.",
                "sources",
                6,
            )
        )
    if _count(session, Paper) == 0:
        gaps.append(
            _gap(
                "papers",
                "Research papers",
                "No papers collected yet: collect papers for your topics in Sources.",
                "research",
                4,
            )
        )
    return gaps


def assess(session: Session, profile: Profile | None) -> dict[str, Any]:
    """Score 0-100 and the list of gaps, most important first."""
    interest = ctx.active_interest(session)
    gaps = _profile_gaps(profile, interest) + _data_gaps(session, profile, interest)
    gaps.sort(key=lambda g: -g["weight"])
    score = max(0, min(100, 100 - sum(g["weight"] for g in gaps)))
    for g in gaps:
        del g["weight"]
    return {"score": score, "gaps": gaps}
