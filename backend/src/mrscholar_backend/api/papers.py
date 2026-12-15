"""Research paper assistant API: search / similar (/papers), library, citations, checks.

Routers to register: ``papers_router``, ``library_router``, ``citations_router``,
``check_router``. Outbound calls go to fixed API hosts (OpenAlex, Crossref, arXiv, Semantic
Scholar, CORE); the only other host contacted is the open-access PDF link an API reported, and
only through the SSRF guard (see ``research.download``).
"""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import AfterValidator, Field, StringConstraints, model_validator
from sqlalchemy import func, text
from sqlmodel import Session, col, select

from .. import schemas as s
from ..models import AppSetting, CollectionPaper, Paper, PaperCollection, Professor, ProfessorPaper
from ..professors.openalex import CROSSREF_URL, OpenAlexClient, OpenAlexError
from ..research import (
    analysis,
    citations,
    clients,
    download,
    external,
    library,
    pdfstore,
    refcheck,
    similarity,
    sources,
)
from ..research.ids import (
    normalize_arxiv_id,
    normalize_author_id,
    normalize_core_id,
    normalize_doi,
    normalize_s2_id,
    normalize_work_id,
)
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

papers_router = APIRouter(prefix="/papers", tags=["research"])
library_router = APIRouter(prefix="/library", tags=["research"])
citations_router = APIRouter(prefix="/citations", tags=["research"])
check_router = APIRouter(prefix="/research-check", tags=["research"])

Query300 = Annotated[
    str, StringConstraints(min_length=1, max_length=300), AfterValidator(s._no_nul)
]


# ---------------------------------------------------------------- outbound clients


def _mailto(request: Request) -> str | None:
    with Session(request.app.state.engine) as session:
        row = session.get(AppSetting, "openalex_mailto")
        return row.value if row else None


def _factory(request: Request, attr: str, base: str | None, folder: str) -> Callable[[], Any]:
    custom = getattr(request.app.state, attr, None)
    if custom is not None:
        return custom
    settings = request.app.state.settings
    mailto = _mailto(request)
    kw: dict[str, Any] = {"mailto": mailto, "cache_dir": settings.data_dir / "cache" / folder}
    if base:
        kw["base_url"] = base
    return lambda: OpenAlexClient(**kw)


def openalex_client(request: Request) -> OpenAlexClient:
    return _factory(request, "openalex_client_factory", None, "openalex")()


def crossref_client(request: Request) -> OpenAlexClient:
    return _factory(request, "crossref_client_factory", CROSSREF_URL, "crossref")()


def _source_client(request: Request, attr: str, cls: type[Any], folder: str) -> Any:
    custom = getattr(request.app.state, attr, None)
    if custom is not None:
        return custom()
    return cls(cache_dir=request.app.state.settings.data_dir / "cache" / folder)


def arxiv_client(request: Request) -> clients.ArxivClient:
    return _source_client(request, "arxiv_client_factory", clients.ArxivClient, "arxiv")


def s2_client(request: Request) -> clients.SemanticScholarClient:
    return _source_client(request, "s2_client_factory", clients.SemanticScholarClient, "s2")


def core_client(request: Request) -> clients.CoreClient:
    return _source_client(request, "core_client_factory", clients.CoreClient, "core")


def _upstream(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail="the paper service could not be reached")


# ---------------------------------------------------------------- search


SOURCE_NAMES = ("openalex", "semantic_scholar", "arxiv", "core")


class SearchIn(s.Schema):
    q: Query300 | None = None
    author: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=2, max_length=200),
            AfterValidator(s._no_nul),
        ]
        | None
    ) = None
    source: Annotated[str, Field(pattern="^(openalex|arxiv|semantic_scholar|core|all)$")] = (
        "openalex"
    )
    year_from: Annotated[int, Field(ge=1500, le=2200)] | None = None
    year_to: Annotated[int, Field(ge=1500, le=2200)] | None = None
    open_access: bool | None = None
    min_citations: Annotated[int, Field(ge=0, le=100_000_000)] | None = None
    work_type: Annotated[str, Field(pattern=r"^[a-z][a-z-]{2,29}$")] | None = None
    sort: Annotated[str, Field(pattern="^(relevance|citations|newest)$")] = "relevance"
    # OpenAlex field ids (see GET /vocab), OR-ed. Only OpenAlex can filter by field.
    field_ids: Annotated[
        list[Annotated[str, Field(pattern=r"^[0-9]{1,5}$")]], Field(max_length=50)
    ] = []
    limit: Annotated[int, Field(ge=1, le=50)] = 25
    page: Annotated[int, Field(ge=1, le=100)] = 1

    @model_validator(mode="after")
    def _has_query(self) -> "SearchIn":
        if self.q is None and self.author is None:
            raise ValueError("give q, author or both")
        return self


