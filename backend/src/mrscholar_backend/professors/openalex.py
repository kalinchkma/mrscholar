"""Small OpenAlex client: polite rate limit, retries, size cap, on-disk cache.

OpenAlex data is queried at runtime and cached, never bundled. A ``mailto`` is sent only when
the user set one in settings; it is never logged and no address is hard-coded.
"""

import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

BASE_URL = "https://api.openalex.org"
CROSSREF_URL = "https://api.crossref.org"
ALLOWED_BASES = frozenset({BASE_URL, CROSSREF_URL})  # fixed hosts; never a user-supplied URL
USER_AGENT = "MrScholar/0.1 (+desktop app)"
DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_BYTES = 5_000_000
DEFAULT_MIN_INTERVAL = 0.2
CACHE_TTL = 24 * 3600
MAX_RETRIES = 2
RETRY_STATUSES = {429, 500, 502, 503, 504}
_MAILTO = re.compile(r"[^@\s]{1,64}@[^@\s]{1,255}")
API_KEY_ENV = "MRSCHOLAR_OPENALEX_API_KEY"
_API_KEY = re.compile(r"[A-Za-z0-9_\-]{8,256}")
_stored_key = (
    ""  # key taken from the environment at first construction (the env var is then removed)
)
_PATH = re.compile(r"[a-z]{3,20}")
AUTHOR_SELECT = (
    "id,display_name,orcid,works_count,cited_by_count,summary_stats,topics,last_known_institutions"
)
_INSTITUTION = re.compile(r"I\d{1,15}")
AUTHOR_SORTS = {"citations": "cited_by_count:desc", "works": "works_count:desc"}


def _take_env_key() -> str:
    global _stored_key
    env = os.environ.pop(API_KEY_ENV, None)
    if env is not None:
        _stored_key = env.strip()
    return _stored_key


class OpenAlexError(Exception):
    """An OpenAlex call failed. The message is safe to show to the user."""


