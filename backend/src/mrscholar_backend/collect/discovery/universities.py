"""Find funding / scholarship pages on university websites and save them as auto sources."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, func, select

from ...models import Application, DiscoveryRun, Opportunity, Source, University, utcnow
from ..fetcher import Fetcher, FetchError, FetchResult
from ..guard import BlockedUrl
from .scoring import COMMON_PATHS, THRESHOLD, rank_urls, score_page
from .settings import RECHECK_DAYS, RETRY_FAILED_DAYS, get_batch_size, get_scope
from .sitemap import MAX_URLS, SitemapError, clean_url, parse_sitemap, sitemaps_from_robots
from .targets import _country_spellings, effective_target_ids, profile_countries

log = logging.getLogger("mrscholar.discovery")

KIND = "university_pages"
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
            # Each redirect hop is checked before it is followed, so an off-domain
            # target is never requested.
            res = self.fetcher.fetch(url, allow_url=lambda u: in_domain(u, self.base), **cond)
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


# ---------------------------------------------------------------------- queue


def _usable_universities(session: Session) -> list[tuple[int, str | None]]:
    """(id, country) of enabled universities with a usable website, in seed order."""
    rows = session.exec(
        select(University.id, University.website, University.country)
        .where(col(University.enabled).is_(True))
        .order_by(col(University.id))
    ).all()
    return [(i, c) for i, w, c in rows if i is not None and site_host(w)]


def _priority_ids(session: Session) -> list[int]:
    """The user's own universities: stored targets, applied-to ones, else suggestions."""
    target_ids, auto = effective_target_ids(session)
    ordered = [] if auto else list(target_ids)
    applied = session.exec(
        select(Opportunity.university_id)
        .join(Application, col(Application.opportunity_id) == col(Opportunity.id))
        .where(col(Opportunity.university_id).is_not(None))
        .order_by(col(Application.id))
    ).all()
    ordered += [i for i in applied if i is not None]
    if auto:
        ordered += target_ids
    return list(dict.fromkeys(ordered))


def select_targets(
    session: Session,
    university_ids: list[int] | None = None,
    limit: int = DEFAULT_LIMIT,
    *,
    scope: str | None = None,
    now: datetime | None = None,
) -> list[int]:
    """University ids to process now.

    Explicit ids are returned as given (unknown ones dropped). Otherwise the crawl queue:
    targets first, then universities in the interest countries, then the rest, skipping
    those checked within the recheck interval. ``scope`` "targets" keeps only the first
    group, "off" returns nothing; None reads the discovery_scope setting.
    """
    limit = max(1, min(limit, 500))
    if university_ids is not None:
        have = set(
            session.exec(select(University.id).where(col(University.id).in_(university_ids)))
        )
        return [i for i in dict.fromkeys(university_ids) if i in have][:limit]

    scope = scope or get_scope(session)
    if scope == "off":
        return []
    now = now or utcnow()
    usable = _usable_universities(session)
    usable_ids = {i for i, _ in usable}
    groups = [[i for i in _priority_ids(session) if i in usable_ids]]
    if scope == "all":
        wanted = _country_spellings(profile_countries(session))
        if wanted:
            groups.append([i for i, c in usable if c in wanted])
        groups.append([i for i, _ in usable])
    last = _last_checks(session)
    out: list[int] = []
    seen: set[int] = set()
    for group in groups:
        for i in group:
            if i in seen:
                continue
            seen.add(i)
            if not _is_due(last.get(i), now):
                continue
            out.append(i)
            if len(out) >= limit:
                return out
    return out


def _is_due(entry: tuple[datetime, bool] | None, now: datetime) -> bool:
    if entry is None:
        return True
    started, failed = entry
    days = RETRY_FAILED_DAYS if failed else RECHECK_DAYS
    return started + timedelta(days=days) <= now


def _last_checks(session: Session) -> dict[int, tuple[datetime, bool]]:
    """university id -> (start of its latest discovery run, whether that run failed)."""
    last: dict[int, tuple[datetime, bool]] = {}
    rows = session.exec(
        select(DiscoveryRun.target, DiscoveryRun.started_at, DiscoveryRun.status).where(
            DiscoveryRun.kind == KIND, col(DiscoveryRun.target).startswith("university:")
        )
    )
    for target, started, status in rows:
        if target and target[11:].isdigit():
            uid = int(target[11:])
            cur = last.get(uid)
            if cur is None or started > cur[0]:
                last[uid] = (started, status == "failed")
    return last


def discovery_progress(session: Session) -> dict:
    """Crawl progress for the status API: scope, batch size and how far the list has got."""
    usable_ids = {i for i, _ in _usable_universities(session)}
    now = utcnow()
    last = _last_checks(session)
    checked = sum(1 for i in usable_ids if i in last and not _is_due(last[i], now))
    pages = session.exec(
        select(func.count())
        .select_from(Source)
        .where(col(Source.category) == "university_page", col(Source.origin) == "auto")
    ).one()
    return {
        "scope": get_scope(session),
        "batch_size": get_batch_size(session),
        "universities_total": len(usable_ids),
        "universities_checked": checked,
        "pages_found": int(pages),
    }


# ------------------------------------------------------------------------- run


def _run_sync(
    engine: Engine,
    university_ids: list[int] | None,
    limit: int | None,
    fetcher_factory: Callable[[], Fetcher],
    threshold: float,
    max_candidates: int,
) -> list[int]:
    with Session(engine) as session:
        if limit is None:
            limit = get_batch_size(session) if university_ids is None else DEFAULT_LIMIT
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
    limit: int | None = None,
    *,
    fetcher_factory: Callable[[], Fetcher] = Fetcher,
    threshold: float = THRESHOLD,
    max_candidates: int = MAX_CANDIDATES,
) -> list[int]:
    """Discover pages for up to ``limit`` universities; returns the DiscoveryRun ids.

    ``university_ids=None`` takes the next batch of the crawl queue (see ``select_targets``;
    ``limit`` defaults to the discovery_batch_size setting). The blocking work runs in a thread.
    """
    return await asyncio.to_thread(
        _run_sync, engine, university_ids, limit, fetcher_factory, threshold, max_candidates
    )
