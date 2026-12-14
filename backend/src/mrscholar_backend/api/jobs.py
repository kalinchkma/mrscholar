"""Background jobs: list what is running or finished, and read one job."""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from .. import jobs

router = APIRouter(prefix="/jobs", tags=["jobs"])


class JobProgress(BaseModel):
    done: int | None
    total: int | None
    message: str | None


class JobOut(BaseModel):
    id: str
    kind: str
    label: str
    status: str  # queued | running | done | failed
    started_at: str
    finished_at: str | None
    progress: JobProgress
    result: dict[str, Any] | None
    error: str | None
    target: str | None


class JobStarted(BaseModel):
    """202 body of the endpoints that run in the background."""

    job_id: str
    status: str


@router.get("", response_model=list[JobOut])
def list_jobs(active: Annotated[bool | None, Query()] = None):
    """Newest first. ``active=true`` lists queued/running jobs, ``false`` the finished ones."""
    return jobs.list_jobs(active)


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: str):
    """404 for unknown ids and for anything that is not a 32-character lowercase hex id."""
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job
