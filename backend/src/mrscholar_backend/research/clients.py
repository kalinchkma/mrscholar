"""HTTP clients for arXiv, Semantic Scholar and CORE.

Same rules as the OpenAlex client: one fixed host per client (allow-list), no redirects, no
proxy or environment settings, polite rate limit shared by every client of one host, retries
with ``Retry-After`` on 429, response size cap and an on-disk cache.

The CORE key is read from the environment once and removed from it. It is sent only to CORE, in
an ``Authorization`` header: never in a URL, a cache file name or an error message.
"""

import hashlib
import json
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

USER_AGENT = "MrScholar/0.1 (+desktop app)"
DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_BYTES = 5_000_000
CACHE_TTL = 6 * 3600
MAX_RETRIES = 2
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER = 15.0
_PATH = re.compile(r"[a-z0-9][a-z0-9/_-]{0,60}")
CORE_KEY_ENV = "MRSCHOLAR_CORE_API_KEY"
_CORE_KEY = re.compile(r"[A-Za-z0-9_\-]{8,256}")
_core_key = ""  # taken from the environment at first construction (the env var is then removed)


def _take_core_key() -> str:
    global _core_key
    env = os.environ.pop(CORE_KEY_ENV, None)
    if env is not None:
        _core_key = env.strip()
    return _core_key


class SourceError(Exception):
    """A source call failed. The message is safe to show to the user."""


class SourceUnavailable(SourceError):
    """The source cannot be used in this setup (for example CORE without a key)."""


class RateLimiter:
    """Minimum gap between calls per host, shared by every client instance that uses it."""

    def __init__(self) -> None:
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(
        self,
        host: str,
        interval: float,
        sleep: Callable[[float], None],
        clock: Callable[[], float],
    ) -> None:
        with self._lock:
            last = self._last.get(host)
            delay = (last + interval - clock()) if last is not None else 0.0
            if delay > 0:
                sleep(delay)
            self._last[host] = clock()


SHARED_LIMITER = RateLimiter()


