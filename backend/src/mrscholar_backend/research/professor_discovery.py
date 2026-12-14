"""Automatic professor discovery: target universities x user fields, within a request budget.

For every target university (stored, or auto-suggested) with a ROR id and every field named
in the interest profiles, the existing ``professors.discovery.discover`` queries OpenAlex
authors and upserts them. That code only fills fields the user has not set (email, lab,
position, status and name are never overwritten). All OpenAlex calls go through a client
with a hard per-run request cap.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

from fastapi.concurrency import run_in_threadpool
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from ..collect.discovery.targets import effective_target_ids
from ..models import DiscoveryRun, InterestProfile, University
from ..professors.discovery import ROR_RE, DiscoveryError, discover
from ..professors.openalex import OpenAlexError
from .trends import BudgetedClient, BudgetExceeded

MAX_FIELDS = 5
MAX_UNIVERSITIES = 50
MAX_AUTHORS = 15


def target_fields(session: Session) -> list[str]:
    names: list[str] = []
    for fields in session.exec(select(InterestProfile.fields)).all():
        for f in fields or []:
            f = " ".join(f.split())[:100] if isinstance(f, str) else ""
            if f and "\x00" not in f and f not in names:
                names.append(f)
    return names[:MAX_FIELDS]


def _run_sync(
    engine: Engine,
    client: BudgetedClient,
    fields: Sequence[str] | None,
    now: datetime,
) -> DiscoveryRun:
    run = DiscoveryRun(kind="professors", status="running")
    with Session(engine) as session:
        session.add(run)
        session.commit()
        run_id = run.id
        status, error = "ok", None
        found = added = 0
        pairs_done = 0
        target = None
        try:
            target_ids, _auto = effective_target_ids(session)
            found_unis = session.exec(
                select(University).where(
                    col(University.enabled).is_(True), col(University.id).in_(target_ids)
                )
            ).all()
            by_id = {u.id: u for u in found_unis}
            unis = [by_id[i] for i in target_ids if i in by_id]
            unis = [u for u in unis if u.ror_id and ROR_RE.fullmatch(u.ror_id)][:MAX_UNIVERSITIES]
            names = list(fields) if fields is not None else target_fields(session)
            pairs = [(u, f) for u in unis for f in names]
            target = f"{len(unis)} universities x {len(names)} fields"
            if pairs:  # rotate the start so a small budget covers different pairs each day
                k = now.toordinal() % len(pairs)
                pairs = pairs[k:] + pairs[:k]
            for uni, field in pairs:
                try:
                    res = discover(session, client, uni, [field], max_authors=MAX_AUTHORS, now=now)
                except DiscoveryError:
                    continue
                found += res.authors_seen
                added += res.created
                pairs_done += 1
        except BudgetExceeded:
            session.rollback()
            status, error = "partial", f"request budget used up after {pairs_done} pairs"
        except OpenAlexError as exc:
            session.rollback()
            status, error = "error", str(exc)[:200]
        except Exception:
            session.rollback()
            status, error = "error", "unexpected error"
        row = session.get(DiscoveryRun, run_id) or run
        row.target = target
        row.status, row.error, row.found, row.added = status, error, found, added
        row.finished_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(row)
        session.commit()
        session.refresh(row)
        session.expunge(row)
        return row


async def run_professor_discovery(
    engine: Engine,
    *,
    client: BudgetedClient,
    fields: Sequence[str] | None = None,
    now: datetime | None = None,
) -> DiscoveryRun:
    """Discover professors for all enabled target universities x the user's fields.

    ``client`` is a ``research.trends.BudgetedClient`` (default budget 60 requests keyless, 300
    with an API key; pass ``max_requests=`` to ``make_client`` to change it). Work stops cleanly
    with status "partial" when the budget is used up. Records DiscoveryRun(kind="professors").
    """
    when = now or datetime.now(UTC)
    return await run_in_threadpool(_run_sync, engine, client, fields, when)
