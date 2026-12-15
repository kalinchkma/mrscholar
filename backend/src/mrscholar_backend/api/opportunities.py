"""Opportunities: CRUD, filtered search and the closing-soon / new views."""

import heapq
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, exists, func, or_, text
from sqlmodel import Session, col, select

from .. import schemas as s
from ..matching import match_opportunity
from ..models import (
    ChangeLog,
    InterestProfile,
    Opportunity,
    OpportunityDeadline,
    OpportunitySource,
    Professor,
    Profile,
    Source,
    University,
)
from ..related import MIN_SIMILARITY, is_expired, opportunity_similarity, professor_relevance
from . import multi as mu
from .deps import (
    PageDep,
    Pagination,
    SessionDep,
    fts_clause,
    get_or_404,
    make_page,
    merged,
    paginate,
)

router = APIRouter(prefix="/opportunities", tags=["opportunities"])

TRACKED = (
    "title",
    "type",
    "country",
    "funding_type",
    "amount_text",
    "amount_value",
    "app_fee_amount",
    "fee_waiver",
    "intake",
    "official_url",
    "status",
    "verification",
)
OpportunityPatch = s.partial(s.OpportunityWrite, "OpportunityPatch")

# sort=match scores every row that passes the filters, this many at a time.
MATCH_BATCH = 500
# Candidate rows loaded to rank similar opportunities and professors.
RELATED_POOL = 500
RelatedLimit = Annotated[int, Query(ge=1, le=20)]


def _today() -> date:
    return datetime.now(UTC).date()


@dataclass
class OppFilters:
    country: str | None = None
    type: str | None = None
    field: str | None = None
    funding_type: str | None = None
    deadline_from: date | None = None
    deadline_to: date | None = None
    free_to_apply: bool | None = None
    tier: str | None = None
    status: str | None = None
    verification: str | None = None
    university_id: int | None = None
    q: str | None = None
    sort: str = "newest"
    first_seen_from: datetime | None = None
    # Multi-value filters: OR within one list, AND with every other filter.
    types: list[str] | None = None
    funding_types: list[str] | None = None
    countries: list[str] | None = None
    field_names: list[str] | None = None
    degree_levels: list[str] | None = None
    source_ids: list[int] | None = None
    university_ids: list[int] | None = None
    tiers: list[str] | None = None
    statuses: list[str] | None = None
    # Soft country filter: also keep rows whose country is unknown (NULL or empty).
    include_unknown_country: bool = False


def opp_filters(
    country: Annotated[str | None, Query(max_length=100)] = None,
    type: s.OpportunityType | None = None,
    field: Annotated[str | None, Query(max_length=200)] = None,
    funding_type: s.FundingType | None = None,
    deadline_from: date | None = None,
    deadline_to: date | None = None,
    free_to_apply: bool | None = None,
    tier: s.Tier | None = None,
    status: s.OpportunityStatus | None = None,
    verification: s.Verification | None = None,
    university_id: int | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[str, Query(pattern="^(deadline|newest|match)$")] = "newest",
    types: Annotated[list[s.OpportunityType] | None, mu.CAP] = None,
    funding_types: Annotated[list[s.FundingType] | None, mu.CAP] = None,
    countries: mu.CountryCodes = None,
    field_ids: mu.IntIds = None,
    subfield_ids: mu.IntIds = None,
    degree_levels: mu.Labels = None,
    source_ids: mu.IntIds = None,
    university_ids: mu.IntIds = None,
    tiers: Annotated[list[s.Tier] | None, mu.CAP] = None,
    statuses: Annotated[list[s.OpportunityStatus] | None, mu.CAP] = None,
    include_unknown_country: bool = False,
) -> OppFilters:
    return OppFilters(
        types=[v.value for v in types] if types else None,
        funding_types=[v.value for v in funding_types] if funding_types else None,
        countries=mu.country_values(countries) or None,
        field_names=mu.field_names(field_ids, subfield_ids) or None,
        degree_levels=degree_levels or None,
        source_ids=source_ids or None,
        university_ids=university_ids or None,
        tiers=[v.value for v in tiers] if tiers else None,
        statuses=[v.value for v in statuses] if statuses else None,
        include_unknown_country=include_unknown_country,
        country=country,
        type=type.value if type else None,
        field=field,
        funding_type=funding_type.value if funding_type else None,
        deadline_from=deadline_from,
        deadline_to=deadline_to,
        free_to_apply=free_to_apply,
        tier=tier.value if tier else None,
        status=status.value if status else None,
        verification=verification.value if verification else None,
        university_id=university_id,
        q=q,
        sort=sort,
    )


