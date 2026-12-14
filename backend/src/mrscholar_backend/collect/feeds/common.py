"""Defensive helpers shared by the connectors. Everything here treats input as hostile."""

import datetime as dt
import json
import re
from typing import Any

from selectolax.lexbor import LexborHTMLParser

from .. import normalize as nz
from ..candidate import ParseError
from ..htmlutil import node_text

MAX_JSON_DEPTH = 40
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def load_json(content: bytes | str) -> Any:
    """Parse JSON; any failure (including absurd nesting) becomes ParseError."""
    try:
        return json.loads(content)
    except (ValueError, RecursionError):
        raise ParseError("response is not valid JSON") from None


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def text_of(value: Any, limit: int = nz.MAX_TEXT) -> str | None:
    """A cleaned string from a str, a number or the first usable item of a list."""
    if isinstance(value, list):
        for item in value[:20]:
            got = text_of(item, limit)
            if got:
                return got
        return None
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return nz.clean(value, limit)
    return None


def plain_text(html: Any, limit: int = nz.MAX_TEXT) -> str | None:
    """Visible text of an HTML fragment (tags, scripts and styles removed)."""
    if not isinstance(html, str) or not html:
        return None
    try:
        tree = LexborHTMLParser(f"<div>{html[:200_000]}</div>")
        for bad in tree.css("script,style"):
            bad.decompose()
        text = node_text(tree.body) if tree.body is not None else ""
    except Exception:
        return nz.clean(re.sub(r"<[^>]*>", " ", html), limit)
    return nz.clean(text, limit)


def iso_date(value: Any) -> dt.date | None:
    """Date from 'YYYY-MM-DD...' text; None for anything else (also impossible dates)."""
    if not isinstance(value, str):
        return None
    m = _DATE.match(value.strip())
    if not m:
        return None
    try:
        day = dt.date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    return day if 2000 <= day.year <= dt.date.today().year + nz.MAX_YEARS_AHEAD else None


def money(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 < value < 1e12 else None


def fmt_amount(value: float, currency: str) -> str:
    return f"{currency} {value:,.0f}"
