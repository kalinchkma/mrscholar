"""Find funding / scholarship pages on university websites and save them as auto sources."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from ...models import Application, AppSetting, DiscoveryRun, Opportunity, Source, University, utcnow
from ..fetcher import Fetcher, FetchError, FetchResult
from ..guard import BlockedUrl
from .scoring import COMMON_PATHS, THRESHOLD, rank_urls, score_page
from .sitemap import MAX_URLS, SitemapError, clean_url, parse_sitemap, sitemaps_from_robots

log = logging.getLogger("mrscholar.discovery")

KIND = "university_pages"
TARGETS_SETTING = "target_university_ids"  # optional JSON list of university ids
MAX_CANDIDATES = 5  # pages fetched per university
MAX_SITEMAP_DOCS = 5  # sitemap files read per university
MAX_PROBES = 8
DEFAULT_LIMIT = 10


def site_host(website: str | None) -> str | None:
    """Lower-case host of a university website, or None when it is unusable."""
    if not website or not website.strip():
        return None
    raw = website.strip()
    if "://" not in raw:
        raw = "https://" + raw
    url = clean_url(raw)
    if url is None:
        return None
    return (urlsplit(url).hostname or "").lower().rstrip(".") or None


def base_domain(host: str) -> str:
    return host[4:] if host.startswith("www.") else host


def in_domain(url: str, base: str) -> bool:
    """True for the university domain itself and its subdomains only."""
    try:
        host = (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return host == base or host.endswith("." + base)


@dataclass
class UniResult:
    found: int = 0
    added: int = 0
    error: str | None = None
    urls: list[str] = field(default_factory=list)


class _Crawl:
    def __init__(self, fetcher: Fetcher, base: str) -> None:
        self.fetcher, self.base = fetcher, base

    def get(self, url: str, **cond: str | None) -> FetchResult | None:
        """Fetch an in-domain URL; None on any failure or when a redirect left the domain."""
        if not in_domain(url, self.base):
            return None
        try:
            res = self.fetcher.fetch(url, **cond)
        except (FetchError, BlockedUrl):
            return None
        if not in_domain(res.url, self.base):
            return None
        return res

    def sitemap_urls(self, origin: str) -> list[str]:
        queue: list[str] = []
        robots = self.get(origin + "/robots.txt")
        if robots is not None:
            queue = [u for u in sitemaps_from_robots(robots.text()) if in_domain(u, self.base)]
        if not queue:
            queue = [origin + "/sitemap.xml"]
        urls: list[str] = []
        seen: set[str] = set()
        docs = 0
        while queue and docs < MAX_SITEMAP_DOCS and len(urls) < MAX_URLS:
            sm = queue.pop(0)
            if sm in seen:
                continue
            seen.add(sm)
            res = self.get(sm)
            docs += 1
            if res is None or res.not_modified:
                continue
            try:
                kind, locs = parse_sitemap(res.content)
            except SitemapError:
                continue
            for loc in locs:
                cleaned = clean_url(loc)
                if cleaned is None or not in_domain(cleaned, self.base):
                    continue
                if kind == "index":
                    queue.append(cleaned)
                elif len(urls) < MAX_URLS:
                    urls.append(cleaned)
        return list(dict.fromkeys(urls))


def discover_university(
    session: Session,
    uni: University,
    fetcher: Fetcher,
    *,
    max_candidates: int = MAX_CANDIDATES,
    threshold: float = THRESHOLD,
) -> UniResult:
    """Discover pages for one university. Never raises for network or content problems."""
    out = UniResult()
    host = site_host(uni.website)
    if host is None or uni.id is None:
        out.error = "university has no usable website"
        return out
    base = base_domain(host)
    origin = f"https://{host}"  # every fetch below goes through the SSRF guard
    crawl = _Crawl(fetcher, base)

    candidates = rank_urls(crawl.sitemap_urls(origin), max_candidates * 2)
    if not candidates:
        candidates = [origin + p for p in COMMON_PATHS[:MAX_PROBES]]

    fetched = 0
    for url in candidates:
        if fetched >= max_candidates:
            break
        row = _row_for(session, url)
        if row is not None and row.origin != "auto":
            continue  # never touch manual or builtin rows
        cond = {"etag": row.etag, "last_modified": row.last_modified} if row else {}
        res = crawl.get(url, **cond)
        if res is None:
            continue
        fetched += 1
        if res.not_modified and row is not None:
            row.last_checked = utcnow()
            session.add(row)
            session.commit()
            if (row.confidence or 0) >= threshold:
                out.found += 1
            continue
        conf, title = score_page(res.text(), url)
        if conf < threshold:
            if row is not None:
                row.confidence, row.last_checked = conf, utcnow()
                session.add(row)
                session.commit()
            continue
        out.found += 1
        out.urls.append(url)
        if row is not None:
            row.confidence, row.etag, row.last_modified = conf, res.etag, res.last_modified
            row.last_checked = utcnow()
            session.add(row)
            session.commit()
            continue
        session.add(
            Source(
                name=title or f"{uni.name} funding page",
                url=url,
                kind="html",
                country=uni.country,
                university_id=uni.id,
                category="university_page",
                origin="auto",
                confidence=conf,
                etag=res.etag,
                last_modified=res.last_modified,
                last_checked=utcnow(),
                is_default=False,
            )
        )
        try:
            session.commit()
            out.added += 1
        except IntegrityError:  # another writer added the same URL first
            session.rollback()
    if fetched == 0:
        out.error = "no reachable pages (site unreachable, blocked by robots.txt or empty)"
    return out


def _row_for(session: Session, url: str) -> Source | None:
    return session.exec(select(Source).where(Source.url == url)).first()


# ---------------------------------------------------------------------- targets


def select_targets(
    session: Session, university_ids: list[int] | None = None, limit: int = DEFAULT_LIMIT
) -> list[int]:
    """University ids to process: explicit ids, else the user's targets, then the rest."""
    limit = max(1, min(limit, 500))
    if university_ids is not None:
        have = set(
            session.exec(select(University.id).where(col(University.id).in_(university_ids)))
        )
        return [i for i in dict.fromkeys(university_ids) if i in have][:limit]

    ordered: list[int] = []
    setting = session.get(AppSetting, TARGETS_SETTING)
    if setting is not None:
        try:
            raw = json.loads(setting.value)
            ordered += [i for i in raw if isinstance(i, int) and not isinstance(i, bool)]
        except (ValueError, TypeError):
            pass
    applied = session.exec(
        select(Opportunity.university_id)
        .join(Application, col(Application.opportunity_id) == col(Opportunity.id))
        .where(col(Opportunity.university_id).is_not(None))
        .order_by(col(Application.id))
    ).all()
    ordered += [i for i in applied if i is not None]
    candidates = session.exec(
        select(University.id, University.website)
        .where(col(University.enabled).is_(True))
        .order_by(col(University.id))
    ).all()
    usable = {i for i, w in candidates if site_host(w)}
    last = _last_run_times(session)
    rest = sorted((i for i in usable), key=lambda i: (last.get(i) is not None, last.get(i), i))
    # Targets that were never discovered, or discovered longest ago, still come first.
    out = [i for i in dict.fromkeys(ordered) if i in usable]
    out += [i for i in rest if i not in set(out)]
    return out[:limit]


