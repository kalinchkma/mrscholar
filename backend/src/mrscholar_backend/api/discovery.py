"""Discovery endpoints: start a university page discovery run and list recent runs."""

import threading
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from pydantic import BaseModel
from sqlmodel import col, select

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


async def _background(request_app, ids: list[int]) -> None:
    try:
        factory = getattr(request_app.state, "discovery_fetcher_factory", Fetcher)
        await run_university_discovery(
            request_app.state.engine, university_ids=ids, fetcher_factory=factory
        )
    finally:
        _RUN_LOCK.release()


@router.post("/universities/run", response_model=DiscoveryStarted, status_code=202)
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
    background.add_task(_background, request.app, ids)
    return {"university_ids": ids}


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
