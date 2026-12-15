"""Research trends: cached top-growing topics and a budgeted refresh from OpenAlex."""

import asyncio
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlmodel import Session, col, select

from .. import jobs
from ..collect.automation import mark_done, running_kinds, try_mark_running
from ..models import AppSetting, DiscoveryRun, InterestProfile
from ..professors.openalex import OpenAlexError
from ..research import trends as tr
from ..schemas import UtcDt
from .deps import SessionDep
from .jobs import JobStarted

router = APIRouter(prefix="/trends", tags=["trends"])
KIND = "trends"

FieldId = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,5}$")]


class TrendOut(BaseModel):
    field_id: str
    topic_id: str
    topic_name: str
    year: int
    works_count: int
    growth: float | None


class RefreshIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field_ids: Annotated[list[FieldId], Field(max_length=tr.MAX_FIELDS)] = []
    years: Annotated[int, Field(ge=2, le=tr.MAX_YEARS)] = 3
    max_requests: Annotated[int, Field(ge=1, le=1000)] | None = None


@router.get("", response_model=list[TrendOut])
def list_trends(
    session: SessionDep,
    field_id: Annotated[str | None, Query(pattern=r"^[0-9]{1,5}$")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    field_ids: Annotated[list[FieldId] | None, Query(max_length=50)] = None,
):
    """Top growing topics from the cache (newest year with a growth figure per field).
    ``field_id`` and the repeatable ``field_ids`` are OR-ed together."""
    wanted = list(dict.fromkeys([*([field_id] if field_id else []), *(field_ids or [])]))
    return tr.top_growing(session, wanted or None, limit)


class TrendStatus(BaseModel):
    last_run_at: UtcDt | None
    last_status: str | None
    next_run_at: UtcDt | None
    running: bool


@router.get("/status", response_model=TrendStatus)
def trends_status(session: SessionDep):
    """When the trends were last refreshed and when the weekly job is due next. ``next_run_at``
    is the last run plus the weekly period, or null while it has never run (the first run is
    scheduled about 12 minutes after the app starts). ``running`` is true during a refresh."""
    last = session.exec(
        select(DiscoveryRun)
        .where(col(DiscoveryRun.kind) == "trends")
        .order_by(col(DiscoveryRun.started_at).desc())
        .limit(1)
    ).first()
    running = jobs.find_active(KIND) is not None or KIND in running_kinds()
    return {
        "last_run_at": last.started_at if last else None,
        "last_status": last.status if last else None,
        "next_run_at": last.started_at + timedelta(days=7) if last else None,
        "running": running,
    }


def _client(app, max_requests: int | None) -> tr.BudgetedClient:
    with Session(app.state.engine) as session:
        row = session.get(AppSetting, "openalex_mailto")
        mailto = row.value if row else None
    opts: dict[str, Any] = getattr(app.state, "trends_client_options", {})
    return tr.make_client(
        max_requests=max_requests,
        mailto=mailto,
        cache_dir=app.state.settings.data_dir / "cache" / "openalex",
        **opts,
    )


def _profile_field_names(app) -> list[str]:
    with Session(app.state.engine) as session:
        rows = session.exec(select(InterestProfile.fields)).all()
    names: list[str] = []
    for fields in rows:
        for f in fields or []:
            if isinstance(f, str) and f.strip() and f.strip() not in names:
                names.append(f.strip()[:100])
    return names[: tr.MAX_FIELDS]


def _refresh_work(app, body: RefreshIn):
    async def run(handle: jobs.JobHandle) -> dict:
        handle.progress(message="Connecting to OpenAlex")
        client = await asyncio.to_thread(_client, app, body.max_requests)
        try:
            ids = list(body.field_ids)
            if not ids:
                names = await asyncio.to_thread(_profile_field_names, app)
                if names:
                    try:
                        ids = await asyncio.to_thread(tr.resolve_profile_fields, client, names)
                    except (OpenAlexError, tr.BudgetExceeded):
                        raise jobs.JobError("the research service could not be reached") from None
            if not ids:
                raise jobs.JobError("no fields: give field_ids or set a field in a profile")
            handle.progress(0, len(ids), "Fetching topic counts")
            year = tr.last_full_year()  # the current year is incomplete
            years = list(range(year - body.years + 1, year + 1))
            run = await tr.compute_trends(app.state.engine, ids, years, client=client)
        finally:
            await asyncio.to_thread(client.close)
        result = {
            "run_id": run.id,
            "status": run.status,
            "found": run.found,
            "added": run.added,
            "error": run.error,
        }
        if run.status == "error":
            handle.set_result(result)
            raise jobs.JobError(run.error or "the refresh failed")
        return result

    async def work(handle: jobs.JobHandle) -> dict:
        try:
            return await run(handle)
        finally:
            mark_done(KIND)  # the claim taken by the endpoint

    return work


@router.post("/refresh", response_model=JobStarted, status_code=202)
def refresh_trends(body: RefreshIn, request: Request):
    """Start a budgeted topic-count refresh from OpenAlex in the background. Returns the job at
    once (poll ``GET /jobs/{job_id}``; ``result`` holds run_id/status/found/added). While a
    refresh is already running its job is returned instead of starting a second one. Without
    ``field_ids`` the fields of the saved interest profiles are looked up by name."""
    existing = jobs.find_active(KIND) or jobs.find_active("bootstrap")
    if existing:
        return {"job_id": existing["id"], "status": existing["status"]}
    app = request.app
    if not body.field_ids and not _profile_field_names(app):
        raise HTTPException(
            status_code=422, detail="no fields: give field_ids or set a field in a profile"
        )
    if not try_mark_running(KIND):  # the scheduler or a bootstrap holds the kind
        raise HTTPException(status_code=409, detail="a trends refresh is already running")
    try:
        job = jobs.start_job(
            KIND, "Refreshing research trends", _refresh_work(app, body), dedupe=False
        )
    except BaseException:
        mark_done(KIND)
        raise
    return {"job_id": job["id"], "status": job["status"]}
