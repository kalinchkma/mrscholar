"""Download an open-access PDF whose URL came from API data (OpenAlex, arXiv, CORE).

The URL is untrusted. It must be https, pass the collector's SSRF guard (public addresses only,
resolved once and pinned for the connection), is never redirected, and the body is capped,
type-checked and must start with ``%PDF-``.
"""

import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from ..collect.guard import BlockedUrl, Resolver, resolve_url, system_resolver
from .pdfstore import PdfRejected, PdfSink

USER_AGENT = "MrScholar/0.1 (+desktop app)"
TIMEOUT = 30.0
MAX_SECONDS = 180.0
MAX_ADDRESSES = 4
OK_TYPES = ("application/pdf", "application/x-pdf", "application/octet-stream")


class DownloadError(Exception):
    """The download failed. The message is safe to show to the user."""


def download_pdf(
    url: str,
    sink: PdfSink,
    *,
    transport: httpx.BaseTransport | None = None,
    resolver: Resolver = system_resolver,
    max_seconds: float = MAX_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Stream ``url`` into ``sink``. Raises DownloadError or PdfRejected; caller aborts the sink."""
    if not isinstance(url, str) or not url.startswith("https://"):
        raise DownloadError("only https download links are allowed")
    try:
        scheme, host, _port, addresses = resolve_url(url, resolver)
    except BlockedUrl as exc:
        raise DownloadError(f"blocked: {exc}") from None
    if scheme != "https":
        raise DownloadError("only https download links are allowed")
    parts = urlsplit(url)
    shown = f"[{host}]" if ":" in host else host
    host_header = shown if parts.port in (None, 443) else f"{shown}:{parts.port}"
    started = clock()
    # Every address in ``addresses`` passed the public-address check above; when one does not
    # accept the connection the next is tried. Nothing is written to the sink before a connect.
    for index, address in enumerate(addresses[:MAX_ADDRESSES]):
        try:
            # Connect to the address that passed the check; the Host header and TLS server name
            # keep the real host name so the certificate is still verified.
            pinned = httpx.URL(url).copy_with(host=address)
        except (httpx.InvalidURL, ValueError):
            raise DownloadError("malformed URL") from None
        try:
            _stream(pinned, host, host_header, sink, transport, max_seconds, clock, started)
            return
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            if index + 1 < min(len(addresses), MAX_ADDRESSES):
                continue
            if isinstance(exc, httpx.ConnectTimeout):
                raise DownloadError("the download timed out") from None
            raise DownloadError("could not connect to the server") from None
        except httpx.TimeoutException:
            raise DownloadError("the download timed out") from None
        except (httpx.TransportError, httpx.DecodingError):
            raise DownloadError("the download failed (network error)") from None
        except httpx.InvalidURL:
            raise DownloadError("malformed URL") from None


def _stream(
    pinned: httpx.URL,
    host: str,
    host_header: str,
    sink: PdfSink,
    transport: httpx.BaseTransport | None,
    max_seconds: float,
    clock: Callable[[], float],
    started: float,
) -> None:
    with httpx.Client(
        transport=transport,
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(TIMEOUT),
        headers={"User-Agent": USER_AGENT, "Accept": "application/pdf"},
    ) as client:
        with client.stream(
            "GET", pinned, headers={"Host": host_header}, extensions={"sni_hostname": host}
        ) as r:
            if 300 <= r.status_code < 400:
                raise DownloadError("the link redirects; redirects are not followed")
            if r.status_code != 200:
                raise DownloadError(f"the server answered http {r.status_code}")
            ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if ctype not in OK_TYPES:
                raise DownloadError("the link does not serve a PDF")
            declared = r.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > sink.max_bytes:
                raise PdfRejected("the PDF is too large", 413)
            for chunk in r.iter_bytes():
                sink.write(chunk)
                if clock() - started > max_seconds:
                    raise DownloadError("the download took too long")