def _decorate(session: Session, works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add professor links to authors and the library id of papers already saved."""
    authors = library.with_professors(session, [w["authors"] for w in works])
    out = []
    for w, au in zip(works, authors, strict=True):
        row = None
        for column, value in (
            (Paper.openalex_id, w.get("openalex_id")),
            (Paper.doi, w.get("doi")),
            (Paper.arxiv_id, w.get("arxiv_id")),
            (Paper.semantic_scholar_id, w.get("semantic_scholar_id")),
            (Paper.core_id, w.get("core_id")),
        ):
            if row is None and value:
                row = session.exec(select(Paper.id).where(column == value)).first()
        out.append({**w, "authors": au, "library_paper_id": row})
    return out


class _Skip(Exception):
    """A source cannot honour the request (reason is shown to the user)."""


def _run_openalex(request: Request, body: SearchIn) -> tuple[list[dict[str, Any]], int]:
    client = openalex_client(request)
    try:
        doi = normalize_doi(body.q) if body.q else None
        if doi and not body.author:
            return sources.works_by_doi(client, [doi]), 1
        author_ids: list[str] = []
        if body.author:
            found, _ = sources.search_authors(client, name=body.author, limit=5)
            author_ids = [a for a in (normalize_author_id(x["openalex_id"]) for x in found) if a]
            if not author_ids:
                return [], 0
        return sources.search_works(
            client,
            q=body.q or "",
            year_from=body.year_from,
            year_to=body.year_to,
            open_access=body.open_access,
            min_citations=body.min_citations,
            work_type=body.work_type,
            sort=body.sort,
            limit=body.limit,
            page=body.page,
            author_ids=author_ids,
            field_ids=body.field_ids,
        )
    finally:
        client.close()


def _plain_query_only(body: SearchIn) -> None:
    if body.field_ids:
        raise _Skip("field_ids is only supported by OpenAlex")
    if body.q and normalize_doi(body.q):
        raise _Skip("DOI lookups are answered by OpenAlex")


def _run_semantic_scholar(request: Request, body: SearchIn) -> tuple[list[dict[str, Any]], int]:
    _plain_query_only(body)
    if body.work_type:
        raise _Skip("work_type is not supported by this source")
    if body.open_access is False:
        raise _Skip("open_access=false is not supported by this source")
    client = s2_client(request)
    try:
        return external.search_semantic_scholar(
            client,
            q=body.q,
            author=body.author,
            year_from=body.year_from,
            year_to=body.year_to,
            open_access=body.open_access,
            min_citations=body.min_citations,
            limit=body.limit,
            page=body.page,
        )
    finally:
        client.close()


def _run_arxiv(request: Request, body: SearchIn) -> tuple[list[dict[str, Any]], int]:
    _plain_query_only(body)
    if body.work_type or body.min_citations:
        raise _Skip("arXiv has no citation counts or work types")
    if body.open_access is False:
        raise _Skip("every arXiv paper is open access")
    client = arxiv_client(request)
    try:
        by_id = normalize_arxiv_id(body.q) if body.q and not body.author else None
        if by_id:
            works = external.arxiv_by_ids(client, [by_id])
            return works, len(works)
        return external.search_arxiv(
            client,
            q=body.q,
            author=body.author,
            year_from=body.year_from,
            year_to=body.year_to,
            sort=body.sort,
            limit=body.limit,
            page=body.page,
        )
    finally:
        client.close()


def _run_core(request: Request, body: SearchIn) -> tuple[list[dict[str, Any]], int]:
    _plain_query_only(body)
    if body.work_type or body.min_citations:
        raise _Skip("CORE has no citation filter or work types here")
    if body.open_access is False:
        raise _Skip("every CORE paper is open access")
    client = core_client(request)
    try:
        return external.search_core(
            client,
            q=body.q,
            author=body.author,
            year_from=body.year_from,
            year_to=body.year_to,
            limit=body.limit,
            page=body.page,
        )
    finally:
        client.close()


_RUNNERS = {
    "openalex": _run_openalex,
    "semantic_scholar": _run_semantic_scholar,
    "arxiv": _run_arxiv,
    "core": _run_core,
}


def _interleave(groups: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Rank 1 of every source, then rank 2 ..., so that cutting the merged list keeps the best
    of each source."""
    longest = max((len(g) for g in groups), default=0)
    return [g[i] for i in range(longest) for g in groups if i < len(g)]


@papers_router.post("/search")
def search_papers(body: SearchIn, request: Request, session: SessionDep):
    """Search OpenAlex (default), arXiv, Semantic Scholar, CORE or all of them, optionally by
    author name. Results found in several sources are merged; each item lists its ``sources``
    and ``source_status`` tells how every requested source answered."""
    if body.year_from and body.year_to and body.year_from > body.year_to:
        raise HTTPException(status_code=422, detail="year_from is after year_to")
    wanted = SOURCE_NAMES if body.source == "all" else (body.source,)
    status: dict[str, dict[str, Any]] = {}
    groups: list[list[dict[str, Any]]] = []
    totals: list[int] = []
    for name in wanted:
        try:
            items, total = _RUNNERS[name](request, body)
        except _Skip as exc:
            status[name] = {"status": "skipped", "message": str(exc), "count": 0}
        except clients.SourceUnavailable as exc:
            status[name] = {"status": "unavailable", "message": str(exc), "count": 0}
        except (OpenAlexError, clients.SourceError, ValueError):
            status[name] = {
                "status": "error",
                "message": "the source could not be reached",
                "count": 0,
            }
        else:
            status[name] = {"status": "ok", "count": len(items), "total": total}
            groups.append(items)
            totals.append(total)
    if not groups and any(v["status"] == "error" for v in status.values()):
        raise HTTPException(status_code=502, detail="the paper service could not be reached")
    if len(groups) == 1:
        merged, total = groups[0], totals[0]
    else:
        flat = _interleave(groups)
        merged = external.merge_works([flat])
        total = max(sum(totals) - (len(flat) - len(merged)), len(merged))
        merged = merged[: body.limit]
    return {
        "items": _decorate(session, merged),
        "total": total,
        "limit": body.limit,
        "offset": (body.page - 1) * body.limit,
        "source_status": status,
    }


# ---------------------------------------------------------------- local papers (no network)


def _open_url(paper: Paper) -> str | None:
    if paper.oa_url and paper.oa_url.lower().startswith("https://"):
        return paper.oa_url
    return f"https://doi.org/{paper.doi}" if paper.doi else None


@library_router.get("/local-papers")
def list_local_papers(
    session: SessionDep,
    page: PageDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    year_from: Annotated[int | None, Query(ge=1500, le=2200)] = None,
    year_to: Annotated[int | None, Query(ge=1500, le=2200)] = None,
    professor: Annotated[str | None, Query(max_length=100, description="Professor name")] = None,
    professor_id: Annotated[int | None, Query(ge=1, le=2_000_000_000)] = None,
):
    """Browse the papers collected locally (no network). ``q`` searches title, abstract and
    authors through the FTS index. Newest first. Each row lists the linked professors."""
    if (q and "\x00" in q) or (professor and "\x00" in professor):
        raise HTTPException(status_code=422, detail="not a valid text")
    stmt = select(Paper)
    if q and q.strip():
        stmt = stmt.where(fts_clause("papers", q.strip()))
    if year_from is not None:
        stmt = stmt.where(col(Paper.year) >= year_from)
    if year_to is not None:
        stmt = stmt.where(col(Paper.year) <= year_to)
    link = select(ProfessorPaper.paper_id).where(col(ProfessorPaper.paper_id) == Paper.id)
    if professor_id is not None:
        link = link.where(col(ProfessorPaper.professor_id) == professor_id)
    if professor and professor.strip():
        link = link.join(Professor, col(Professor.id) == col(ProfessorPaper.professor_id)).where(
            col(Professor.name).contains(professor.strip(), autoescape=True)
        )
    if professor_id is not None or (professor and professor.strip()):
        stmt = stmt.where(link.exists())
    stmt = stmt.order_by(col(Paper.year).desc().nulls_last(), col(Paper.id).desc())
    rows, total = paginate(session, stmt, page)
    ids = [r.id for r in rows if r.id is not None]
    by_paper: dict[int, list[dict[str, Any]]] = {}
    if ids:
        for pid, prof_id, name in session.exec(
            select(ProfessorPaper.paper_id, Professor.id, Professor.name)
            .join(Professor, col(Professor.id) == col(ProfessorPaper.professor_id))
            .where(col(ProfessorPaper.paper_id).in_(ids))
            .order_by(col(Professor.name))
        ).all():
            by_paper.setdefault(pid, []).append({"id": prof_id, "name": name})
    items = [
        {
            "id": r.id,
            "title": r.title,
            "year": r.year,
            "venue": r.venue,
            "doi": r.doi,
            "citations": r.citations,
            "url": _open_url(r),
            "authors": [a.get("name") for a in r.authors if isinstance(a, dict) and a.get("name")][
                :12
            ],
            "professors": by_paper.get(r.id or 0, []),
        }
        for r in rows
    ]
    return {"items": items, "total": total, "limit": page.limit, "offset": page.offset}


@papers_router.get("/search/sources")
def list_sources(request: Request):
    """Which search sources can be used right now (CORE needs an API key)."""
    core = core_client(request)
    try:
        core_ok = core.available
    finally:
        core.close()
    return {
        "items": [
            {"id": "openalex", "available": True},
            {"id": "semantic_scholar", "available": True},
            {"id": "arxiv", "available": True},
            {"id": "core", "available": core_ok},
        ]
    }


@papers_router.get("/search/authors")
def search_author_names(
    request: Request,
    session: SessionDep,
    q: Annotated[str, Query(min_length=2, max_length=200, description="Author name to look for")],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    page: Annotated[int, Query(ge=1, le=100)] = 1,
):
    """Find authors by name in OpenAlex (institution, works count, OpenAlex id). Each hit that
    matches a professor in the directory by OpenAlex id carries that ``professor_id``."""
    if "\x00" in q or not q.strip():
        raise HTTPException(status_code=422, detail="not a valid name")
    client = openalex_client(request)
    try:
        items, total = sources.search_authors(client, name=q.strip(), limit=limit, page=page)
    except OpenAlexError as exc:
        raise _upstream(exc) from None
    finally:
        client.close()
    short = {a: x for x in items if (a := normalize_author_id(x["openalex_id"]))}
    pmap = library.professor_map(session, set(short))
    out = [{**x, "professor_id": pmap.get(a)} for a, x in short.items()]
    return {"items": out, "total": total, "limit": limit, "offset": (page - 1) * limit}


@papers_router.get("/doi/{doi:path}")
def lookup_doi(doi: str, request: Request, session: SessionDep):
    clean = normalize_doi(doi)
    if clean is None:
        raise HTTPException(status_code=422, detail="not a valid DOI")
    client = openalex_client(request)
    try:
        found = sources.works_by_doi(client, [clean])
    except OpenAlexError as exc:
        raise _upstream(exc) from None
    finally:
        client.close()
    if not found:
        raise not_found("paper")
    return _decorate(session, found)[0]


class SimilarIn(s.Schema):
    dois: Annotated[list[str], Field(max_length=5)] = []
    openalex_ids: Annotated[list[str], Field(max_length=5)] = []
    paper_ids: Annotated[list[int], Field(max_length=5)] = []
    limit: Annotated[int, Field(ge=1, le=50)] = 20


@papers_router.post("/similar")
def similar_papers(body: SimilarIn, request: Request, session: SessionDep):
    """ "More like this": papers related to the seeds, ranked, each with its reasons."""
    dois = [normalize_doi(d) for d in body.dois]
    if any(d is None for d in dois):
        raise HTTPException(status_code=422, detail="not a valid DOI")
    ids = [normalize_work_id(i) for i in body.openalex_ids]
    if any(i is None for i in ids):
        raise HTTPException(status_code=422, detail="not a valid OpenAlex work id")
    want_dois = [d for d in dois if d]
    want_ids = [i for i in ids if i]
    for pid in body.paper_ids:
        paper = get_or_404(session, Paper, pid, "paper")
        if paper.openalex_id and normalize_work_id(paper.openalex_id):
            want_ids.append(normalize_work_id(paper.openalex_id) or "")
        elif paper.doi:
            want_dois.append(paper.doi)
        else:
            raise HTTPException(status_code=422, detail=f"paper {pid} has no DOI or OpenAlex id")
    if not want_dois and not want_ids:
        raise HTTPException(status_code=422, detail="give at least one seed")
    if len(want_dois) + len(want_ids) > sources.MAX_SEEDS:
        raise HTTPException(status_code=422, detail=f"at most {sources.MAX_SEEDS} seeds")
    client = openalex_client(request)
    try:
        seeds = sources.works_by_doi(client, want_dois) + sources.works_by_ids(client, want_ids)
        if not seeds:
            raise not_found("seed paper")
        ranked = sources.similar_works(client, seeds, limit=body.limit)
    except OpenAlexError as exc:
        raise _upstream(exc) from None
    finally:
        client.close()
    return {
        "seeds": _decorate(session, seeds),
        "items": _decorate(session, ranked),
    }


# ---------------------------------------------------------------- library


class ManualPaper(s.Schema):
    title: s.Title
    year: Annotated[int, Field(ge=1500, le=2200)] | None = None
    venue: s.Short | None = None
    authors: Annotated[list[s.Short], Field(max_length=100)] = []
    doi: s.Short | None = None
    abstract: s.OptText | None = None
    arxiv_id: s.Tiny | None = None
    semantic_scholar_id: s.Tiny | None = None
    core_id: s.Tiny | None = None


class SaveIn(s.Schema):
    doi: s.Short | None = None
    openalex_id: s.Tiny | None = None
    arxiv_id: s.Tiny | None = None
    manual: ManualPaper | None = None
    notes: s.OptText | None = None
    tags: s.StrList = []


class MembershipPatch(s.Schema):
    notes: s.OptText | None = None
    tags: s.StrList | None = None


class LibraryEntry(s.ReadSchema):
    collection_id: int
    paper_id: int
    notes: str | None
    tags: list[str]
    added_at: s.UtcDt
    paper: dict[str, Any]


def _entry(session: Session, link: CollectionPaper, paper: Paper | None = None) -> dict[str, Any]:
    paper = paper or session.get(Paper, link.paper_id)
    if paper is None:
        raise not_found("paper")
    authors = library.with_professors(session, [library.author_entries(paper)])[0]
    return {
        "collection_id": link.collection_id,
        "paper_id": link.paper_id,
        "notes": link.notes,
        "tags": link.tags,
        "added_at": link.added_at,
        "paper": library.paper_view(paper, authors),
    }


Crud(
    library_router,
    model=PaperCollection,
    write=s.CollectionIn,
    patch=s.partial(s.CollectionIn, "LibraryCollectionPatch"),
    read=s.CollectionRead,
    path="/collections",
    what="collection",
).register()


@library_router.get("/collections")
def list_library_collections(session: SessionDep, page: PageDep):
    counts = (
        select(CollectionPaper.collection_id, func.count().label("n"))
        .group_by(col(CollectionPaper.collection_id))
        .subquery()
    )
    stmt = select(PaperCollection, func.coalesce(counts.c.n, 0)).outerjoin(
        counts, col(PaperCollection.id) == counts.c.collection_id
    )
    rows, total = paginate(
        session, stmt.order_by(col(PaperCollection.id).desc()), page, scalars=False
    )
    items = [
        {
            "id": c.id,
            "name": c.name,
            "description": c.description,
            "created_at": c.created_at,
            "paper_count": n,
        }
        for c, n in rows
    ]
    return make_page(items, total, page)


@library_router.get("/collections/{cid}/papers")
def list_library_papers(
    cid: int,
    session: SessionDep,
    page: PageDep,
    tag: Annotated[str | None, Query(max_length=200)] = None,
):
    get_or_404(session, PaperCollection, cid, "collection")
    stmt = select(CollectionPaper).where(CollectionPaper.collection_id == cid)
    if tag:
        stmt = stmt.where(
            text(
                "EXISTS (SELECT 1 FROM json_each(collection_papers.tags) "
                "WHERE json_each.value = :tag_filter)"
            ).bindparams(tag_filter=tag)
        )
    rows, total = paginate(session, stmt.order_by(col(CollectionPaper.added_at).desc()), page)
    return make_page([_entry(session, r) for r in rows], total, page)


def _resolve_work(body: SaveIn, request: Request) -> dict[str, Any]:
    given = [x for x in (body.doi, body.openalex_id, body.arxiv_id, body.manual) if x]
    if len(given) != 1:
        raise HTTPException(
            status_code=422, detail="give exactly one of doi, openalex_id, arxiv_id, manual"
        )
    if body.arxiv_id:
        aid = normalize_arxiv_id(body.arxiv_id)
        if aid is None:
            raise HTTPException(status_code=422, detail="not a valid arXiv id")
        ax = arxiv_client(request)
        try:
            found_ax = external.arxiv_by_ids(ax, [aid])
        except clients.SourceError as exc:
            raise _upstream(exc) from None
        finally:
            ax.close()
        if not found_ax:
            raise not_found("paper")
        return found_ax[0]
    if body.manual:
        m = body.manual
        doi = normalize_doi(m.doi) if m.doi else None
        if m.doi and doi is None:
            raise HTTPException(status_code=422, detail="not a valid DOI")
        ids = {
            "arxiv_id": (normalize_arxiv_id(m.arxiv_id), m.arxiv_id),
            "semantic_scholar_id": (normalize_s2_id(m.semantic_scholar_id), m.semantic_scholar_id),
            "core_id": (normalize_core_id(m.core_id), m.core_id),
        }
        for key, (clean, given_id) in ids.items():
            if given_id and clean is None:
                raise HTTPException(status_code=422, detail=f"not a valid {key}")
        return {
            **{k: v[0] for k, v in ids.items()},
            "title": m.title,
            "year": m.year,
            "venue": m.venue,
            "doi": doi,
            "abstract": m.abstract,
            "authors": [{"name": a, "openalex_id": None} for a in m.authors],
            "openalex_id": None,
        }
    client = openalex_client(request)
    try:
        if body.doi:
            doi = normalize_doi(body.doi)
            if doi is None:
                raise HTTPException(status_code=422, detail="not a valid DOI")
            found = sources.works_by_doi(client, [doi])
        else:
            wid = normalize_work_id(body.openalex_id)
            if wid is None:
                raise HTTPException(status_code=422, detail="not a valid OpenAlex work id")
            found = sources.works_by_ids(client, [wid])
    except OpenAlexError as exc:
        raise _upstream(exc) from None
    finally:
        client.close()
    if not found:
        raise not_found("paper")
    return found[0]


@library_router.post("/collections/{cid}/papers", response_model=LibraryEntry)
def save_paper(cid: int, body: SaveIn, request: Request, response: Response, session: SessionDep):
    """Save a paper (by DOI, OpenAlex id or typed-in details) into a collection."""
    get_or_404(session, PaperCollection, cid, "collection")
    work = _resolve_work(body, request)
    paper = library.upsert_paper(session, work)
    if paper.id is None:
        raise not_found("paper")
    is_new = session.get(CollectionPaper, (cid, paper.id)) is None
    link = library.set_membership(session, cid, paper, body.notes, body.tags)
    session.commit()
    session.refresh(link)
    session.refresh(paper)
    response.status_code = 201 if is_new else 200
    return _entry(session, link, paper)


@library_router.patch("/collections/{cid}/papers/{pid}", response_model=LibraryEntry)
def patch_membership(cid: int, pid: int, body: MembershipPatch, session: SessionDep):
    link = session.get(CollectionPaper, (cid, pid))
    if link is None:
        raise not_found("paper in collection")
    data = body.model_dump(exclude_unset=True)
    if "notes" in data:
        link.notes = data["notes"]
    if data.get("tags") is not None:
        link.tags = list(dict.fromkeys(data["tags"]))
    session.add(link)
    session.commit()
    session.refresh(link)
    return _entry(session, link)


@library_router.delete("/collections/{cid}/papers/{pid}", status_code=204)
def remove_paper(cid: int, pid: int, session: SessionDep) -> None:
    link = session.get(CollectionPaper, (cid, pid))
    if link is None:
        raise not_found("paper in collection")
    session.delete(link)
    session.commit()


# ---------------------------------------------------------------- PDFs


class PdfInfo(s.ReadSchema):
    paper_id: int
    sha256: str
    size: int
    path: str
    source: str
    suggested_doi: str | None = None
    paper: dict[str, Any]


def _pdf_info(paper: Paper, suggested_doi: str | None = None) -> dict[str, Any]:
    return {
        "paper_id": paper.id,
        "sha256": paper.pdf_sha256,
        "size": paper.pdf_size,
        "path": paper.pdf_path,
        "source": paper.pdf_source,
        "suggested_doi": suggested_doi,
        "paper": library.paper_view(paper, library.author_entries(paper)),
    }


def _release_file(session: Session, data_dir: Any, sha: str) -> None:
    """Delete a stored PDF once no paper refers to it any more (identical files are shared)."""
    with pdfstore.PDF_LOCK:  # no attach may slip in between the check and the delete
        session.rollback()  # fresh snapshot: see references committed by other requests
        still = session.exec(select(Paper.id).where(Paper.pdf_sha256 == sha)).first()
        if still is None:
            pdfstore.remove_file(data_dir, sha)


def _set_pdf(paper: Paper, sha: str, size: int, source: str) -> None:
    paper.pdf_sha256 = sha
    paper.pdf_size = size
    paper.pdf_path = pdfstore.relative_path(sha)
    paper.pdf_source = source


def _oa_pdf_urls(request: Request, paper: Paper) -> list[Any]:
    """Lazily yield open-access PDF links, only from what arXiv, OpenAlex and CORE report."""

    def arxiv() -> list[str]:
        aid = normalize_arxiv_id(paper.arxiv_id)
        return [f"https://arxiv.org/pdf/{aid}"] if aid else []

    def openalex() -> list[str]:
        client = openalex_client(request)
        try:
            wid = normalize_work_id(paper.openalex_id)
            doi = normalize_doi(paper.doi)
            if wid:
                found = sources.works_by_ids(client, [wid])
            elif doi:
                found = sources.works_by_doi(client, [doi])
            else:
                return []
        finally:
            client.close()
        return [w["pdf_url"] for w in found if w.get("pdf_url")]

    def core() -> list[str]:
        doi = normalize_doi(paper.doi)
        client = core_client(request)
        try:
            if not doi or not client.available:
                return []
            url = external.core_pdf_for_doi(client, doi)
        finally:
            client.close()
        return [url] if url else []

    return [arxiv, openalex, core]


@library_router.post("/papers/{pid}/pdf/download", response_model=PdfInfo, status_code=201)
def download_oa_pdf(pid: int, request: Request, session: SessionDep):
    """Download the open-access PDF of a library paper (arXiv, OpenAlex or CORE locations only)."""
    paper = get_or_404(session, Paper, pid, "paper")
    if paper.pdf_sha256:
        raise HTTPException(status_code=409, detail="this paper already has a PDF")
    data_dir = request.app.state.settings.data_dir
    options = getattr(request.app.state, "pdf_download_options", {})
    tried = 0
    failure = "the PDF could not be downloaded"
    for finder in _oa_pdf_urls(request, paper):
        try:
            urls = finder()
        except (OpenAlexError, clients.SourceError):
            continue  # one location source being down does not stop the next one
        for url in dict.fromkeys(urls):
            tried += 1
            sink = pdfstore.PdfSink(data_dir)
            try:
                download.download_pdf(url, sink, **options)
            except (download.DownloadError, pdfstore.PdfRejected) as exc:
                sink.abort()
                failure = f"the PDF could not be downloaded: {exc}"
                continue
            except OSError:
                sink.abort()
                raise HTTPException(status_code=500, detail="could not store the PDF") from None
            with pdfstore.PDF_LOCK:  # finish + commit must not interleave with a release
                try:
                    sha, size = sink.finish()
                except pdfstore.PdfRejected as exc:
                    sink.abort()
                    failure = f"the PDF could not be downloaded: {exc}"
                    continue
                except OSError:
                    sink.abort()
                    raise HTTPException(status_code=500, detail="could not store the PDF") from None
                session.refresh(paper)
                if paper.pdf_sha256:
                    _release_file(session, data_dir, sha)
                    raise HTTPException(status_code=409, detail="this paper already has a PDF")
                _set_pdf(paper, sha, size, "download")
                session.add(paper)
                try:
                    session.commit()
                except Exception:
                    session.rollback()
                    _release_file(session, data_dir, sha)
                    raise
                session.refresh(paper)
                return _pdf_info(paper)
    if tried == 0:
        raise HTTPException(status_code=422, detail="no open-access PDF location is known")
    raise HTTPException(status_code=502, detail=failure)


async def _receive_pdf(request: Request, data_dir: Any) -> pdfstore.PdfSink:
    """Stream the raw request body into a temp file in papers/ (size cap, %PDF- check).

    Disk writes run in a worker thread. The file is not stored under its hash yet: the caller
    finishes the sink while holding ``pdfstore.PDF_LOCK``."""
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(status_code=422, detail="send the PDF as an application/pdf body")
    declared = request.headers.get("content-length")
    if declared is not None:
        if not declared.isdigit():
            raise HTTPException(status_code=422, detail="invalid Content-Length")
        if int(declared) > pdfstore.MAX_PDF_BYTES:
            raise HTTPException(status_code=413, detail="the PDF is too large")
    sink = await run_in_threadpool(pdfstore.PdfSink, data_dir)
    try:
        async for chunk in request.stream():
            await run_in_threadpool(sink.write, chunk)
    except pdfstore.PdfRejected as exc:
        await run_in_threadpool(sink.abort)
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None
    except BaseException:
        await run_in_threadpool(sink.abort)
        raise
    return sink


def _finish_sink(sink: pdfstore.PdfSink, data_dir: Any) -> tuple[str, int, Any]:
    """Store the received file under its hash. Call with ``pdfstore.PDF_LOCK`` held."""
    try:
        sha, size = sink.finish()
    except pdfstore.PdfRejected as exc:
        sink.abort()
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None
    except OSError:
        sink.abort()
        raise HTTPException(status_code=500, detail="could not store the PDF") from None
    return sha, size, pdfstore.path_for(data_dir, sha)


def _attach_pdf(request: Request, pid: int, sink: pdfstore.PdfSink) -> dict[str, Any]:
    data_dir = request.app.state.settings.data_dir
    with pdfstore.PDF_LOCK, Session(request.app.state.engine) as session:
        sha, size, path = _finish_sink(sink, data_dir)
        try:
            paper = get_or_404(session, Paper, pid, "paper")
            if paper.pdf_sha256:
                raise HTTPException(status_code=409, detail="this paper already has a PDF")
            _set_pdf(paper, sha, size, "import")
            session.add(paper)
            session.commit()
            session.refresh(paper)
            return _pdf_info(paper, pdfstore.suggest_doi(path))
        except BaseException:
            _release_file(session, data_dir, sha)
            raise


def _precheck_paper(request: Request, pid: int) -> None:
    with Session(request.app.state.engine) as session:
        paper = get_or_404(session, Paper, pid, "paper")
        if paper.pdf_sha256:
            raise HTTPException(status_code=409, detail="this paper already has a PDF")


@library_router.post("/papers/import-pdf", response_model=PdfInfo, status_code=201)
async def import_pdf_as_new_paper(
    request: Request,
    title: Annotated[s.Title, Query(description="Title of the new library paper")],
    collection_id: int | None = None,
):
    """Body: the raw ``application/pdf``. Creates a library paper with ``title`` and attaches the
    PDF. ``suggested_doi`` is a best-effort DOI found in the file (never applied automatically)."""
    data_dir = request.app.state.settings.data_dir
    if collection_id is not None:
        with Session(request.app.state.engine) as session:
            get_or_404(session, PaperCollection, collection_id, "collection")
    sink = await _receive_pdf(request, data_dir)

    def create() -> dict[str, Any]:
        with pdfstore.PDF_LOCK, Session(request.app.state.engine) as session:
            sha, size, path = _finish_sink(sink, data_dir)
            try:
                paper = Paper(title=title)
                _set_pdf(paper, sha, size, "import")
                session.add(paper)
                session.flush()
                if collection_id is not None:
                    library.set_membership(session, collection_id, paper, None, [])
                session.commit()
                session.refresh(paper)
                return _pdf_info(paper, pdfstore.suggest_doi(path))
            except BaseException:
                _release_file(session, data_dir, sha)
                raise

    return await run_in_threadpool(create)


@library_router.post("/papers/{pid}/pdf", response_model=PdfInfo, status_code=201)
async def attach_pdf(pid: int, request: Request):
    """Body: the raw ``application/pdf``. Attaches a local PDF to an existing library paper."""
    await run_in_threadpool(_precheck_paper, request, pid)
    sink = await _receive_pdf(request, request.app.state.settings.data_dir)
    return await run_in_threadpool(_attach_pdf, request, pid, sink)


@library_router.get("/papers/{pid}/pdf")
def get_pdf(pid: int, request: Request, session: SessionDep):
    paper = get_or_404(session, Paper, pid, "paper")
    path = pdfstore.path_for(request.app.state.settings.data_dir, paper.pdf_sha256)
    if path is None or not path.is_file():
        raise not_found("pdf")
    name = pdfstore.safe_filename(paper.title, pid)
    return FileResponse(
        path,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@library_router.delete("/papers/{pid}/pdf", status_code=204)
def delete_pdf(pid: int, request: Request, session: SessionDep) -> None:
    paper = get_or_404(session, Paper, pid, "paper")
    sha = paper.pdf_sha256
    if not sha:
        raise not_found("pdf")
    paper.pdf_sha256 = paper.pdf_size = paper.pdf_path = paper.pdf_source = None
    session.add(paper)
    session.commit()
    _release_file(session, request.app.state.settings.data_dir, sha)


def _collection_papers(session: Session, cid: int) -> list[Paper]:
    get_or_404(session, PaperCollection, cid, "collection")
    return list(
        session.exec(
            select(Paper)
            .join(CollectionPaper, col(CollectionPaper.paper_id) == col(Paper.id))
            .where(CollectionPaper.collection_id == cid)
            .order_by(col(Paper.id))
            .limit(2000)
        ).all()
    )


@library_router.get("/collections/{cid}/analysis")
def analyse_collection(cid: int, session: SessionDep):
    papers = _collection_papers(session, cid)
    ids = {
        a["openalex_id"] for p in papers for a in library.author_entries(p) if a.get("openalex_id")
    }
    return analysis.analyse(papers, library.professor_map(session, ids))


# ---------------------------------------------------------------- citations


class Selection(s.Schema):
    collection_id: int | None = None
    paper_ids: Annotated[list[int], Field(max_length=200)] = []


def _select_papers(
    session: Session, collection_id: int | None, paper_ids: list[int]
) -> list[Paper]:
    if (collection_id is None) == (not paper_ids):
        raise HTTPException(status_code=422, detail="give either collection_id or paper_ids")
    if collection_id is not None:
        return _collection_papers(session, collection_id)
    papers = []
    for pid in dict.fromkeys(paper_ids):
        papers.append(get_or_404(session, Paper, pid, "paper"))
    return papers


@citations_router.get("/export")
def export_citations(
    session: SessionDep,
    format: Annotated[str, Query(pattern="^(bibtex|ris)$")] = "bibtex",
    collection_id: int | None = None,
    paper_ids: Annotated[str | None, Query(max_length=2000, pattern=r"^[0-9,]*$")] = None,
):
    ids = [int(x) for x in (paper_ids or "").split(",") if x][:200]
    papers = _select_papers(session, collection_id, ids)
    if format == "ris":
        return Response(
            citations.to_ris(papers),
            media_type="application/x-research-info-systems",
            headers={"Content-Disposition": 'attachment; filename="library.ris"'},
        )
    return Response(
        citations.to_bibtex(papers),
        media_type="application/x-bibtex; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="library.bib"'},
    )


class FormatIn(Selection):
    style: Annotated[str, Field(pattern="^(apa|ieee|harvard|vancouver)$")]


@citations_router.post("/format")
def format_citations(body: FormatIn, session: SessionDep):
    papers = _select_papers(session, body.collection_id, body.paper_ids)
    return {
        "style": body.style,
        "items": [
            {"paper_id": p.id, "text": citations.format_reference(p, body.style)} for p in papers
        ],
    }


class ImportIn(s.Schema):
    bibtex: s.BibtexText
    collection_id: int | None = None


@citations_router.post("/import", status_code=201)
def import_bibtex(body: ImportIn, session: SessionDep):
    """Import BibTeX into the library (and optionally a collection)."""
    if body.collection_id is not None:
        get_or_404(session, PaperCollection, body.collection_id, "collection")
    papers, skipped, warnings = citations.import_bibtex(session, body.bibtex)
    if body.collection_id is not None:
        for p in papers:
            link = session.get(CollectionPaper, (body.collection_id, p.id))
            if link is None:
                library.set_membership(session, body.collection_id, p, None, [])
    session.commit()
    return {
        "imported": len(papers),
        "skipped": skipped,
        "warnings": warnings,
        "paper_ids": [p.id for p in papers],
    }


# ---------------------------------------------------------------- self-checks


class ReferenceCheckIn(s.Schema):
    text: s.ReferenceListText


@check_router.post("/references")
def check_references(body: ReferenceCheckIn, request: Request):
    """Verify each reference against arXiv (when it has an arXiv id), Crossref, then OpenAlex."""
    crossref, openalex, arxiv = (
        crossref_client(request),
        openalex_client(request),
        arxiv_client(request),
    )
    try:
        results = refcheck.check_references(body.text, crossref, openalex, arxiv)
    finally:
        crossref.close()
        openalex.close()
        arxiv.close()
    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"total": len(results), "counts": counts, "items": results}


class SimilarityCheckIn(s.Schema):
    text: s.DraftText
    collection_id: int | None = None
    threshold: Annotated[float, Field(ge=0.0, le=1.0)] = 0.25


@check_router.post("/similarity")
def check_similarity(body: SimilarityCheckIn, session: SessionDep):
    """Compare a draft with abstracts and notes of library papers."""
    if body.collection_id is not None:
        get_or_404(session, PaperCollection, body.collection_id, "collection")
        stmt = (
            select(Paper, CollectionPaper.notes)
            .join(CollectionPaper, col(CollectionPaper.paper_id) == col(Paper.id))
            .where(CollectionPaper.collection_id == body.collection_id)
        )
    else:
        stmt = (
            select(Paper, func.group_concat(CollectionPaper.notes, " "))
            .outerjoin(CollectionPaper, col(CollectionPaper.paper_id) == col(Paper.id))
            .group_by(col(Paper.id))
        )
    rows = session.execute(stmt.limit(similarity.MAX_DOCS)).all()
    docs = [
        similarity.Doc(
            paper_id=p.id,
            title=p.title,
            year=p.year,
            text=" ".join(x for x in (p.abstract, notes) if x),
        )
        for p, notes in rows
        if p.id is not None and (p.abstract or notes)
    ]
    return similarity.check_similarity(body.text, docs, body.threshold)
