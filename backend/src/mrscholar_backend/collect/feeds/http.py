"""HTTP for the connectors: the collector's Fetcher (SSRF guard, robots, rate limit, size cap)
plus JSON POST for the API connectors.

Rules: https only; every request resolves and checks the host through ``guard`` and connects to
the checked address; redirects are never followed on POST; timeouts and a body size cap always
apply. Secrets travel only in request headers and never appear in an exception message or a log
line: failures are reported with fixed texts.
"""

import json as _json
from typing import Any
from urllib.parse import urlsplit

import httpx

from ..fetcher import (
    RETRY_STATUSES,
    Fetcher,
    FetchError,
    FetchResult,
    _host_header,
    _read_capped,
    _retry_after,
)
from ..guard import BlockedUrl, resolve_url

API_MAX_BYTES = 4_000_000
API_MIN_INTERVAL = 1.0
JSON_TYPES = ("application/json", "+json")


class FeedHttp(Fetcher):
    def get_page(self, url: str) -> FetchResult:
        """GET with robots.txt, rate limit and size cap. https only."""
        _require_https(url)
        return self.fetch(url)

    def post_json(
        self,
        url: str,
        *,
        json: Any = None,
        files: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
        max_bytes: int = API_MAX_BYTES,
    ) -> bytes:
        """POST and return the body of a 2xx JSON answer. ``files`` are multipart text parts
        sent as application/json (the EU search API takes its filter that way).

        robots.txt is deliberately not consulted here: this calls a documented API endpoint
        (a machine interface with its own terms and keys), not a crawled web page. The SSRF
        guard, https-only rule, timeout and size cap still apply."""
        _require_https(url)
        try:
            _scheme, host, _port, addresses = resolve_url(url, self._resolver)
        except BlockedUrl as exc:
            raise FetchError(f"blocked: {exc}") from None
        try:
            pinned = httpx.URL(url).copy_with(host=addresses[0])
        except (httpx.InvalidURL, ValueError):
            raise FetchError("malformed URL") from None
        send = {"Accept": "application/json", **(headers or {}), "Host": _host_header(url, host)}
        kwargs: dict[str, Any] = {}
        if files is not None:
            kwargs["files"] = {k: (None, v, "application/json") for k, v in files.items()}
        elif json is not None:
            kwargs["content"] = _json.dumps(json).encode()
            send["Content-Type"] = "application/json"
        attempts = self._max_retries + 1
        last_error = "request failed"
        for attempt in range(attempts):
            self._wait_turn(host)
            retry_after: float | None = None
            try:
                with self._client.stream(
                    "POST", pinned, headers=send, extensions={"sni_hostname": host}, **kwargs
                ) as r:
                    status = r.status_code
                    if status in RETRY_STATUSES and attempt < attempts - 1:
                        last_error = f"http {status}"
                        retry_after = _retry_after(r.headers.get("retry-after"))
                    else:
                        body = _read_capped(r, max_bytes)
                        if not 200 <= status < 300:
                            raise FetchError(f"http {status}")
                        ctype = r.headers.get("content-type", "").lower()
                        if ctype and not any(t in ctype for t in JSON_TYPES):
                            raise FetchError("unsupported content type")
                        return body
            except httpx.TimeoutException:
                last_error = "timeout"
            except (httpx.TransportError, httpx.DecodingError, httpx.InvalidURL):
                last_error = "network error"
            if attempt < attempts - 1:
                self._sleep(retry_after if retry_after is not None else self._backoff * 2**attempt)
        raise FetchError(last_error)


def _require_https(url: str) -> None:
    if urlsplit(url).scheme.lower() != "https":
        raise FetchError("only https is allowed")