class OpenAlexClient:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        base_url: str = BASE_URL,
        mailto: str | None = None,
        cache_dir: Path | None = None,
        cache_ttl: float = CACHE_TTL,
        min_interval: float = DEFAULT_MIN_INTERVAL,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = DEFAULT_MAX_BYTES,
        backoff: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ) -> None:
        if base_url not in ALLOWED_BASES:
            raise ValueError("host is not on the allow-list")
        self._client = httpx.Client(
            transport=transport,
            base_url=base_url,
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(timeout),
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        self._mailto = mailto.strip() if mailto and _MAILTO.fullmatch(mailto.strip()) else None
        # Taken from the environment once and removed from it, so child processes do not inherit it.
        # It goes into OpenAlex request URLs only; HTTP loggers are kept quiet and log output is
        # redacted in __main__, and it is never cached or put in an exception.
        raw_key = _take_env_key()
        self._api_key = raw_key if base_url == BASE_URL and _API_KEY.fullmatch(raw_key) else None
        self._cache_dir = cache_dir
        self._ttl = cache_ttl
        self._min_interval = min_interval
        self._max_bytes = max_bytes
        self._backoff = backoff
        self._sleep, self._clock, self._wall = sleep, clock, wall
        self._last: float | None = None

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "OpenAlexClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ cache

    def _cache_file(self, path: str, params: dict[str, str]) -> Path | None:
        if self._cache_dir is None:
            return None
        key = json.dumps([path, sorted(params.items())], separators=(",", ":"))
        return self._cache_dir / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def _cache_read(self, file: Path | None) -> dict[str, Any] | None:
        if file is None:
            return None
        try:
            if self._wall() - file.stat().st_mtime > self._ttl:
                return None
            data = json.loads(file.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _cache_write(self, file: Path | None, data: dict[str, Any]) -> None:
        if file is None:
            return
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(data), "utf-8")
        except OSError:
            pass  # a cache that cannot be written is not an error

    # ------------------------------------------------------------------ requests

    def get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        """GET ``/{path}`` and return the decoded JSON object."""
        if not _PATH.fullmatch(path):
            raise OpenAlexError("bad OpenAlex path")
        file = self._cache_file(path, params)
        cached = self._cache_read(file)
        if cached is not None:
            return cached
        sent = dict(params)
        if self._mailto:
            sent["mailto"] = self._mailto
        if self._api_key:
            sent["api_key"] = self._api_key
        last_error = "request failed"
        for attempt in range(MAX_RETRIES + 1):
            self._wait_turn()
            retry = False
            try:
                with self._client.stream("GET", "/" + path, params=sent) as r:
                    if r.status_code in RETRY_STATUSES and attempt < MAX_RETRIES:
                        last_error, retry = f"http {r.status_code}", True
                    elif r.status_code != 200:
                        raise OpenAlexError(f"OpenAlex answered http {r.status_code}")
                    else:
                        body = _read_capped(r, self._max_bytes)
                        data = _decode(body)
                        self._cache_write(file, data)
                        return data
            except httpx.TimeoutException:
                last_error, retry = "timeout", True
            except httpx.TransportError:
                last_error, retry = "network error", True
            if not retry:
                break
            if attempt < MAX_RETRIES:
                self._sleep(self._backoff * 2**attempt)
        raise OpenAlexError(f"OpenAlex request failed ({last_error})")

    def _wait_turn(self) -> None:
        if self._last is not None:
            delay = self._last + self._min_interval - self._clock()
            if delay > 0:
                self._sleep(delay)
        self._last = self._clock()

    # ------------------------------------------------------------------ queries

    def topic_ids(self, query: str, limit: int = 3) -> list[str]:
        data = self.get("topics", {"search": query, "per_page": str(limit), "select": "id"})
        return [short_id(r.get("id")) for r in _results(data) if short_id(r.get("id"))]

    def authors(self, ror: str, topic_ids: list[str], per_page: int) -> list[dict[str, Any]]:
        filt = f"last_known_institutions.ror:{ror},works_count:>9"
        if topic_ids:
            filt += ",topics.id:" + "|".join(topic_ids)
        data = self.get(
            "authors",
            {
                "filter": filt,
                "sort": "cited_by_count:desc",
                "per_page": str(per_page),
                "select": AUTHOR_SELECT,
            },
        )
        return _results(data)

    def find_institution(self, name: str, country_code: str | None = None) -> dict[str, Any] | None:
        """Best OpenAlex institution for a name (the first hit in the country, if one is given)."""
        params = {
            "search": name[:200],
            "per_page": "5",
            "select": "id,display_name,ror,country_code",
        }
        for row in _results(self.get("institutions", params)):
            if short_id(row.get("id")) is None:
                continue
            if country_code and row.get("country_code") not in (None, country_code):
                continue
            return row
        return None

    def institution_authors(
        self,
        institution: str,
        *,
        page: int,
        per_page: int,
        sort: str = "citations",
        topic_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """One page of authors whose last known institution is ``institution`` (a ROR url or an
        OpenAlex institution id), most cited (or most prolific) first."""
        if short_id(institution) is not None and _INSTITUTION.fullmatch(
            short_id(institution) or ""
        ):
            filt = f"last_known_institutions.id:{short_id(institution)}"
        else:
            filt = f"last_known_institutions.ror:{institution}"
        filt += ",works_count:>9"
        if topic_ids:
            filt += ",topics.id:" + "|".join(topic_ids)
        data = self.get(
            "authors",
            {
                "filter": filt,
                "sort": AUTHOR_SORTS.get(sort, AUTHOR_SORTS["citations"]),
                "per_page": str(max(1, min(per_page, 200))),
                "page": str(max(1, min(page, 50))),
                "select": AUTHOR_SELECT,
            },
        )
        return _results(data)

    def author(self, author_id: str) -> dict[str, Any] | None:
        """One author by OpenAlex id (``A123``), or None when OpenAlex has no such author."""
        if short_id(author_id) is None:
            raise OpenAlexError("bad OpenAlex author id")
        data = self.get(
            "authors",
            {"filter": f"openalex:{short_id(author_id)}", "per_page": "1", "select": AUTHOR_SELECT},
        )
        rows = _results(data)
        return rows[0] if rows else None

    def recent_works(self, author_id: str, limit: int = 10) -> list[dict[str, Any]]:
        """The author's newest works."""
        if short_id(author_id) is None:
            raise OpenAlexError("bad OpenAlex author id")
        data = self.get(
            "works",
            {
                "filter": f"author.id:{short_id(author_id)}",
                "sort": "publication_date:desc",
                "per_page": str(max(1, min(limit, 25))),
                "select": "id,doi,title,publication_year,primary_location,open_access",
            },
        )
        return _results(data)

    def works_of(self, author_ids: list[str], from_year: int) -> list[dict[str, Any]]:
        ids = "|".join(author_ids)
        data = self.get(
            "works",
            {
                "filter": f"author.id:{ids},from_publication_date:{from_year}-01-01",
                "sort": "publication_date:desc",
                "per_page": "200",
                "select": "id,doi,title,publication_year,cited_by_count,authorships,"
                "primary_location,open_access",
            },
        )
        return _results(data)


def _read_capped(r: httpx.Response, limit: int) -> bytes:
    declared = r.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise OpenAlexError("OpenAlex response too large")
    chunks: list[bytes] = []
    size = 0
    for chunk in r.iter_bytes():
        size += len(chunk)
        if size > limit:
            raise OpenAlexError("OpenAlex response too large")
        chunks.append(chunk)
    return b"".join(chunks)


def _decode(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except ValueError:
        raise OpenAlexError("OpenAlex returned invalid JSON") from None
    if not isinstance(data, dict):
        raise OpenAlexError("OpenAlex returned an unexpected document")
    return data


def _results(data: dict[str, Any]) -> list[dict[str, Any]]:
    res = data.get("results")
    if not isinstance(res, list):
        raise OpenAlexError("OpenAlex returned an unexpected document")
    return [r for r in res if isinstance(r, dict)]


def short_id(value: Any) -> str | None:
    """``https://openalex.org/A123`` -> ``A123``; anything else -> None."""
    if not isinstance(value, str):
        return None
    tail = value.rstrip("/").rsplit("/", 1)[-1]
    return tail if re.fullmatch(r"[A-Z]\d{1,15}", tail) else None
