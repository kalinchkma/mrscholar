"""Write candidates to the database: dedup by (source, url), change_log on real changes."""

import datetime as dt
from dataclasses import dataclass
from typing import Any

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, delete, select

from ..linking import UniversityIndex
from ..models import (
    ChangeLog,
    Opportunity,
    OpportunityDeadline,
    OpportunitySource,
    Source,
)
from . import normalize as nz
from .candidate import Candidate

# Fields compared on re-runs. Empty or unknown new values never overwrite known old ones.
TRACKED = (
    "title",
    "description",
    "country",
    "funding_type",
    "degree_levels",
    "amount_text",
    "intake",
    "app_fee_amount",
    "app_fee_currency",
    "official_url",
)
# Detail fields: filled in when empty, never logged as changes and never overwritten by a
# re-run (a person may have corrected them). ``amount_value`` follows ``amount_text`` below.
ENRICH = (
    "fields",
    "eligibility",
    "english_tests",
    "documents",
    "how_to_apply",
    "apply_url",
    "duration",
    "amount_value",
    "amount_currency",
)
MAX_LOG_VALUE = 2000


@dataclass
class UpsertResult:
    new: int = 0
    changed: int = 0
    seen: int = 0


def _is_empty(value: Any) -> bool:
    return value is None or value in ([], {}, "", "unknown")


def _fmt(value: Any) -> str | None:
    if value is None:
        return None
    text = ", ".join(map(str, value)) if isinstance(value, list) else str(value)
    return text[:MAX_LOG_VALUE]


def _deadline_key(d: Any) -> tuple[str, bool]:
    return (d.date.isoformat() if d.date else "", bool(d.is_rolling))


def _deadline_text(items: set[tuple[str, bool]]) -> str | None:
    if not items:
        return None
    return "; ".join(sorted(f"{d or 'rolling'}" for d, _ in items))[:MAX_LOG_VALUE]


def _find_existing(session: Session, source: Source, cand: Candidate) -> Opportunity | None:
    row = session.exec(
        select(Opportunity)
        .join(OpportunitySource, col(OpportunitySource.opportunity_id) == col(Opportunity.id))
        .where(
            OpportunitySource.source_id == source.id,
            OpportunitySource.found_url == cand.key,
        )
    ).first()
    if row is not None:
        return row
    if cand.official_url:
        # The same opportunity found through another source: link it, do not duplicate it.
        return session.exec(
            select(Opportunity).where(Opportunity.official_url == cand.official_url)
        ).first()
    return None


def _set_deadlines(session: Session, opp_id: int, cand: Candidate) -> None:
    for d in cand.deadlines:
        session.add(
            OpportunityDeadline(
                opportunity_id=opp_id,
                date=d.date,
                round=d.round,
                is_rolling=d.is_rolling,
                note=d.note,
            )
        )


def _fill_empty(existing: Opportunity, cand: Candidate) -> bool:
    """Copy detail fields (and their evidence) the row does not have yet. True if any changed."""
    filled = False
    for name in ENRICH:
        new = getattr(cand, name)
        if _is_empty(new) or not _is_empty(getattr(existing, name)):
            continue
        setattr(existing, name, new)
        filled = True
    if filled:
        evidence = dict(existing.extracted_evidence or {})
        for key, value in cand.evidence.items():
            evidence.setdefault(key, value)
        existing.extracted_evidence = evidence
    return filled


