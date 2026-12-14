"""What a parser returns: one record per opportunity found on a page or in a feed."""

from dataclasses import dataclass, field
from urllib.parse import urldefrag, urlsplit

from . import normalize as nz

MAX_CANDIDATES_PER_SOURCE = 500


class ParseError(Exception):
    """The content is not what the parser expects (malformed feed, not HTML, ...)."""


@dataclass
class Deadline:
    date: object | None = None  # datetime.date
    is_rolling: bool = False
    note: str | None = None
    round: str | None = None


@dataclass
class Candidate:
    key: str  # stable per source: the opportunity URL without fragment
    title: str
    type: str = "scholarship"
    country: str | None = None
    description: str | None = None
    degree_levels: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    funding_type: str = "unknown"
    amount_text: str | None = None
    intake: str | None = None
    app_fee_amount: float | None = None
    app_fee_currency: str | None = None
    fee_waiver: bool = False
    fee_waiver_text: str | None = None
    official_url: str | None = None
    deadlines: list[Deadline] = field(default_factory=list)
    evidence: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ParseContext:
    """Per-source settings a parser may use."""

    url: str
    country: str | None = None
    type: str = "scholarship"
    degree_hint: tuple[str, ...] = ()
    title_from: str = "h1"  # h1 | title | og
    title: str | None = None  # fixed official title for pages whose own heading is generic


def safe_http_url(url: str | None) -> str | None:
    """Absolute http(s) URL without fragment, <= 2048 chars, no whitespace; else None."""
    if not url:
        return None
    url = urldefrag(url.strip())[0]
    if len(url) > nz.MAX_URL or any(ord(c) < 32 or c.isspace() for c in url):
        return None
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    return url


def finalize(c: Candidate) -> Candidate | None:
    """Clamp every field to the schema limits. Returns None when the candidate is unusable."""
    title = nz.clean(c.title, nz.MAX_TITLE)
    key = safe_http_url(c.key)
    if not title or not key:
        return None
    c.title, c.key = title, key
    c.official_url = safe_http_url(c.official_url) or key
    c.description = nz.clean(c.description, nz.MAX_TEXT)
    c.amount_text = nz.clean(c.amount_text, nz.MAX_SHORT)
    c.intake = nz.clean(c.intake, nz.MAX_SHORT)
    c.fee_waiver_text = nz.clean(c.fee_waiver_text, nz.MAX_TEXT)
    c.country = nz.country_code(c.country)
    c.degree_levels = list(dict.fromkeys(c.degree_levels))[:20]
    c.fields = [f for f in (nz.clean(x, nz.MAX_SHORT) for x in c.fields) if f][:50]
    if c.app_fee_currency:
        cur = c.app_fee_currency.strip().upper()
        c.app_fee_currency = cur if len(cur) == 3 and cur.isalpha() else None
    if c.app_fee_amount is not None and not (0 <= c.app_fee_amount <= 1e9):
        c.app_fee_amount = None
    c.deadlines = [
        Deadline(d.date, d.is_rolling, nz.clean(d.note, 500), nz.clean(d.round, nz.MAX_SHORT))
        for d in c.deadlines[:20]
    ]
    c.evidence = {
        k: v for k, v in ((k, nz.clean(v, 300)) for k, v in list(c.evidence.items())[:20]) if v
    }
    return c
