"""Library service: upsert papers, collection membership, author -> professor links."""

from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from ..models import CollectionPaper, Paper, Professor
from .ids import normalize_doi


def author_entries(paper: Paper) -> list[dict[str, Any]]:
    """``Paper.authors`` holds plain names (older rows) or {name, openalex_id} dicts."""
    out: list[dict[str, Any]] = []
    for a in paper.authors or []:
        if isinstance(a, str) and a.strip():
            out.append({"name": a.strip(), "openalex_id": None})
        elif isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"].strip():
            oid = a.get("openalex_id")
            out.append(
                {"name": a["name"].strip(), "openalex_id": oid if isinstance(oid, str) else None}
            )
    return out


def professor_map(session: Session, author_ids: set[str]) -> dict[str, int]:
    """OpenAlex author id (short form) -> Professor.id for every known professor."""
    if not author_ids:
        return {}
    urls = {"https://openalex.org/" + a: a for a in author_ids} | {a: a for a in author_ids}
    rows = session.exec(
        select(Professor.id, Professor.openalex_id).where(
            col(Professor.openalex_id).in_(list(urls))
        )
    ).all()
    return {urls[oid]: pid for pid, oid in rows if oid in urls and pid is not None}


def with_professors(
    session: Session, authors_per_work: list[list[dict[str, Any]]]
) -> list[list[dict[str, Any]]]:
    ids = {
        a["openalex_id"] for authors in authors_per_work for a in authors if a.get("openalex_id")
    }
    pmap = professor_map(session, ids)
    return [
        [{**a, "professor_id": pmap.get(a.get("openalex_id") or "")} for a in authors]
        for authors in authors_per_work
    ]


def upsert_paper(session: Session, work: dict[str, Any], existing: Paper | None = None) -> Paper:
    """Insert or update a Paper from a normalised work dict.

    Matches by OpenAlex id, then DOI, then arXiv id, Semantic Scholar id and CORE id.
    """
    doi = normalize_doi(work.get("doi"))
    oa = work.get("openalex_id")
    arxiv = work.get("arxiv_id")
    paper = existing
    if oa and paper is None:
        paper = session.exec(select(Paper).where(Paper.openalex_id == oa)).first()
    if paper is None and doi:
        paper = session.exec(select(Paper).where(Paper.doi == doi)).first()
    for column, value in (
        (Paper.arxiv_id, arxiv),
        (Paper.semantic_scholar_id, work.get("semantic_scholar_id")),
        (Paper.core_id, work.get("core_id")),
    ):
        if paper is None and value:
            paper = session.exec(select(Paper).where(column == value)).first()
    if paper is None:
        paper = Paper(title=work["title"])
    paper.title = work["title"]
    paper.doi = paper.doi or doi
    paper.openalex_id = paper.openalex_id or oa
    if arxiv and not paper.arxiv_id:
        taken = session.exec(select(Paper.id).where(Paper.arxiv_id == arxiv)).first()
        if taken is None:  # the column is unique: never steal another row's id
            paper.arxiv_id = arxiv
    for key in ("semantic_scholar_id", "core_id"):
        if work.get(key) and not getattr(paper, key):
            setattr(paper, key, work[key])
    for key in ("abstract", "year", "venue", "citations", "oa_url", "work_type"):
        if work.get(key) is not None:
            setattr(paper, key, work[key])
    if work.get("authors"):
        paper.authors = [
            {"name": a["name"], "openalex_id": a.get("openalex_id")} for a in work["authors"]
        ]
    for key in ("topics", "institutions", "referenced_works"):
        if work.get(key):
            setattr(paper, key, list(work[key]))
    session.add(paper)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise
    return paper


def set_membership(
    session: Session, collection_id: int, paper: Paper, notes: str | None, tags: list[str]
) -> CollectionPaper:
    if paper.id is None:
        raise ValueError("paper must be saved first")
    link = session.get(CollectionPaper, (collection_id, paper.id))
    if link is None:
        link = CollectionPaper(collection_id=collection_id, paper_id=paper.id)
    link.notes = notes
    link.tags = list(dict.fromkeys(tags))
    session.add(link)
    return link


def paper_view(paper: Paper, authors: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": paper.id,
        "doi": paper.doi,
        "openalex_id": paper.openalex_id,
        "arxiv_id": paper.arxiv_id,
        "semantic_scholar_id": paper.semantic_scholar_id,
        "core_id": paper.core_id,
        "title": paper.title,
        "abstract": paper.abstract,
        "year": paper.year,
        "venue": paper.venue,
        "authors": authors,
        "citations": paper.citations,
        "oa_url": paper.oa_url,
        "work_type": paper.work_type,
        "topics": paper.topics,
        "has_pdf": bool(paper.pdf_sha256),
        "pdf_size": paper.pdf_size,
        "pdf_sha256": paper.pdf_sha256,
        "pdf_source": paper.pdf_source,
    }
