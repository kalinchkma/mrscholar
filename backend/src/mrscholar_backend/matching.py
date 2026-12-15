"""How well an opportunity fits the user: a pure function, no database and no network.

``match_opportunity`` returns ``{"score": 0..100, "reasons": [{"label", "ok"}]}``.
Each signal gives a value from 0 (does not fit) to 1 (fits) and has a weight. When the data
needed to decide is missing, the signal counts as neutral (0.5) and its reason has
``ok = None``: unknown data never pulls the score down to 0. A signal the user has no
preference for (for example no wanted types) is left out.
"""

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .schemas import NEED_TO_FUNDING_TYPES
from .vocab_data import COUNTRIES, FIELDS

MIN_DAYS_LEFT = 14
NEUTRAL = 0.5
MAX_TEXT = 5_000

WEIGHTS = {
    "type": 15,
    "country": 15,
    "field": 20,
    "funding": 15,
    "free": 5,
    "deadline": 10,
    "degree": 10,
    "nationality": 10,
    "gpa": 5,
}

EUROPE = frozenset(
    "EU GB IE FR DE ES IT PT NL BE LU CH AT SE NO DK FI IS PL CZ HU SK SI HR RO BG GR EE LV LT "
    "MT CY RS".split()
)
_ALIASES: dict[str, frozenset[str]] = {
    "usa": frozenset({"US"}),
    "u.s.": frozenset({"US"}),
    "u.s.a.": frozenset({"US"}),
    "america": frozenset({"US"}),
    "united states of america": frozenset({"US"}),
    "uk": frozenset({"GB"}),
    "u.k.": frozenset({"GB"}),
    "great britain": frozenset({"GB"}),
    "britain": frozenset({"GB"}),
    "england": frozenset({"GB"}),
    "scotland": frozenset({"GB"}),
    "wales": frozenset({"GB"}),
    "europe": EUROPE,
    "european union": frozenset({"EU"}),
    "korea": frozenset({"KR"}),
    "turkey": frozenset({"TR"}),
    "czech republic": frozenset({"CZ"}),
}
_BY_NAME = {c["name"].lower(): c["code"].upper() for c in COUNTRIES}
_BY_CODE = {c["code"].upper(): c["name"] for c in COUNTRIES}

_STOP = frozenset(
    "a an and are as at be by for from in into is of on or the to with using use based study "
    "studies research programme program scholarship fellowship application applications".split()
)
_TOKEN = re.compile(r"[a-z0-9]+")

# Levels in the order a person moves through them.
_LEVELS = {"bachelor": 1, "master": 2, "phd": 3, "postdoc": 4}
_LEVEL_WORDS = [
    ("postdoc", re.compile(r"post-?doc", re.I)),
    ("phd", re.compile(r"\bph\.?d\b|doctor", re.I)),
    ("master", re.compile(r"\bmaster|\bm\.?sc\b|\bm\.?a\b|\bmba\b|\bm\.?eng\b", re.I)),
    (
        "bachelor",
        re.compile(r"bachelor|undergrad|\bb\.?sc\b|\bb\.?a\b|\bb\.?eng\b|\bb\.?s\b", re.I),
    ),
]
_TYPE_LEVEL = {"masters": "master", "phd": "phd", "postdoc": "postdoc", "undergrad": "bachelor"}
_GPA = re.compile(
    r"(?P<val>\d{1,2}(?:\.\d{1,2})?)(?:\s*(?:/|out of)\s*(?P<scale>\d{1,3}(?:\.\d{1,2})?))?"
)


