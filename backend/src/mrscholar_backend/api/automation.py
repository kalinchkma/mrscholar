"""Automation: start everything once now, and show what has run."""

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from ..collect.automation import automation_status, start_bootstrap

router = APIRouter(prefix="/automation", tags=["automation"])


class BootstrapOut(BaseModel):
    started: list[str]
    skipped: list[str]
    job_id: str | None = None


class SourceStatus(BaseModel):
    name: str
    status: str
    error_type: str | None


class KindStatus(BaseModel):
    last_started: str | None
    last_finished: str | None
    status: str
    found: int
    added: int
    error_type: str | None
    sources: list[SourceStatus] = []


class Counts(BaseModel):
    opportunities: int
    sources_auto: int
    professors: int
    trend_topics: int


class DiscoveryProgress(BaseModel):
    scope: str
    batch_size: int
    universities_total: int
    universities_checked: int
    pages_found: int


class StatusOut(BaseModel):
    kinds: dict[str, KindStatus]
    counts: Counts
    running: list[str]
    discovery: DiscoveryProgress


@router.post(
    "/bootstrap", response_model=BootstrapOut, response_model_exclude_none=True, status_code=202
)
def bootstrap(request: Request):
    """Returns at once; feeds, universities, professors and trends run in a background thread."""
    started, skipped, job_id = start_bootstrap(
        request.app.state.engine, request.app.state.settings.data_dir
    )
    return {"started": started, "skipped": skipped, "job_id": job_id}


@router.get("/status", response_model=StatusOut)
async def status(request: Request):
    return await run_in_threadpool(automation_status, request.app.state.engine)
