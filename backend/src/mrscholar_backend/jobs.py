"""In-process registry of background jobs, so any page can show what is running.

Every long, user-triggered action registers a job here. The registry is thread-safe, bounded
(only the last ``MAX_FINISHED`` finished jobs are kept) and in memory only: it is empty after a
restart. Jobs never carry tracebacks: ``error`` is a short, redacted message.

Two ways to register work:

* ``start_job`` runs a function in a daemon thread (sync, or async via ``asyncio.run``).
* ``create_job`` + ``JobHandle.finish`` / ``JobHandle.fail`` track work that something else
  already runs (a FastAPI background task, the scheduler, the bootstrap thread).

Duplicates: ``start_job(..., dedupe=True)`` returns the job that is already queued or running
for the same ``kind`` and ``target`` instead of starting a second one. API callers answer
202 with that existing job.
"""

import asyncio
import inspect
import logging
import re
import threading
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

log = logging.getLogger("mrscholar.jobs")

MAX_FINISHED = 50
MAX_ACTIVE = 100
MAX_ERROR = 300
MAX_MESSAGE = 200
MAX_RESULT_KEYS = 30
MAX_RESULT_LIST = 50
MAX_RESULT_STR = 200
ACTIVE = ("queued", "running")
JOB_ID_RE = re.compile(r"[0-9a-f]{32}")
_SECRET_RE = re.compile(
    r"(?i)([?&;\s]\w*(?:key|token|secret|auth|password|mailto)\w*=)[^&\s;]+|(bearer\s+)\S+"
)
_ANY: Any = object()

_lock = threading.RLock()
_jobs: "OrderedDict[str, _Job]" = OrderedDict()


class JobError(Exception):
    """Raise inside a job function for a failure whose message is safe to show."""


class TooManyJobsError(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(UTC).replace(tzinfo=None).isoformat() + "Z"


def safe_text(value: object, limit: int) -> str:
    text = " ".join(str(value).replace("\x00", " ").split())
    text = _SECRET_RE.sub(lambda m: f"{m.group(1) or m.group(2)}***", text)
    return text[:limit]


def _clean_scalar(v: Any) -> Any:
    if v is None or isinstance(v, bool | int | float):
        return v
    return safe_text(v, MAX_RESULT_STR)


def clean_result(result: Any) -> dict[str, Any] | None:
    """A small JSON-safe dict: scalars and short lists of scalars only."""
    if not isinstance(result, dict):
        return None
    out: dict[str, Any] = {}
    for k, v in list(result.items())[:MAX_RESULT_KEYS]:
        key = safe_text(k, 50)
        if isinstance(v, list | tuple):
            out[key] = [_clean_scalar(x) for x in list(v)[:MAX_RESULT_LIST]]
        else:
            out[key] = _clean_scalar(v)
    return out


class _Job:
    def __init__(self, kind: str, label: str, target: str | None) -> None:
        self.id = uuid.uuid4().hex
        self.kind = safe_text(kind, 50)
        self.label = safe_text(label, 200)
        self.target = safe_text(target, 100) if target is not None else None
        self.status = "queued"
        self.started_at = _now()
        self.finished_at: str | None = None
        self.progress: dict[str, Any] = {"done": None, "total": None, "message": None}
        self.result: dict[str, Any] | None = None
        self.error: str | None = None
        self.finished = threading.Event()

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "label": self.label,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "progress": dict(self.progress),
            "result": dict(self.result) if self.result is not None else None,
            "error": self.error,
            "target": self.target,
        }


class JobHandle:
    """What a job function gets: report progress, set the result, finish or fail."""

    def __init__(self, job: _Job) -> None:
        self._job = job

    @property
    def id(self) -> str:
        return self._job.id

    def progress(
        self, done: int | None = None, total: int | None = None, message: str | None = None
    ) -> None:
        with _lock:
            if self._job.status not in ACTIVE:
                return
            p = self._job.progress
            if done is not None:
                p["done"] = max(0, int(done))
            if total is not None:
                p["total"] = max(0, int(total))
            if message is not None:
                p["message"] = safe_text(message, MAX_MESSAGE)

    def set_result(self, result: dict[str, Any] | None) -> None:
        with _lock:
            if self._job.status in ACTIVE:
                self._job.result = clean_result(result)

    def running(self) -> None:
        with _lock:
            if self._job.status == "queued":
                self._job.status = "running"

    def finish(self, result: dict[str, Any] | None = None) -> None:
        self._end("done", result, None)

    def fail(self, error: object) -> None:
        self._end("failed", None, safe_text(error, MAX_ERROR) or "failed")

    def _end(self, status: str, result: dict[str, Any] | None, error: str | None) -> None:
        with _lock:
            job = self._job
            if job.status not in ACTIVE:
                return  # idempotent
            job.status = status
            job.finished_at = _now()
            if result is not None:
                job.result = clean_result(result)
            job.error = error
            if status == "done" and job.progress["total"] is not None:
                job.progress["done"] = job.progress["total"]
            job.finished.set()
            _prune()


