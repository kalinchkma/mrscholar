"""One-shot automation bootstrap and status.

Runs the four automation jobs (feeds, universities, professors, trends) once, now, in a
background thread, reusing the scheduler's job functions. A process-wide registry of running
kinds keeps the scheduler and the bootstrap from running the same kind twice, and a bootstrap
lock keeps two bootstraps from running at once.
"""

import asyncio
import logging
import os
import threading
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session, col, func, select

from .. import jobs
from ..models import (
    AppSetting,
    DiscoveryRun,
    Opportunity,
    Professor,
    Source,
    TrendTopic,
)
from .discovery.universities import discovery_progress

log = logging.getLogger("mrscholar.automation")

ENV_FLAG = "MRSCHOLAR_AUTO_BOOTSTRAP"
OFF_VALUES = {"0", "off", "false", "no", "disabled"}
AUTO_BOOTSTRAP_DELAY_SECONDS = 8.0

# API kind -> kind recorded in discovery_runs.
KINDS: dict[str, str] = {
    "feeds": "feeds",
    "universities": "university_pages",
    "professors": "professors",
    "trends": "trends",
}
# Scheduler job id -> API kind.
JOB_KINDS = {
    "feeds-daily": "feeds",
    "universities-crawl": "universities",
    "professors-daily": "professors",
    "trends-weekly": "trends",
}

_state = threading.Lock()
_running: set[str] = set()
_bootstrap_lock = threading.Lock()


def try_mark_running(kind: str) -> bool:
    """Claim ``kind``; False when it is already running."""
    with _state:
        if kind in _running:
            return False
        _running.add(kind)
        return True


def mark_done(kind: str) -> None:
    with _state:
        _running.discard(kind)


def running_kinds() -> list[str]:
    with _state:
        return [k for k in KINDS if k in _running]


# ------------------------------------------------------------------- bootstrap


def _jobs(engine: Engine, data_dir: Path) -> dict[str, Callable[[], Awaitable[object]]]:
    from . import scheduler as sch  # looked up at call time

    return {
        "feeds": lambda: sch._job_feeds(engine),
        "universities": lambda: sch._job_universities(engine),
        "professors": lambda: sch._job_professors(engine, data_dir),
        "trends": lambda: sch._job_trends(engine, data_dir),
    }


async def _run_claimed(
    engine: Engine,
    data_dir: Path,
    kinds: list[str],
    handle: jobs.JobHandle | None = None,
) -> list[str]:
    """Run each claimed kind in turn. Returns the kinds that failed."""
    work = _jobs(engine, data_dir)
    failed: list[str] = []
    total = len(kinds)
    for n, kind in enumerate(kinds):
        if handle is not None:
            handle.progress(n, total, f"Running {kind}")
        try:
            await work[kind]()
        except Exception as exc:  # one failing kind must not stop the others
            failed.append(kind)
            log.error("bootstrap %s failed: %s", kind, type(exc).__name__)
        finally:
            mark_done(kind)
    if handle is not None:
        handle.progress(total, total, "finished")
    return failed


def _thread_main(
    engine: Engine,
    data_dir: Path,
    kinds: list[str],
    handle: jobs.JobHandle | None = None,
) -> None:
    try:
        failed = asyncio.run(_run_claimed(engine, data_dir, kinds, handle))
        if handle is not None:
            handle.finish({"kinds": kinds, "failed": failed})
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt | SystemExit):
            raise
        log.error("bootstrap failed: %s", type(exc).__name__)
        if handle is not None:
            handle.fail(f"bootstrap failed ({type(exc).__name__})")
    finally:
        for kind in kinds:
            mark_done(kind)  # idempotent; covers a crash before a kind was reached
        _bootstrap_lock.release()


def _bootstrap_job(kinds: list[str]) -> jobs.JobHandle | None:
    try:
        handle = jobs.create_job("bootstrap", "Setting up automation", target=None)
    except jobs.TooManyJobsError:
        return None
    handle.progress(0, len(kinds), "starting")
    return handle


def start_bootstrap(engine: Engine, data_dir: Path) -> tuple[list[str], list[str], str | None]:
    """Start the jobs in a background thread. Returns (started, skipped, job_id) where job_id is
    the registry job (None when nothing started or the registry was full).

    Kinds already running (scheduler or an earlier bootstrap) are skipped. While a bootstrap is
    in progress a second call starts nothing and skips every kind.
    """
    if not _bootstrap_lock.acquire(blocking=False):
        return [], list(KINDS), None
    started: list[str] = []
    skipped: list[str] = []
    handle: jobs.JobHandle | None = None
    try:
        for kind in KINDS:
            (started if try_mark_running(kind) else skipped).append(kind)
        if not started:
            _bootstrap_lock.release()
            return [], skipped, None
        handle = _bootstrap_job(started)
        threading.Thread(
            target=_thread_main,
            args=(engine, data_dir, list(started), handle),
            name="mrscholar-bootstrap",
            daemon=True,
        ).start()
    except BaseException:
        if handle is not None:
            handle.fail("could not start")
        for kind in started:
            mark_done(kind)
        _bootstrap_lock.release()
        raise
    return started, skipped, handle.id if handle is not None else None


def auto_bootstrap_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "").strip().lower() not in OFF_VALUES


