"""Professors (+signals), papers and paper collections."""

from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AfterValidator
from sqlalchemy import false, func, or_, text
from sqlmodel import col, select

from .. import schemas as s
from ..models import (
    CollectionPaper,
    Paper,
    PaperCollection,
    Professor,
    ProfessorPaper,
    ProfessorSignal,
    University,
    utcnow,
)
from . import multi as mu
from .deps import (
    Crud,
    PageDep,
    SessionDep,
    fts_clause,
    get_or_404,
    make_page,
    not_found,
    paginate,
)

Q = Annotated[str | None, Query(max_length=200)]
# Exact-match filters refuse NUL bytes (422). ``q`` keeps the shared search behaviour: NUL is
# dropped as a non-word character (test_search covers it).
QNoNul = Annotated[str | None, Query(max_length=200), AfterValidator(s._no_nul)]


class ProfessorSort(StrEnum):
    name = "name"
    citations = "citations"
    h_index = "h_index"
    works = "works"
    recent = "recent"  # newest publication first


professors = APIRouter(prefix="/professors", tags=["professors"])
Crud(
    professors,
    model=Professor,
    write=s.ProfessorIn,
    patch=s.partial(s.ProfessorIn, "ProfessorPatch"),
    read=s.ProfessorRead,
    path="",
    what="professor",
).register()


@professors.get("", response_model=s.Page[s.ProfessorRead])
def list_professors(
    session: SessionDep,
    page: PageDep,
    q: Q = None,
    university_id: Annotated[int | None, Query(ge=1, le=2_147_483_647)] = None,
    country: mu.CountryText | None = None,
    accepting_status: s.AcceptingStatus | None = None,
    topic: QNoNul = None,
    has_contact: bool | None = None,
    sort: ProfessorSort = ProfessorSort.name,
    countries: mu.CountryCodes = None,
    university_ids: mu.IntIds = None,
    topics: mu.Labels = None,
    accepting_statuses: Annotated[list[s.AcceptingStatus] | None, mu.CAP] = None,
    positions: mu.Labels = None,
):
    """Professors, filtered and sorted. ``country`` is an ISO code or a country name (matches the
    professor's own country or the university's); ``has_contact`` means a public email, homepage
    or lab page is known; ``sort`` is name (default, A-Z), citations, h_index, works or recent
    (newest publication), all descending with missing values last."""
    stmt = select(Professor)
    if countries:
        stmt = stmt.where(
            or_(
                col(Professor.country_code).in_([c.upper() for c in countries]),
                col(Professor.university_id).in_(
                    select(University.id).where(
                        col(University.country).in_(mu.country_values(countries))
                    )
                ),
            )
        )
    if university_ids:
        stmt = stmt.where(col(Professor.university_id).in_(university_ids))
    if topics:
        stmt = stmt.where(mu.json_array_any("professors.topics", topics))
    if accepting_statuses:
        stmt = stmt.where(
            col(Professor.accepting_status).in_([v.value for v in accepting_statuses])
        )
    if positions:
        stmt = stmt.where(func.lower(Professor.position).in_([p.lower() for p in positions]))
    if q:
        stmt = stmt.where(fts_clause("professors", q))
    if university_id is not None:
        stmt = stmt.where(Professor.university_id == university_id)
    if country:
        code = _country_code(country)
        spellings = mu.country_values_loose([country, *([code] if code else [])])
        stmt = stmt.where(
            or_(
                col(Professor.country_code) == code if code else false(),
                col(Professor.university_id).in_(
                    select(University.id).where(col(University.country).in_(spellings))
                ),
            )
        )
    if has_contact is not None:
        known = or_(
            func.coalesce(Professor.email, "") != "",
            func.coalesce(Professor.homepage_url, "") != "",
            func.coalesce(Professor.lab_url, "") != "",
        )
        stmt = stmt.where(known if has_contact else ~known)
    if accepting_status:
        stmt = stmt.where(Professor.accepting_status == accepting_status.value)
    if topic:
        stmt = stmt.where(
            text(
                "EXISTS (SELECT 1 FROM json_each(professors.topics) "
                "WHERE json_each.value = :topic_filter)"
            ).bindparams(topic_filter=topic)
        )
    rows, total = paginate(session, stmt.order_by(*_professor_order(sort)), page)
    return make_page(rows, total, page)


