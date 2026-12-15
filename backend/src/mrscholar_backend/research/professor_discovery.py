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
from ..models import AppSetting, DiscoveryRun, InterestProfile, Professor, University
from ..professors.discovery import ROR_RE, DiscoveryError, discover
from ..professors.enrich import EnrichError, enrich_professor
from ..professors.openalex import OpenAlexError
from ..professors.world import discover_university
from .clients import OrcidClient, SourceError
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


# ---------------------------------------------------------------- worldwide sweep

SWEEP_KIND = "professors_sweep"
CURSOR_KEY = "professors.sweep_cursor"
SWEEP_BATCH = 3  # universities per run
SWEEP_MAX = 10  # hard cap on the batch, whatever the caller asks
SWEEP_AUTHORS = 100  # authors kept per university
SWEEP_ENRICH = 8  # professors enriched per run
SWEEP_ENRICH_MAX = 25


def sweep_order(session: Session) -> list[int]:
    """Enabled university ids in sweep order: the target universities first, then all others."""
    enabled = {
        i for i in session.exec(select(University.id).where(col(University.enabled))).all() if i
    }
    target_ids, _auto = effective_target_ids(session)
    first = [i for i in target_ids if i in enabled]
    rest = sorted(enabled - set(first))
    return [*first, *rest]


def next_batch(session: Session, size: int) -> tuple[list[int], int]:
    """The next ``size`` universities after the stored cursor, and the new cursor (it wraps)."""
    order = sweep_order(session)
    if not order:
        return [], 0
    size = max(1, min(size, SWEEP_MAX, len(order)))
    row = session.get(AppSetting, CURSOR_KEY)
    try:
        start = int(row.value) if row else 0
    except ValueError:
        start = 0
    start %= len(order)
    batch = [order[(start + k) % len(order)] for k in range(size)]
    cursor = (start + size) % len(order)
    if row is None:
        session.add(AppSetting(key=CURSOR_KEY, value=str(cursor)))
    else:
        row.value = str(cursor)
        session.add(row)
    session.commit()
    return batch, cursor


def _sweep_sync(
    engine: Engine,
    client: BudgetedClient,
    orcid: OrcidClient | None,
    batch: int,
    enrich: int,
    now: datetime,
) -> DiscoveryRun:
    run = DiscoveryRun(kind=SWEEP_KIND, status="running")
    with Session(engine) as session:
        session.add(run)
        session.commit()
        run_id = run.id
        status, error = "ok", None
        found = added = enriched = 0
        target = ""
        try:
            ids, cursor = next_batch(session, batch)
            target = f"{len(ids)} universities, next position {cursor}"
            for uid in ids:
                uni = session.get(University, uid)
                if uni is None:
                    continue
                res = discover_university(session, client, uni, max_authors=SWEEP_AUTHORS, now=now)
                found += res.authors_seen
                added += res.created
            todo = session.exec(
                select(Professor)
                .where(
                    col(Professor.enriched_at).is_(None), col(Professor.openalex_id).is_not(None)
                )
                .order_by(col(Professor.citations).desc(), col(Professor.id))
                .limit(max(0, min(enrich, SWEEP_ENRICH_MAX)))
            ).all()
            for prof in todo:
                try:
                    enrich_professor(session, prof, client, orcid, now=now)
                    enriched += 1
                except (EnrichError, SourceError):
                    session.rollback()
                    # Stamp it so a failing professor does not take a slot in every sweep.
                    failed = session.get(Professor, prof.id)
                    if failed is not None:
                        failed.enriched_at = now.replace(tzinfo=None)
                        session.add(failed)
                        session.commit()
        except BudgetExceeded:
            session.rollback()
            status, error = "partial", "request budget used up"
        except OpenAlexError as exc:
            session.rollback()
            status, error = "error", str(exc)[:200]
        except Exception:
            session.rollback()
            status, error = "error", "unexpected error"
        row = session.get(DiscoveryRun, run_id) or run
        row.target = f"{target}, enriched {enriched}"[:200]
        row.status, row.error, row.found, row.added = status, error, found, added
        row.finished_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(row)
        session.commit()
        session.refresh(row)
        session.expunge(row)
        return row


async def run_professor_sweep(
    engine: Engine,
    *,
    client: BudgetedClient,
    orcid: OrcidClient | None = None,
    batch: int = SWEEP_BATCH,
    enrich: int = SWEEP_ENRICH,
    now: datetime | None = None,
) -> DiscoveryRun:
    """One rotating step of the worldwide sweep: discover professors of the next ``batch``
    universities (targets first, then the rest, wrapping around), then enrich the ``enrich`` most
    cited professors not enriched yet. Bounded by the client's request budget; records
    DiscoveryRun(kind="professors_sweep")."""
    when = now or datetime.now(UTC)
    return await run_in_threadpool(_sweep_sync, engine, client, orcid, batch, enrich, when)
