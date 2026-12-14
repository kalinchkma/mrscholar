"""Built-in feed sources. Kept apart from ``collect.registry.DEFAULT_SOURCES`` on purpose: these
rows are filled by ``run_feeds`` (API calls), not by the page/RSS collector, so the collector's
offline fixtures and parsers do not apply to them."""

from dataclasses import dataclass

from sqlmodel import Session, select

from ...models import Source, utcnow
from . import euraxess, grants_gov, scholars4dev, sedia

KIND = "feeds"


@dataclass(frozen=True)
class FeedDef:
    key: str  # stored as Source.parser_key
    name: str
    url: str  # unique per source; not fetched with GET by run_feeds
    country: str
    category: str  # funding_api | job_board | other
    needs_key: bool = False
    min_interval: float = 1.0  # seconds between requests to the host
    enabled: bool = True  # initial state of a new row; a user's choice is never overwritten


FEED_SOURCES: tuple[FeedDef, ...] = (
    FeedDef("feed_sedia", "EU Funding & Tenders portal: open calls", sedia.API_URL, "EU",
            "funding_api"),
    FeedDef("feed_grants_gov", "Grants.gov opportunities (US)", grants_gov.API_URL, "US",
            "funding_api", needs_key=True),
    FeedDef("feed_euraxess", "EURAXESS research jobs", euraxess.BASE + "/jobs/search", "EU",
            "job_board", min_interval=3.0, enabled=False),  # answers 403 to automated clients
    FeedDef("feed_scholars4dev", "Scholars4Dev scholarship feed (title, link, date)",
            scholars4dev.FEED_URL, "", "other"),
)  # fmt: skip

BY_KEY: dict[str, FeedDef] = {d.key: d for d in FEED_SOURCES}


def ensure_feed_sources(session: Session) -> dict[str, Source]:
    """Insert missing feed source rows (user edits are kept). Returns key to row."""
    rows = {s.url: s for s in session.exec(select(Source)).all()}
    for d in FEED_SOURCES:
        if d.url not in rows:
            session.add(
                Source(
                    name=d.name,
                    url=d.url,
                    kind="api",
                    country=d.country or None,
                    enabled=d.enabled,
                    parser_key=d.key,
                    is_default=True,
                    category=d.category,
                    origin="builtin",
                    created_at=utcnow(),
                )
            )
    session.commit()
    rows = {s.url: s for s in session.exec(select(Source)).all()}
    return {d.key: rows[d.url] for d in FEED_SOURCES if d.url in rows}
