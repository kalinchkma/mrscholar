"""Backup archive creation and validation (stdlib only)."""

import contextlib
import functools
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import tempfile
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine

from .. import __version__
from ..migrations import latest_version, migrate
from ..research.pdfstore import MAGIC, MAX_PDF_BYTES, PDF_LOCK, ROLLBACK_PREFIX

DB_NAME = "mrscholar.sqlite"
MANIFEST_NAME = "manifest.json"
EXPECTED_NAMES = frozenset({DB_NAME, MANIFEST_NAME})
MAX_UPLOAD_BYTES = 1024 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024
PDF_DIR = "papers"
MAX_PDF_FILES = 10_000
_PDF_FILE = re.compile(r"[0-9a-f]{64}\.pdf")
_PDF_ENTRY = re.compile(r"papers/([0-9a-f]{64})\.pdf")
REQUIRED_TABLES = frozenset(
    {
        "app_meta",
        "opportunities",
        "opportunity_deadlines",
        "applications",
        "outreach_emails",
        "professors",
        "profile",
    }
)
_CHUNK = 1024 * 1024
_SMOKE_SQL = (
    "SELECT * FROM app_meta LIMIT 1",
    "SELECT * FROM opportunities LIMIT 1",
    "SELECT * FROM opportunity_deadlines LIMIT 1",
    "SELECT * FROM applications LIMIT 1",
    "SELECT * FROM outreach_emails LIMIT 1",
    "SELECT * FROM professors LIMIT 1",
    "SELECT * FROM profile LIMIT 1",
)


class InvalidBackup(ValueError):
    """The uploaded archive is not an acceptable MrScholar backup."""


def snapshot_to(source: sqlite3.Connection, dest_path: Path) -> None:
    """Write a consistent copy of ``source`` using the SQLite online backup API."""
    dest = sqlite3.connect(dest_path)
    try:
        source.backup(dest)
    finally:
        dest.close()


def read_schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'schema_version'").fetchone()
    if row is None:
        raise InvalidBackup("database has no schema version")
    try:
        return int(row[0])
    except (TypeError, ValueError):
        raise InvalidBackup("database schema version is invalid") from None


def _pdf_files(pdf_dir: Path | None) -> list[Path]:
    """Stored PDFs worth backing up: regular files with a hash name, within the size cap."""
    if pdf_dir is None:
        return []
    found: list[Path] = []
    try:
        entries = sorted(os.scandir(pdf_dir), key=lambda e: e.name)
    except OSError:
        return []
    for e in entries:
        try:
            if (
                _PDF_FILE.fullmatch(e.name)
                and e.is_file(follow_symlinks=False)
                and e.stat(follow_symlinks=False).st_size <= MAX_PDF_BYTES
            ):
                found.append(Path(e.path))
        except OSError:
            continue
    return found[:MAX_PDF_FILES]


def write_archive(
    db_copy: Path, archive_path: Path, schema_version: int, pdf_dir: Path | None = None
) -> int:
    """Write the zip: manifest, database and (when ``pdf_dir`` is given) the stored PDFs as
    ``papers/<sha256>.pdf``. Returns the number of PDFs included."""
    manifest = {
        "app": "mrscholar",
        "app_version": __version__,
        "schema_version": schema_version,
        "created_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "database": DB_NAME,
    }
    total = db_copy.stat().st_size
    included = 0
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2))
        zf.write(db_copy, DB_NAME)
        for pdf in _pdf_files(pdf_dir):
            try:
                size = pdf.stat().st_size
                if total + size > MAX_UNCOMPRESSED_BYTES:
                    break  # keep the archive restorable under its own size cap
                zf.write(pdf, f"{PDF_DIR}/{pdf.name}")
            except OSError:
                continue  # deleted meanwhile
            total += size
            included += 1
    return included


