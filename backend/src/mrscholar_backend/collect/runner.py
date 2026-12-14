"""Start collection runs from the API and the scheduler (one at a time per process)."""

import logging
from collections.abc import Callable

from sqlalchemy.engine import Engine

from .engine import RUN_LOCK, run_online, start_run
from .fetcher import Fetcher

log = logging.getLogger("mrscholar.collect")


def try_start(engine: Engine) -> int | None:
    """Take the run lock and create the run_log row. None when a run is already going."""
    if not RUN_LOCK.acquire(blocking=False):
        return None
    try:
        return start_run(engine)
    except Exception:
        RUN_LOCK.release()
        raise


def run_and_release(
    engine: Engine,
    run_id: int,
    *,
    source_ids: list[int] | None = None,
    force: bool = False,
    only_due: bool = False,
    fetcher_factory: Callable[[], Fetcher] = Fetcher,
) -> None:
    """Background body for a run started with ``try_start``. Always releases the lock."""
    try:
        run_online(
            engine,
            run_id,
            fetcher_factory=fetcher_factory,
            source_ids=source_ids,
            force=force,
            only_due=only_due,
        )
    except Exception:
        log.exception("collection run %s failed", run_id)
    finally:
        RUN_LOCK.release()
