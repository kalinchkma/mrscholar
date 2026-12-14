"""Research paper assistant API: search / similar (/papers), library, citations, checks.

Routers to register: ``papers_router``, ``library_router``, ``citations_router``,
``check_router``. Outbound calls only go to fixed hosts (OpenAlex, Crossref).
"""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import AfterValidator, Field, StringConstraints
from sqlalchemy import func, text
from sqlmodel import Session, col, select

from .. import schemas as s
from ..models import AppSetting, CollectionPaper, Paper, PaperCollection
from ..professors.openalex import CROSSREF_URL, OpenAlexClient, OpenAlexError
from ..research import analysis, citations, library, refcheck, similarity, sources
from ..research.ids import normalize_doi, normalize_work_id
from .deps import Crud, PageDep, SessionDep, get_or_404, make_page, not_found, paginate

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


def _upstream(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail="the paper service could not be reached")


# ---------------------------------------------------------------- search


class SearchIn(s.Schema):
    q: Query300
    year_from: Annotated[int, Field(ge=1500, le=2200)] | None = None
    year_to: Annotated[int, Field(ge=1500, le=2200)] | None = None
    open_access: bool | None = None
    min_citations: Annotated[int, Field(ge=0, le=100_000_000)] | None = None
    work_type: Annotated[str, Field(pattern=r"^[a-z][a-z-]{2,29}$")] | None = None
    sort: Annotated[str, Field(pattern="^(relevance|citations|newest)$")] = "relevance"
    limit: Annotated[int, Field(ge=1, le=50)] = 25
    page: Annotated[int, Field(ge=1, le=100)] = 1


def _decorate(session: Session, works: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add professor links to authors and the library id of papers already saved."""
    authors = library.with_professors(session, [w["authors"] for w in works])
    out = []
    for w, au in zip(works, authors, strict=True):
        row = None
        if w["openalex_id"]:
            row = session.exec(
                select(Paper.id).where(Paper.openalex_id == w["openalex_id"])
            ).first()
        if row is None and w["doi"]:
            row = session.exec(select(Paper.id).where(Paper.doi == w["doi"])).first()
        out.append({**w, "authors": au, "library_paper_id": row})
    return out


@papers_router.post("/search")
def search_papers(body: SearchIn, request: Request, session: SessionDep):
    """OpenAlex works search. A query that is a DOI is looked up directly."""
    if body.year_from and body.year_to and body.year_from > body.year_to:
        raise HTTPException(status_code=422, detail="year_from is after year_to")
    client = openalex_client(request)
    try:
        doi = normalize_doi(body.q)
        if doi:
            items, total = sources.works_by_doi(client, [doi]), 1
        else:
            items, total = sources.search_works(
                client,
                q=body.q,
                year_from=body.year_from,
                year_to=body.year_to,
                open_access=body.open_access,
                min_citations=body.min_citations,
                work_type=body.work_type,
                sort=body.sort,
                limit=body.limit,
                page=body.page,
            )
    except OpenAlexError as exc:
        raise _upstream(exc) from None
    finally:
        client.close()
    return {
        "items": _decorate(session, items),
        "total": total,
        "limit": body.limit,
        "offset": (body.page - 1) * body.limit,
    }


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


class SaveIn(s.Schema):
    doi: s.Short | None = None
    openalex_id: s.Tiny | None = None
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
    given = [x for x in (body.doi, body.openalex_id, body.manual) if x]
    if len(given) != 1:
        raise HTTPException(status_code=422, detail="give exactly one of doi, openalex_id, manual")
    if body.manual:
        m = body.manual
        doi = normalize_doi(m.doi) if m.doi else None
        if m.doi and doi is None:
            raise HTTPException(status_code=422, detail="not a valid DOI")
        return {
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
    """Verify each reference against Crossref, then OpenAlex (at most 50 per call)."""
    crossref, openalex = crossref_client(request), openalex_client(request)
    try:
        results = refcheck.check_references(body.text, crossref, openalex)
    finally:
        crossref.close()
        openalex.close()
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