FiltersDep = Annotated[OppFilters, Depends(opp_filters)]


def build_query(f: OppFilters) -> Any:
    stmt = select(Opportunity)
    if f.country:
        stmt = stmt.where(Opportunity.country == f.country)
    if f.type:
        stmt = stmt.where(Opportunity.type == f.type)
    if f.funding_type:
        stmt = stmt.where(Opportunity.funding_type == f.funding_type)
    if f.status:
        stmt = stmt.where(Opportunity.status == f.status)
    if f.verification:
        stmt = stmt.where(Opportunity.verification == f.verification)
    if f.university_id is not None:
        stmt = stmt.where(Opportunity.university_id == f.university_id)
    if f.first_seen_from:
        stmt = stmt.where(Opportunity.first_seen >= f.first_seen_from)
    if f.field:
        stmt = stmt.where(
            text(
                "EXISTS (SELECT 1 FROM json_each(opportunities.fields) "
                "WHERE json_each.value = :field_filter)"
            ).bindparams(field_filter=f.field)
        )
    if f.types:
        stmt = stmt.where(col(Opportunity.type).in_(f.types))
    if f.funding_types:
        stmt = stmt.where(col(Opportunity.funding_type).in_(f.funding_types))
    if f.countries:
        known = col(Opportunity.country).in_(f.countries)
        if f.include_unknown_country:
            known = or_(known, col(Opportunity.country).is_(None), Opportunity.country == "")
        stmt = stmt.where(known)
    if f.statuses:
        stmt = stmt.where(col(Opportunity.status).in_(f.statuses))
    if f.university_ids:
        stmt = stmt.where(col(Opportunity.university_id).in_(f.university_ids))
    if f.field_names:
        stmt = stmt.where(mu.json_array_any("opportunities.fields", f.field_names))
    if f.degree_levels:
        stmt = stmt.where(mu.json_array_any("opportunities.degree_levels", f.degree_levels))
    if f.source_ids:
        stmt = stmt.where(
            exists().where(
                OpportunitySource.opportunity_id == Opportunity.id,
                col(OpportunitySource.source_id).in_(f.source_ids),
            )
        )
    if f.tiers:
        stmt = stmt.where(
            col(Opportunity.university_id).in_(
                select(University.id).where(col(University.tier_overall).in_(f.tiers))
            )
        )
    if f.deadline_from or f.deadline_to:
        conds = [OpportunityDeadline.opportunity_id == Opportunity.id]
        if f.deadline_from:
            conds.append(OpportunityDeadline.date >= f.deadline_from)
        if f.deadline_to:
            conds.append(OpportunityDeadline.date <= f.deadline_to)
        stmt = stmt.where(exists().where(and_(*conds)))
    # "Free to apply" means the fee is known to be zero, or a fee waiver is available.
    if f.free_to_apply is True:
        stmt = stmt.where(
            or_(Opportunity.app_fee_amount == 0, col(Opportunity.fee_waiver).is_(True))
        )
    elif f.free_to_apply is False:
        stmt = stmt.where(Opportunity.app_fee_amount > 0, col(Opportunity.fee_waiver).is_(False))
    if f.tier:
        stmt = stmt.where(
            col(Opportunity.university_id).in_(
                select(University.id).where(University.tier_overall == f.tier)
            )
        )
    if f.q:
        stmt = stmt.where(fts_clause("opportunities", f.q))
    if f.sort == "deadline":
        nxt = (
            select(func.min(OpportunityDeadline.date))
            .where(
                OpportunityDeadline.opportunity_id == Opportunity.id,
                OpportunityDeadline.date >= _today(),
            )
            .correlate(Opportunity)
            .scalar_subquery()
        )
        stmt = stmt.order_by(nxt.is_(None), nxt, col(Opportunity.id))
    else:
        stmt = stmt.order_by(col(Opportunity.first_seen).desc(), col(Opportunity.id).desc())
    return stmt