def _prune() -> None:
    """Drop finished jobs beyond the newest ``MAX_FINISHED``. Caller holds the lock."""
    finished = [jid for jid, j in _jobs.items() if j.status not in ACTIVE]
    for jid in finished[: max(0, len(finished) - MAX_FINISHED)]:
        del _jobs[jid]


def _find_active(kind: str, target: Any) -> _Job | None:
    for j in _jobs.values():
        if j.status in ACTIVE and j.kind == kind and (target is _ANY or j.target == target):
            return j
    return None


def create_job(
    kind: str, label: str, *, target: str | None = None, running: bool = True
) -> JobHandle:
    """Register a job for work that something else runs. Call ``finish`` or ``fail`` on it."""
    with _lock:
        active = sum(1 for j in _jobs.values() if j.status in ACTIVE)
        if active >= MAX_ACTIVE:
            raise TooManyJobsError("too many background jobs")
        job = _Job(kind, label, target)
        if running:
            job.status = "running"
        _jobs[job.id] = job
        return JobHandle(job)


def find_active(kind: str, target: Any = _ANY) -> dict[str, Any] | None:
    """The queued or running job of ``kind`` (any target unless one is given)."""
    with _lock:
        j = _find_active(kind, target)
        return j.snapshot() if j else None


def start_job(
    kind: str,
    label: str,
    fn: Callable[[JobHandle], Any],
    *,
    target: str | None = None,
    dedupe: bool = True,
) -> dict[str, Any]:
    """Run ``fn(handle)`` in a daemon thread and return the job snapshot.

    ``fn`` may be sync or async. A dict it returns becomes the job result. Raising ``JobError``
    fails the job with that message; any other exception fails it with a generic message.
    With ``dedupe`` an already queued/running job of the same kind and target is returned and
    ``fn`` is not run.
    """
    with _lock:
        if dedupe:
            existing = _find_active(kind, target)
            if existing is not None:
                return existing.snapshot()
        handle = create_job(kind, label, target=target, running=False)
        snap = _jobs[handle.id].snapshot()
    try:
        threading.Thread(
            target=_run, args=(handle, fn), name=f"mrscholar-job-{kind}", daemon=True
        ).start()
    except Exception:
        # Re-raise so callers release the locks or claims they took for this job.
        handle.fail("could not start the job")
        raise
    return snap


async def _await(aw: Awaitable[Any]) -> Any:
    return await aw


def _run(handle: JobHandle, fn: Callable[[JobHandle], Any]) -> None:
    handle.running()
    try:
        out = fn(handle)
        if inspect.isawaitable(out):
            out = asyncio.run(_await(out))
        handle.finish(out if isinstance(out, dict) else None)
    except JobError as exc:
        handle.fail(exc)
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt | SystemExit):
            raise
        log.error("job %s (%s) failed: %s", handle.id, handle._job.kind, type(exc).__name__)
        handle.fail(f"unexpected error ({type(exc).__name__})")


def list_jobs(active: bool | None = None, limit: int = 100) -> list[dict[str, Any]]:
    """Newest first. ``active=True`` only queued/running, ``False`` only finished."""
    with _lock:
        rows = [
            j.snapshot()
            for j in reversed(_jobs.values())
            if active is None or (j.status in ACTIVE) == active
        ]
    return rows[:limit]


def get_job(job_id: str) -> dict[str, Any] | None:
    if not JOB_ID_RE.fullmatch(job_id):
        return None
    with _lock:
        j = _jobs.get(job_id)
        return j.snapshot() if j else None


def wait(job_id: str, timeout: float = 10.0) -> dict[str, Any] | None:
    """Block until the job ends (for tests and shutdown). Returns the final snapshot."""
    with _lock:
        j = _jobs.get(job_id)
    if j is None:
        return None
    j.finished.wait(timeout)
    return j.snapshot()


def reset() -> None:
    """Forget every job (tests)."""
    with _lock:
        _jobs.clear()
