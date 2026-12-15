"""Enrich one professor from OpenAlex (country, counts, topics, recent works) and the public ORCID
record (links, public emails, keywords).

Only data the sources publish is stored: an email is taken from ORCID only when the record lists
it publicly, and nothing is guessed, built from a name or scraped. Links are kept when they are
plain http(s) URLs. Fields a user typed (email, homepage, position, ...) are never overwritten.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

from sqlmodel import Session, select

from ..models import Professor
from ..research.clients import OrcidClient, SourceError
from .discovery import (
    COUNTRY_RE,
    MAX_TOPICS_STORED,
    _author_topics,
    _clip,
    _doi,
    _int,
    author_country,
    normalize_orcid,
)
from .openalex import OpenAlexClient, OpenAlexError, short_id

RECENT_WORKS = 10
MAX_LINKS = 20
MAX_KEYWORDS = 20
MAX_URL = 2048
ORCID_RE = re.compile(r"[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X]")
_EMAIL_CHAR = r"[^@\s\x00-\x1f<>(),;:\\\"?#&%/]"
_EMAIL = re.compile(
    rf"{_EMAIL_CHAR}{{1,64}}@{_EMAIL_CHAR}{{1,190}}\.[a-z]{{2,24}}", re.I | re.ASCII
)
# Hosts of profile pages that are not a person's own website.
SOCIAL_HOSTS = (
    "scholar.google.",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "github.com",
    "researchgate.net",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "orcid.org",
    "semanticscholar.org",
    "scopus.com",
    "webofscience.com",
    "publons.com",
    "academia.edu",
    "mastodon.",
    "bsky.app",
    "dblp.org",
    "openalex.org",
    "wikipedia.org",
)


class EnrichError(Exception):
    """No source could be read. The message is safe to show."""


@dataclass
class EnrichResult:
    fields: list[str] = field(default_factory=list)
    links: int = 0
    emails: int = 0
    recent_works: int = 0
    keywords: int = 0
    warnings: list[str] = field(default_factory=list)


def clean_url(value: Any) -> str | None:
    """The URL when it is a plain http(s) URL with a host and no credentials, else None."""
    if not isinstance(value, str):
        return None
    v = value.strip()
    if not v or len(v) > MAX_URL or any(ord(c) < 33 or ord(c) == 127 for c in v):
        return None
    try:
        parts = urlsplit(v)
        host = parts.hostname
        _ = parts.port  # raises ValueError for a bad port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not host or "." not in host:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return v


def clean_links(
    items: list[Any], existing: list[dict[str, str]] | None = None
) -> list[dict[str, str]]:
    """{label, url} dicts with http(s) URLs only, de-duplicated, capped."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in [*(existing or []), *items]:
        if not isinstance(item, dict):
            continue
        url = clean_url(item.get("url"))
        if url is None or url.rstrip("/").lower() in seen:
            continue
        label = _clip(item.get("label"), 80) or (urlsplit(url).hostname or "link")
        seen.add(url.rstrip("/").lower())
        out.append({"label": label, "url": url})
        if len(out) >= MAX_LINKS:
            break
    return out


