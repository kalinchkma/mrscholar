"""Discovery, lab-page scanning and email drafts for professors. No email is ever sent."""

import logging
import threading
from datetime import timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import func
from sqlmodel import Session, col, select

from .. import jobs
from .. import schemas as s
from ..collect.fetcher import Fetcher, FetchError
from ..models import (
    AppSetting,
    DiscoveryRun,
    OutreachEmail,
    Professor,
    Profile,
    Template,
    University,
    utcnow,
)
from ..professors import drafts
from ..professors.discovery import ROR_RE, DiscoveryError, discover, latest_paper, need_id
from ..professors.enrich import EnrichError, enrich_professor
from ..professors.openalex import OpenAlexClient, OpenAlexError
from ..professors.signals import scan_url
from ..professors.world import (
    MAX_AUTHORS,
    MAX_UNIVERSITIES,
    discover_country,
    discover_university,
    universities_for_country,
)
from ..research.clients import OrcidClient, SourceError
from .deps import SessionDep, get_or_404
from .jobs import JobStarted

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


CountryCodeStr = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]


class WorldDiscoverIn(BaseModel):
    """Discover professors at one university or at the universities of one country."""

    model_config = ConfigDict(extra="forbid")
    university_id: Annotated[int, Field(ge=1, le=2_147_483_647)] | None = None
    country_code: CountryCodeStr | None = None
    topics: Annotated[list[Topic], Field(max_length=5)] = Field(default_factory=list)
    max_authors: Annotated[int, Field(ge=1, le=MAX_AUTHORS)] = 100  # per university
    max_universities: Annotated[int, Field(ge=1, le=MAX_UNIVERSITIES)] = 10  # country mode
    sort: Literal["citations", "works"] = "citations"

    @field_validator("topics")
    @classmethod
    def _topics(cls, v: list[str]) -> list[str]:
        return [_no_nul(t) for t in v]

    @model_validator(mode="after")
    def _one_target(self) -> "WorldDiscoverIn":
        if (self.university_id is None) == (self.country_code is None):
            raise ValueError("give exactly one of university_id and country_code")
        return self


class ScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: s.Url | None = None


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


def _openalex_factory(app):
    factory = getattr(app.state, "openalex_client_factory", None)
    if factory is not None:
        return factory
    settings = app.state.settings
    engine = app.state.engine

    def make() -> OpenAlexClient:
        from sqlmodel import Session

        with Session(engine) as session:
            row = session.get(AppSetting, "openalex_mailto")
            mailto = row.value if row else None
        return OpenAlexClient(mailto=mailto, cache_dir=settings.data_dir / "cache" / "openalex")

    return make


def _discover_work(app, uni_id: int, body: DiscoverIn):
    def work(handle: jobs.JobHandle) -> dict:
        try:
            handle.progress(message="Asking OpenAlex")
            with Session(app.state.engine) as session:
                uni = session.get(University, uni_id)
                if uni is None:
                    raise jobs.JobError("university not found")
                with _openalex_factory(app)() as client:
                    res = discover(
                        session,
                        client,
                        uni,
                        body.topics,
                        years=body.years,
                        max_authors=body.max_authors,
                    )
        except DiscoveryError as exc:
            raise jobs.JobError(str(exc)) from None
        except OpenAlexError as exc:
            log.warning("openalex discovery failed: %s", exc)
            raise jobs.JobError(str(exc)) from None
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

    return work


@router.post("/discover", response_model=JobStarted, status_code=202)
def discover_professors(body: DiscoverIn, request: Request, session: SessionDep):
    """Start a bounded OpenAlex discovery in the background (see max_authors). Returns the job;
    ``result`` holds the counts and professor_ids. While a professor discovery is running its
    job is returned instead of starting another."""
    uni = get_or_404(session, University, body.university_id, "university")
    if not uni.ror_id or not ROR_RE.fullmatch(uni.ror_id):
        raise HTTPException(status_code=422, detail="this university has no valid ROR id")
    existing = jobs.find_active("professors")
    if existing:
        return {"job_id": existing["id"], "status": existing["status"]}
    if not _DISCOVER_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="a discovery run is already in progress")
    try:
        job = jobs.start_job(
            "professors",
            f"Finding professors at {uni.name}",
            _discover_work(request.app, body.university_id, body),
            target=str(body.university_id),
            dedupe=False,
        )
    except BaseException:
        _DISCOVER_LOCK.release()
        raise
    return {"job_id": job["id"], "status": job["status"]}


