"""Discovery, lab-page scanning and email drafts for professors. No email is ever sent."""

import logging
import threading
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlmodel import col, select

from .. import schemas as s
from ..collect.fetcher import Fetcher, FetchError
from ..models import AppSetting, OutreachEmail, Professor, Profile, Template, University, utcnow
from ..professors import drafts
from ..professors.discovery import DiscoveryError, discover, latest_paper, need_id
from ..professors.openalex import OpenAlexClient, OpenAlexError
from ..professors.signals import scan_url
from .deps import SessionDep, get_or_404

log = logging.getLogger("mrscholar.professors")
router = APIRouter(prefix="/professors", tags=["professors"])
_DISCOVER_LOCK = threading.Lock()

Topic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _no_nul(v: str) -> str:
    if "\x00" in v:
        raise ValueError("NUL bytes are not allowed")
    return v


class DiscoverIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    university_id: Annotated[int, Field(ge=1)]
    topics: Annotated[list[Topic], Field(min_length=1, max_length=5)]
    years: Annotated[int, Field(ge=1, le=15)] = 5
    max_authors: Annotated[int, Field(ge=1, le=50)] = 25

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        return [_no_nul(t) for t in v]


class DiscoverOut(BaseModel):
    authors_seen: int
    created: int
    updated: int
    papers_created: int
    papers_linked: int
    professor_ids: list[int]


class ScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: s.Url | None = None


class ScanOut(BaseModel):
    accepting_status: str
    signals: list[s.SignalRead]


class DraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_key: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    values: dict[
        Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")],
        Annotated[str, StringConstraints(max_length=drafts.MAX_VALUE)],
    ] = Field(default_factory=dict, max_length=40)
    follow_up_days: Annotated[int, Field(ge=1, le=90)] | None = None

    @field_validator("values")
    @classmethod
    def _values(cls, v: dict[str, str]) -> dict[str, str]:
        for val in v.values():
            _no_nul(val)
        return v


class DraftOut(s.OutreachRead):
    gaps: list[str]


def _openalex_factory(request: Request):
    factory = getattr(request.app.state, "openalex_client_factory", None)
    if factory is not None:
        return factory
    settings = request.app.state.settings
    engine = request.app.state.engine

    def make() -> OpenAlexClient:
        from sqlmodel import Session

        with Session(engine) as session:
            row = session.get(AppSetting, "openalex_mailto")
            mailto = row.value if row else None
        return OpenAlexClient(mailto=mailto, cache_dir=settings.data_dir / "cache" / "openalex")

    return make


@router.post("/discover", response_model=DiscoverOut)
def discover_professors(body: DiscoverIn, request: Request, session: SessionDep):
    """Bounded synchronous run: at most a handful of OpenAlex calls (see max_authors)."""
    uni = get_or_404(session, University, body.university_id, "university")
    if not _DISCOVER_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="a discovery run is already in progress")
    try:
        with _openalex_factory(request)() as client:
            res = discover(
                session,
                client,
                uni,
                body.topics,
                years=body.years,
                max_authors=body.max_authors,
            )
    except DiscoveryError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except OpenAlexError as exc:
        session.rollback()
        log.warning("openalex discovery failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from None
    finally:
        _DISCOVER_LOCK.release()
    return {
        "authors_seen": res.authors_seen,
        "created": res.created,
        "updated": res.updated,
        "papers_created": res.papers_created,
        "papers_linked": res.papers_linked,
        "professor_ids": res.professor_ids or [],
    }


@router.post("/{item_id}/scan-signals", response_model=ScanOut)
def scan_signals(item_id: int, request: Request, session: SessionDep, body: ScanIn | None = None):
    prof = get_or_404(session, Professor, item_id, "professor")
    url = (body.url if body else None) or prof.lab_url
    if not url:
        raise HTTPException(status_code=422, detail="give a url or set the professor's lab_url")
    factory = getattr(request.app.state, "collect_fetcher_factory", Fetcher)
    fetcher = factory()
    try:
        label, added = scan_url(session, fetcher, prof, url)
    except FetchError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    finally:
        fetcher.close()
    return {"accepting_status": label, "signals": added}


def _find_template(session, key: str) -> Template | None:
    """``template_key`` is a template id (digits), else its exact name, else its kind."""
    if key.isdigit() and len(key) < 10:
        return session.get(Template, int(key))
    for column in (Template.name, Template.kind):
        row = session.exec(
            select(Template)
            .where(column == key)
            .order_by(col(Template.built_in).desc(), col(Template.id))
            .limit(1)
        ).first()
        if row is not None:
            return row
    return None


@router.post("/{item_id}/draft-email", response_model=DraftOut, status_code=201)
def draft_email(item_id: int, body: DraftIn, session: SessionDep):
    prof = get_or_404(session, Professor, item_id, "professor")
    template = _find_template(session, body.template_key)
    if template is None:
        raise HTTPException(status_code=404, detail="template not found")
    uni = session.get(University, prof.university_id) if prof.university_id else None
    paper = latest_paper(session, need_id(prof.id))
    values = drafts.build_values(prof, uni, paper, session.get(Profile, 1), dict(body.values))
    draft = drafts.render(template, values)
    row = OutreachEmail(
        professor_id=need_id(prof.id),
        template_id=template.id,
        subject=draft.subject[:500],
        body=draft.body[:20_000],
        status="draft",
        follow_up_at=(utcnow() + timedelta(days=body.follow_up_days))
        if body.follow_up_days
        else None,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    out = s.OutreachRead.model_validate(row).model_dump()
    return {**out, "gaps": draft.gaps}
