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
    amount_value: float | None = None
    amount_currency: str | None = None
    intake: str | None = None
    eligibility: dict = field(default_factory=dict)
    english_tests: dict = field(default_factory=dict)
    documents: list[str] = field(default_factory=list)
    how_to_apply: str | None = None
    apply_url: str | None = None
    duration: str | None = None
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


MAX_HOW_TO_APPLY = 2_000
ELIGIBILITY_KEYS = (
    "nationalities",
    "min_gpa",
    "degree_required",
    "age_limit",
    "work_experience",
    "notes",
)


def _currency(value: str | None) -> str | None:
    if not value:
        return None
    cur = value.strip().upper()
    return cur if len(cur) == 3 and cur.isascii() and cur.isalpha() else None


def _clamp_eligibility(raw: object) -> dict:
    """Keep known keys only, as short clean strings (or lists of them)."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for key in ELIGIBILITY_KEYS:
        value = raw.get(key)
        if isinstance(value, list):
            items = [x for x in (nz.clean(i, 220) for i in value[:30] if isinstance(i, str)) if x]
            if items:
                out[key] = items[:30]
        elif isinstance(value, str):
            text = nz.clean(value, 220)
            if text:
                out[key] = text
    return out


def _clamp_tests(raw: object) -> dict:
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    for name, value in list(raw.items())[:10]:
        label = nz.clean(name, 30) if isinstance(name, str) else None
        if label and isinstance(value, (int, float)) and not isinstance(value, bool):
            if 0 < value < 1000:
                out[label] = value
    return out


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
    c.duration = nz.clean(c.duration, nz.MAX_SHORT)
    c.how_to_apply = nz.clean(c.how_to_apply, MAX_HOW_TO_APPLY)
    c.apply_url = safe_http_url(c.apply_url)
    if c.apply_url == c.key:
        c.apply_url = None
    c.amount_currency = _currency(c.amount_currency)
    if c.amount_value is not None and not (0 < c.amount_value < 1e12):
        c.amount_value = None
    if c.amount_value is None:
        c.amount_currency = None
    c.eligibility = _clamp_eligibility(c.eligibility)
    c.english_tests = _clamp_tests(c.english_tests)
    c.documents = [d for d in (nz.clean(x, 100) for x in c.documents[:30]) if d]
    c.documents = list(dict.fromkeys(c.documents))[:20]
    c.fee_waiver_text = nz.clean(c.fee_waiver_text, nz.MAX_TEXT)
    c.country = nz.country_code(c.country)
    c.degree_levels = list(dict.fromkeys(c.degree_levels))[:20]
    c.fields = [f for f in (nz.clean(x, nz.MAX_SHORT) for x in c.fields) if f][:50]
    c.app_fee_currency = _currency(c.app_fee_currency)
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