def extract_validated(archive_path: Path, db_out: Path, pdf_stage: Path | None = None) -> int:
    """Validate the archive and write its database to ``db_out``. Returns the schema version.

    PDFs (``papers/<64 hex>.pdf`` only) are written to the existing, empty directory
    ``pdf_stage``, under names rebuilt from the validated hash; each must start with ``%PDF-``
    and hash to its own name. Without ``pdf_stage`` they are validated but not written.
    Raises InvalidBackup for anything unexpected; never trusts names or sizes in the archive.
    """
    try:
        zf = zipfile.ZipFile(archive_path)
    except (zipfile.BadZipFile, OSError):
        raise InvalidBackup("not a valid zip archive") from None
    with zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        pdf_names = [n for n in names if _PDF_ENTRY.fullmatch(n)]
        if (
            len(names) != len(set(names))
            or not EXPECTED_NAMES <= set(names)
            or set(names) - EXPECTED_NAMES != set(pdf_names)
        ):
            raise InvalidBackup("archive must contain exactly the database and the manifest")
        if len(pdf_names) > MAX_PDF_FILES:
            raise InvalidBackup("archive holds too many PDF files")
        total = 0
        for info in infos:
            if info.flag_bits & 0x1:
                raise InvalidBackup("encrypted archives are not supported")
            mode = info.external_attr >> 16
            if info.is_dir() or (stat.S_IFMT(mode) and not stat.S_ISREG(mode)):
                raise InvalidBackup("archive entries must be regular files")
            if info.filename in pdf_names and info.file_size > MAX_PDF_BYTES:
                raise InvalidBackup("a PDF in the archive is too large")
            total += info.file_size
        if total > MAX_UNCOMPRESSED_BYTES:
            raise InvalidBackup("archive is too large when uncompressed")
        try:
            manifest = _read_manifest(zf)
            _extract_member(zf, DB_NAME, db_out, MAX_UNCOMPRESSED_BYTES)
            budget = MAX_UNCOMPRESSED_BYTES
            for name in pdf_names:
                m = _PDF_ENTRY.fullmatch(name)
                sha = m.group(1) if m else ""
                budget -= _extract_pdf(zf, name, sha, pdf_stage)
                if budget < 0:
                    raise InvalidBackup("archive is too large when uncompressed")
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError):
            raise InvalidBackup("archive is damaged") from None
    try:
        return _validate_db(db_out, manifest)
    except sqlite3.Error:
        raise InvalidBackup("file is not a valid database") from None


def _extract_pdf(zf: zipfile.ZipFile, name: str, sha: str, stage: Path | None) -> int:
    """Check one PDF member (real decompressed bytes) and write it to ``stage/<sha>.pdf``."""
    digest = hashlib.sha256()
    written = 0
    head = b""
    with contextlib.ExitStack() as stack:
        out = stack.enter_context(open(stage / f"{sha}.pdf", "wb")) if stage is not None else None
        src = stack.enter_context(zf.open(name))
        while chunk := src.read(_CHUNK):
            written += len(chunk)
            if written > MAX_PDF_BYTES:
                raise InvalidBackup("a PDF in the archive is too large")
            if len(head) < len(MAGIC):
                head += chunk[: len(MAGIC) - len(head)]
            digest.update(chunk)
            if out is not None:
                out.write(chunk)
    if head != MAGIC or digest.hexdigest() != sha:
        raise InvalidBackup("a PDF in the archive is damaged")
    return written


def install_pdfs(stage: Path, papers_dir: Path) -> "PdfInstall":
    """Move validated PDFs from ``stage`` into ``papers_dir`` transactionally.

    A file that would be overwritten is first moved to a rollback directory inside ``papers_dir``.
    Call ``commit()`` on success or ``undo()`` on any failure (undo is also used internally if
    this function itself fails part way).
    """
    papers_dir.mkdir(parents=True, exist_ok=True)
    txn = PdfInstall(papers_dir)
    try:
        with PDF_LOCK:  # a concurrent release must not delete a file that is being restored
            for e in os.scandir(stage):
                if not (_PDF_FILE.fullmatch(e.name) and e.is_file(follow_symlinks=False)):
                    continue
                txn.place(Path(e.path), e.name)
    except BaseException:
        txn.undo()
        raise
    return txn


class PdfInstall:
    """Undo log for a restore's PDF changes."""

    def __init__(self, papers_dir: Path) -> None:
        self.papers_dir = papers_dir
        self.rollback_dir = papers_dir / f"{ROLLBACK_PREFIX}{secrets.token_hex(8)}"
        self.added: list[str] = []
        self.replaced: list[str] = []

    def place(self, src: Path, name: str) -> None:
        final = self.papers_dir / name
        tmp = self.papers_dir / f".incoming-{secrets.token_hex(8)}.tmp"
        shutil.move(src, tmp)
        try:
            if os.path.lexists(final):
                self.rollback_dir.mkdir(exist_ok=True)
                os.replace(final, self.rollback_dir / name)
                self.replaced.append(name)
            else:
                self.added.append(name)
            os.replace(tmp, final)
        except BaseException:
            with contextlib.suppress(OSError):
                tmp.unlink()
            raise

    def commit(self) -> None:
        shutil.rmtree(self.rollback_dir, ignore_errors=True)

    def undo(self) -> None:
        """Put originals back and remove files this restore added. Never raises."""
        with PDF_LOCK:
            for name in self.added:
                with contextlib.suppress(OSError):
                    (self.papers_dir / name).unlink()
            for name in self.replaced:
                with contextlib.suppress(OSError):
                    os.replace(self.rollback_dir / name, self.papers_dir / name)
            self.added = []
            self.replaced = []
            shutil.rmtree(self.rollback_dir, ignore_errors=True)