def _match_context(session: Session) -> tuple[Profile | None, InterestProfile] | None:
    """The profile and the active interest profile, loaded once. None without an interest."""
    interest = session.exec(
        select(InterestProfile)
        .where(col(InterestProfile.active).is_(True))
        .order_by(col(InterestProfile.id))
        .limit(1)
    ).first()
    if interest is None:
        return None
    return session.get(Profile, 1), interest


def build_reads(
    session: Session, opps: list[Opportunity], *, with_match: bool = False
) -> list[dict[str, Any]]:
    ids = [o.id for o in opps]
    deadlines: dict[int, list[dict[str, Any]]] = {i: [] for i in ids}
    sources: dict[int, list[int]] = {i: [] for i in ids}
    if ids:
        for d in session.exec(
            select(OpportunityDeadline)
            .where(col(OpportunityDeadline.opportunity_id).in_(ids))
            .order_by(col(OpportunityDeadline.date), col(OpportunityDeadline.id))
        ):
            deadlines[d.opportunity_id].append(
                {
                    "id": d.id,
                    "date": d.date,
                    "round": d.round,
                    "is_rolling": d.is_rolling,
                    "note": d.note,
                }
            )
        for link in session.exec(
            select(OpportunitySource).where(col(OpportunitySource.opportunity_id).in_(ids))
        ):
            sources[link.opportunity_id].append(link.source_id)
    uni_ids = {o.university_id for o in opps if o.university_id is not None}
    unis = {
        u.id: u
        for u in (
            session.exec(select(University).where(col(University.id).in_(uni_ids))).all()
            if uni_ids
            else []
        )
    }
    context = _match_context(session) if with_match else None
    out = []
    for o in opps:
        data = {k: getattr(o, k) for k in s.OpportunityIn.model_fields}
        uni = unis.get(o.university_id) if o.university_id is not None else None
        data.update(
            id=o.id,
            first_seen=o.first_seen,
            deadlines=deadlines[o.id],
            source_ids=sorted(sources[o.id]),
            university_name=uni.name if uni else None,
            university_tier=uni.tier_overall if uni else None,
        )
        if with_match:
            data["match"] = (
                match_opportunity(o, context[0], context[1], deadlines=deadlines[o.id])
                if context
                else None
            )
        out.append(data)
    return out


def _list(session: Session, f: OppFilters, page: Pagination) -> dict[str, Any]:
    if f.sort == "match":
        return _list_by_match(session, f, page)
    rows, total = paginate(session, build_query(f), page)
    return make_page(build_reads(session, rows, with_match=True), total, page)


def _list_by_match(session: Session, f: OppFilters, page: Pagination) -> dict[str, Any]:
    """Best match first, across every row that passes the filters. The score is computed in
    Python (it reads several tables and the profile), so SQL cannot order by it. Rows are scored
    in batches of ``MATCH_BATCH`` and only the best ``offset + limit`` are kept, so memory stays
    bounded. Without an active interest profile the order stays newest first. Ties keep the
    newest-first order."""
    stmt = build_query(f)
    total = int(
        session.exec(select(func.count()).select_from(stmt.order_by(None).subquery())).one()
    )
    if _match_context(session) is None:
        rows, _ = paginate(session, stmt, page)
        return make_page(build_reads(session, rows, with_match=True), total, page)
    keep = page.offset + page.limit
    best: list[tuple[int, int, dict[str, Any]]] = []  # (-score, position, read)
    position = 0
    while position < total:
        rows = list(session.exec(stmt.offset(position).limit(MATCH_BATCH)).all())
        if not rows:
            break
        batch = [
            (-(r["match"]["score"] if r["match"] else 0), position + i, r)
            for i, r in enumerate(build_reads(session, rows, with_match=True))
        ]
        position += len(rows)
        best = heapq.nsmallest(keep, best + batch, key=lambda x: (x[0], x[1]))
    window = [r for _, _, r in best[page.offset : keep]]
    return make_page(window, total, page)


