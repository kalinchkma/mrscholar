"""Safe construction of FTS5 MATCH expressions from user input."""

import re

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
