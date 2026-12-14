"""Universities, sources and webinars."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from sqlmodel import select

from .. import schemas as s
from ..models import Source, University, Webinar
from .deps import Crud, PageDep, SessionDep, like_contains, make_page, paginate

Str100 = Annotated[str | None, Query(max_length=100)]

universities = APIRouter(prefix="/universities", tags=["universities"])
Crud(
    universities,
    model=University,
    write=s.UniversityIn,
    patch=s.partial(s.UniversityIn, "UniversityPatch"),
    read=s.UniversityRead,
    path="",
    what="university",
).register()


@universities.get("", response_model=s.Page[s.UniversityRead])
def list_universities(
    session: SessionDep,
    page: PageDep,
    country: Str100 = None,
    tier: s.Tier | None = None,
    enabled: bool | None = None,
    q: Str100 = None,
):
    stmt = select(University)
    if country:
        stmt = stmt.where(University.country == country)
    if tier:
        stmt = stmt.where(University.tier_overall == tier.value)
    if enabled is not None:
        stmt = stmt.where(University.enabled == enabled)
    if q:
        stmt = stmt.where(like_contains(University.name, q))
    rows, total = paginate(session, stmt.order_by(University.name, University.id), page)
    return make_page(rows, total, page)


sources = APIRouter(prefix="/sources", tags=["sources"])
Crud(
    sources,
    model=Source,
    write=s.SourceIn,
    patch=s.partial(s.SourceIn, "SourcePatch"),
    read=s.SourceRead,
    path="",
    what="source",
).register()


@sources.get("", response_model=s.Page[s.SourceRead])
def list_sources(
    session: SessionDep,
    page: PageDep,
    kind: s.SourceKind | None = None,
    country: Str100 = None,
    university_id: int | None = None,
    enabled: bool | None = None,
    is_default: bool | None = None,
    min_fail_count: Annotated[int | None, Query(ge=0, le=1_000_000)] = None,
    category: Annotated[list[s.SourceCategory] | None, Query(max_length=20)] = None,
    origin: Annotated[list[s.SourceOrigin] | None, Query(max_length=10)] = None,
):
    stmt = select(Source)
    if category:
        stmt = stmt.where(Source.category.in_([c.value for c in category]))
    if origin:
        stmt = stmt.where(Source.origin.in_([o.value for o in origin]))
    if kind:
        stmt = stmt.where(Source.kind == kind.value)
    if country:
        stmt = stmt.where(Source.country == country)
    if university_id is not None:
        stmt = stmt.where(Source.university_id == university_id)
    if enabled is not None:
        stmt = stmt.where(Source.enabled == enabled)
    if is_default is not None:
        stmt = stmt.where(Source.is_default == is_default)
    if min_fail_count is not None:
        stmt = stmt.where(Source.fail_count >= min_fail_count)
    rows, total = paginate(session, stmt.order_by(Source.id), page)
    return make_page(rows, total, page)


webinars = APIRouter(prefix="/webinars", tags=["webinars"])
Crud(
    webinars,
    model=Webinar,
    write=s.WebinarIn,
    patch=s.partial(s.WebinarIn, "WebinarPatch"),
    read=s.WebinarRead,
    path="",
    what="webinar",
).register()


@webinars.get("", response_model=s.Page[s.WebinarRead])
def list_webinars(
    session: SessionDep,
    page: PageDep,
    opportunity_id: int | None = None,
    university_id: int | None = None,
    starts_from: datetime | None = None,
    starts_to: datetime | None = None,
):
    stmt = select(Webinar)
    if opportunity_id is not None:
        stmt = stmt.where(Webinar.opportunity_id == opportunity_id)
    if university_id is not None:
        stmt = stmt.where(Webinar.university_id == university_id)
    if starts_from:
        stmt = stmt.where(Webinar.starts_at >= s.to_utc_naive(starts_from))
    if starts_to:
        stmt = stmt.where(Webinar.starts_at <= s.to_utc_naive(starts_to))
    rows, total = paginate(session, stmt.order_by(Webinar.starts_at, Webinar.id), page)
    return make_page(rows, total, page)
