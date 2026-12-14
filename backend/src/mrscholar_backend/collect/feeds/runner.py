"""``run_feeds``: pull every feed connector into the opportunities pipeline."""

import asyncio
import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from ...models import DiscoveryRun, OpportunitySource, Source, utcnow
from ..candidate import Candidate, ParseError, finalize
from ..fetcher import FetchError
from ..store import upsert_candidates
from . import euraxess, grants_gov, scholars4dev, sedia
from .http import FeedHttp
from .registry import BY_KEY, FEED_SOURCES, KIND, ensure_feed_sources

log = logging.getLogger("mrscholar.collect.feeds")

FEEDS_LOCK = threading.Lock()
HttpFactory = Callable[[float], FeedHttp]


@dataclass
class FeedOutcome:
    key: str
    status: str  # ok | failed | skipped
    found: int = 0
    added: int = 0
    changed: int = 0
    error: str | None = None


@dataclass
class FeedsResult:
    status: str  # finished | busy
    outcomes: list[FeedOutcome]


def default_http(min_interval: float) -> FeedHttp:
    return FeedHttp(min_interval=min_interval)


def _fetch(
    key: str, http: FeedHttp, session: Session, source: Source, api_key: str
) -> list[Candidate]:
    if key == "feed_sedia":
        return sedia.fetch_all(http)
    if key == "feed_grants_gov":
        return grants_gov.fetch_all(http, api_key)
    if key == "feed_scholars4dev":
        return scholars4dev.fetch_all(http)
    known = set(
        session.exec(
            select(OpportunitySource.found_url).where(col(OpportunitySource.source_id) == source.id)
        ).all()
    )
    return euraxess.fetch_all(http, known=known)


def _run_one(
    engine: Engine, key: str, http_factory: HttpFactory, grants_key: str | None
) -> FeedOutcome:
    definition = BY_KEY[key]
    outcome = FeedOutcome(key, "ok")
    with Session(engine) as session:
        source = ensure_feed_sources(session)[key]
        run = DiscoveryRun(kind=KIND, target=key, started_at=utcnow(), status="running")
        session.add(run)
        session.commit()
        api_key = (grants_key if grants_key is not None else grants_gov.take_key()) or ""
        now = utcnow()
        if not source.enabled:
            outcome.status, outcome.error = "skipped", "source is disabled"
        elif definition.needs_key and not api_key:
            outcome.status, outcome.error = "skipped", "no API key configured"
        else:
            http = http_factory(definition.min_interval)
            try:
                raw = _fetch(key, http, session, source, api_key)
                cands = [c for c in (finalize(c) for c in raw) if c is not None]
                result = upsert_candidates(session, source, cands, now)
                source.last_checked = source.last_success = now
                source.fail_count = 0
                session.add(source)
                session.commit()
                outcome.found, outcome.added, outcome.changed = (
                    result.seen,
                    result.new,
                    result.changed,
                )
            except (FetchError, ParseError) as exc:
                session.rollback()
                outcome.status, outcome.error = "failed", str(exc)[:200]
            except Exception as exc:  # a connector must never crash the scheduler
                session.rollback()
                log.warning("feed %s failed with %s", key, type(exc).__name__)
                outcome.status, outcome.error = "failed", f"unexpected error ({type(exc).__name__})"
            finally:
                http.close()
            if outcome.status == "failed":
                fresh = session.get(Source, source.id)
                if fresh is not None:
                    fresh.last_checked = now
                    fresh.fail_count = (fresh.fail_count or 0) + 1
                    session.add(fresh)
                    session.commit()
        row = session.get(DiscoveryRun, run.id)
        if row is not None:
            row.finished_at = utcnow()
            row.status = outcome.status
            row.found, row.added, row.error = outcome.found, outcome.added, outcome.error
            session.add(row)
            session.commit()
    log.info("feed %s: %s found=%s new=%s", key, outcome.status, outcome.found, outcome.added)
    return outcome


async def run_feeds(
    engine: Engine,
    *,
    only: Sequence[str] | None = None,
    http_factory: HttpFactory = default_http,
    grants_api_key: str | None = None,
) -> FeedsResult:
    """Run the feed connectors one after the other; one DiscoveryRun(kind="feeds") per connector.

    ``only`` limits the run to connector keys (feed_sedia, feed_grants_gov, feed_euraxess,
    feed_scholars4dev);
    unknown keys are ignored. A connector without its key (Grants.gov) or whose source row is
    disabled is skipped with status "skipped". A failing connector never stops the others and
    nothing is raised for source errors. Returns status "busy" (and does nothing) when another
    feeds run is in progress. ``http_factory`` and ``grants_api_key`` exist for tests.
    """
    if not FEEDS_LOCK.acquire(blocking=False):
        return FeedsResult("busy", [])
    try:
        keys = [d.key for d in FEED_SOURCES if only is None or d.key in only]
        outcomes = [
            await asyncio.to_thread(_run_one, engine, key, http_factory, grants_api_key)
            for key in keys
        ]
        return FeedsResult("finished", outcomes)
    finally:
        FEEDS_LOCK.release()
