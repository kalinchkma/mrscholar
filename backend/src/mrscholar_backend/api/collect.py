"""Collection endpoints: start a background run and read its status."""

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import col, func, select

from .. import jobs
from ..collect.engine import RUN_LOCK, run_online
from ..collect.fetcher import Fetcher
from ..collect.runner import try_start
from ..models import RunLog, Source
from .deps import SessionDep

router = APIRouter(prefix="/collect", tags=["collect"])
log = logging.getLogger("mrscholar.collect")


def _run_tracked(
    engine,
    run_id: int,
    handle: jobs.JobHandle,
    *,
    source_ids: list[int] | None,
    force: bool,
    fetcher_factory,
) -> None:
    """Background body for a run started with ``try_start``: reports to the job registry and
    always releases the run lock."""
    checked = 0
    total = len(source_ids) if source_ids else None
    handle.progress(0, total, "starting")

    def on_outcome(_outcome) -> None:
        nonlocal checked
        checked += 1
        handle.progress(checked, total, f"{checked} sources checked")

    try:
        run = run_online(
            engine,
            run_id,
            fetcher_factory=fetcher_factory,
            source_ids=source_ids,
            force=force,
            on_outcome=on_outcome,
        )
        handle.finish(
            {
                "run_id": run_id,
                "sources_checked": run.sources_checked,
                "new": run.new_count,
                "changed": run.changed_count,
                "failed": run.failed_count,
            }
        )
    except Exception as exc:
        log.exception("collection run %s failed", run_id)
        handle.fail(f"collection run failed ({type(exc).__name__})")
    except BaseException:
        # Cancellation: do not leave the job "running" forever.
        handle.fail("collection run was cancelled")
        raise
    finally:
        RUN_LOCK.release()


class CollectRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: Annotated[int | None, Field(ge=1)] = None
    force: bool = False


class CollectRunOut(BaseModel):
    run_id: int
    job_id: str | None = None


class FailingSource(BaseModel):
    id: int
    name: str | None
    url: str
    fail_count: int


class LastRun(BaseModel):
    id: int
    started: str
    finished: str | None
    sources_checked: int
    new_count: int
    changed_count: int
    failed_count: int


class CollectStatus(BaseModel):
    running: bool
    enabled_sources: int
    last_run: LastRun | None
    failing_sources: list[FailingSource]


@router.post("/run", response_model=CollectRunOut, status_code=202)
def start_collect(
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    body: CollectRunIn | None = None,
):
    body = body or CollectRunIn()
    source_ids = None
    if body.source_id is not None:
        if session.get(Source, body.source_id) is None:
            raise HTTPException(status_code=404, detail="source not found")
        source_ids = [body.source_id]
    engine = request.app.state.engine
    run_id = try_start(engine)
    if run_id is None:
        raise HTTPException(status_code=409, detail="a collection run is already in progress")
    factory = getattr(request.app.state, "collect_fetcher_factory", Fetcher)
    try:
        handle = jobs.create_job("collect", "Collecting sources", target=None)
    except jobs.TooManyJobsError:
        RUN_LOCK.release()
        raise HTTPException(status_code=503, detail="too many background jobs") from None
    background.add_task(
        _run_tracked,
        engine,
        run_id,
        handle,
        source_ids=source_ids,
        force=body.force,
        fetcher_factory=factory,
    )
    return {"run_id": run_id, "job_id": handle.id}


@router.get("/status", response_model=CollectStatus)
def collect_status(session: SessionDep):
    last = session.exec(select(RunLog).order_by(col(RunLog.started).desc()).limit(1)).first()
    enabled = session.exec(
        select(func.count()).select_from(Source).where(col(Source.enabled).is_(True))
    ).one()
    failing = session.exec(
        select(Source)
        .where(Source.fail_count > 0)
        .order_by(col(Source.fail_count).desc(), col(Source.id))
        .limit(50)
    ).all()
    return {
        "running": RUN_LOCK.locked(),
        "enabled_sources": int(enabled),
        "last_run": None
        if last is None
        else {
            "id": last.id,
            "started": last.started.isoformat() + "Z",
            "finished": last.finished.isoformat() + "Z" if last.finished else None,
            "sources_checked": last.sources_checked,
            "new_count": last.new_count,
            "changed_count": last.changed_count,
            "failed_count": last.failed_count,
        },
        "failing_sources": [
            {"id": s.id, "name": s.name, "url": s.url, "fail_count": s.fail_count} for s in failing
        ],
    }