def _country_code(value: str) -> str | None:
    """ISO code for a code or an English country name (any case), else None."""
    v = value.strip()
    if len(v) == 2 and v.upper() in mu._BY_CODE:
        return v.upper()
    for code, name in mu._BY_CODE.items():
        if name.lower() == v.lower():
            return code
    return None


def _professor_order(sort: ProfessorSort) -> list:
    tail = [col(Professor.name), col(Professor.id)]
    if sort == ProfessorSort.name:
        return tail
    if sort == ProfessorSort.recent:
        newest = func.json_extract(Professor.recent_works, "$[0].year")
        return [newest.desc(), col(Professor.citations).desc(), *tail]
    key = {
        ProfessorSort.citations: Professor.citations,
        ProfessorSort.h_index: Professor.h_index,
        ProfessorSort.works: Professor.works_count,
    }[sort]
    return [col(key).desc(), *tail]


@professors.get("/{item_id}/signals", response_model=s.Page[s.SignalRead])
def list_signals(item_id: int, session: SessionDep, page: PageDep):
    get_or_404(session, Professor, item_id, "professor")
    stmt = (
        select(ProfessorSignal)
        .where(ProfessorSignal.professor_id == item_id)
        .order_by(col(ProfessorSignal.observed_at).desc(), col(ProfessorSignal.id).desc())
    )
    rows, total = paginate(session, stmt, page)
    return make_page(rows, total, page)


@professors.post("/{item_id}/signals", response_model=s.SignalRead, status_code=201)
def add_signal(item_id: int, body: s.SignalIn, session: SessionDep):
    get_or_404(session, Professor, item_id, "professor")
    data = body.model_dump()
    if data["observed_at"] is None:
        data["observed_at"] = utcnow()
    sig = ProfessorSignal(professor_id=item_id, **data)
    session.add(sig)
    session.commit()
    session.refresh(sig)
    return sig


@professors.delete("/{item_id}/signals/{signal_id}", status_code=204)
def delete_signal(item_id: int, signal_id: int, session: SessionDep) -> None:
    sig = session.get(ProfessorSignal, signal_id)
    if sig is None or sig.professor_id != item_id:
        raise not_found("signal")
    session.delete(sig)
    session.commit()


@professors.get("/{item_id}/papers", response_model=s.Page[s.PaperRead])
def professor_papers(item_id: int, session: SessionDep, page: PageDep):
    get_or_404(session, Professor, item_id, "professor")
    stmt = (
        select(Paper)
        .where(
            col(Paper.id).in_(
                select(ProfessorPaper.paper_id).where(ProfessorPaper.professor_id == item_id)
            )
        )
        .order_by(col(Paper.year).desc(), col(Paper.id).desc())
    )
    rows, total = paginate(session, stmt, page)
    return make_page(rows, total, page)


@professors.put("/{item_id}/papers/{paper_id}", status_code=204)
def link_paper(item_id: int, paper_id: int, session: SessionDep) -> None:
    get_or_404(session, Professor, item_id, "professor")
    get_or_404(session, Paper, paper_id, "paper")
    if session.get(ProfessorPaper, (item_id, paper_id)) is None:
        session.add(ProfessorPaper(professor_id=item_id, paper_id=paper_id))
        session.commit()


@professors.delete("/{item_id}/papers/{paper_id}", status_code=204)
def unlink_paper(item_id: int, paper_id: int, session: SessionDep) -> None:
    link = session.get(ProfessorPaper, (item_id, paper_id))
    if link is None:
        raise not_found("link")
    session.delete(link)
    session.commit()


