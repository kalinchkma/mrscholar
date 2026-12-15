"""Discovery endpoints: start a university page discovery run and list recent runs."""

import threading
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel
from sqlmodel import Session, col, select

from .. import jobs
from ..collect.discovery.settings import get_batch_size
from ..collect.discovery.universities import KIND, run_university_discovery, select_targets
from ..collect.fetcher import Fetcher
from ..models import DiscoveryRun, University
from .deps import PageDep, SessionDep, make_page, paginate

router = APIRouter(prefix="/discovery", tags=["discovery"])

_RUN_LOCK = threading.Lock()


class DiscoveryRunOut(BaseModel):
    id: int
    kind: str
    target: str | None
    started_at: str
    finished_at: str | None
    status: str
    found: int
    added: int
    error: str | None


class DiscoveryStarted(BaseModel):
    university_ids: list[int]
    job_id: str | None = None


def _out(r: DiscoveryRun) -> dict:
    return {
        "id": r.id,
        "kind": r.kind,
        "target": r.target,
        "started_at": r.started_at.isoformat() + "Z",
        "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
        "status": r.status,
        "found": r.found,
        "added": r.added,
        "error": r.error,
    }


async def _background(request_app, ids: list[int], handle: jobs.JobHandle) -> None:
    """Runs the universities one by one so the job can report how many are done."""
    total = len(ids)
    found = added = failed = 0
    try:
        factory = getattr(request_app.state, "discovery_fetcher_factory", Fetcher)
        engine = request_app.state.engine
        handle.progress(0, total, "starting")
        for i, uid in enumerate(ids, start=1):
            run_ids = await run_university_discovery(
                engine, university_ids=[uid], fetcher_factory=factory
            )
            with Session(engine) as session:
                for r in session.exec(
                    select(DiscoveryRun).where(col(DiscoveryRun.id).in_(run_ids))
                ):
                    found += r.found
                    added += r.added
                    failed += 0 if r.status in ("ok", "skipped") else 1
            handle.progress(i, total, f"{i} of {total} universities")
        handle.finish({"universities": total, "found": found, "added": added, "failed": failed})
    except Exception as exc:
        handle.fail(f"discovery failed ({type(exc).__name__})")
    except BaseException:
        # Cancellation: do not leave the job "running" forever.
        handle.fail("discovery was cancelled")
        raise
    finally:
        _RUN_LOCK.release()


@router.post(
    "/universities/run",
    response_model=DiscoveryStarted,
    response_model_exclude_none=True,
    status_code=202,
)
def start_university_discovery(
    request: Request,
    background: BackgroundTasks,
    session: SessionDep,
    university_id: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int | None, Query(ge=1, le=50)] = None,
):
    if university_id is not None:
        if session.get(University, university_id) is None:
            raise HTTPException(status_code=404, detail="university not found")
        ids = [university_id]
    else:
        ids = select_targets(session, None, limit or get_batch_size(session))
    if not ids:
        return {"university_ids": []}
    if not _RUN_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="a discovery run is already in progress")
    try:
        handle = jobs.create_job("discovery", "Finding university pages", target=None)
    except jobs.TooManyJobsError:
        _RUN_LOCK.release()
        raise HTTPException(status_code=503, detail="too many background jobs") from None
    background.add_task(_background, request.app, ids, handle)
    return {"university_ids": ids, "job_id": handle.id}


@router.get("/runs")
def list_runs(
    session: SessionDep,
    page: PageDep,
    kind: Annotated[str | None, Query(max_length=50)] = None,
):
    stmt = select(DiscoveryRun)
    if kind:
        stmt = stmt.where(DiscoveryRun.kind == kind)
    stmt = stmt.order_by(col(DiscoveryRun.started_at).desc(), col(DiscoveryRun.id).desc())
    rows, total = paginate(session, stmt, page)
    return make_page([_out(r) for r in rows], total, page)


__all__ = ["KIND", "router"]