def _read_manifest(zf: zipfile.ZipFile) -> dict:
    with zf.open(MANIFEST_NAME) as fh:
        raw = fh.read(MAX_MANIFEST_BYTES + 1)  # actual bytes, not the declared size
    if len(raw) > MAX_MANIFEST_BYTES:
        raise InvalidBackup("manifest is too large")
    try:
        data = json.loads(raw)
    except ValueError:
        raise InvalidBackup("manifest is not valid JSON") from None
    version = data.get("schema_version") if isinstance(data, dict) else None
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise InvalidBackup("manifest has no valid schema version")
    if version > latest_version():
        raise InvalidBackup("backup was made by a newer version of the app")
    return data


def _extract_member(zf: zipfile.ZipFile, name: str, out: Path, cap: int) -> None:
    """Copy one member to ``out`` (a path we choose), counting real decompressed bytes."""
    written = 0
    with zf.open(name) as src, open(out, "wb") as dst:
        while chunk := src.read(_CHUNK):
            written += len(chunk)
            if written > cap:
                raise InvalidBackup("archive is too large when uncompressed")
            dst.write(chunk)


@functools.cache
def reference_schema() -> tuple[dict[str, frozenset[str]], dict[tuple[str, str], str]]:
    """Columns per table and the SQL of every trigger/view, from a freshly migrated database."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ref.sqlite"
        engine = create_engine(f"sqlite:///{path}")
        try:
            migrate(engine)
        finally:
            engine.dispose()
        conn = sqlite3.connect(path)
        try:
            return _read_schema(conn)
        finally:
            conn.close()


def _norm(sql: str | None) -> str:
    return " ".join((sql or "").split())


def _read_schema(
    conn: sqlite3.Connection,
) -> tuple[dict[str, frozenset[str]], dict[tuple[str, str], str]]:
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    columns = {
        name: frozenset(r[1] for r in conn.execute("SELECT * FROM pragma_table_info(?)", (name,)))
        for name in tables
    }
    objects = {
        (r[0], r[1]): _norm(r[2])
        for r in conn.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE type IN ('trigger', 'view')"
        )
    }
    return columns, objects


def check_schema(conn: sqlite3.Connection, *, require_columns: bool) -> None:
    """Reject foreign triggers/views, missing tables/columns, and unreadable core tables."""
    ref_columns, ref_objects = reference_schema()
    columns, objects = _read_schema(conn)
    if not REQUIRED_TABLES <= columns.keys():
        raise InvalidBackup("database is missing expected tables")
    for key, sql in objects.items():
        if ref_objects.get(key) != sql:
            raise InvalidBackup("database contains unexpected triggers or views")
    if require_columns:
        for table, cols in ref_columns.items():
            if table in columns and not cols <= columns[table]:
                raise InvalidBackup("database is missing expected columns")
        if not ref_columns.keys() <= columns.keys():
            raise InvalidBackup("database is missing expected tables")
    for stmt in _SMOKE_SQL:
        conn.execute(stmt).fetchall()


def _validate_db(path: Path, manifest: dict) -> int:
    with path.open("rb") as fh:
        if fh.read(16) != b"SQLite format 3\x00":
            raise InvalidBackup("file is not a valid database")
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA trusted_schema = OFF")
        conn.execute("PRAGMA query_only = ON")
        result = conn.execute("PRAGMA integrity_check").fetchall()
        if result != [("ok",)]:
            raise InvalidBackup("database failed its integrity check")
        version = read_schema_version(conn)
        if version > latest_version():
            raise InvalidBackup("backup was made by a newer version of the app")
        check_schema(conn, require_columns=version == latest_version())
    finally:
        conn.close()
    if version != manifest["schema_version"]:
        raise InvalidBackup("manifest does not match the database")
    return version


def backup_filename(now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%d%H%M%S")
    return f"mrscholar-backup-{stamp}.zip"
