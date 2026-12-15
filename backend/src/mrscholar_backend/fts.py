"""Safe construction of FTS5 MATCH expressions from user input."""

import re

from sqlalchemy import text
from sqlmodel import Session

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
MAX_TOKENS = 12
MAX_TOKEN_LEN = 64


def to_match(q: str) -> str | None:
    """Turn free text into a quoted FTS5 expression, or None when nothing searchable remains.

    Only letters and digits survive, each token is double-quoted (so NEAR, AND, OR, ``*``,
    ``:``, parentheses and quotes lose their operator meaning) and gets a prefix star.
    The result is always passed as a bound parameter, never interpolated into SQL.
    """
    tokens = [t[:MAX_TOKEN_LEN] for t in _TOKEN.findall(q)][:MAX_TOKENS]
    if not tokens:
        return None
    return " ".join(f'"{t}"*' for t in tokens)


_STOPWORDS = frozenset(
    "a an and are as at be but by can do does for from how i in is it me my of on or should "
    "so that the their there this to was what when where which who why will with would you "
    "your about any have has not than then them they we".split()
)

# Static statements; only the match expression and the limit are bound parameters.
_TOP_SQL = {
    "opportunities": text(
        "SELECT rowid FROM opportunities_fts WHERE opportunities_fts MATCH :q "
        "ORDER BY bm25(opportunities_fts), rowid LIMIT :k"
    ),
    "professors": text(
        "SELECT rowid FROM professors_fts WHERE professors_fts MATCH :q "
        "ORDER BY bm25(professors_fts), rowid LIMIT :k"
    ),
    "papers": text(
        "SELECT rowid FROM papers_fts WHERE papers_fts MATCH :q "
        "ORDER BY bm25(papers_fts), rowid LIMIT :k"
    ),
}


def to_match_any(q: str) -> str | None:
    """Like to_match but ORs the meaningful words (stopwords and 1-2 letter words dropped)."""
    tokens = [t[:MAX_TOKEN_LEN] for t in _TOKEN.findall(q)]
    words = [t for t in tokens if len(t) > 2 and t.lower() not in _STOPWORDS][:MAX_TOKENS]
    if not words:
        return None
    return " OR ".join(f'"{t}"*' for t in words)


def top_ids(session: Session, table: str, q: str, k: int) -> list[int]:
    """Ids of the ``k`` best FTS matches for free text ``q``, best (bm25) first.

    ``table`` must be opportunities, professors or papers. Any word may match; ranking sorts
    out relevance. Returns [] when nothing searchable remains.
    """
    stmt = _TOP_SQL.get(table)
    match = to_match_any(q)
    if stmt is None or match is None or k <= 0:
        return []
    rows = session.connection().execute(stmt, {"q": match, "k": k}).all()
    return [int(r[0]) for r in rows]
