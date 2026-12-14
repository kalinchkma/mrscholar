"""EURAXESS research jobs.

robots.txt (euraxess.ec.europa.eu) disallows any URL with a query string, API/JSON paths and
ajax, but explicitly allows ``/jobs`` and ``/jobs/search?page=``. The sitemap lists no job pages
(checked 2026-12-14: only basic pages, events and news), so job URLs come from the allowed
listing ``/jobs/search?page=N``. Job pages (``/jobs/<id>``, no query string) are read from
JSON-LD ``JobPosting`` when present, else from the page's label/value list. The fetcher enforces
robots.txt, the SSRF guard and one request per 3 seconds.
"""

import datetime as dt
import json
import re
from collections.abc import Collection
from typing import Any
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser

from .. import extract
from .. import normalize as nz
from ..candidate import Candidate, Deadline, ParseError, safe_http_url
from ..fetcher import FetchError
from .common import as_dict, as_list, iso_date, plain_text, text_of
from .http import FeedHttp

BASE = "https://euraxess.ec.europa.eu"
SEARCH_URL = BASE + "/jobs/search?page={page}"
DEFAULT_MAX_SEARCH_PAGES = 3
DEFAULT_MAX_JOBS = 30
MAX_LINKS_PER_PAGE = 100
_JOB_PATH = re.compile(r"^/jobs/\d{1,12}$")
_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.S | re.I)


def job_links(content: bytes | str) -> list[str]:
    """Absolute job page URLs found on a listing page (clean paths only, no query strings)."""
    html = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    tree = LexborHTMLParser(html)
    urls: dict[str, None] = {}
    for a in tree.css("a[href]")[:5000]:
        href = (a.attributes.get("href") or "").strip()
        parts = urlsplit(href)
        if parts.scheme or parts.netloc or parts.query or parts.fragment:
            continue
        if _JOB_PATH.match(parts.path):
            urls[BASE + parts.path] = None
        if len(urls) >= MAX_LINKS_PER_PAGE:
            break
    return list(urls)


def _meta(tree: LexborHTMLParser, prop: str) -> str | None:
    node = tree.css_first(f'meta[property="{prop}"]') or tree.css_first(f'meta[name="{prop}"]')
    return text_of((node.attributes.get("content") if node else None), nz.MAX_TEXT)


def _terms(tree: LexborHTMLParser) -> dict[str, Any]:
    """label -> definition node; the first occurrence of a label wins (the job)."""
    found: dict[str, Any] = {}
    for dt_node in tree.css("dt")[:300]:
        label = nz.clean(dt_node.text(), 100)
        dd = dt_node.next
        while dd is not None and dd.tag != "dd":
            dd = dd.next
        if label and dd is not None and label.lower() not in found:
            found[label.lower()] = dd
    return found


def _json_ld_job(html: str) -> dict[str, Any]:
    for raw in _LD.findall(html)[:10]:
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        for item in as_list(data) or [data]:
            node = as_dict(item)
            if node.get("@type") == "JobPosting":
                return node
    return {}


def _position_type(positions: str, profile: str) -> str:
    text = f"{positions} {profile}".lower()
    if "phd" in text or "doctoral" in text or "first stage researcher" in text:
        return "phd"
    if "postdoc" in text or "recognised researcher" in text or "r2" in text:
        return "postdoc"
    if "master" in text:
        return "masters"
    return "ra"


def parse_job(content: bytes | str, url: str, *, today: dt.date | None = None) -> Candidate | None:
    """One job page. None when it has no usable title or is already closed."""
    today = today or dt.date.today()
    html = content.decode("utf-8", errors="replace") if isinstance(content, bytes) else content
    key = safe_http_url(url)
    if key is None:
        return None
    tree = LexborHTMLParser(html)
    ld = _json_ld_job(html)
    terms = _terms(tree)

    def field(label: str) -> str | None:
        node = terms.get(label)
        return nz.clean(node.text(), nz.MAX_SHORT) if node is not None else None

    title = text_of(ld.get("title"), nz.MAX_TITLE) or _meta(tree, "og:title")
    if not title:
        return None
    description = plain_text(ld.get("description")) or _meta(tree, "og:description")
    employer = field("organisation/company")
    if employer:
        description = f"{employer}. {description or ''}".strip()

    deadline: dt.date | None = None
    time_node = (
        terms["application deadline"].css_first("time") if "application deadline" in terms else None
    )
    if time_node is not None:
        deadline = iso_date(time_node.attributes.get("datetime"))
    if deadline is None:
        deadline = iso_date(ld.get("validThrough"))
    if deadline is not None and deadline < today:
        return None

    country = field("country")
    if country is None:
        location = as_dict(as_dict(ld.get("jobLocation")).get("address"))
        country = text_of(location.get("addressCountry"), 100)
    positions, profile = field("positions") or "", field("researcher profile") or ""
    area = field("research field")
    cand = Candidate(
        key=key,
        title=title,
        type=_position_type(positions, profile),
        country=country,
        description=description,
        fields=[p.strip() for p in area.split("»") if p.strip()] if area else [],
        funding_type="stipend" if "phd" in positions.lower() else "unknown",
    )
    cand.degree_levels = nz.degree_levels(f"{positions} {title}")
    extract.enrich_candidate(cand, f"{title}. {description or ''}")
    if deadline:
        cand.deadlines.append(Deadline(deadline))
        cand.evidence["deadline"] = deadline.isoformat()
    if employer:
        cand.evidence["employer"] = employer
    return cand


def fetch_all(
    http: FeedHttp,
    *,
    known: Collection[str] = (),
    max_search_pages: int = DEFAULT_MAX_SEARCH_PAGES,
    max_jobs: int = DEFAULT_MAX_JOBS,
) -> list[Candidate]:
    """Newest jobs first. A failed listing page ends the run (robots or network trouble); a
    failed job page is skipped. ``known`` job URLs are not fetched again."""
    urls: list[str] = []
    for page in range(max_search_pages):
        try:
            res = http.get_page(SEARCH_URL.format(page=page))
        except FetchError:
            if page == 0:
                raise
            break
        found = [u for u in job_links(res.content) if u not in known and u not in urls]
        if not found:
            break
        urls.extend(found)
        if len(urls) >= max_jobs:
            break
    out: list[Candidate] = []
    failures = 0
    for url in urls[:max_jobs]:
        try:
            res = http.get_page(url)
        except FetchError:
            failures += 1
            if failures >= 5:
                break
            continue
        cand = parse_job(res.content, url)
        if cand is not None:
            out.append(cand)
    if urls and not out and failures:
        raise ParseError("no job page could be read")
    return out
