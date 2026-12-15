"""Daily collection job (APScheduler). Started from the app lifespan; never blocks startup."""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from .. import jobs
from ..models import AppSetting, DiscoveryRun, InterestProfile, RunLog, utcnow
from .fetcher import Fetcher
from .runner import run_and_release, try_start

log = logging.getLogger("mrscholar.collect")

ENV_FLAG = "MRSCHOLAR_COLLECT_SCHEDULER"
SETTING_KEY = "collect.scheduler"
FIRST_RUN_DELAY_SECONDS = 120
OFF_VALUES = {"0", "off", "false", "no", "disabled"}


def scheduler_enabled(engine: Engine) -> bool:
    """On by default. Off when the env var or the 'collect.scheduler' setting says so."""
    if os.environ.get(ENV_FLAG, "").strip().lower() in OFF_VALUES:
        return False
    try:
        with Session(engine) as session:
            row = session.get(AppSetting, SETTING_KEY)
    except Exception:
        return True
    return not (row is not None and row.value.strip().lower() in OFF_VALUES)


JOB_LABELS = {
    "feeds": "funding feeds",
    "universities": "university page discovery",
    "professors": "professor discovery",
    "professors_sweep": "worldwide professor sweep",
    "trends": "research trends",
}


def _scheduled_job(kind: str, what: str) -> jobs.JobHandle | None:
    """Show a scheduler run in the job registry. Never blocks or fails the run."""
    try:
        return jobs.create_job(kind, f"Scheduled: {what}")
    except jobs.TooManyJobsError:
        return None


def _run_due(engine: Engine, fetcher_factory: Callable[[], Fetcher]) -> None:
    run_id = try_start(engine)
    if run_id is None:
        log.info("scheduled collection skipped: a run is already in progress")
        return
    handle = _scheduled_job("collect", "collection of due sources")
    try:
        run_and_release(engine, run_id, only_due=True, fetcher_factory=fetcher_factory)
    except BaseException as exc:
        if handle is not None:
            handle.fail(f"scheduled run failed ({type(exc).__name__})")
        raise
    if handle is not None:
        handle.finish({"run_id": run_id})


def _catch_up(engine: Engine, fetcher_factory: Callable[[], Fetcher]) -> None:
    """After app start: run once if the last run is older than a day."""
    with Session(engine) as session:
        last = session.exec(select(RunLog).order_by(col(RunLog.started).desc()).limit(1)).first()
    if last is None or last.started < utcnow() - timedelta(hours=24):
        _run_due(engine, fetcher_factory)


# Batch-6 automation jobs: id -> (kind in discovery_runs, period, first-run delay in minutes).
# Delays differ so the jobs never start together; each runs at most one instance at a time.
DAY = timedelta(days=1)
WEEK = timedelta(days=7)
CRAWL_PERIOD = timedelta(minutes=30)
# Jobs that work through a queue in small steps: the 'ran recently' guard does not apply.
BATCH_JOBS = {"universities-crawl", "professors-sweep"}
SWEEP_PERIOD = timedelta(minutes=30)
AUTOMATION_JOBS = {
    "feeds-daily": ("feeds", DAY, 10),
    # Small batches of the university crawl queue; each university is rechecked every 30 days.
    "universities-crawl": ("university_pages", CRAWL_PERIOD, 25),
    "professors-daily": ("professors", DAY, 40),
    # A few universities per run, rotating through all of them (targets first), then enrich.
    "professors-sweep": ("professors_sweep", SWEEP_PERIOD, 18),
    "trends-weekly": ("trends", WEEK, 55),
}
MISFIRE_GRACE_SECONDS = 3600
# Jobs that have no entry in the automation module's JOB_KINDS (they are not bootstrap steps).
EXTRA_JOB_KINDS = {"professors-sweep": "professors_sweep"}


def _recently_ran(engine: Engine, kind: str, period: timedelta) -> bool:
    """True when a run of this kind started within 90% of its period (restart catch-up guard)."""
    cutoff = utcnow() - period * 0.9
    with Session(engine) as session:
        last = session.exec(
            select(DiscoveryRun.started_at)
            .where(col(DiscoveryRun.kind) == kind)
            .order_by(col(DiscoveryRun.started_at).desc())
            .limit(1)
        ).first()
    return last is not None and last >= cutoff


FIRST_TRENDS_DELAY_MIN = 12  # until the first trends run exists (distinct from the other delays)


def _ever_ran(engine: Engine, kind: str) -> bool:
    with Session(engine) as session:
        return (
            session.exec(
                select(DiscoveryRun.id).where(col(DiscoveryRun.kind) == kind).limit(1)
            ).first()
            is not None
        )


def _guarded(job_id: str, engine: Engine, work: Callable[[], Awaitable[object]]) -> None:
    """Run one automation job. Skips when it ran recently; never raises; logs no secrets."""
    from .automation import JOB_KINDS, mark_done, try_mark_running

    kind, period, _ = AUTOMATION_JOBS[job_id]
    api_kind = EXTRA_JOB_KINDS.get(job_id) or JOB_KINDS[job_id]
    claimed = False
    handle: jobs.JobHandle | None = None
    try:
        if job_id not in BATCH_JOBS and _recently_ran(engine, kind, period):
            log.info("job %s skipped: ran recently", job_id)
            return
        claimed = try_mark_running(api_kind)
        if not claimed:
            log.info("job %s skipped: already running", job_id)
            return
        handle = _scheduled_job(api_kind, JOB_LABELS.get(api_kind, job_id))
        asyncio.run(work())
        if handle is not None:
            handle.finish()
        log.info("job %s finished", job_id)
    except BaseException as exc:  # a job must never take the scheduler down
        if isinstance(exc, KeyboardInterrupt | SystemExit):
            raise
        # Only the exception type: messages and tracebacks can carry URLs with keys.
        log.error("job %s failed: %s", job_id, type(exc).__name__)
        if handle is not None:
            handle.fail(f"scheduled run failed ({type(exc).__name__})")
    finally:
        if claimed:
            mark_done(api_kind)