def _scan_work(app, prof_id: int, url: str):
    def work(handle: jobs.JobHandle) -> dict:
        factory = getattr(app.state, "collect_fetcher_factory", Fetcher)
        fetcher = factory()
        try:
            with Session(app.state.engine) as session:
                prof = session.get(Professor, prof_id)
                if prof is None:
                    raise jobs.JobError("professor not found")
                label, added = scan_url(session, fetcher, prof, url)
                signal_ids = [sig.id for sig in added]
        except FetchError as exc:
            raise jobs.JobError(str(exc)) from None
        finally:
            fetcher.close()
        return {
            "accepting_status": label,
            "signals_added": len(signal_ids),
            "signal_ids": signal_ids,
        }

    return work


@router.post("/{item_id}/scan-signals", response_model=JobStarted, status_code=202)
def scan_signals(item_id: int, request: Request, session: SessionDep, body: ScanIn | None = None):
    """Scan the professor's page for 'accepting students' signals in the background. Returns the
    job; ``result`` holds accepting_status and the new signal ids. A scan already running for
    this professor is returned instead of starting another."""
    prof = get_or_404(session, Professor, item_id, "professor")
    url = (body.url if body else None) or prof.lab_url
    if not url:
        raise HTTPException(status_code=422, detail="give a url or set the professor's lab_url")
    job = jobs.start_job(
        "professor_signals",
        f"Scanning {prof.name} for openings",
        _scan_work(request.app, item_id, url),
        target=str(item_id),
    )
    return {"job_id": job["id"], "status": job["status"]}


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


# ---------------------------------------------------------------- worldwide discovery


def _orcid_factory(app):
    factory = getattr(app.state, "orcid_client_factory", None)
    if factory is not None:
        return factory
    cache = app.state.settings.data_dir / "cache" / "orcid"
    return lambda: OrcidClient(cache_dir=cache)


def _world_work(app, body: WorldDiscoverIn):
    def work(handle: jobs.JobHandle) -> dict:
        try:
            handle.progress(message="Asking OpenAlex")
            with Session(app.state.engine) as session, _openalex_factory(app)() as client:
                if body.university_id is not None:
                    uni = session.get(University, body.university_id)
                    if uni is None:
                        raise jobs.JobError("university not found")
                    res = discover_university(
                        session,
                        client,
                        uni,
                        max_authors=body.max_authors,
                        sort=body.sort,
                        topics=body.topics,
                    )
                    out: dict[str, Any] = {
                        "mode": "university",
                        "universities": 1,
                        "authors_seen": res.authors_seen,
                        "created": res.created,
                        "updated": res.updated,
                        "professor_ids": res.professor_ids,
                    }
                else:

                    def progress(done: int, total: int, name: str) -> None:
                        handle.progress(done=done, total=total, message=name[:100])

                    code = body.country_code or ""
                    wr = discover_country(
                        session,
                        client,
                        code,
                        max_universities=body.max_universities,
                        max_authors=body.max_authors,
                        sort=body.sort,
                        topics=body.topics,
                        progress=progress,
                    )
                    if wr.error and wr.universities == 0:
                        raise jobs.JobError(wr.error)
                    out = {
                        "mode": "country",
                        "country_code": code,
                        "universities": wr.universities,
                        "authors_seen": wr.authors_seen,
                        "created": wr.created,
                        "updated": wr.updated,
                        "professor_ids": wr.professor_ids,
                        "error": wr.error,
                    }
        except OpenAlexError as exc:
            log.warning("openalex discovery failed: %s", exc)
            raise jobs.JobError(str(exc)) from None
        finally:
            _DISCOVER_LOCK.release()
        out["professor_ids"] = out["professor_ids"][:500]
        return out

    return work


@router.post("/discovery", response_model=JobStarted, status_code=202)
def start_world_discovery(body: WorldDiscoverIn, request: Request, session: SessionDep):
    """Find professors of one university (``university_id``) or of the universities of one
    country (``country_code``, two upper-case letters), in the background. Authors come from
    OpenAlex, most cited (or ``sort=works``) first, at most ``max_authors`` per university and
    ``max_universities`` universities (country mode, those without professors first). The
    university is found by its ROR id, else by name. Returns the job; ``result`` holds mode,
    universities, authors_seen, created, updated, professor_ids and error. While a professor
    discovery runs, its job is returned instead of starting another."""
    if body.university_id is not None:
        get_or_404(session, University, body.university_id, "university")
    elif not universities_for_country(session, body.country_code or "", 1):
        raise HTTPException(status_code=404, detail="no enabled universities for that country")
    existing = jobs.find_active("professors")
    if existing:
        return {"job_id": existing["id"], "status": existing["status"]}
    if not _DISCOVER_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="a discovery run is already in progress")
    label = (
        "Finding professors at one university"
        if body.university_id is not None
        else f"Finding professors in {body.country_code}"
    )
    try:
        job = jobs.start_job(
            "professors",
            label,
            _world_work(request.app, body),
            target=str(body.university_id or body.country_code),
            dedupe=False,
        )
    except BaseException:
        _DISCOVER_LOCK.release()
        raise
    return {"job_id": job["id"], "status": job["status"]}


