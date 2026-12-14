"""Collection run: fetch -> change detection -> parse -> normalise -> upsert -> run_log."""

import datetime as dt
import hashlib
import json
import logging
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import feedparser
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, or_, select

from ..models import AppSetting, RunLog, Source, utcnow
from .candidate import ParseContext, ParseError, finalize
from .fetcher import Fetcher, FetchError, FetchResult
from .htmlutil import body_text, parse_html
from .parsers import PARSERS, ParserFn, get_parser
from .registry import definition_for, ensure_default_sources
from .store import upsert_candidates

log = logging.getLogger("mrscholar.collect")

# One run at a time per process (API, scheduler and CLI share it).
RUN_LOCK = threading.Lock()
MAX_DETAIL_ROWS = 500

FetchFn = Callable[[Source], FetchResult]
FetchFactory = Callable[[Session], tuple[FetchFn, Callable[[], None]]]


@dataclass
class SourceOutcome:
    source_id: int
    name: str
    status: str  # ok | unchanged | failed
    found: int = 0
    new: int = 0
    changed: int = 0
    error: str | None = None


# ----------------------------------------------------------------------- helpers


def fingerprint(content: bytes, *, is_feed: bool) -> str:
    """Hash of what matters: feed entries or visible page text (not markup, tokens or scripts)."""
    material: bytes
    try:
        if is_feed:
            parsed = feedparser.parse(content)
            material = json.dumps(
                [(e.get("link"), e.get("title"), e.get("summary")) for e in parsed.entries]
            ).encode()
            if not parsed.entries:
                material = content
        else:
            material = body_text(parse_html(content.decode("utf-8", errors="replace"))).encode()
    except Exception:  # unparsable content still gets a stable hash of the raw bytes
        material = content
    return hashlib.sha256(material).hexdigest()


def parser_for(source: Source) -> tuple[ParserFn, ParseContext, bool]:
    """(parse function, context, is_feed) for a source row."""
    definition = definition_for(source)
    if definition is not None:
        ctx = ParseContext(
            url=source.url,
            country=source.country or definition.country,
            type=definition.type,
            degree_hint=definition.degree_hint,
            title_from=definition.title_from,
        )
        return PARSERS[definition.parser], ctx, definition.parser == "feed"
    fn = get_parser(source.parser_key, source.kind)
    return fn, ParseContext(url=source.url, country=source.country), fn is PARSERS["feed"]


def _cache_key(source_id: int | None) -> str:
    return f"collect.cache.{source_id}"


def _load_cache(session: Session, source: Source) -> dict[str, str | None]:
    row = session.get(AppSetting, _cache_key(source.id))
    if row is None:
        return {}
    try:
        data = json.loads(row.value)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _save_cache(session: Session, source: Source, res: FetchResult) -> None:
    if not (res.etag or res.last_modified):
        return
    value = json.dumps({"etag": res.etag, "last_modified": res.last_modified})
    row = session.get(AppSetting, _cache_key(source.id))
    if row is None:
        session.add(AppSetting(key=_cache_key(source.id), value=value))
    else:
        row.value = value
        session.add(row)


# ----------------------------------------------------------------------- one source


def collect_source(
    session: Session, source: Source, fetch: FetchFn, *, force: bool = False
) -> SourceOutcome:
    """Process one source. Never raises: failures are recorded on the source and returned."""
    now = utcnow()
    if source.id is None:
        raise RuntimeError("missing database id")
    source_id = source.id
    outcome = SourceOutcome(source_id, source.name or source.url, "ok")
    try:
        res = fetch(source)
        source.last_checked = now
        if res.not_modified:
            source.last_success = now
            source.fail_count = 0
            outcome.status = "unchanged"
        else:
            parse, ctx, is_feed = parser_for(source)
            digest = fingerprint(res.content, is_feed=is_feed)
            if digest == source.content_hash and not force:
                source.last_success = now
                source.fail_count = 0
                outcome.status = "unchanged"
            else:
                raw = parse(res.content, ctx)
                cands = [c for c in (finalize(c) for c in raw) if c is not None]
                result = upsert_candidates(session, source, cands, now)
                source.content_hash = digest
                source.last_success = now
                source.fail_count = 0
                outcome.found, outcome.new, outcome.changed = (
                    result.seen,
                    result.new,
                    result.changed,
                )
        _save_cache(session, source, res)
        session.add(source)
        session.commit()
    except (FetchError, ParseError) as exc:
        session.rollback()
        outcome.status, outcome.error = "failed", str(exc)[:200]
        _record_failure(session, source_id, now)
    except Exception as exc:
        session.rollback()
        log.exception("unexpected error while collecting source %s", source_id)
        outcome.status, outcome.error = "failed", f"unexpected error ({type(exc).__name__})"
        _record_failure(session, source_id, now)
    return outcome


def _record_failure(session: Session, source_id: int, now: dt.datetime) -> None:
    fresh = session.get(Source, source_id)
    if fresh is None:
        return
    fresh.last_checked = now
    fresh.fail_count = (fresh.fail_count or 0) + 1
    session.add(fresh)
    session.commit()


