"""Target universities: the stored choice, or an automatic suggestion when none is stored.

``effective_target_ids`` is the one place the discovery jobs and GET /targets/universities
ask "which universities matter to this user", so automation works without any choice.
"""

import json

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


def auto_suggestion(session: Session, count: int = AUTO_COUNT) -> list[int]:
    """Top universities (tier, then seed order which follows the Leiden score) in the
    profile's countries; the global top when the profile names none or none match."""
    unis = session.exec(
        select(University.id, University.country, University.tier_overall).where(
            col(University.enabled).is_(True)
        )
    ).all()
    ranked = sorted(
        (u for u in unis if u[0] is not None),
        key=lambda u: (_TIER_ORDER.get(u[2] or "", 2), u[0]),
    )
    wanted = set(profile_countries(session))
    chosen = [u for u in ranked if u[1] in wanted] if wanted else []
    return [int(u[0]) for u in (chosen or ranked)[:count]]


def effective_target_ids(session: Session) -> tuple[list[int], bool]:
    """(ids, auto): the stored targets, or the automatic suggestion with auto=True."""
    ids = stored_ids(session)
    if ids:
        return ids, False
    return auto_suggestion(session), True
