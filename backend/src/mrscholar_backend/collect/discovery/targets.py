"""Target universities: the stored choice, or an automatic suggestion when none is stored.

``effective_target_ids`` is the one place the discovery jobs and GET /targets/universities
ask "which universities matter to this user", so automation works without any choice.
"""

import json

from sqlalchemy import text
from sqlmodel import Session, col, select

from ...models import AppSetting, InterestProfile, University
from ...vocab_data import COUNTRIES

TARGETS_SETTING = "target_university_ids"
MAX_TARGETS = 200
AUTO_COUNT = 20
_TIER_ORDER = {"top": 0, "mid": 1}


def stored_ids(session: Session) -> list[int]:
    """The saved ids that still exist, in saved order (empty when nothing valid is stored)."""
    row = session.get(AppSetting, TARGETS_SETTING)
    if row is None:
        return []
    try:
        raw = json.loads(row.value)
    except (ValueError, TypeError):
        return []
    if not isinstance(raw, list):
        return []
    ids = [i for i in raw if isinstance(i, int) and not isinstance(i, bool)]
    have = set(session.exec(select(University.id).where(col(University.id).in_(ids))))
    return [i for i in dict.fromkeys(ids) if i in have][:MAX_TARGETS]


def profile_countries(session: Session) -> list[str]:
    """ISO alpha-2 codes named by the active interest profiles (codes or country names)."""
    by_name = {c["name"].lower(): c["code"] for c in COUNTRIES}
    codes = {c["code"] for c in COUNTRIES}
    out: list[str] = []
    rows = session.exec(
        select(InterestProfile.countries).where(col(InterestProfile.active).is_(True))
    ).all()
    for countries in rows:
        for c in countries or []:
            if not isinstance(c, str):
                continue
            v = c.strip()
            code = v.upper() if v.upper() in codes else by_name.get(v.lower())
            if code and code not in out:
                out.append(code)
    return out


def _country_spellings(codes: list[str]) -> set[str]:
    by_code = {c["code"]: c["name"] for c in COUNTRIES}
    out: set[str] = set()
    for c in codes:
        code = c.strip().upper()
        out.add(code)
        if code in by_code:
            out.add(by_code[code])
    return out


def _universities_with_fields(session: Session, names: list[str]) -> set[int]:
    """Ids of universities that have an active opportunity tagged with one of ``names``."""
    rows = session.execute(
        text(
            "SELECT DISTINCT university_id FROM opportunities WHERE status = 'active' "
            "AND university_id IS NOT NULL AND EXISTS "
            "(SELECT 1 FROM json_each(opportunities.fields) "
            "WHERE lower(json_each.value) IN (SELECT value FROM json_each(:names)))"
        ),
        {"names": json.dumps([n.lower() for n in names])},
    ).all()
    return {int(r[0]) for r in rows}


def auto_suggestion(
    session: Session,
    count: int = AUTO_COUNT,
    countries: list[str] | None = None,
    field_names: list[str] | None = None,
) -> list[int]:
    """Top universities (tier, then seed order which follows the Leiden score) in the
    profile's countries; the global top when the profile names none or none match.

    ``countries`` (ISO codes) overrides the profile's countries and ``field_names`` ranks
    universities with active opportunities in those fields first (both used by the preview;
    the stored automation passes neither)."""
    unis = session.exec(
        select(University.id, University.country, University.tier_overall).where(
            col(University.enabled).is_(True)
        )
    ).all()
    ranked = sorted(
        (u for u in unis if u[0] is not None),
        key=lambda u: (_TIER_ORDER.get(u[2] or "", 2), u[0]),
    )
    wanted = _country_spellings(countries if countries is not None else profile_countries(session))
    chosen = [u for u in ranked if u[1] in wanted] if wanted else []
    pool = chosen or ranked
    if field_names:
        hit = _universities_with_fields(session, field_names)
        pool = [u for u in pool if u[0] in hit] + [u for u in pool if u[0] not in hit]
    return [int(u[0]) for u in pool[:count]]


def effective_target_ids(session: Session) -> tuple[list[int], bool]:
    """(ids, auto): the stored targets, or the automatic suggestion with auto=True."""
    ids = stored_ids(session)
    if ids:
        return ids, False
    return auto_suggestion(session), True