def _openalex_client(engine: Engine, data_dir: Path):
    from ..research import trends as tr

    with Session(engine) as session:
        row = session.get(AppSetting, "openalex_mailto")
        mailto = row.value if row else None
    return tr.make_client(
        max_requests=None, mailto=mailto, cache_dir=data_dir / "cache" / "openalex"
    )


def _profile_field_names(engine: Engine) -> list[str]:
    """Field names of the saved interest profiles (same rule as POST /trends/refresh)."""
    from ..research import trends as tr

    with Session(engine) as session:
        rows = session.exec(select(InterestProfile.fields)).all()
    names: list[str] = []
    for fields in rows:
        for f in fields or []:
            if isinstance(f, str) and f.strip() and f.strip() not in names:
                names.append(f.strip()[:100])
    return names[: tr.MAX_FIELDS]


async def _job_feeds(engine: Engine) -> None:
    from .feeds import run_feeds

    await run_feeds(engine)


async def _job_universities(engine: Engine) -> None:
    from .discovery import run_university_discovery

    await run_university_discovery(engine, None)


async def _job_professors(engine: Engine, data_dir: Path) -> None:
    from ..research.professor_discovery import run_professor_discovery

    client = await asyncio.to_thread(_openalex_client, engine, data_dir)
    try:
        await run_professor_discovery(engine, client=client)
    finally:
        await asyncio.to_thread(client.close)


async def _job_professor_sweep(engine: Engine, data_dir: Path) -> None:
    from ..research.clients import OrcidClient
    from ..research.professor_discovery import run_professor_sweep

    client = await asyncio.to_thread(_openalex_client, engine, data_dir)
    orcid = OrcidClient(cache_dir=data_dir / "cache" / "orcid")
    try:
        await run_professor_sweep(engine, client=client, orcid=orcid)
    finally:
        await asyncio.to_thread(client.close)
        await asyncio.to_thread(orcid.close)


async def _job_trends(engine: Engine, data_dir: Path) -> None:
    from ..research import trends as tr

    names = await asyncio.to_thread(_profile_field_names, engine)
    if not names:
        return
    client = await asyncio.to_thread(_openalex_client, engine, data_dir)
    try:
        ids = await asyncio.to_thread(tr.resolve_profile_fields, client, names)
        if not ids:
            return
        year = tr.last_full_year()  # the current year is incomplete: growth would be negative
        await tr.compute_trends(engine, ids, [year - 1, year], client=client)
    finally:
        await asyncio.to_thread(client.close)


def _add_automation_jobs(scheduler: BackgroundScheduler, engine: Engine, data_dir: Path) -> None:
    work: dict[str, Callable[[], Awaitable[object]]] = {
        "feeds-daily": lambda: _job_feeds(engine),
        "universities-crawl": lambda: _job_universities(engine),
        "professors-daily": lambda: _job_professors(engine, data_dir),
        "professors-sweep": lambda: _job_professor_sweep(engine, data_dir),
        "trends-weekly": lambda: _job_trends(engine, data_dir),
    }
    now = datetime.now(UTC)
    for job_id, (kind, period, delay_min) in AUTOMATION_JOBS.items():
        if kind == "trends" and not _ever_ran(engine, kind):
            # Weekly with a long delay never fires in an app that is restarted often.
            delay_min = FIRST_TRENDS_DELAY_MIN
        scheduler.add_job(
            _guarded,
            "interval",
            seconds=int(period.total_seconds()),
            start_date=now + timedelta(minutes=delay_min),
            args=[job_id, engine, work[job_id]],
            id=job_id,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=MISFIRE_GRACE_SECONDS,
        )


def start_scheduler(
    engine: Engine,
    fetcher_factory: Callable[[], Fetcher] = Fetcher,
    data_dir: Path | None = None,
) -> BackgroundScheduler | None:
    """Start the background scheduler, or return None when disabled or it cannot start."""
    try:
        if not scheduler_enabled(engine):
            return None
        scheduler = BackgroundScheduler(daemon=True, timezone="UTC")
        scheduler.add_job(
            _run_due,
            "interval",
            hours=24,
            args=[engine, fetcher_factory],
            id="collect-daily",
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            _catch_up,
            "date",
            run_date=datetime.now(UTC) + timedelta(seconds=FIRST_RUN_DELAY_SECONDS),
            args=[engine, fetcher_factory],
            id="collect-catch-up",
        )
        if data_dir is not None:
            _add_automation_jobs(scheduler, engine, data_dir)
        scheduler.start()
        return scheduler
    except Exception:
        log.exception("could not start the collection scheduler")
        return None


def stop_scheduler(scheduler: BackgroundScheduler | None) -> None:
    if scheduler is not None:
        try:
            scheduler.shutdown(wait=False)
        except Exception:
            log.exception("could not stop the collection scheduler")
