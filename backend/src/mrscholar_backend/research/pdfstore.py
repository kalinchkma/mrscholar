"""PDF storage under ``<data dir>/papers/``.

Files are named by the SHA-256 of their content and nothing else: no remote file name, user
title or id ever becomes part of a path. The path used to read or delete a file is rebuilt from
the (validated) hash, never taken from a stored string.
"""

import hashlib
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from .ids import normalize_doi

MAX_PDF_BYTES = 50 * 1024 * 1024
MAGIC = b"%PDF-"
DOI_SCAN_BYTES = 2 * 1024 * 1024
FOLDER = "papers"
ROLLBACK_PREFIX = ".restore-rollback-"
STAGE_PREFIX = "restore-pdfs-"
_ROLLBACK_DIR = re.compile(r"\.restore-rollback-[0-9a-f]{16}")
_STAGE_DIR = re.compile(r"restore-pdfs-[A-Za-z0-9_]+")
_TMP_NAME = re.compile(r"\.incoming-[0-9a-f]{16}\.tmp")
_SHA = re.compile(r"[0-9a-f]{64}")
_DOI_RAW = re.compile(rb"10\.\d{4,9}/[-._;()/:A-Za-z0-9]{1,150}")


# Serialises every change of "which papers refer to which stored file": attach (finish + commit)
# and release (check + delete). Re-entrant because release runs inside an attach that failed.
PDF_LOCK = threading.RLock()


class PdfRejected(Exception):
    """The bytes are not an acceptable PDF. ``status`` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def folder(data_dir: Path) -> Path:
    return data_dir / FOLDER


def relative_path(sha256: str) -> str:
    return f"{FOLDER}/{sha256}.pdf"


def path_for(data_dir: Path, sha256: str | None) -> Path | None:
    """Absolute path of the stored file for a hash, or None when the hash is not a SHA-256."""
    if not isinstance(sha256, str) or not _SHA.fullmatch(sha256):
        return None
    return folder(data_dir) / f"{sha256}.pdf"


class PdfSink:
    """Receives a PDF in chunks into a temp file inside papers/, hashing and checking as it goes.

    ``finish()`` moves the file to its content-addressed name; ``abort()`` removes the temp file.
    """

    def __init__(self, data_dir: Path, max_bytes: int = MAX_PDF_BYTES) -> None:
        self._dir = folder(data_dir)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._tmp = self._dir / f".incoming-{secrets.token_hex(8)}.tmp"
        self._fh = open(self._tmp, "wb")
        self._hash = hashlib.sha256()
        self.max_bytes = max_bytes
        self.size = 0
        self._head = b""

    def write(self, chunk: bytes) -> None:
        if not chunk:
            return
        if len(self._head) < len(MAGIC):
            self._head += chunk[: len(MAGIC) - len(self._head)]
            if not MAGIC.startswith(self._head):
                raise PdfRejected("the file is not a PDF")
        self.size += len(chunk)
        if self.size > self.max_bytes:
            raise PdfRejected("the PDF is too large", 413)
        self._hash.update(chunk)
        self._fh.write(chunk)

    def finish(self) -> tuple[str, int]:
        """Check the magic, store the file. Returns (sha256, size)."""
        self._fh.close()
        if self.size == 0:
            self.abort()
            raise PdfRejected("empty request body")
        if self._head != MAGIC:
            self.abort()
            raise PdfRejected("the file is not a PDF")
        sha = self._hash.hexdigest()
        final = self._dir / f"{sha}.pdf"
        if final.exists():
            self.abort()
        else:
            os.replace(self._tmp, final)
        return sha, self.size

    def abort(self) -> None:
        try:
            self._fh.close()
        except OSError:
            pass
        try:
            self._tmp.unlink(missing_ok=True)
        except OSError:
            pass


def suggest_doi(path: Path) -> str | None:
    """Best effort: first DOI-looking string in the first 2 MiB of raw bytes (text that the PDF
    stores uncompressed, such as metadata). Compressed page text is not searched."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(DOI_SCAN_BYTES)
    except OSError:
        return None
    for m in _DOI_RAW.finditer(head):
        found = normalize_doi(m.group(0).decode("ascii").rstrip(".;:()"))
        if found:
            return found
    return None


def remove_file(data_dir: Path, sha256: str | None) -> None:
    path = path_for(data_dir, sha256)
    if path is not None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def safe_filename(title: str, paper_id: int) -> str:
    """ASCII-only download name: a slug of the title plus the id."""
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60].strip("-")
    return f"{slug + '-' if slug else ''}{paper_id}.pdf"


def sweep_incoming(data_dir: Path, min_age_seconds: float = 60.0) -> int:
    """Delete leftover ``.incoming-*.tmp`` files (interrupted uploads). Call once at startup.

    Only names this module creates are touched, never symlinks, and files younger than
    ``min_age_seconds`` are kept. Returns the number of files removed.
    """
    removed = 0
    recover_restore_leftovers(data_dir)
    try:
        entries = list(os.scandir(folder(data_dir)))
    except OSError:
        return 0
    cutoff = time.time() - min_age_seconds
    for entry in entries:
        try:
            if (
                _TMP_NAME.fullmatch(entry.name)
                and entry.is_file(follow_symlinks=False)
                and entry.stat(follow_symlinks=False).st_mtime <= cutoff
            ):
                os.unlink(entry.path)
                removed += 1
        except OSError:
            continue
    return removed


def recover_restore_leftovers(data_dir: Path, min_age_seconds: float = 60.0) -> int:
    """Finish or undo a restore that was interrupted by a crash. Call once at startup.

    Files in a ``.restore-rollback-*`` directory are the originals the restore had moved aside:
    they go back to ``papers/`` (content-addressed, so this is safe even if the restore had
    already committed). Leftover ``restore-pdfs-*`` staging dirs under ``tmp/`` are deleted.
    Only names this code creates are touched, never symlinks. Returns the number of
    originals restored.
    """
    restored = 0
    papers = folder(data_dir)
    try:
        entries = list(os.scandir(papers))
    except OSError:
        entries = []
    for entry in entries:
        try:
            if not (_ROLLBACK_DIR.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False)):
                continue
            for f in os.scandir(entry.path):
                m = re.fullmatch(r"([0-9a-f]{64})\.pdf", f.name)
                if m and f.is_file(follow_symlinks=False):
                    os.replace(f.path, papers / f.name)
                    restored += 1
            shutil.rmtree(entry.path, ignore_errors=True)
        except OSError:
            continue
    cutoff = time.time() - min_age_seconds
    try:
        tmp_entries = list(os.scandir(data_dir / "tmp"))
    except OSError:
        return restored
    for entry in tmp_entries:
        try:
            if (
                _STAGE_DIR.fullmatch(entry.name)
                and entry.is_dir(follow_symlinks=False)
                and entry.stat(follow_symlinks=False).st_mtime <= cutoff
            ):
                shutil.rmtree(entry.path, ignore_errors=True)
        except OSError:
            continue
    return restored