def is_personal_site(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return not any(s in host for s in SOCIAL_HOSTS)


def scholar_id_from(url: str) -> str | None:
    parts = urlsplit(url)
    if "scholar.google." not in (parts.hostname or ""):
        return None
    ids = parse_qs(parts.query).get("user") or []
    return ids[0] if ids and re.fullmatch(r"[\w-]{6,20}", ids[0]) else None


def parse_orcid_person(data: dict[str, Any]) -> tuple[list[dict[str, str]], list[str], list[str]]:
    """(links, public emails, keywords) from an ORCID ``/person`` document."""
    raw_links: list[Any] = []
    block = data.get("researcher-urls")
    for row in (block.get("researcher-url") if isinstance(block, dict) else None) or []:
        if not isinstance(row, dict):
            continue
        url = row.get("url")
        raw_links.append(
            {
                "label": row.get("url-name"),
                "url": url.get("value") if isinstance(url, dict) else None,
            }
        )
    emails: list[str] = []
    block = data.get("emails")
    for row in (block.get("email") if isinstance(block, dict) else None) or []:
        if not isinstance(row, dict):
            continue
        vis = row.get("visibility")
        addr = row.get("email")
        if isinstance(vis, str) and vis.lower() != "public":
            continue
        if isinstance(addr, str) and _EMAIL.fullmatch(addr.strip()):
            addr = addr.strip()
            if addr.lower() not in [e.lower() for e in emails]:
                emails.append(addr)
    keywords: list[str] = []
    block = data.get("keywords")
    for row in (block.get("keyword") if isinstance(block, dict) else None) or []:
        word = _clip(row.get("content"), 100) if isinstance(row, dict) else None
        if word and word.lower() not in [k.lower() for k in keywords]:
            keywords.append(word)
        if len(keywords) >= MAX_KEYWORDS:
            break
    return clean_links(raw_links), emails[:5], keywords


def parse_works(rows: list[dict[str, Any]], limit: int = RECENT_WORKS) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for w in rows:
        title = _clip(w.get("title"), 500)
        wid = short_id(w.get("id"))
        if not title or not wid:
            continue
        doi = _doi(w.get("doi"))
        loc = w.get("primary_location") if isinstance(w.get("primary_location"), dict) else {}
        src = loc.get("source") if isinstance(loc.get("source"), dict) else {}
        oa = w.get("open_access") if isinstance(w.get("open_access"), dict) else {}
        url = (
            f"https://doi.org/{doi}"
            if doi and re.fullmatch(r"10\.\d{4,9}/[^\s]{1,180}", doi)
            else clean_url(oa.get("oa_url")) or clean_url(loc.get("landing_page_url"))
        ) or f"https://openalex.org/{wid}"
        out.append(
            {
                "title": title,
                "year": _int(w.get("publication_year")),
                "venue": _clip(src.get("display_name"), 300),
                "doi": doi,
                "url": url,
            }
        )
    out.sort(key=lambda x: -(x["year"] or 0))  # stable: OpenAlex order within a year
    return out[:limit]


def _set(prof: Professor, name: str, value: Any, res: EnrichResult) -> None:
    if value is not None and getattr(prof, name) != value:
        setattr(prof, name, value)
        res.fields.append(name)


def _apply_openalex(
    session: Session, client: OpenAlexClient, prof: Professor, res: EnrichResult
) -> None:
    aid = short_id(prof.openalex_id)
    if aid is None:
        return
    author = client.author(aid)
    if author is not None:
        stats = author.get("summary_stats") if isinstance(author.get("summary_stats"), dict) else {}
        country = author_country(author)
        _set(
            prof,
            "country_code",
            country if country and COUNTRY_RE.fullmatch(country) else None,
            res,
        )
        _set(prof, "works_count", _int(author.get("works_count")), res)
        _set(prof, "citations", _int(author.get("cited_by_count")), res)
        _set(prof, "h_index", _int(stats.get("h_index")), res)
        topics = _author_topics(author)[:MAX_TOPICS_STORED]
        _set(prof, "topics", topics or None, res)
        orcid = normalize_orcid(author.get("orcid"))
        if orcid and not prof.orcid:
            taken = session.exec(select(Professor).where(Professor.orcid == orcid)).first()
            if taken is None:
                prof.orcid = orcid
                res.fields.append("orcid")
    works = parse_works(client.recent_works(aid, RECENT_WORKS))
    if works != prof.recent_works:
        prof.recent_works = works
        res.fields.append("recent_works")
    res.recent_works = len(works)


def _apply_orcid(prof: Professor, orcid_client: OrcidClient, res: EnrichResult) -> None:
    if not prof.orcid or not ORCID_RE.fullmatch(prof.orcid):
        return
    links, emails, keywords = parse_orcid_person(orcid_client.person(prof.orcid))
    merged = clean_links(links, prof.links)
    if merged != prof.links:
        prof.links = merged
        res.fields.append("links")
    res.links = len(links)
    if keywords and keywords != prof.keywords:
        prof.keywords = keywords
        res.fields.append("keywords")
    res.keywords = len(keywords)
    res.emails = len(emails)
    if emails and not prof.email:
        prof.email = emails[0]
        res.fields.append("email")
    if not prof.homepage_url:
        site = next((link["url"] for link in links if is_personal_site(link["url"])), None)
        _set(prof, "homepage_url", site, res)
    if not prof.scholar_id:
        sid = next((x for link in links if (x := scholar_id_from(link["url"]))), None)
        _set(prof, "scholar_id", sid, res)


def enrich_professor(
    session: Session,
    prof: Professor,
    openalex: OpenAlexClient,
    orcid: OrcidClient | None,
    *,
    now: datetime | None = None,
) -> EnrichResult:
    """Fill the professor from OpenAlex and ORCID. A failing source becomes a warning; when no
    source could be read ``EnrichError`` is raised and nothing is saved."""
    res = EnrichResult()
    ok = 0
    if short_id(prof.openalex_id):
        try:
            _apply_openalex(session, openalex, prof, res)
            ok += 1
        except OpenAlexError as exc:
            res.warnings.append(f"OpenAlex: {str(exc)[:120]}")
    if orcid is not None and prof.orcid:
        try:
            _apply_orcid(prof, orcid, res)
            ok += 1
        except SourceError as exc:
            res.warnings.append(f"ORCID: {str(exc)[:120]}")
    if ok == 0:
        session.rollback()
        raise EnrichError(
            res.warnings[0] if res.warnings else "this professor has no OpenAlex or ORCID id"
        )
    prof.enriched_at = (now or datetime.now(UTC)).replace(tzinfo=None)
    session.add(prof)
    session.commit()
    return res


CONTACT_KINDS = ("email", "homepage", "lab", "orcid", "openalex")


def contact_routes(prof: Any) -> list[dict[str, str]]:
    """How to reach a professor, best route first, from stored data only: the public email, then
    the homepage, the lab page, the ORCID profile and the OpenAlex profile."""
    routes: list[dict[str, str]] = []
    if prof.email and _EMAIL.fullmatch(prof.email):
        routes.append({"kind": "email", "label": prof.email, "url": f"mailto:{prof.email}"})
    if prof.homepage_url:
        routes.append({"kind": "homepage", "label": "Homepage", "url": prof.homepage_url})
    if prof.lab_url:
        routes.append({"kind": "lab", "label": prof.lab_name or "Lab page", "url": prof.lab_url})
    if prof.orcid and ORCID_RE.fullmatch(prof.orcid):
        routes.append(
            {"kind": "orcid", "label": "ORCID profile", "url": f"https://orcid.org/{prof.orcid}"}
        )
    aid = short_id(prof.openalex_id)
    if aid:
        routes.append(
            {"kind": "openalex", "label": "OpenAlex profile", "url": f"https://openalex.org/{aid}"}
        )
    return routes
