"""Scholars4Dev scholarship listing: public RSS feed, title + link + date only.

robots.txt (scholars4dev.com, checked 2026-12-14) disallows only /wp-admin/; the feed at
``/feed/`` is the site's own advertised RSS. Only the title, the article link and the publish
date are kept; the feed's excerpt and the article pages are never stored or fetched. Every
record names the site as its source. The XML is parsed by feedparser (the collector's feed
parser); documents with a DOCTYPE or entity declaration are refused before parsing, so entity
expansion tricks cannot run.
"""

import datetime as dt
import re
from calendar import timegm
from typing import Any

import feedparser

from .. import normalize as nz
from ..candidate import Candidate, ParseError, safe_http_url
from .http import FeedHttp

FEED_URL = "https://www.scholars4dev.com/feed/"
SOURCE_LABEL = "Scholars4Dev"
MAX_ITEMS = 50
MAX_BYTES = 1_000_000
_DECLARATION = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.I)


def _published(entry: Any) -> dt.date | None:
    stamp = entry.get("published_parsed")
    if not stamp:
        return None
    try:
        day = dt.datetime.fromtimestamp(timegm(stamp), dt.UTC).date()
    except (OverflowError, ValueError, OSError, TypeError):
        return None
    return day if 2000 <= day.year <= dt.date.today().year + 1 else None


def parse_feed(content: bytes | str) -> list[Candidate]:
    raw = content.encode("utf-8") if isinstance(content, str) else content
    if len(raw) > MAX_BYTES:
        raise ParseError("feed is too large")
    # Only ASCII-compatible encodings: in UTF-16/32 the declaration check
    # below would not match. Those start with a BOM or a NUL in the first bytes.
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:4]:
        raise ParseError("feed is not UTF-8 or an ASCII-compatible encoding")
    if _DECLARATION.search(raw):
        raise ParseError("feed has a DOCTYPE or entity declaration")
    parsed = feedparser.parse(raw)
    if not parsed.get("version"):
        raise ParseError("not an RSS or Atom feed")
    if parsed.get("bozo") and not parsed.entries:
        raise ParseError("malformed feed")
    out: list[Candidate] = []
    seen: set[str] = set()
    for entry in parsed.entries[:MAX_ITEMS]:
        link = safe_http_url(entry.get("link"))
        title = nz.clean(entry.get("title"), nz.MAX_TITLE)
        if not link or not title or link in seen:
            continue
        seen.add(link)
        day = _published(entry)
        note = f"Listed by {SOURCE_LABEL}" + (f", published {day.isoformat()}" if day else "")
        cand = Candidate(key=link, title=title, description=note, official_url=link)
        cand.evidence["source"] = SOURCE_LABEL
        if day:
            cand.evidence["published"] = day.isoformat()
        out.append(cand)
    if not out and parsed.get("bozo"):
        raise ParseError("malformed feed")
    return out


def fetch_all(http: FeedHttp) -> list[Candidate]:
    """One GET of the feed (robots.txt, rate limit and size cap come from the fetcher)."""
    return parse_feed(http.get_page(FEED_URL).content)
