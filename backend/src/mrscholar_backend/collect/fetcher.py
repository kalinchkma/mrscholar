"""Polite HTTP fetcher: robots.txt, rate limit, retries, conditional GET, size cap, SSRF guard."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from .guard import BlockedUrl, Resolver, resolve_url, system_resolver
from .robots import Robots

log = logging.getLogger("mrscholar.collect")

USER_AGENT = "MrScholar/0.1 (+desktop app)"
DEFAULT_MIN_INTERVAL = 3.0  # seconds between requests to one host
DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_BYTES = 5_000_000
MAX_REDIRECTS = 5
MAX_RETRIES = 3
RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_RETRY_AFTER = 30.0
ALLOWED_TYPES = ("text/html", "application/xhtml", "xml", "text/plain", "application/json")


class FetchError(Exception):
    """A fetch failed. The message is safe to show to the user."""


@dataclass
class FetchResult:
    url: str  # final URL after redirects
    status: int
    content: bytes
    encoding: str | None
    etag: str | None
    last_modified: str | None
    not_modified: bool = False

    def text(self) -> str:
        return self.content.decode(self.encoding or "utf-8", errors="replace")


class Fetcher:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        resolver: Resolver = system_resolver,
        min_interval: float = DEFAULT_MIN_INTERVAL,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_retries: int = MAX_RETRIES,
        backoff: float = 1.0,
        respect_robots: bool = True,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = httpx.Client(
            transport=transport,
            follow_redirects=False,
            trust_env=False,
            timeout=httpx.Timeout(timeout),
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5",
            },
        )
        self._resolver = resolver
        self._min_interval = min_interval
        self._max_bytes = max_bytes
        self._max_retries = max_retries
        self._backoff = backoff
        self._respect_robots = respect_robots
        self._sleep, self._clock = sleep, clock
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, Robots] = {}

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "Fetcher":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ public

    def fetch(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        allow_url: Callable[[str], bool] | None = None,
    ) -> FetchResult:
        """GET ``url``. ``allow_url`` is asked about every redirect target before it is
        followed (SSRF checks run on every hop too); a refused hop raises FetchError."""
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        current = url
        for _hop in range(MAX_REDIRECTS + 1):
            try:
                scheme, host, port, addresses = resolve_url(current, self._resolver)
            except BlockedUrl as exc:
                raise FetchError(f"blocked: {exc}") from None
            self._check_robots(current, scheme, host, port, addresses, allow_url)
            resp = self._request(current, headers, addresses[0])
            if resp.status in (301, 302, 303, 307, 308):
                location = resp.location
                if not location:
                    raise FetchError("redirect without a location")
                current = urljoin(current, location)
                if allow_url is not None and not allow_url(current):
                    raise FetchError("redirect to a disallowed location")
                continue
            return resp.result(current)
        raise FetchError("too many redirects")

    # ------------------------------------------------------------------ robots

    def _check_robots(
        self,
        url: str,
        scheme: str,
        host: str,
        port: int,
        addresses: list[str],
        allow_url: Callable[[str], bool] | None = None,
    ) -> None:
        if not self._respect_robots:
            return
        origin = f"{scheme}://{host}:{port}"
        robots = self._robots.get(origin)
        if robots is None:
            robots = self._load_robots(scheme, host, port, addresses, allow_url)
            self._robots[origin] = robots
        parts = urlsplit(url)
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        if not robots.can_fetch(target):
            raise FetchError("disallowed by robots.txt")

    def _load_robots(
        self,
        scheme: str,
        host: str,
        port: int,
        addresses: list[str],
        allow_url: Callable[[str], bool] | None = None,
    ) -> Robots:
        current = _origin_url(scheme, host, port) + "/robots.txt"
        try:
            for hop in range(MAX_REDIRECTS + 1):
                if hop > 0:  # the first hop reuses the address the caller already checked
                    addresses = resolve_url(current, self._resolver)[3]
                resp = self._request(current, {}, addresses[0], max_bytes=500_000, retries=1)
                if resp.status in (301, 302, 303, 307, 308) and resp.location:
                    current = urljoin(current, resp.location)
                    if allow_url is not None and not allow_url(current):
                        return Robots(None, deny_all=True)
                    continue
                break
            else:
                return Robots(None, deny_all=True)
        except (FetchError, BlockedUrl):
            return Robots(None, deny_all=True)  # RFC 9309: unreachable means do not crawl
        if 200 <= resp.status < 300:
            return Robots(resp.body.decode("utf-8", errors="replace"))
        if 400 <= resp.status < 500:
            return Robots(None, allow_all=True)  # no robots.txt
        return Robots(None, deny_all=True)

    # ------------------------------------------------------------------ transport

    def _wait_turn(self, host: str) -> None:
        last = self._last_request.get(host)
        if last is not None:
            delay = last + self._min_interval - self._clock()
            if delay > 0:
                self._sleep(delay)
        self._last_request[host] = self._clock()

    def _request(
        self,
        url: str,
        headers: dict[str, str],
        address: str,
        *,
        max_bytes: int | None = None,
        retries: int | None = None,
    ) -> "_Response":
        limit = max_bytes or self._max_bytes
        attempts = (self._max_retries if retries is None else retries) + 1
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        try:
            # Connect to the address that passed the SSRF check. The Host header and the TLS
            # server name keep the original host name, so certificates are still verified.
            pinned = httpx.URL(url).copy_with(host=address)
        except (httpx.InvalidURL, ValueError):
            raise FetchError("malformed URL") from None
        send_headers = {**headers, "Host": _host_header(url, host)}
        extensions = {"sni_hostname": host} if parts.scheme.lower() == "https" else {}
        last_error = "request failed"
        for attempt in range(attempts):
            self._wait_turn(host)
            retry_after: float | None = None
            try:
                with self._client.stream(
                    "GET", pinned, headers=send_headers, extensions=extensions
                ) as r:
                    status = r.status_code
                    if status in RETRY_STATUSES and attempt < attempts - 1:
                        last_error = f"http {status}"
                        retry_after = _retry_after(r.headers.get("retry-after"))
                    else:
                        return _Response(status, r, _read_capped(r, limit))
            except httpx.TimeoutException:
                last_error = "timeout"
            except (httpx.TransportError, httpx.DecodingError):
                last_error = "network error"
            except httpx.InvalidURL:
                raise FetchError("malformed URL") from None
            if attempt < attempts - 1:
                self._sleep(retry_after if retry_after is not None else self._backoff * 2**attempt)
        raise FetchError(last_error)


def _origin_url(scheme: str, host: str, port: int) -> str:
    shown = f"[{host}]" if ":" in host else host
    return f"{scheme}://{shown}:{port}"


def _host_header(url: str, host: str) -> str:
    parts = urlsplit(url)
    shown = f"[{host}]" if ":" in host else host
    default = 443 if parts.scheme.lower() == "https" else 80
    try:
        port = parts.port
    except ValueError:
        port = None
    return shown if port in (None, default) else f"{shown}:{port}"


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return min(max(float(value), 0.0), MAX_RETRY_AFTER)
    except ValueError:
        return None


def _read_capped(r: httpx.Response, limit: int) -> bytes:
    declared = r.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise FetchError("response too large")
    chunks: list[bytes] = []
    size = 0
    for chunk in r.iter_bytes():
        size += len(chunk)
        if size > limit:
            raise FetchError("response too large")
        chunks.append(chunk)
    return b"".join(chunks)


class _Response:
    def __init__(self, status: int, r: httpx.Response, body: bytes) -> None:
        self.status = status
        self.body = body
        self.location = r.headers.get("location")
        self.etag = r.headers.get("etag")
        self.last_modified = r.headers.get("last-modified")
        self.content_type = r.headers.get("content-type", "").lower()
        self.encoding = r.charset_encoding

    def result(self, url: str) -> FetchResult:
        if self.status == 304:
            return FetchResult(url, 304, b"", None, self.etag, self.last_modified, True)
        if not 200 <= self.status < 300:
            raise FetchError(f"http {self.status}")
        if self.content_type and not any(t in self.content_type for t in ALLOWED_TYPES):
            raise FetchError("unsupported content type")
        return FetchResult(
            url, self.status, self.body, self.encoding, self.etag, self.last_modified
        )