class CoverageOut(BaseModel):
    universities: int
    universities_with_professors: int
    professors: int
    with_email: int
    with_homepage: int
    enriched: int


class SweepRunOut(BaseModel):
    kind: str
    status: str
    target: str | None
    found: int
    added: int
    error: str | None
    started_at: str
    finished_at: str | None


class DiscoveryStatusOut(BaseModel):
    active: dict[str, Any] | None  # the running professor discovery job, see GET /jobs/{id}
    recent_jobs: list[dict[str, Any]]  # latest finished professor jobs, newest first (max 5)
    last_sweep: SweepRunOut | None  # last automatic background sweep run
    coverage: CoverageOut


def _count(session: Session, stmt) -> int:
    return int(session.exec(stmt).one() or 0)


@router.get("/discovery", response_model=DiscoveryStatusOut)
def world_discovery_status(session: SessionDep):
    """Progress of the professor discovery (on demand and the background sweep) and how much of
    the world is covered so far."""
    done = [j for j in jobs.list_jobs(False) if j["kind"] == "professors"][:5]
    sweep = session.exec(
        select(DiscoveryRun)
        .where(DiscoveryRun.kind == "professors_sweep")
        .order_by(col(DiscoveryRun.started_at).desc())
        .limit(1)
    ).first()

    def nonempty(column):
        return func.coalesce(column, "") != ""

    cov = CoverageOut(
        universities=_count(
            session, select(func.count()).select_from(University).where(col(University.enabled))
        ),
        universities_with_professors=_count(
            session, select(func.count(func.distinct(Professor.university_id)))
        ),
        professors=_count(session, select(func.count()).select_from(Professor)),
        with_email=_count(
            session, select(func.count()).select_from(Professor).where(nonempty(Professor.email))
        ),
        with_homepage=_count(
            session,
            select(func.count()).select_from(Professor).where(nonempty(Professor.homepage_url)),
        ),
        enriched=_count(
            session,
            select(func.count())
            .select_from(Professor)
            .where(col(Professor.enriched_at).is_not(None)),
        ),
    )
    return DiscoveryStatusOut(
        active=jobs.find_active("professors"),
        recent_jobs=done,
        last_sweep=SweepRunOut(
            kind=sweep.kind,
            status=sweep.status,
            target=sweep.target,
            found=sweep.found,
            added=sweep.added,
            error=sweep.error,
            started_at=sweep.started_at.isoformat() + "Z",
            finished_at=sweep.finished_at.isoformat() + "Z" if sweep.finished_at else None,
        )
        if sweep
        else None,
        coverage=cov,
    )


def _enrich_work(app, prof_id: int):
    def work(handle: jobs.JobHandle) -> dict:
        handle.progress(message="Reading OpenAlex and ORCID")
        try:
            with (
                Session(app.state.engine) as session,
                _openalex_factory(app)() as oa,
                _orcid_factory(app)() as orcid,
            ):
                prof = session.get(Professor, prof_id)
                if prof is None:
                    raise jobs.JobError("professor not found")
                res = enrich_professor(session, prof, oa, orcid)
        except EnrichError as exc:
            raise jobs.JobError(str(exc)) from None
        except (OpenAlexError, SourceError) as exc:
            log.warning("enrichment failed: %s", exc)
            raise jobs.JobError(str(exc)) from None
        return {
            "fields": res.fields,
            "links": res.links,
            "emails": res.emails,
            "recent_works": res.recent_works,
            "keywords": res.keywords,
            "warnings": res.warnings,
        }

    return work


@router.post("/{item_id}/enrich", response_model=JobStarted, status_code=202)
def enrich(item_id: int, request: Request, session: SessionDep):
    """Fill one professor from OpenAlex (country, counts, topics, recent works) and the public
    ORCID record (links, public emails, keywords), in the background. Returns the job; ``result``
    holds fields (names changed), links, emails, recent_works, keywords and warnings. 422 when
    the professor has neither an OpenAlex nor an ORCID id."""
    prof = get_or_404(session, Professor, item_id, "professor")
    if not prof.openalex_id and not prof.orcid:
        raise HTTPException(status_code=422, detail="the professor has no OpenAlex or ORCID id")
    job = jobs.start_job(
        "professor_enrich",
        f"Enriching {prof.name}",
        _enrich_work(request.app, item_id),
        target=str(item_id),
    )
    return {"job_id": job["id"], "status": job["status"]}
