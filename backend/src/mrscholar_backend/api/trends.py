"""Research trends: cached top-growing topics and a budgeted refresh from OpenAlex."""

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlmodel import Session, select

from ..models import AppSetting, InterestProfile, utcnow
from ..professors.openalex import OpenAlexError
from ..research import trends as tr
from .deps import SessionDep

router = APIRouter(prefix="/trends", tags=["trends"])
_refresh_lock = asyncio.Lock()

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


class RefreshOut(BaseModel):
    run_id: int | None
    status: str
    found: int
    added: int
    error: str | None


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


def _client(request: Request, max_requests: int | None) -> tr.BudgetedClient:
    with Session(request.app.state.engine) as session:
        row = session.get(AppSetting, "openalex_mailto")
        mailto = row.value if row else None
    opts: dict[str, Any] = getattr(request.app.state, "trends_client_options", {})
    return tr.make_client(
        max_requests=max_requests,
        mailto=mailto,
        cache_dir=request.app.state.settings.data_dir / "cache" / "openalex",
        **opts,
    )


def _profile_field_names(request: Request) -> list[str]:
    with Session(request.app.state.engine) as session:
        rows = session.exec(select(InterestProfile.fields)).all()
    names: list[str] = []
    for fields in rows:
        for f in fields or []:
            if isinstance(f, str) and f.strip() and f.strip() not in names:
                names.append(f.strip()[:100])
    return names[: tr.MAX_FIELDS]


@router.post("/refresh", response_model=RefreshOut)
async def refresh_trends(body: RefreshIn, request: Request):
    """Fetch topic counts from OpenAlex (budgeted). Without ``field_ids`` the fields of the
    saved interest profiles are looked up by name."""
    if _refresh_lock.locked():
        raise HTTPException(status_code=409, detail="a trends refresh is already running")
    async with _refresh_lock:
        client = _client(request, body.max_requests)
        try:
            ids = list(body.field_ids)
            if not ids:
                names = await run_in_threadpool(_profile_field_names, request)
                if names:
                    try:
                        ids = await run_in_threadpool(tr.resolve_field_ids, client, names)
                    except (OpenAlexError, tr.BudgetExceeded):
                        raise HTTPException(
                            status_code=502, detail="the research service could not be reached"
                        ) from None
            if not ids:
                raise HTTPException(
                    status_code=422, detail="no fields: give field_ids or set a field in a profile"
                )
            year = utcnow().year - 1  # the current year is incomplete
            years = list(range(year - body.years + 1, year + 1))
            run = await tr.compute_trends(request.app.state.engine, ids, years, client=client)
        finally:
            await run_in_threadpool(client.close)
    return RefreshOut(
        run_id=run.id, status=run.status, found=run.found, added=run.added, error=run.error
    )
