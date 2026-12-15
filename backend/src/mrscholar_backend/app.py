import hmac
import logging
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session
from starlette.middleware.base import RequestResponseEndpoint

from . import __version__
from .api import build_api_router
from .collect.automation import schedule_first_start_bootstrap
from .collect.feeds import take_grants_key
from .collect.registry import ensure_builtin_sources
from .collect.scheduler import start_scheduler, stop_scheduler
from .collect.store import normalize_existing
from .config import ALLOWED_ORIGINS, Settings
from .content import load_builtin_content
from .db import check_db, create_db_engine, init_db
from .export.maintenance import MaintenanceGate
from .linking import backfill_university_links
from .research.pdfstore import sweep_incoming

log = logging.getLogger("mrscholar.app")


_link_lock = threading.Lock()
_link_running: set[int] = set()


def _normalize_rows(engine: Engine) -> None:
    """One idempotent pass: canonical country codes and field names on older rows."""
    try:
        changed = normalize_existing(engine)
        if changed:
            log.info("normalized %d opportunities", changed)
    except Exception:
        log.warning("could not normalize existing opportunities", exc_info=True)


def _link_universities(engine: Engine) -> None:
    """One idempotent pass: link opportunities that have no university yet."""
    try:
        with Session(engine) as session:
            linked = backfill_university_links(session)
            session.commit()
        if linked:
            log.info("linked %d opportunities to universities", linked)
    except Exception:
        log.warning("could not link opportunities to universities", exc_info=True)


def start_link_backfill(engine: Engine) -> threading.Thread | None:
    """Run the university backfill in a daemon thread so startup does not wait for it.

    Returns the thread, or None when a backfill for this engine is already running."""
    key = id(engine)
    with _link_lock:
        if key in _link_running:
            return None
        _link_running.add(key)

    def _main() -> None:
        try:
            _normalize_rows(engine)
            _link_universities(engine)
        finally:
            with _link_lock:
                _link_running.discard(key)

    thread = threading.Thread(target=_main, name="mrscholar-link-backfill", daemon=True)
    try:
        thread.start()
    except Exception:
        with _link_lock:
            _link_running.discard(key)
        log.warning("could not start the university link backfill", exc_info=True)
        return None
    return thread


def create_app(settings: Settings) -> FastAPI:
    engine = create_db_engine(settings)
    init_db(engine)
    load_builtin_content(engine)
    if not os.environ.get("MRSCHOLAR_SKIP_BUILTIN_SOURCES"):  # tests that need an empty table
        with Session(engine) as session:
            ensure_builtin_sources(session)
    link_thread = start_link_backfill(engine)
    take_grants_key()  # move the Grants.gov key out of os.environ, like the other API keys
    expected = settings.token.encode("utf-8")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            sweep_incoming(settings.data_dir)
        except Exception:
            log.warning("could not sweep leftover upload files")
        scheduler = start_scheduler(engine, data_dir=settings.data_dir)
        first_start = schedule_first_start_bootstrap(engine, settings.data_dir)
        yield
        if first_start is not None:
            first_start.cancel()
        stop_scheduler(scheduler)
        engine.dispose()

    app = FastAPI(
        title="MrScholar backend",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.gate = MaintenanceGate()
    app.state.link_thread = link_thread

    @app.middleware("http")
    async def require_token(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # CORS preflight is answered by the outer CORS middleware before reaching here.
        header = request.headers.get("authorization", "")
        scheme, _, value = header.partition(" ")
        value = value.strip()
        if (
            scheme.lower() != "bearer"
            or not value
            or not hmac.compare_digest(value.encode("utf-8"), expected)
        ):
            return JSONResponse(
                {"detail": "unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)

    @app.middleware("http")
    async def maintenance_gate(request: Request, call_next: RequestResponseEndpoint) -> Response:
        # While a restore swaps the database file, turn new requests away and count the rest.
        gate: MaintenanceGate = request.app.state.gate
        if not gate.enter():
            return JSONResponse(
                {"detail": "restore in progress, retry shortly"},
                status_code=503,
                headers={"Retry-After": "5"},
            )
        try:
            return await call_next(request)
        finally:
            gate.leave()

    # Added last so it is outermost: preflights and 401s get CORS headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(IntegrityError)
    async def integrity_error(_request: Request, exc: IntegrityError) -> JSONResponse:
        # Map constraint failures to client errors without leaking SQL or schema details.
        msg = str(exc.orig).upper() if exc.orig is not None else ""
        if "FOREIGN KEY" in msg:
            return JSONResponse(
                {"detail": "referenced record does not exist or is still in use"},
                status_code=422,
            )
        if "UNIQUE" in msg:
            return JSONResponse({"detail": "a record with the same unique value exists"}, 409)
        return JSONResponse({"detail": "constraint violation"}, status_code=409)

    app.include_router(build_api_router())

    @app.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "version": __version__,
            "db": "ok" if check_db(engine) else "error",
        }

    return app
