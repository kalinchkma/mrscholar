"""Daily collection job (APScheduler). Started from the app lifespan; never blocks startup."""

import logging
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from ..models import AppSetting, RunLog, utcnow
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


def _run_due(engine: Engine, fetcher_factory: Callable[[], Fetcher]) -> None:
    run_id = try_start(engine)
    if run_id is None:
        log.info("scheduled collection skipped: a run is already in progress")
        return
    run_and_release(engine, run_id, only_due=True, fetcher_factory=fetcher_factory)


def _catch_up(engine: Engine, fetcher_factory: Callable[[], Fetcher]) -> None:
    """After app start: run once if the last run is older than a day."""
    with Session(engine) as session:
        last = session.exec(select(RunLog).order_by(col(RunLog.started).desc()).limit(1)).first()
    if last is None or last.started < utcnow() - timedelta(hours=24):
        _run_due(engine, fetcher_factory)


def start_scheduler(
    engine: Engine, fetcher_factory: Callable[[], Fetcher] = Fetcher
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