# Fixed paths first so they are not captured by /{item_id}.
@router.get("/closing-soon", response_model=s.Page[s.OpportunityRead])
def closing_soon(
    session: SessionDep,
    page: PageDep,
    f: FiltersDep,
    days: Annotated[int, Query(ge=1, le=365)] = 14,
):
    f.status = "active"
    f.deadline_from = _today()
    f.deadline_to = _today() + timedelta(days=days)
    f.sort = "deadline"
    return _list(session, f, page)


@router.get("/new", response_model=s.Page[s.OpportunityRead])
def new_opportunities(
    session: SessionDep,
    page: PageDep,
    f: FiltersDep,
    days: Annotated[int, Query(ge=1, le=365)] = 7,
):
    f.status = "active"
    f.first_seen_from = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days)
    f.sort = "newest"
    return _list(session, f, page)


@router.get("", response_model=s.Page[s.OpportunityRead])
def list_opportunities(session: SessionDep, page: PageDep, f: FiltersDep):
    return _list(session, f, page)


@router.post("", response_model=s.OpportunityRead, status_code=201)
def create_opportunity(body: s.OpportunityWrite, session: SessionDep):
    opp = Opportunity(**body.model_dump(exclude={"deadlines", "source_ids"}))
    session.add(opp)
    session.flush()
    _set_deadlines(session, opp.id, body.deadlines)
    _set_sources(session, opp.id, body.source_ids)
    session.commit()
    session.refresh(opp)
    return build_reads(session, [opp], with_match=True)[0]


@router.get("/{item_id}", response_model=s.OpportunityDetail)
def get_opportunity(item_id: int, session: SessionDep):
    opp = get_or_404(session, Opportunity, item_id, "opportunity")
    data = build_reads(session, [opp], with_match=True)[0]
    data["sources"] = [
        {
            "id": src.id,
            "name": src.name,
            "url": src.url,
            "found_url": link.found_url,
            "last_checked": src.last_checked,
            "last_success": src.last_success,
        }
        for link, src in session.exec(
            select(OpportunitySource, Source)
            .join(Source, col(Source.id) == col(OpportunitySource.source_id))
            .where(OpportunitySource.opportunity_id == opp.id)
            .order_by(col(Source.id))
        )
    ]
    uni = session.get(University, opp.university_id) if opp.university_id is not None else None
    data["university"] = (
        {
            "id": uni.id,
            "name": uni.name,
            "country": uni.country,
            "city": uni.city,
            "website": uni.website,
            "tier_overall": uni.tier_overall,
        }
        if uni
        else None
    )
    return data


@router.get("/{item_id}/similar", response_model=list[s.SimilarOpportunity])
def similar_opportunities(item_id: int, session: SessionDep, limit: RelatedLimit = 6):
    """Other active, not expired opportunities that look like this one, most similar first."""
    opp = get_or_404(session, Opportunity, item_id, "opportunity")
    same = [Opportunity.type == opp.type]
    if opp.country:
        same.append(Opportunity.country == opp.country)
    if opp.university_id is not None:
        same.append(Opportunity.university_id == opp.university_id)
    pool = session.exec(
        select(Opportunity)
        .where(Opportunity.status == "active", Opportunity.id != item_id, or_(*same))
        .order_by(col(Opportunity.first_seen).desc(), col(Opportunity.id).desc())
        .limit(RELATED_POOL)
    ).all()
    deadlines: dict[int, list[OpportunityDeadline]] = {o.id: [] for o in pool}
    if pool:
        for d in session.exec(
            select(OpportunityDeadline).where(
                col(OpportunityDeadline.opportunity_id).in_(list(deadlines))
            )
        ):
            deadlines[d.opportunity_id].append(d)
    today = _today()
    scored = [
        (opportunity_similarity(opp, o), o) for o in pool if not is_expired(deadlines[o.id], today)
    ]
    scored = [(sc, o) for sc, o in scored if sc >= MIN_SIMILARITY]
    scored.sort(key=lambda t: (-t[0], -t[1].id))
    top = scored[:limit]
    reads = build_reads(session, [o for _, o in top], with_match=True)
    for read, (sc, _) in zip(reads, top, strict=True):
        read["similarity"] = sc
    return reads


