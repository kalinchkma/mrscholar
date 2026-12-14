"""Backup (consistent SQLite snapshot in a zip) and restore.

Restore swaps the database file under the *same* Engine object held in ``app.state.engine``
(and captured by the scheduler): ``engine.dispose()`` drops every pooled connection, the file
is replaced atomically, and the next checkout opens the new file. No app.py change is needed.
"""

import asyncio
import contextlib
import logging
import os
import shutil
import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.engine import Engine
from starlette.background import BackgroundTask

from ..collect.engine import RUN_LOCK
from ..db import init_db
from ..export import backup as bk
from ..research import pdfstore

log = logging.getLogger("mrscholar.backup")
router = APIRouter(tags=["backup"])

_restore_lock = threading.Lock()


def _remove(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()


def _workdir(request: Request) -> Path:
    path = request.app.state.settings.data_dir / "tmp"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _temp_path(directory: Path, suffix: str) -> Path:
    fd, name = tempfile.mkstemp(suffix=suffix, dir=directory)
    os.close(fd)
    return Path(name)


def _snapshot_live(engine: Engine, dest: Path) -> int:
    raw = engine.raw_connection()
    try:
        conn = raw.driver_connection
        bk.snapshot_to(conn, dest)
        return bk.read_schema_version(conn)
    finally:
        raw.close()


def _make_backup(engine: Engine, workdir: Path, pdf_dir: Path | None = None) -> Path:
    archive = _temp_path(workdir, ".zip")
    snap = archive.with_name(archive.name + ".sqlite")
    try:
        version = _snapshot_live(engine, snap)
        bk.write_archive(snap, archive, version, pdf_dir)
    except BaseException:
        _remove(archive)
        raise
    finally:
        _remove(snap)
    return archive


@router.post("/backup")
async def create_backup(request: Request) -> FileResponse:
    pdf_dir = pdfstore.folder(request.app.state.settings.data_dir)
    archive = await run_in_threadpool(
        _make_backup, request.app.state.engine, _workdir(request), pdf_dir
    )
    return FileResponse(
        archive,
        media_type="application/zip",
        filename=bk.backup_filename(),
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(_remove, archive),
    )


async def _receive_body(request: Request, dest: Path) -> None:
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            too_big = int(declared) > bk.MAX_UPLOAD_BYTES
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid Content-Length") from None
        if too_big:
            raise HTTPException(status_code=413, detail="backup file is too large")
    size = 0
    with open(dest, "wb") as fh:
        async for chunk in request.stream():
            size += len(chunk)
            if size > bk.MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="backup file is too large")
            await asyncio.to_thread(fh.write, chunk)
    if size == 0:
        raise HTTPException(status_code=422, detail="empty request body")


def _rollback(db_path: Path, pre_restore: Path, engine: Engine) -> None:
    engine.dispose()
    for suffix in ("-wal", "-shm"):
        _remove(db_path.with_name(db_path.name + suffix))
    os.replace(pre_restore, db_path)


def _verify_live(engine: Engine) -> int:
    """Smoke-check the swapped-in database through the engine; returns its schema version."""
    with contextlib.closing(engine.raw_connection()) as raw:
        conn = raw.driver_connection
        bk.check_schema(conn, require_columns=True)
        return bk.read_schema_version(conn)


def _swap_database(engine: Engine, db_path: Path, staged: Path) -> int:
    """Replace the live DB with ``staged`` (validated, same directory). Rolls back on failure."""
    pre_restore = db_path.with_name(db_path.name + ".pre-restore")
    pre_tmp = db_path.with_name(db_path.name + ".pre-restore.tmp")
    had_live = db_path.exists()
    if had_live:
        _snapshot_live(engine, pre_tmp)
        os.replace(pre_tmp, pre_restore)
    engine.dispose()
    for suffix in ("-wal", "-shm"):
        _remove(db_path.with_name(db_path.name + suffix))
    os.replace(staged, db_path)
    try:
        init_db(engine)  # applies any migrations newer than the backup
        return _verify_live(engine)
    except Exception:
        log.exception("restore failed after the swap; rolling back")
        if had_live:
            _rollback(db_path, pre_restore, engine)
        raise


def _pdf_names(folder: Path) -> set[str]:
    try:
        return {e.name for e in os.scandir(folder)}
    except OSError:
        return set()


def _remove_new_pdfs(folder: Path, before: set[str]) -> None:
    """Delete files that appeared in ``folder`` since ``before`` (PDFs a failed restore added)."""
    with bk.PDF_LOCK:
        for name in _pdf_names(folder) - before:
            with contextlib.suppress(OSError):
                (folder / name).unlink()


@router.post("/restore")
async def restore_backup(request: Request) -> JSONResponse:
    """Body: the raw ``application/zip`` produced by POST /backup (no multipart dependency)."""
    if not _restore_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="a restore is already in progress")
    # Holding the collect run lock keeps the scheduler and manual runs from writing meanwhile.
    if not RUN_LOCK.acquire(blocking=False):
        _restore_lock.release()
        raise HTTPException(status_code=409, detail="a collection run is in progress")
    gate = request.app.state.gate
    settings = request.app.state.settings
    workdir = _workdir(request)
    upload = _temp_path(workdir, ".zip")
    # Staged beside the live file so os.replace is an atomic same-filesystem rename.
    staged = _temp_path(settings.data_dir, ".restore")
    pdf_stage = Path(tempfile.mkdtemp(prefix="restore-pdfs-", dir=workdir))
    try:
        await _receive_body(request, upload)
        try:
            await run_in_threadpool(bk.extract_validated, upload, staged, pdf_stage)
        except bk.InvalidBackup as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        if not await run_in_threadpool(gate.close_and_drain):
            raise HTTPException(status_code=503, detail="server busy, retry shortly")
        papers_dir = pdfstore.folder(settings.data_dir)
        had_pdfs = _pdf_names(papers_dir)
        try:
            await run_in_threadpool(bk.install_pdfs, pdf_stage, papers_dir)
        except OSError:
            await run_in_threadpool(_remove_new_pdfs, papers_dir, had_pdfs)
            raise HTTPException(status_code=500, detail="restore failed; data unchanged") from None
        try:
            version = await run_in_threadpool(
                _swap_database, request.app.state.engine, settings.db_path, staged
            )
        except Exception:
            # The staged PDFs are already in place; drop the ones this restore added.
            await run_in_threadpool(_remove_new_pdfs, papers_dir, had_pdfs)
            raise HTTPException(status_code=500, detail="restore failed; data unchanged") from None
        return JSONResponse({"status": "restored", "schema_version": version})
    finally:
        # Always reopen: the drain thread can close the gate even if this request
        # is cancelled mid-await. open() is idempotent and _restore_lock makes this
        # the only restore, so nothing else holds the gate closed.
        gate.open()
        _remove(upload)
        _remove(staged)
        shutil.rmtree(pdf_stage, ignore_errors=True)
        RUN_LOCK.release()
        _restore_lock.release()
