"""Grants.gov Simpler API: posted and forecasted federal funding opportunities.

Needs a key (header ``X-API-Key``). The key is read from the environment once, removed from
``os.environ`` and kept only in this module. Without a key the connector is disabled.
The schema follows the public API documentation; fields are read defensively.
"""

import datetime as dt
import os
import re
from typing import Any

from .. import extract
from .. import normalize as nz
from ..candidate import MAX_CANDIDATES_PER_SOURCE, Candidate, Deadline, ParseError
from .common import as_dict, as_list, fmt_amount, iso_date, load_json, money, plain_text, text_of
from .http import FeedHttp

KEY_ENV = "MRSCHOLAR_GRANTS_API_KEY"
API_URL = "https://api.simpler.grants.gov/v1/opportunities/search"
OPPORTUNITY_URL = "https://simpler.grants.gov/opportunity/"
PAGE_SIZE = 25
DEFAULT_MAX_PAGES = 4
_KEY_OK = re.compile(r"[\x21-\x7e]{8,256}")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_key = ""  # taken from the environment at the first call (the variable is then removed)


def take_key() -> str:
    """Move the key out of the environment into this module. Safe to call many times."""
    global _key
    env = os.environ.pop(KEY_ENV, None)
    if env is not None:
        value = env.strip()
        _key = value if _KEY_OK.fullmatch(value) else ""
    return _key


def request_body(page: int) -> dict[str, Any]:
    return {
        "filters": {"opportunity_status": {"one_of": ["posted", "forecasted"]}},
        "pagination": {
            "page_offset": page,
            "page_size": PAGE_SIZE,
            "sort_order": [{"order_by": "post_date", "sort_direction": "descending"}],
        },
    }


def _level(text: str) -> str:
    low = text.lower()
    if "postdoc" in low:
        return "postdoc"
    if "doctoral" in low or "phd" in low or "dissertation" in low:
        return "phd"
    return "scholarship"


def _candidates(rows: list[Any], today: dt.date) -> list[Candidate]:
    out: list[Candidate] = []
    for item in rows[: PAGE_SIZE * 2]:
        row = as_dict(item)
        oid = text_of(row.get("opportunity_id"), 64)
        title = text_of(row.get("opportunity_title"), nz.MAX_TITLE)
        if not oid or not _UUID.fullmatch(oid) or not title:
            continue
        summary = as_dict(row.get("summary"))
        description = plain_text(summary.get("summary_description"))
        text = f"{title}. {description or ''}"
        ceiling, floor = money(summary.get("award_ceiling")), money(summary.get("award_floor"))
        amount = None
        if ceiling:
            amount = f"up to {fmt_amount(ceiling, 'USD')} per award"
            if floor:
                amount = f"{fmt_amount(floor, 'USD')} to {fmt_amount(ceiling, 'USD')} per award"
        cand = Candidate(
            key=OPPORTUNITY_URL + oid.lower(),
            title=title,
            type=_level(text),
            country="US",
            description=description,
            degree_levels=nz.degree_levels(text),
            funding_type=nz.funding_type(text),
            amount_text=amount,
            amount_value=ceiling,
            amount_currency="USD" if ceiling else None,
        )
        extract.enrich_candidate(cand, text)
        close = iso_date(summary.get("close_date"))
        if close and close >= today:
            cand.deadlines.append(Deadline(close))
            cand.evidence["deadline"] = close.isoformat()
        agency = text_of(row.get("agency_name"), 200)
        if agency:
            cand.evidence["agency"] = agency
        number = text_of(row.get("opportunity_number"), 100)
        if number:
            cand.evidence["number"] = number
        out.append(cand)
    return out


def parse_search(content: bytes | str, *, today: dt.date | None = None) -> list[Candidate]:
    data = load_json(content)
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise ParseError("unexpected response shape")
    return _candidates(as_list(data["data"]), today or dt.date.today())


def fetch_all(
    http: FeedHttp, api_key: str, *, max_pages: int = DEFAULT_MAX_PAGES
) -> list[Candidate]:
    out: list[Candidate] = []
    seen: set[str] = set()
    for page in range(1, max_pages + 1):
        body = http.post_json(API_URL, json=request_body(page), headers={"X-API-Key": api_key})
        data = load_json(body)
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise ParseError("unexpected response shape")
        rows = data["data"]
        for c in _candidates(rows, dt.date.today()):
            if c.key not in seen:
                seen.add(c.key)
                out.append(c)
        info = as_dict(data.get("pagination_info"))
        pages = info.get("total_pages")
        if not rows or len(out) >= MAX_CANDIDATES_PER_SOURCE:
            break
        if isinstance(pages, int) and page >= pages:
            break
    return out[:MAX_CANDIDATES_PER_SOURCE]
