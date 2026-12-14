"""Safe sitemap reading. Sitemaps are untrusted: no DTD or entities, size caps, gzip-bomb caps."""

import zlib
from urllib.parse import urldefrag, urlsplit
from xml.parsers import expat

MAX_SITEMAP_BYTES = 5_000_000  # decoded size of one sitemap document
MAX_URLS = 5000  # per university
MAX_URL_LENGTH = 1000


class SitemapError(Exception):
    """The document is unsafe or unreadable."""


def decode_body(content: bytes) -> bytes:
    """Return the XML bytes, inflating gzip with a hard output cap."""
    if content[:2] == b"\x1f\x8b":
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        try:
            out = d.decompress(content, MAX_SITEMAP_BYTES + 1)
        except zlib.error:
            raise SitemapError("bad gzip data") from None
        if len(out) > MAX_SITEMAP_BYTES or d.unconsumed_tail:
            raise SitemapError("sitemap too large after decompression")
        return out
    if len(content) > MAX_SITEMAP_BYTES:
        raise SitemapError("sitemap too large")
    return content


def parse_sitemap(content: bytes) -> tuple[str, list[str]]:
    """Return ("index" | "urlset", locs). Raises SitemapError on DOCTYPE, entities or bad XML.

    Uses expat directly with handlers that refuse any DTD, entity or external reference, and
    stops reading once MAX_URLS locations are found.
    """
    data = decode_body(content)
    locs: list[str] = []
    state = {"root": "", "in_loc": False, "buf": []}

    def refuse(*_args: object) -> None:
        raise SitemapError("DTD and entity declarations are not allowed")

    def local(name: str) -> str:
        return name.rsplit(" ", 1)[-1].lower()

    def start(name: str, _attrs: object) -> None:
        tag = local(name)
        if not state["root"]:
            state["root"] = tag
            if tag not in ("sitemapindex", "urlset"):
                raise SitemapError("not a sitemap")
        if tag == "loc":
            state["in_loc"], state["buf"] = True, []

    def end(name: str) -> None:
        if local(name) == "loc" and state["in_loc"]:
            state["in_loc"] = False
            loc = "".join(state["buf"]).strip()
            if loc and len(loc) <= MAX_URL_LENGTH:
                locs.append(loc)
            if len(locs) >= MAX_URLS:
                raise _Enough

    def chars(text: str) -> None:
        if state["in_loc"] and sum(len(x) for x in state["buf"]) <= MAX_URL_LENGTH:
            state["buf"].append(text)

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    parser.SkippedEntityHandler = refuse
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    try:
        parser.Parse(data, True)
    except _Enough:
        pass
    except expat.ExpatError:
        raise SitemapError("malformed XML") from None
    if not state["root"]:
        raise SitemapError("not a sitemap")
    return ("index" if state["root"] == "sitemapindex" else "urlset"), locs


class _Enough(Exception):
    """Raised internally to stop parsing at the URL cap."""


def sitemaps_from_robots(text: str) -> list[str]:
    found: list[str] = []
    for raw in text.splitlines()[:5000]:
        name, _, value = raw.split("#", 1)[0].partition(":")
        if name.strip().lower() == "sitemap" and value.strip():
            found.append(value.strip())
        if len(found) >= 10:
            break
    return found


def clean_url(url: str) -> str | None:
    """Drop the fragment; None unless it is a plain http(s) URL without credentials."""
    try:
        url, _ = urldefrag(url.strip())
        parts = urlsplit(url)
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            return None
        if parts.username is not None or parts.password is not None:
            return None
        _ = parts.port  # raises ValueError on a bad port
    except ValueError:
        return None
    if any(ord(c) < 33 for c in url):
        return None
    return url
