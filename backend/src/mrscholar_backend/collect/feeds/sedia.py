"""EU Funding & Tenders portal: open and forthcoming calls (unofficial, keyless search API).

The portal's own search backend. Calls for proposals live under ``apiKey=SEDIA`` (the key the
portal front end uses; it is public, not a secret). The ``SEDIA_NONH2020_PROD`` key named in the
brief returns awarded projects only, so it is not used. The schema is undocumented, so every
field is optional and read defensively.
"""

import datetime as dt
import json
import re
from typing import Any
from urllib.parse import urlencode

from .. import extract
from .. import normalize as nz
from ..candidate import Candidate, Deadline, ParseError, safe_http_url
from .common import as_dict, as_list, fmt_amount, iso_date, load_json, money, plain_text, text_of
from .http import FeedHttp

API_URL = "https://api.tech.ec.europa.eu/search-api/prod/rest/search"
API_KEY = "SEDIA"  # public front-end key for topics and calls
PAGE_SIZE = 50
DEFAULT_MAX_PAGES = 5
MAX_ITEMS = 250
# Calls aimed at individuals (fellowships, doctoral networks, ERC, Erasmus+, COST). A bare "*"
# search returns institutional research topics almost exclusively.
TEXT = "fellowship OR fellowships OR doctoral OR postdoctoral OR MSCA OR ERC OR Erasmus OR COST"
# type 1/2/8 = topics and calls; status 31094501 = forthcoming, 31094502 = open.
QUERY = {
    "bool": {
        "must": [
            {"terms": {"type": ["1", "2", "8"]}},
            {"terms": {"status": ["31094501", "31094502"]}},
        ]
    }
}
# DESC: the portal keeps closed-years-ago calls flagged "open" with only past deadlines, and
# ASC returned those first, so the capped pages held nothing we keep. DESC puts the calls
# with the latest (future) deadlines first.
SORT = {"order": "DESC", "field": "deadlineDate"}
_DEADLINE_ITEM = re.compile(r"\d{4}-\d{2}-\d{2}")


def page_url(page: int, text: str = TEXT) -> str:
    query = urlencode({"apiKey": API_KEY, "text": text, "pageSize": PAGE_SIZE, "pageNumber": page})
    return f"{API_URL}?{query}"


def _level(text: str) -> str:
    low = text.lower()
    if "postdoctoral" in low or "postdoc" in low:
        return "postdoc"
    if "doctoral" in low or "phd" in low:
        return "phd"
    if "internship" in low:
        return "internship"
    if "exchange" in low or "staff exchanges" in low:
        return "exchange"
    return "scholarship"


def _budget_value(meta: dict[str, Any]) -> float:
    """The largest per-grant contribution in the call's budget overview (0 when none)."""
    raw = text_of(meta.get("budgetOverview"))
    if not raw:
        return 0.0
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return 0.0
    best = 0.0
    for actions in as_dict(as_dict(data).get("budgetTopicActionMap")).values():
        for action in as_list(actions)[:50]:
            value = money(as_dict(action).get("maxContribution"))
            if value and value > best:
                best = value
    return best


def _budget(meta: dict[str, Any], default_currency: str = "EUR") -> str | None:
    best = _budget_value(meta)
    return f"up to {fmt_amount(best, default_currency)} per grant" if best else None


def _deadlines(meta: dict[str, Any], today: dt.date) -> list[Deadline]:
    found: set[dt.date] = set()
    for item in as_list(meta.get("deadlineDate"))[:20]:
        day = iso_date(item)
        if day:
            found.add(day)
    model = text_of(meta.get("deadlineModel"), 100)
    future = sorted(d for d in found if d >= today)
    return [Deadline(d, note=model) for d in future[:10]]


def parse_search(content: bytes | str, *, today: dt.date | None = None) -> list[Candidate]:
    return _candidates(_results(load_json(content)), today or dt.date.today())


def _results(data: Any) -> list[Any]:
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ParseError("unexpected response shape")
    return data["results"][: PAGE_SIZE * 2]


def _candidates(results: list[Any], today: dt.date) -> list[Candidate]:
    out: list[Candidate] = []
    for item in results:
        entry = as_dict(item)
        meta = as_dict(entry.get("metadata"))
        url = safe_http_url(text_of(entry.get("url"), 2048) or text_of(meta.get("url"), 2048))
        title = text_of(meta.get("title"), nz.MAX_TITLE) or text_of(
            entry.get("summary"), nz.MAX_TITLE
        )
        if not url or not title:
            continue
        deadlines = _deadlines(meta, today)
        if not deadlines and meta.get("deadlineDate"):
            continue  # every deadline is in the past
        budget = _budget_value(meta)
        description = plain_text(text_of(meta.get("descriptionByte")))
        call = text_of(meta.get("callTitle"), 300)
        text = f"{title}. {call or ''} {description or ''}"
        cand = Candidate(
            key=url,
            title=title,
            type=_level(f"{title} {call or ''} {text_of(meta.get('typesOfAction')) or ''}"),
            country="EU",
            description=description,
            funding_type="unknown",  # inferred from the call text by extract.enrich_candidate
            amount_text=_budget(meta),
            amount_value=budget or None,
            amount_currency="EUR" if budget else None,
            degree_levels=nz.degree_levels(text),
            deadlines=deadlines,
        )
        extract.enrich_candidate(cand, text)
        ident = text_of(meta.get("identifier"), 100)
        if ident:
            cand.evidence["identifier"] = ident
        if deadlines:
            cand.evidence["deadline"] = ", ".join(d.date.isoformat() for d in deadlines if d.date)
        out.append(cand)
    return out


def fetch_all(
    http: FeedHttp, *, max_pages: int = DEFAULT_MAX_PAGES, text: str = TEXT
) -> list[Candidate]:
    out: list[Candidate] = []
    seen: set[str] = set()
    for page in range(1, min(max_pages, DEFAULT_MAX_PAGES) + 1):
        body = http.post_json(
            page_url(page, text),
            files={
                "query": json.dumps(QUERY),
                "languages": json.dumps(["en"]),
                "sort": json.dumps(SORT),
            },
        )
        data = load_json(body)
        results = _results(data)
        for c in _candidates(results, dt.date.today()):
            if c.key not in seen:
                seen.add(c.key)
                out.append(c)
        if not results or len(out) >= MAX_ITEMS:
            break
        total = as_dict(data).get("totalResults")
        if isinstance(total, int) and page * PAGE_SIZE >= total:
            break
    return out[:MAX_ITEMS]
