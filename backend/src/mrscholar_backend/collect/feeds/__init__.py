"""Feed connectors: public funding and job APIs that feed the opportunities pipeline."""

from .grants_gov import take_key as take_grants_key
from .registry import FEED_SOURCES, FeedDef, ensure_feed_sources
from .runner import FeedOutcome, FeedsResult, run_feeds

__all__ = [
    "FEED_SOURCES",
    "FeedDef",
    "FeedOutcome",
    "FeedsResult",
    "ensure_feed_sources",
    "run_feeds",
    "take_grants_key",
]