def _g(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def country_codes(value: str | None) -> frozenset[str]:
    """ISO codes a country name, code or alias stands for ('Europe' gives all European codes)."""
    if not value or not isinstance(value, str):
        return frozenset()
    v = value.strip()[:100]
    low = v.lower()
    if low in _ALIASES:
        return _ALIASES[low]
    if len(v) == 2 and v.upper() in _BY_CODE:
        return frozenset({v.upper()})
    code = _BY_NAME.get(low)
    return frozenset({code}) if code else frozenset()


def _tokens(text: str | None) -> set[str]:
    out = set()
    for tok in _TOKEN.findall((text or "")[:MAX_TEXT].lower()):
        if tok in _STOP or len(tok) < 2:
            continue
        out.add(tok[:-1] if len(tok) > 3 and tok.endswith("s") else tok)
    return out


def _phrase_in(phrase_tokens: set[str], text_tokens: set[str]) -> bool:
    return bool(phrase_tokens) and phrase_tokens <= text_tokens


_FIELD_FAMILY: dict[str, set[str]] = {}
for _f in FIELDS:
    _names = {_f["name"].lower(), *(sf["name"].lower() for sf in _f["subfields"])}
    for _n in _names:
        _FIELD_FAMILY.setdefault(_n, set()).update(_names)


def _signal(label: str, ok: bool | None, value: float) -> tuple[str, bool | None, float]:
    return (label, ok, value)


def _type_signal(opp: Any, interest: Any) -> tuple[str, bool | None, float] | None:
    wanted = [str(t) for t in (_g(interest, "opportunity_types") or [])]
    if not wanted:
        return None
    typ = _g(opp, "type")
    if not typ:
        return _signal("Opportunity type is not stated", None, NEUTRAL)
    if typ in wanted:
        return _signal(f"Type '{typ}' is one you want", True, 1.0)
    return _signal(f"Type '{typ}' is not one you want", False, 0.0)


def _country_signal(opp: Any, interest: Any) -> tuple[str, bool | None, float] | None:
    wanted_raw = [c for c in (_g(interest, "countries") or []) if isinstance(c, str)]
    if not wanted_raw:
        return None
    wanted: set[str] = set()
    for c in wanted_raw:
        wanted |= country_codes(c)
    if not wanted:
        return None
    raw = _g(opp, "country")
    codes = country_codes(raw)
    if not codes:
        return _signal("Country is not stated", None, NEUTRAL)
    if codes & wanted:
        return _signal(f"Country {raw} is one you want", True, 1.0)
    if codes == {"EU"}:
        return _signal("EU-wide call: eligibility depends on the country", None, NEUTRAL)
    return _signal(f"Country {raw} is not one you want", False, 0.0)


def _field_signal(opp: Any, interest: Any) -> tuple[str, bool | None, float] | None:
    wanted = [
        w.strip()
        for w in [*(_g(interest, "fields") or []), *(_g(interest, "topics") or [])]
        if isinstance(w, str) and w.strip()
    ]
    wanted = [w for w in wanted if isinstance(w, str) and w.strip()][:50]
    if not wanted:
        return None
    opp_fields = {str(f).lower() for f in (_g(opp, "fields") or []) if isinstance(f, str)}
    family: set[str] = set()
    for w in wanted:
        family |= _FIELD_FAMILY.get(w.lower(), {w.lower()})
    hit = opp_fields & family
    if hit:
        return _signal(f"Field '{sorted(hit)[0]}' matches your interests", True, 1.0)
    text_tokens = _tokens(f"{_g(opp, 'title') or ''} {_g(opp, 'description') or ''}")
    for w in wanted:
        if _phrase_in(_tokens(w), text_tokens):
            return _signal(f"'{w}' appears in the title or description", True, 0.8)
    if opp_fields:
        return _signal("Fields do not overlap with your interests", False, 0.1)
    return _signal("Field is not stated", None, NEUTRAL)


def _funding_signal(opp: Any, interest: Any) -> tuple[str, bool | None, float] | None:
    wanted = [str(t) for t in (_g(interest, "funding_types") or [])]
    if not wanted:
        need = _g(interest, "funding_need")
        wanted = list(NEED_TO_FUNDING_TYPES.get(str(need), [])) if need else []
    if not wanted:
        return None
    ftype = _g(opp, "funding_type") or "unknown"
    if ftype == "unknown":
        return _signal("Funding is not stated", None, NEUTRAL)
    if ftype in wanted:
        return _signal(f"Funding '{ftype}' meets your need", True, 1.0)
    return _signal(f"Funding '{ftype}' is not what you need", False, 0.0)


def _free_signal(opp: Any, interest: Any) -> tuple[str, bool | None, float] | None:
    if not _g(interest, "free_only"):
        return None
    fee, waiver = _g(opp, "app_fee_amount"), bool(_g(opp, "fee_waiver"))
    if fee == 0 or waiver:
        return _signal("Free to apply" if fee == 0 else "Fee waiver available", True, 1.0)
    if fee is None:
        return _signal("Application fee is not stated", None, NEUTRAL)
    return _signal("Has an application fee", False, 0.0)


def _deadline_dates(deadlines: Iterable[Any] | None) -> tuple[list[dt.date], bool]:
    dates: list[dt.date] = []
    rolling = False
    for d in deadlines or []:
        day = _g(d, "date")
        if isinstance(day, dt.datetime):
            day = day.date()
        if isinstance(day, dt.date):
            dates.append(day)
        elif _g(d, "is_rolling"):
            rolling = True
        if day is not None and _g(d, "is_rolling"):
            rolling = True
    return dates, rolling


def _deadline_signal(
    deadlines: Iterable[Any] | None, today: dt.date, min_days: int
) -> tuple[str, bool | None, float]:
    dates, rolling = _deadline_dates(deadlines)
    if rolling:
        return _signal("Rolling deadline", True, 1.0)
    if not dates:
        return _signal("Deadline is not stated", None, NEUTRAL)
    future = sorted(d for d in dates if d >= today)
    if not future:
        return _signal("Deadline has passed", False, 0.0)
    days = (future[-1] - today).days
    if days >= min_days:
        return _signal(f"{days} days until the deadline", True, 1.0)
    return _signal(f"Only {days} days until the deadline", False, 0.3)


def _level_of(text: str | None) -> str | None:
    for name, pat in _LEVEL_WORDS:
        if text and pat.search(text[:200]):
            return name
    return None


def _degree_signal(opp: Any, profile: Any) -> tuple[str, bool | None, float] | None:
    levels = {
        lvl
        for raw in (_g(opp, "degree_levels") or [])
        if isinstance(raw, str)
        for lvl in [_level_of(raw)]
        if lvl
    }
    if not levels:
        inferred = _TYPE_LEVEL.get(str(_g(opp, "type")))
        levels = {inferred} if inferred else set()
    if not levels:
        return None
    mine = _level_of(_g(profile, "degree"))
    if mine is None:
        return _signal("Your degree level is not set", None, NEUTRAL)
    rank = _LEVELS[mine]
    if any(_LEVELS[lvl] in (rank + 1, rank + 2) for lvl in levels):
        return _signal("Degree level fits your current degree", True, 1.0)
    return _signal("Degree level does not follow your current degree", False, 0.1)


def _nationality_signal(opp: Any, profile: Any) -> tuple[str, bool | None, float]:
    elig = _g(opp, "eligibility") or {}
    nat = elig.get("nationalities") if isinstance(elig, Mapping) else None
    mine_all = _g(profile, "nationalities")
    mine_list = (
        [m for m in mine_all if isinstance(m, str) and m.strip()]
        if isinstance(mine_all, list)
        else []
    )
    single = _g(profile, "nationality")
    if isinstance(single, str) and single.strip() and single not in mine_list:
        mine_list.append(single)
    if not nat:
        return _signal("Nationality eligibility is not stated", None, NEUTRAL)
    if nat == "any":
        return _signal("Open to all nationalities", True, 1.0)
    if not isinstance(nat, list):
        return _signal("Restricted to a group of countries: check you qualify", None, NEUTRAL)
    if not mine_list:
        return _signal("Restricted by nationality and yours is not set", None, NEUTRAL)
    listed = [str(n) for n in nat]
    for mine in mine_list:
        mine_codes = country_codes(mine)
        if any(
            n.lower() == mine.strip().lower() or (mine_codes & country_codes(n)) for n in listed
        ):
            return _signal("Your nationality is eligible", True, 1.0)
    return _signal("Your nationality is not in the eligible list", False, 0.05)


def _parse_gpa(text: str | None) -> float | None:
    """A GPA as a fraction of its scale; a bare number up to 4.3 is taken as out of 4."""
    m = _GPA.fullmatch((text or "").strip()[:30])
    if not m:
        return None
    val = float(m.group("val"))
    scale = float(m.group("scale")) if m.group("scale") else (4.0 if val <= 4.3 else None)
    return val / scale if scale and 0 < val <= scale else None


def _gpa_signal(opp: Any, profile: Any) -> tuple[str, bool | None, float] | None:
    elig = _g(opp, "eligibility") or {}
    need_text = elig.get("min_gpa") if isinstance(elig, Mapping) else None
    if not need_text or not isinstance(need_text, str):
        return None
    need = _parse_gpa(need_text)
    cgpa, scale = _g(profile, "cgpa"), _g(profile, "cgpa_scale")
    if need is None or not isinstance(cgpa, (int, float)):
        return _signal(f"Minimum grade '{need_text}': check your own", None, NEUTRAL)
    mine = _parse_gpa(f"{cgpa}/{scale}") if scale else _parse_gpa(str(cgpa))
    if mine is None:
        return _signal(f"Minimum grade '{need_text}': check your own", None, NEUTRAL)
    if mine >= need:
        return _signal("Your GPA meets the minimum", True, 1.0)
    return _signal("Your GPA is below the minimum", False, 0.1)


def match_opportunity(
    opp: Any,
    profile: Any,
    interest_profile: Any,
    *,
    deadlines: Sequence[Any] | None = None,
    today: dt.date | None = None,
    min_days_left: int = MIN_DAYS_LEFT,
) -> dict[str, Any]:
    """Score 0-100 plus reasons. ``opp``, ``profile`` and ``interest_profile`` may be model
    objects or mappings; ``deadlines`` are the opportunity's deadline rows (objects or dicts)."""
    today = today or dt.datetime.now(dt.UTC).date()
    signals: list[tuple[str, tuple[str, bool | None, float] | None]] = [
        ("type", _type_signal(opp, interest_profile)),
        ("country", _country_signal(opp, interest_profile)),
        ("field", _field_signal(opp, interest_profile)),
        ("funding", _funding_signal(opp, interest_profile)),
        ("free", _free_signal(opp, interest_profile)),
        ("deadline", _deadline_signal(deadlines, today, min_days_left)),
        ("degree", _degree_signal(opp, profile)),
        ("nationality", _nationality_signal(opp, profile)),
        ("gpa", _gpa_signal(opp, profile)),
    ]
    total = got = 0.0
    reasons: list[dict[str, Any]] = []
    for key, sig in signals:
        if sig is None:
            continue
        label, ok, value = sig
        total += WEIGHTS[key]
        got += WEIGHTS[key] * value
        reasons.append({"label": label, "ok": ok})
    score = round(100 * got / total) if total else 50
    return {"score": max(0, min(100, score)), "reasons": reasons}