def should_auto_bootstrap(engine: Engine) -> bool:
    """First start after onboarding: onboarding_done is set and nothing has ever run."""
    try:
        with Session(engine) as session:
            flag = session.get(AppSetting, "onboarding_done")
            if flag is None or flag.value.strip().lower() in OFF_VALUES | {""}:
                return False
            return session.exec(select(DiscoveryRun.id).limit(1)).first() is None
    except SQLAlchemyError:
        return False


def _deferred_bootstrap(engine: Engine, data_dir: Path) -> None:
    if auto_bootstrap_enabled() and should_auto_bootstrap(engine):
        try:
            start_bootstrap(engine, data_dir)
        except Exception as exc:
            log.error("automatic bootstrap failed to start: %s", type(exc).__name__)


def schedule_first_start_bootstrap(
    engine: Engine, data_dir: Path, delay: float = AUTO_BOOTSTRAP_DELAY_SECONDS
) -> threading.Timer | None:
    """Kick one bootstrap shortly after startup (non-blocking). Returns the timer to cancel."""
    if not auto_bootstrap_enabled():
        return None
    timer = threading.Timer(delay, _deferred_bootstrap, args=(engine, data_dir))
    timer.daemon = True
    timer.start()
    return timer


# ---------------------------------------------------------------------- status

_SEVERITY = ["error", "failed", "partial", "ok", "skipped"]


def error_code(status: str, error: str | None) -> str | None:
    """A short fixed code for a failed run. Raw messages may hold URLs, so never returned."""
    if status in ("ok", "running", "skipped"):
        return None
    if not error:
        return "error"
    e = error.lower()
    for needle, code in (
        ("budget", "budget_exhausted"),
        ("no usable website", "no_website"),
        ("timeout", "timeout"),
        ("robots", "blocked"),
        ("unreachable", "unreachable"),
        ("network", "network"),
        ("http 403", "blocked"),
        ("http 401", "blocked"),
        ("http ", "http_error"),
        ("unexpected", "internal"),
    ):
        if needle in e:
            return code
    return "error"


FEED_LABELS = {
    "feed_sedia": "EU Funding & Tenders",
    "feed_grants_gov": "Grants.gov",
    "feed_euraxess": "EURAXESS",
}


def _feed_sources(rows: list[DiscoveryRun]) -> list[dict]:
    """Latest run of each feed connector: its label, status and a fixed error code."""
    latest: dict[str, DiscoveryRun] = {}
    for r in rows:  # newest first
        if r.target in FEED_LABELS and r.target not in latest:
            latest[r.target] = r
    return [
        {
            "name": FEED_LABELS[key],
            "status": "interrupted" if r.status == "running" else r.status,
            "error_type": error_code(r.status, r.error),
        }
        for key, r in latest.items()
    ]


def _kind_status(session: Session, kind: str, running: bool) -> dict:
    db_kind = KINDS[kind]
    latest = session.exec(
        select(DiscoveryRun)
        .where(col(DiscoveryRun.kind) == db_kind)
        .order_by(col(DiscoveryRun.started_at).desc(), col(DiscoveryRun.id).desc())
        .limit(1)
    ).first()
    if latest is None:
        return {
            "last_started": None,
            "last_finished": None,
            "status": "running" if running else "never",
            "found": 0,
            "added": 0,
            "error_type": None,
            "sources": [],
        }
    # One bootstrap writes several rows (a feed or a university each): sum the latest burst.
    rows = session.exec(
        select(DiscoveryRun)
        .where(
            col(DiscoveryRun.kind) == db_kind,
            col(DiscoveryRun.started_at) >= latest.started_at - timedelta(hours=6),
        )
        .order_by(col(DiscoveryRun.started_at).desc())
        .limit(500)
    ).all()
    finished = [r.finished_at for r in rows if r.finished_at is not None]
    if running:
        status = "running"
    else:
        # A "running" row with no live job was interrupted (app closed mid-run).
        seen = ["interrupted" if r.status == "running" else r.status for r in rows]
        status = next((s for s in _SEVERITY if s in seen), seen[0])
        if status == "skipped" and "ok" in seen:
            status = "ok"
        # One failing source among working ones is a partial success, not a blanket failure.
        if status in ("error", "failed") and "ok" in seen:
            status = "partial"
    bad = next((r for r in rows if r.status not in ("ok", "running", "skipped")), None)
    sources = _feed_sources(rows) if db_kind == "feeds" else []
    return {
        "last_started": latest.started_at.isoformat() + "Z",
        "last_finished": (max(finished).isoformat() + "Z") if finished else None,
        "status": status,
        "found": sum(r.found for r in rows),
        "added": sum(r.added for r in rows),
        "error_type": error_code(bad.status, bad.error) if bad is not None else None,
        "sources": sources,
    }


def _count(session: Session, column) -> int:
    return int(session.exec(select(func.count()).select_from(column)).one())


def automation_status(engine: Engine) -> dict:
    running = running_kinds()
    with Session(engine) as session:
        kinds = {k: _kind_status(session, k, k in running) for k in KINDS}
        counts = {
            "opportunities": _count(session, Opportunity),
            "sources_auto": int(
                session.exec(
                    select(func.count()).select_from(Source).where(col(Source.origin) == "auto")
                ).one()
            ),
            "professors": _count(session, Professor),
            "trend_topics": _count(session, TrendTopic),
        }
        discovery = discovery_progress(session)
    return {"kinds": kinds, "counts": counts, "running": running, "discovery": discovery}