# ----------------------------------------------------------------------- fetch strategies


def online_fetch(fetcher: Fetcher, session: Session, *, force: bool) -> FetchFn:
    def fetch(source: Source) -> FetchResult:
        cache = {} if force else _load_cache(session, source)
        return fetcher.fetch(
            source.url, etag=cache.get("etag"), last_modified=cache.get("last_modified")
        )

    return fetch


def offline_fetch(fixtures_dir: Path) -> FetchFn:
    """Serve each default source from its saved sample page."""

    def fetch(source: Source) -> FetchResult:
        definition = definition_for(source)
        if definition is None:
            raise FetchError("no fixture for this source")
        try:
            content = (fixtures_dir / definition.fixture).read_bytes()
        except OSError:
            raise FetchError("fixture file missing") from None
        return FetchResult(source.url, 200, content, "utf-8", None, None)

    return fetch


# ----------------------------------------------------------------------- a whole run


def start_run(engine: Engine) -> int:
    with Session(engine) as session:
        run = RunLog(started=utcnow(), details={"status": "running"})
        session.add(run)
        session.commit()
        if run.id is None:
            raise RuntimeError("missing database id")
        return run.id


def _select_sources(
    session: Session,
    source_ids: list[int] | None,
    only_due: bool,
    now: dt.datetime,
    defaults_only: bool = False,
) -> list[Source]:
    stmt = select(Source).where(col(Source.enabled).is_(True)).order_by(col(Source.id))
    # Feed connectors (parser_key "feed_*") run through collect.feeds, not this collector.
    stmt = stmt.where(
        or_(
            col(Source.parser_key).is_(None),
            ~col(Source.parser_key).startswith("feed_", autoescape=True),
        )
    )
    if defaults_only:
        stmt = stmt.where(col(Source.is_default).is_(True))
    if source_ids:
        stmt = stmt.where(col(Source.id).in_(source_ids))
    rows = list(session.exec(stmt).all())
    if only_due:
        rows = [
            s
            for s in rows
            if s.last_checked is None
            or s.last_checked + dt.timedelta(minutes=s.check_interval_minutes) <= now
        ]
    return rows


def execute_run(
    engine: Engine,
    run_id: int,
    *,
    fetch_factory: FetchFactory,
    source_ids: list[int] | None = None,
    only_due: bool = False,
    force: bool = False,
    defaults_only: bool = False,
    on_outcome: Callable[[SourceOutcome], None] | None = None,
) -> RunLog:
    """Run the sources and fill in the run_log row ``run_id``. Never raises for source errors."""
    outcomes: list[SourceOutcome] = []
    with Session(engine) as session:
        try:
            ensure_default_sources(session)
            sources = _select_sources(session, source_ids, only_due, utcnow(), defaults_only)
            fetch, close = fetch_factory(session)
            try:
                for source in sources:
                    outcome = collect_source(session, source, fetch, force=force)
                    outcomes.append(outcome)
                    if on_outcome:
                        on_outcome(outcome)
            finally:
                close()
            status = "finished"
        except Exception:
            log.exception("collection run aborted")
            session.rollback()
            status = "aborted"
        run = session.get(RunLog, run_id)
        if run is None:
            run = RunLog(started=utcnow())
        run.finished = utcnow()
        run.sources_checked = len(outcomes)
        run.new_count = sum(o.new for o in outcomes)
        run.changed_count = sum(o.changed for o in outcomes)
        run.failed_count = sum(1 for o in outcomes if o.status == "failed")
        run.details = {
            "status": status,
            "sources": [asdict(o) for o in outcomes[:MAX_DETAIL_ROWS]],
        }
        session.add(run)
        session.commit()
        session.refresh(run)
        return run


def run_online(
    engine: Engine,
    run_id: int,
    *,
    fetcher_factory: Callable[[], Fetcher] = Fetcher,
    source_ids: list[int] | None = None,
    only_due: bool = False,
    force: bool = False,
    on_outcome: Callable[[SourceOutcome], None] | None = None,
) -> RunLog:
    def factory(session: Session) -> tuple[FetchFn, Callable[[], None]]:
        fetcher = fetcher_factory()
        return online_fetch(fetcher, session, force=force), fetcher.close

    return execute_run(
        engine,
        run_id,
        fetch_factory=factory,
        source_ids=source_ids,
        only_due=only_due,
        force=force,
        on_outcome=on_outcome,
    )


def run_offline(
    engine: Engine,
    run_id: int,
    fixtures_dir: Path,
    *,
    source_ids: list[int] | None = None,
    force: bool = False,
    on_outcome: Callable[[SourceOutcome], None] | None = None,
) -> RunLog:
    def factory(_session: Session) -> tuple[FetchFn, Callable[[], None]]:
        return offline_fetch(fixtures_dir), lambda: None

    return execute_run(
        engine,
        run_id,
        fetch_factory=factory,
        source_ids=source_ids,
        force=force,
        defaults_only=True,
        on_outcome=on_outcome,
    )
