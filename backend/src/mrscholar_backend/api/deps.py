"""Shared dependencies and helpers for the routers."""

from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy import false, func, text
from sqlmodel import Session, SQLModel, select

from ..fts import to_match
from ..schemas import Page


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


class Pagination:
    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0, le=10_000_000)] = 0,
    ) -> None:
        self.limit = limit
        self.offset = offset


PageDep = Annotated[Pagination, Depends(Pagination)]


def like_contains(column: Any, needle: str) -> Any:
    """Case-insensitive substring match with LIKE wildcards in ``text`` escaped."""
    esc = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{esc}%", escape="\\")


# Static statements: the user's text only ever travels as the bound parameter ``fts_q``.
_FTS_SQL = {
    "opportunities": "opportunities.id IN (SELECT rowid FROM opportunities_fts "
    "WHERE opportunities_fts MATCH :fts_q)",
    "professors": "professors.id IN (SELECT rowid FROM professors_fts "
    "WHERE professors_fts MATCH :fts_q)",
    "papers": "papers.id IN (SELECT rowid FROM papers_fts WHERE papers_fts MATCH :fts_q)",
}


def fts_clause(table: str, q: str) -> Any:
    """``id IN (FTS matches)`` for ``table``, injection-safe (see fts.to_match)."""
    match = to_match(q)
    if match is None:
        return false()
    return text(_FTS_SQL[table]).bindparams(fts_q=match)


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} not found")


def get_or_404[M: SQLModel](session: Session, model: type[M], pk: Any, what: str) -> M:
    obj = session.get(model, pk)
    if obj is None:
        raise not_found(what)
    return obj


def paginate(session: Session, stmt: Any, page: Pagination, *, scalars: bool = True) -> tuple:
    """Run ``stmt`` (a select) with a total count. Returns (rows, total)."""
    total = session.exec(select(func.count()).select_from(stmt.order_by(None).subquery())).one()
    q = stmt.limit(page.limit).offset(page.offset)
    rows = session.exec(q).all() if scalars else session.execute(q).all()
    return list(rows), int(total)


def make_page(items: list, total: int, page: Pagination) -> dict[str, Any]:
    return {"items": items, "total": total, "limit": page.limit, "offset": page.offset}


def merged(
    current: SQLModel,
    schema: type[BaseModel],
    patch: dict[str, Any],
    extra: list[str] | None = None,
) -> dict[str, Any]:
    """Validate ``current`` overlaid with ``patch`` against the full write schema.

    Returns the validated values for the patched keys only. Raises 422 when the result is
    invalid (for example a required field set to null).
    """
    base = {k: getattr(current, k) for k in schema.model_fields if hasattr(current, k)}
    try:
        full = schema.model_validate({**base, **patch})
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_url=False, include_context=False, include_input=False),
        ) from None
    dumped = full.model_dump()
    return {k: dumped[k] for k in patch if k in dumped}


class Crud:
    """Registers create / get / patch / delete for one resource on a router."""

    def __init__(self, router, *, model, write, patch, read, path: str, what: str) -> None:
        self.router, self.model, self.write, self.patch = router, model, write, patch
        self.read, self.path, self.what = read, path, what

    def register(self, *, before_save=None, protect=None, normalize_patch=None) -> None:
        model, write, patch, read, what = (
            self.model,
            self.write,
            self.patch,
            self.read,
            self.what,
        )

        @self.router.post(self.path, response_model=read, status_code=201)
        def create(body: write, session: SessionDep):
            obj = model(**body.model_dump())
            if before_save:
                before_save(session, obj)
            session.add(obj)
            session.commit()
            session.refresh(obj)
            return obj

        @self.router.get(self.path + "/{item_id}", response_model=read)
        def get_one(item_id: int, session: SessionDep):
            return get_or_404(session, model, item_id, what)

        @self.router.patch(self.path + "/{item_id}", response_model=read)
        def update(item_id: int, body: patch, session: SessionDep):
            obj = get_or_404(session, model, item_id, what)
            if protect:
                protect(obj)
            sent = body.model_dump(exclude_unset=True)
            if normalize_patch:
                sent = normalize_patch(sent)
            values = merged(obj, write, sent)
            for k, v in values.items():
                setattr(obj, k, v)
            if before_save:
                before_save(session, obj)
            session.add(obj)
            session.commit()
            session.refresh(obj)
            return obj

        @self.router.delete(self.path + "/{item_id}", status_code=204)
        def delete(item_id: int, session: SessionDep) -> None:
            obj = get_or_404(session, model, item_id, what)
            if protect:
                protect(obj)
            session.delete(obj)
            session.commit()


__all__ = ["Crud", "Page", "PageDep", "SessionDep", "get_or_404", "make_page", "paginate"]
