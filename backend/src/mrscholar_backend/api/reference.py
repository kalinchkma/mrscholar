"""Universities, sources and webinars."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AfterValidator, BaseModel
from sqlalchemy import case, or_, text
from sqlmodel import col, select

from .. import schemas as s
from ..models import Source, University, Webinar
from . import multi as mu
from .deps import Crud, PageDep, SessionDep, like_contains, make_page, paginate

Str100 = Annotated[str | None, Query(max_length=100)]

universities = APIRouter(prefix="/universities", tags=["universities"])


class UniversityBrief(BaseModel):
    id: int
    name: str
    country: str | None
    city: str | None
    tier: str | None


def _like_pattern(needle: str) -> str:
    esc = needle.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


SearchText = Annotated[str | None, Query(max_length=100), AfterValidator(s._no_nul)]


# Registered before Crud so "/search" is not captured by "/{item_id}".
@universities.get("/search", response_model=list[UniversityBrief])
def search_universities(
    session: SessionDep,
    q: SearchText = None,
    country: Annotated[list[mu.CountryText] | None, mu.CAP] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Type-ahead search over name, city and aliases. ``q`` is a literal substring (``%`` and
    ``_`` carry no wildcard meaning). ``country`` is repeatable (ISO code or name, OR-ed).
    Best tiers first, then name."""
    stmt = select(University).where(col(University.enabled).is_(True))
    if q and q.strip():
        needle = q.strip()
        stmt = stmt.where(
            or_(
                like_contains(University.name, needle),
                like_contains(University.city, needle),
                text(
                    "EXISTS (SELECT 1 FROM json_each(universities.aliases) "
                    "WHERE lower(json_each.value) LIKE :alias_pat ESCAPE '\\')"
                ).bindparams(alias_pat=_like_pattern(needle)),
            )
        )
    if country:
        stmt = stmt.where(col(University.country).in_(mu.country_values_loose(country)))
    tier_rank = case(
        (University.tier_overall == "top", 0), (University.tier_overall == "mid", 1), else_=2
    )
    rows = session.exec(stmt.order_by(tier_rank, University.name, University.id).limit(limit)).all()
    return [
        {"id": u.id, "name": u.name, "country": u.country, "city": u.city, "tier": u.tier_overall}
        for u in rows
    ]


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