@router.get("/{item_id}/professors", response_model=list[s.ProfessorRead])
def opportunity_professors(item_id: int, session: SessionDep, limit: RelatedLimit = 6):
    """Professors at the opportunity's university whose topics overlap its fields and title."""
    opp = get_or_404(session, Opportunity, item_id, "opportunity")
    if opp.university_id is None:
        return []
    pool = session.exec(
        select(Professor)
        .where(Professor.university_id == opp.university_id)
        .order_by(col(Professor.h_index).desc(), col(Professor.id))
        .limit(RELATED_POOL)
    ).all()
    scored = [(professor_relevance(p.topics, opp), p) for p in pool]
    scored = [(sc, p) for sc, p in scored if sc > 0]
    scored.sort(key=lambda t: (-t[0], -(t[1].h_index or 0), t[1].id))
    return [p for _, p in scored[:limit]]


@router.patch("/{item_id}", response_model=s.OpportunityRead)
def update_opportunity(item_id: int, body: OpportunityPatch, session: SessionDep):
    opp = get_or_404(session, Opportunity, item_id, "opportunity")
    patch = body.model_dump(exclude_unset=True)
    new_deadlines = patch.pop("deadlines", None)
    new_sources = patch.pop("source_ids", None)
    values = merged(opp, s.OpportunityIn, patch)
    for k, v in values.items():
        old = getattr(opp, k)
        if k in TRACKED and old != v:
            session.add(
                ChangeLog(
                    opportunity_id=opp.id,
                    field=k,
                    old_value=None if old is None else str(old)[:2000],
                    new_value=None if v is None else str(v)[:2000],
                )
            )
        setattr(opp, k, v)
    if new_deadlines is not None:
        old_dates = _deadline_summary(session, opp.id)
        deadlines = [s.DeadlineIn.model_validate(d) for d in new_deadlines]
        _set_deadlines(session, opp.id, deadlines, replace=True)
        new_dates = ",".join(sorted(str(d.date) for d in deadlines if d.date))
        if new_dates != old_dates:
            session.add(
                ChangeLog(
                    opportunity_id=opp.id,
                    field="deadlines",
                    old_value=old_dates or None,
                    new_value=new_dates or None,
                )
            )
    if new_sources is not None:
        _set_sources(session, opp.id, new_sources, replace=True)
    session.add(opp)
    session.commit()
    session.refresh(opp)
    return build_reads(session, [opp], with_match=True)[0]


@router.delete("/{item_id}", status_code=204)
def delete_opportunity(item_id: int, session: SessionDep) -> None:
    opp = get_or_404(session, Opportunity, item_id, "opportunity")
    session.delete(opp)
    session.commit()


@router.get("/{item_id}/changes", response_model=s.Page[s.ChangeRead])
def opportunity_changes(item_id: int, session: SessionDep, page: PageDep):
    get_or_404(session, Opportunity, item_id, "opportunity")
    stmt = (
        select(ChangeLog)
        .where(ChangeLog.opportunity_id == item_id)
        .order_by(col(ChangeLog.at).desc(), col(ChangeLog.id).desc())
    )
    rows, total = paginate(session, stmt, page)
    return make_page(rows, total, page)


def _deadline_summary(session: Session, opp_id: int) -> str:
    rows = session.exec(
        select(OpportunityDeadline.date).where(OpportunityDeadline.opportunity_id == opp_id)
    ).all()
    return ",".join(sorted(str(d) for d in rows if d))


def _set_deadlines(
    session: Session, opp_id: int, deadlines: list[s.DeadlineIn], *, replace: bool = False
) -> None:
    if replace:
        for d in session.exec(
            select(OpportunityDeadline).where(OpportunityDeadline.opportunity_id == opp_id)
        ).all():
            session.delete(d)
        session.flush()
    for d in deadlines:
        session.add(OpportunityDeadline(opportunity_id=opp_id, **d.model_dump()))


def _set_sources(
    session: Session, opp_id: int, source_ids: list[int], *, replace: bool = False
) -> None:
    if replace:
        for link in session.exec(
            select(OpportunitySource).where(OpportunitySource.opportunity_id == opp_id)
        ).all():
            session.delete(link)
        session.flush()
    for sid in sorted(set(source_ids)):
        session.add(OpportunitySource(opportunity_id=opp_id, source_id=sid))
