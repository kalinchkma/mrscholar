"""Related records: opportunities like another one, and professors who fit an opportunity.

Pure scoring functions (no database): the API loads a bounded candidate pool and ranks it here.
"""

import datetime as dt
from collections.abc import Iterable, Sequence
from typing import Any

from .matching import _FIELD_FAMILY, _g, _tokens

MIN_SIMILARITY = 0.2
SIMILARITY_WEIGHTS = {
    "type": 0.2,
    "country": 0.15,
    "university": 0.2,
    "fields": 0.2,
    "degree": 0.05,
    "title": 0.2,
}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _lower_set(values: Iterable[Any] | None) -> set[str]:
    return {v.strip().lower() for v in (values or []) if isinstance(v, str) and v.strip()}


def opportunity_similarity(a: Any, b: Any) -> float:
    """0..1: same type, country and university, overlapping fields and levels, similar titles."""
    w = SIMILARITY_WEIGHTS
    score = 0.0
    if _g(a, "type") and _g(a, "type") == _g(b, "type"):
        score += w["type"]
    country = _g(a, "country")
    if country and country == _g(b, "country"):
        score += w["country"]
    uni = _g(a, "university_id")
    if uni is not None and uni == _g(b, "university_id"):
        score += w["university"]
    score += w["fields"] * jaccard(_lower_set(_g(a, "fields")), _lower_set(_g(b, "fields")))
    score += w["degree"] * jaccard(
        _lower_set(_g(a, "degree_levels")), _lower_set(_g(b, "degree_levels"))
    )
    score += w["title"] * jaccard(_tokens(_g(a, "title")), _tokens(_g(b, "title")))
    return round(min(score, 1.0), 4)


def is_expired(deadlines: Sequence[Any], today: dt.date) -> bool:
    """True when every deadline is a date in the past (rolling or undated: not expired)."""
    if not deadlines:
        return False
    dates = []
    for d in deadlines:
        if _g(d, "is_rolling"):
            return False
        day = _g(d, "date")
        if day is not None:
            dates.append(day)
    return bool(dates) and all(day < today for day in dates)


def professor_relevance(topics: Iterable[Any] | None, opp: Any) -> int:
    """How many of a professor's topics fit the opportunity (0: none)."""
    family: set[str] = set()
    for f in _g(opp, "fields") or []:
        if isinstance(f, str):
            family |= _FIELD_FAMILY.get(f.lower(), {f.lower()})
    title_tokens = _tokens(_g(opp, "title"))
    text_tokens = title_tokens | _tokens(_g(opp, "description"))
    score = 0
    for topic in list(topics or [])[:100]:
        if not isinstance(topic, str) or not topic.strip():
            continue
        tokens = _tokens(topic)
        if topic.strip().lower() in family or (tokens and tokens <= text_tokens):
            score += 2
        elif tokens & title_tokens:
            score += 1
    return score