papers = APIRouter(prefix="/papers", tags=["papers"])
Crud(
    papers,
    model=Paper,
    write=s.PaperIn,
    patch=s.partial(s.PaperIn, "PaperPatch"),
    read=s.PaperRead,
    path="",
    what="paper",
).register()


@papers.get("", response_model=s.Page[s.PaperRead])
def list_papers(
    session: SessionDep,
    page: PageDep,
    q: Q = None,
    year: Annotated[int | None, Query(ge=1500, le=2200)] = None,
    doi: Annotated[str | None, Query(max_length=200)] = None,
):
    stmt = select(Paper)
    if q:
        stmt = stmt.where(fts_clause("papers", q))
    if year is not None:
        stmt = stmt.where(Paper.year == year)
    if doi:
        stmt = stmt.where(Paper.doi == doi)
    rows, total = paginate(
        session, stmt.order_by(col(Paper.year).desc(), col(Paper.id).desc()), page
    )
    return make_page(rows, total, page)


collections = APIRouter(prefix="/collections", tags=["collections"])
Crud(
    collections,
    model=PaperCollection,
    write=s.CollectionIn,
    patch=s.partial(s.CollectionIn, "CollectionPatch"),
    read=s.CollectionRead,
    path="",
    what="collection",
).register()


@collections.get("", response_model=s.Page[s.CollectionRead])
def list_collections(session: SessionDep, page: PageDep):
    rows, total = paginate(
        session, select(PaperCollection).order_by(col(PaperCollection.id).desc()), page
    )
    return make_page(rows, total, page)


def _entry(session: SessionDep, link: CollectionPaper) -> dict:
    return {
        "collection_id": link.collection_id,
        "paper_id": link.paper_id,
        "notes": link.notes,
        "tags": link.tags,
        "added_at": link.added_at,
        "paper": session.get(Paper, link.paper_id),
    }


@collections.get("/{item_id}/papers", response_model=s.Page[s.CollectionPaperRead])
def list_collection_papers(
    item_id: int,
    session: SessionDep,
    page: PageDep,
    tag: Annotated[str | None, Query(max_length=200)] = None,
):
    get_or_404(session, PaperCollection, item_id, "collection")
    stmt = select(CollectionPaper).where(CollectionPaper.collection_id == item_id)
    if tag:
        stmt = stmt.where(
            text(
                "EXISTS (SELECT 1 FROM json_each(collection_papers.tags) "
                "WHERE json_each.value = :tag_filter)"
            ).bindparams(tag_filter=tag)
        )
    rows, total = paginate(session, stmt.order_by(col(CollectionPaper.added_at).desc()), page)
    return make_page([_entry(session, r) for r in rows], total, page)


@collections.put("/{item_id}/papers/{paper_id}", response_model=s.CollectionPaperRead)
def put_collection_paper(
    item_id: int, paper_id: int, body: s.CollectionPaperIn, session: SessionDep
):
    """Add a paper to a collection, or update its notes and tags."""
    get_or_404(session, PaperCollection, item_id, "collection")
    get_or_404(session, Paper, paper_id, "paper")
    link = session.get(CollectionPaper, (item_id, paper_id))
    if link is None:
        link = CollectionPaper(collection_id=item_id, paper_id=paper_id)
    link.notes = body.notes
    link.tags = body.tags
    session.add(link)
    session.commit()
    session.refresh(link)
    return _entry(session, link)


@collections.delete("/{item_id}/papers/{paper_id}", status_code=204)
def remove_collection_paper(item_id: int, paper_id: int, session: SessionDep) -> None:
    link = session.get(CollectionPaper, (item_id, paper_id))
    if link is None:
        raise not_found("paper in collection")
    session.delete(link)
    session.commit()