class SourceClient:
    NAME = ""
    BASE_URL = ""
    ACCEPT = "application/json"
    MIN_INTERVAL = 1.0
    PATH_RE = _PATH

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        base_url: str | None = None,
        cache_dir: Path | None = None,
        cache_ttl: float = CACHE_TTL,
        min_interval: float | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = DEFAULT_MAX_BYTES,
        backoff: float = 1.0,
        limiter: RateLimiter = SHARED_LIMITER,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        base = base_url or self.BASE_URL
        if base != self.BASE_URL:
            raise ValueError("host is not on the allow-list")
        self._client = httpx.Client(
            transport=transport,
            base_url=base,
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(timeout),
            headers={"User-Agent": USER_AGENT, "Accept": self.ACCEPT},
        )
        self._cache_dir = cache_dir
        self._ttl = cache_ttl
        self._min_interval = self.MIN_INTERVAL if min_interval is None else min_interval
        self._max_bytes = max_bytes
        self._backoff = backoff
        self._limiter = limiter
        self._sleep, self._clock, self._wall = sleep, clock, wall

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SourceClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _auth_headers(self) -> dict[str, str]:
        return {}

    # ------------------------------------------------------------------ cache

    def _cache_file(self, path: str, params: dict[str, str]) -> Path | None:
        if self._cache_dir is None:
            return None
        # Only the path and the query go into the name; credentials never do.
        key = json.dumps([self.NAME, path, sorted(params.items())], separators=(",", ":"))
        return self._cache_dir / (hashlib.sha256(key.encode()).hexdigest() + ".bin")

    def _cache_read(self, file: Path | None) -> bytes | None:
        if file is None:
            return None
        try:
            if self._wall() - file.stat().st_mtime > self._ttl:
                return None
            return file.read_bytes()
        except OSError:
            return None

    def _cache_write(self, file: Path | None, body: bytes) -> None:
        if file is None:
            return
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(body)
        except OSError:
            pass  # a cache that cannot be written is not an error

    # ------------------------------------------------------------------ requests

    def get_bytes(self, path: str, params: dict[str, str]) -> bytes:
        if not self.PATH_RE.fullmatch(path):
            raise SourceError(f"bad {self.NAME} path")
        file = self._cache_file(path, params)
        cached = self._cache_read(file)
        if cached is not None:
            return cached
        last_error = "request failed"
        for attempt in range(MAX_RETRIES + 1):
            self._limiter.wait(self.NAME, self._min_interval, self._sleep, self._clock)
            retry_after: float | None = None
            try:
                with self._client.stream(
                    "GET", "/" + path, params=params, headers=self._auth_headers()
                ) as r:
                    if r.status_code in RETRY_STATUSES and attempt < MAX_RETRIES:
                        last_error = f"http {r.status_code}"
                        retry_after = _retry_after(r.headers.get("retry-after"))
                    elif r.status_code == 429:
                        raise SourceError(f"{self.NAME} is rate limiting requests, try later")
                    elif r.status_code != 200:
                        raise SourceError(f"{self.NAME} answered http {r.status_code}")
                    else:
                        body = _read_capped(r, self._max_bytes, self.NAME)
                        self._cache_write(file, body)
                        return body
            except httpx.TimeoutException:
                last_error = "timeout"
            except httpx.TransportError:
                last_error = "network error"
            if attempt < MAX_RETRIES:
                self._sleep(retry_after if retry_after is not None else self._backoff * 2**attempt)
        raise SourceError(f"{self.NAME} request failed ({last_error})")

    def get_json(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        body = self.get_bytes(path, params)
        try:
            data = json.loads(body)
        except ValueError:
            raise SourceError(f"{self.NAME} returned invalid JSON") from None
        if not isinstance(data, dict):
            raise SourceError(f"{self.NAME} returned an unexpected document")
        return data


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return min(max(float(value), 0.0), MAX_RETRY_AFTER)
    except ValueError:
        return None


def _read_capped(r: httpx.Response, limit: int, name: str) -> bytes:
    declared = r.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise SourceError(f"{name} response too large")
    chunks: list[bytes] = []
    size = 0
    for chunk in r.iter_bytes():
        size += len(chunk)
        if size > limit:
            raise SourceError(f"{name} response too large")
        chunks.append(chunk)
    return b"".join(chunks)


class ArxivClient(SourceClient):
    NAME = "arXiv"
    BASE_URL = "https://export.arxiv.org"
    ACCEPT = "application/atom+xml"
    MIN_INTERVAL = 3.0  # arXiv API terms: one request every three seconds

    def query(self, params: dict[str, str]) -> bytes:
        return self.get_bytes("api/query", params)


class SemanticScholarClient(SourceClient):
    NAME = "Semantic Scholar"
    BASE_URL = "https://api.semanticscholar.org"
    MIN_INTERVAL = 1.1  # the keyless pool is shared and small

    def search(self, params: dict[str, str]) -> dict[str, Any]:
        return self.get_json("graph/v1/paper/search", params)


class CoreClient(SourceClient):
    NAME = "CORE"
    BASE_URL = "https://api.core.ac.uk"
    MIN_INTERVAL = 1.0

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        raw = _take_core_key()
        self._api_key = raw if _CORE_KEY.fullmatch(raw) else None

    @property
    def available(self) -> bool:
        return self._api_key is not None

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

    def get_bytes(self, path: str, params: dict[str, str]) -> bytes:
        if not self._api_key:
            raise SourceUnavailable("CORE needs an API key (not configured)")
        return super().get_bytes(path, params)

    def search(self, params: dict[str, str]) -> dict[str, Any]:
        return self.get_json("v3/search/works", params)


_ORCID_PATH = re.compile(
    r"v3\.0/[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X]/(person|researcher-urls|keywords|email)"
)


class OrcidClient(SourceClient):
    """ORCID public API: public record sections only (no key, no login)."""

    NAME = "ORCID"
    BASE_URL = "https://pub.orcid.org"
    MIN_INTERVAL = 0.5
    PATH_RE = _ORCID_PATH

    def person(self, orcid: str) -> dict[str, Any]:
        """``/v3.0/{orcid}/person``: public researcher-urls, emails and keywords."""
        return self.get_json(f"v3.0/{orcid}/person", {})