def _last_run_times(session: Session) -> dict:
    last: dict = {}
    for target, started in session.exec(
        select(DiscoveryRun.target, DiscoveryRun.started_at).where(DiscoveryRun.kind == KIND)
    ):
        if target and target.startswith("university:") and target[11:].isdigit():
            uid = int(target[11:])
            if last.get(uid) is None or started > last[uid]:
                last[uid] = started
    return last


# ------------------------------------------------------------------------- run


def _run_sync(
    engine: Engine,
    university_ids: list[int] | None,
    limit: int,
    fetcher_factory: Callable[[], Fetcher],
    threshold: float,
    max_candidates: int,
) -> list[int]:
    with Session(engine) as session:
        targets = select_targets(session, university_ids, limit)
    run_ids: list[int] = []
    if not targets:
        return run_ids
    fetcher = fetcher_factory()
    try:
        for uid in targets:
            run_ids.append(_run_one(engine, uid, fetcher, threshold, max_candidates))
    finally:
        fetcher.close()
    return run_ids


def _run_one(
    engine: Engine, uid: int, fetcher: Fetcher, threshold: float, max_candidates: int
) -> int:
    with Session(engine) as session:
        run = DiscoveryRun(kind=KIND, target=f"university:{uid}", status="running")
        session.add(run)
        session.commit()
        session.refresh(run)
        run_id = run.id
        if run_id is None:
            raise RuntimeError("run id missing")
        status, error = "ok", None
        found = added = 0
        try:
            uni = session.get(University, uid)
            if uni is None:
                raise LookupError("university not found")
            res = discover_university(
                session, uni, fetcher, max_candidates=max_candidates, threshold=threshold
            )
            found, added, error = res.found, res.added, res.error
            if error:
                status = "failed"
        except LookupError as exc:
            status, error = "failed", str(exc)
        except Exception:  # keep one bad site from stopping the batch
            log.exception("discovery for university %s failed", uid)
            session.rollback()
            status, error = "failed", "unexpected error"
        run = session.get(DiscoveryRun, run_id)
        if run is None:
            raise RuntimeError("run row missing")
        run.status, run.found, run.added = status, found, added
        run.error = error[:500] if error else None
        run.finished_at = utcnow()
        session.add(run)
        session.commit()
    return run_id


async def run_university_discovery(
    engine: Engine,
    university_ids: list[int] | None = None,
    limit: int = DEFAULT_LIMIT,
    *,
    fetcher_factory: Callable[[], Fetcher] = Fetcher,
    threshold: float = THRESHOLD,
    max_candidates: int = MAX_CANDIDATES,
) -> list[int]:
    """Discover pages for up to ``limit`` universities; returns the DiscoveryRun ids.

    ``university_ids=None`` means the user's target universities first, then the others
    (never-checked / least recently checked first). The blocking work runs in a thread.
    """
    return await asyncio.to_thread(
        _run_sync, engine, university_ids, limit, fetcher_factory, threshold, max_candidates
    )