def upsert_candidates(
    session: Session, source: Source, candidates: list[Candidate], now: dt.datetime
) -> UpsertResult:
    """Insert or update in one transaction (the caller commits)."""
    if source.id is None:
        raise RuntimeError("missing database id")
    result = UpsertResult()
    seen_keys: set[str] = set()
    index: UniversityIndex | None = None

    def university_for(cand: Candidate) -> int | None:
        nonlocal index
        if source.university_id is not None:
            return source.university_id
        if index is None:
            index = UniversityIndex.load(session)
        return index.find(urls=[cand.official_url, cand.key], names=[cand.title, source.name])

    for cand in candidates:
        if cand.key in seen_keys:
            continue
        seen_keys.add(cand.key)
        result.seen += 1
        existing = _find_existing(session, source, cand)
        if existing is None:
            opp = Opportunity(
                title=cand.title,
                type=cand.type,
                country=cand.country,
                description=cand.description,
                degree_levels=cand.degree_levels,
                fields=cand.fields,
                funding_type=cand.funding_type,
                amount_text=cand.amount_text,
                amount_value=cand.amount_value,
                amount_currency=cand.amount_currency,
                intake=cand.intake,
                eligibility=cand.eligibility,
                english_tests=cand.english_tests,
                documents=cand.documents,
                how_to_apply=cand.how_to_apply,
                apply_url=cand.apply_url,
                duration=cand.duration,
                university_id=university_for(cand),
                app_fee_amount=cand.app_fee_amount,
                app_fee_currency=cand.app_fee_currency,
                fee_waiver=cand.fee_waiver,
                fee_waiver_text=cand.fee_waiver_text,
                official_url=cand.official_url,
                first_seen=now,
                last_checked=now,
                extracted_evidence=dict(cand.evidence),
            )
            session.add(opp)
            session.flush()
            if opp.id is None:
                raise RuntimeError("missing database id")
            session.add(
                OpportunitySource(opportunity_id=opp.id, source_id=source.id, found_url=cand.key)
            )
            _set_deadlines(session, opp.id, cand)
            result.new += 1
            continue

        if existing.id is None:
            raise RuntimeError("missing database id")
        if session.get(OpportunitySource, (existing.id, source.id)) is None:
            session.add(
                OpportunitySource(
                    opportunity_id=existing.id, source_id=source.id, found_url=cand.key
                )
            )
        changed = False
        changed_names: set[str] = set()
        for name in TRACKED:
            new, old = getattr(cand, name), getattr(existing, name)
            if _is_empty(new) or new == old:
                continue
            session.add(
                ChangeLog(
                    opportunity_id=existing.id,
                    field=name,
                    old_value=_fmt(old),
                    new_value=_fmt(new),
                    at=now,
                )
            )
            setattr(existing, name, new)
            changed = True
            changed_names.add(name)
        if "amount_text" in changed_names:
            # The amount changed: its parsed value and currency follow it.
            if cand.amount_value is not None:
                existing.amount_value = cand.amount_value
                existing.amount_currency = cand.amount_currency
        _fill_empty(existing, cand)
        if existing.university_id is None:
            existing.university_id = university_for(cand)
        if cand.fee_waiver and not existing.fee_waiver:
            existing.fee_waiver = True
            existing.fee_waiver_text = cand.fee_waiver_text
            session.add(
                ChangeLog(
                    opportunity_id=existing.id,
                    field="fee_waiver",
                    old_value="False",
                    new_value="True",
                    at=now,
                )
            )
            changed = True
        if cand.deadlines:
            old_rows = session.exec(
                select(OpportunityDeadline).where(OpportunityDeadline.opportunity_id == existing.id)
            ).all()
            old_set = {_deadline_key(d) for d in old_rows}
            new_set = {_deadline_key(d) for d in cand.deadlines}
            if old_set != new_set:
                session.add(
                    ChangeLog(
                        opportunity_id=existing.id,
                        field="deadline",
                        old_value=_deadline_text(old_set),
                        new_value=_deadline_text(new_set),
                        at=now,
                    )
                )
                session.exec(
                    delete(OpportunityDeadline).where(
                        col(OpportunityDeadline.opportunity_id) == existing.id
                    )
                )
                _set_deadlines(session, existing.id, cand)
                changed = True
        existing.last_checked = now
        if changed:
            existing.verification = "changed"
            existing.extracted_evidence = dict(cand.evidence)
            result.changed += 1
        session.add(existing)
    return result


def normalize_existing(engine: Engine) -> int:
    """Rewrite country and field values of existing opportunities to the canonical forms
    (ISO alpha-2 codes, vocabulary field names). Unknown values are kept. Idempotent: a second
    run changes nothing. Returns the number of rows changed."""
    changed = 0
    with Session(engine) as session:
        for opp in session.exec(select(Opportunity)).all():
            country = nz.normalize_country(opp.country)
            fields = nz.normalize_fields(opp.fields)
            dirty = False
            if country != opp.country:
                opp.country, dirty = country, True
            if fields != list(opp.fields or []):
                opp.fields, dirty = fields, True
            if dirty:
                session.add(opp)
                changed += 1
        session.commit()
    return changed
