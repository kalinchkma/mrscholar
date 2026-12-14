"""Turn messy page text into clean field values (dates, countries, levels, funding, fees)."""

import datetime as dt
import re
from dataclasses import dataclass

import dateparser

# Schema limits (see schemas.py): longer strings are truncated, never rejected.
MAX_TITLE = 500
MAX_SHORT = 200
MAX_TEXT = 20_000
MAX_URL = 2048

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS = re.compile(r"\s+")


def clean(value: str | None, limit: int = MAX_TEXT) -> str | None:
    """Strip control characters (including NUL), collapse whitespace, truncate."""
    if value is None:
        return None
    text = _WS.sub(" ", _CONTROL.sub("", value)).strip()
    if not text:
        return None
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


# --------------------------------------------------------------------------- dates

_MONTHS = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_DATE_PATTERNS = [
    # 15 January 2027, 15th Jan 2027
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTHS}\.?,?\s+\d{{4}}\b", re.I),
    # January 15, 2027
    re.compile(rf"\b{_MONTHS}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}\b", re.I),
    # 2027-01-15
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    # Korean government style '26.5.20 (two-digit year, dot separated)
    re.compile(r"'(\d{2})\.(\d{1,2})\.(\d{1,2})\b"),
]
_DEADLINE_WORDS = re.compile(
    r"deadline|closing date|closes?\b|apply by|due date|application period|"
    r"applications? (?:must|should) be|reception of applications|submission",
    re.I,
)
_ROLLING = re.compile(r"\brolling (?:basis|admission|deadline|applications?)|\bno deadline\b", re.I)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")

MIN_YEAR = 2000
MAX_YEARS_AHEAD = 5


@dataclass(frozen=True)
class FoundDeadline:
    date: dt.date | None
    is_rolling: bool
    note: str | None


def parse_date(text: str | None, *, today: dt.date | None = None) -> dt.date | None:
    """Parse one date string. Returns None for anything invalid or implausible; never raises."""
    if not text:
        return None
    text = _CONTROL.sub("", text).strip()
    if not text or len(text) > 60:
        return None
    today = today or dt.date.today()
    m = re.fullmatch(r"'(\d{2})\.(\d{1,2})\.(\d{1,2})", text)
    try:
        if m:
            parsed = dt.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
        else:
            result = dateparser.parse(
                text,
                languages=["en"],
                settings={
                    "PREFER_DAY_OF_MONTH": "first",
                    "RETURN_AS_TIMEZONE_AWARE": False,
                    "STRICT_PARSING": False,
                },
            )
            if result is None:
                return None
            parsed = result.date()
    except (ValueError, OverflowError, TypeError):
        return None
    if parsed.year < MIN_YEAR or parsed.year > today.year + MAX_YEARS_AHEAD:
        return None
    return parsed


def find_dates(text: str, *, today: dt.date | None = None) -> list[dt.date]:
    found: list[dt.date] = []
    for pat in _DATE_PATTERNS:
        for m in pat.finditer(text):
            d = parse_date(m.group(0), today=today)
            if d is not None and d not in found:
                found.append(d)
    return sorted(found)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if s and s.strip()]


def find_deadlines(
    text: str, *, today: dt.date | None = None, limit: int = 10
) -> list[FoundDeadline]:
    """Dates that appear in sentences talking about a deadline. 'Rolling' is recognised too."""
    out: list[FoundDeadline] = []
    seen: set[dt.date] = set()
    for sent in sentences(text):
        if len(sent) > 600 or not _DEADLINE_WORDS.search(sent):
            continue
        for d in find_dates(sent, today=today):
            if d not in seen and len(out) < limit:
                seen.add(d)
                out.append(FoundDeadline(d, False, clean(sent, 300)))
    if not out and _ROLLING.search(text):
        m = _ROLLING.search(text)
        out.append(FoundDeadline(None, True, clean(m.group(0)) if m else None))
    return out


# --------------------------------------------------------------------------- countries

COUNTRIES: dict[str, str] = {
    "united states": "US", "usa": "US", "united kingdom": "GB", "uk": "GB", "england": "GB",
    "scotland": "GB", "canada": "CA", "australia": "AU", "new zealand": "NZ", "ireland": "IE",
    "germany": "DE", "france": "FR", "netherlands": "NL", "the netherlands": "NL",
    "sweden": "SE", "denmark": "DK", "finland": "FI", "norway": "NO", "switzerland": "CH",
    "austria": "AT", "belgium": "BE", "italy": "IT", "spain": "ES", "portugal": "PT",
    "hungary": "HU", "poland": "PL", "czechia": "CZ", "czech republic": "CZ", "estonia": "EE",
    "greece": "GR", "turkey": "TR", "turkiye": "TR", "türkiye": "TR", "japan": "JP",
    "south korea": "KR", "korea": "KR", "republic of korea": "KR", "china": "CN",
    "hong kong": "HK", "taiwan": "TW", "singapore": "SG", "malaysia": "MY", "india": "IN",
    "united arab emirates": "AE", "saudi arabia": "SA", "qatar": "QA", "brazil": "BR",
    "mexico": "MX", "south africa": "ZA", "european union": "EU", "europe": "EU",
}  # fmt: skip
_ISO2 = re.compile(r"^[A-Z]{2}$")


def country_code(value: str | None) -> str | None:
    """ISO-3166 alpha-2 for a country name or code (EU for the European Union), else None."""
    if not value:
        return None
    v = _CONTROL.sub("", value).strip()
    if _ISO2.match(v):
        return v
    return COUNTRIES.get(v.lower())


# --------------------------------------------------------------------------- levels, funding

_LEVELS = [
    ("masters", re.compile(r"\bmaster'?s?\b|\bmsc\b|\bpostgraduate taught\b", re.I)),
    ("phd", re.compile(r"\bph\.?d\b|\bdoctoral\b|\bdoctorate\b|\bdphil\b", re.I)),
    ("postdoc", re.compile(r"\bpost-?doc(?:toral)?\b", re.I)),
    ("undergrad", re.compile(r"\bundergraduate\b|\bbachelor'?s?\b", re.I)),
]


def degree_levels(text: str) -> list[str]:
    return [name for name, pat in _LEVELS if pat.search(text)]


_FULL = re.compile(
    r"fully[- ]funded|full(?:y)? (?:scholarship|funding|financial support)|"
    r"full tuition (?:fee )?(?:waiver|coverage)|covers? (?:all|full) (?:tuition|costs)|"
    r"full-ride|full scholarships?",
    re.I,
)
_PARTIAL = re.compile(
    r"partial(?:ly)?[- ](?:funded|scholarship|funding)|part-funded|contribution towards", re.I
)
_TUITION = re.compile(r"tuition (?:fee|fees|waiver)|tuition-free|free tuition", re.I)
_STIPEND = re.compile(r"stipend|monthly allowance|living allowance|maintenance allowance", re.I)


def funding_type(text: str) -> str:
    """Conservative: 'unknown' unless the text says so. Matches the FundingType enum values."""
    if _FULL.search(text):
        return "full"
    if _PARTIAL.search(text):
        return "partial"
    has_tuition, has_stipend = bool(_TUITION.search(text)), bool(_STIPEND.search(text))
    if has_tuition and has_stipend:
        return "full"
    if has_tuition:
        return "tuition_only"
    if has_stipend:
        return "stipend"
    return "unknown"


# --------------------------------------------------------------------------- fees

_NO_FEE = re.compile(
    r"no (?:application )?fee(?: is (?:required|charged|payable))?|"
    r"application (?:is )?free(?: of charge)?|free of charge to apply|"
    r"there is no (?:application )?fee|application fee:? (?:is )?(?:free|none|nil|waived)|"
    r"(?:does not|do not|don't) (?:charge|require) (?:an )?application fee",
    re.I,
)
_CODES = r"(?:USD|GBP|EUR|CHF|CAD|AUD|NZD|JPY|KRW|SEK|NOK|DKK|HUF|TRY|PLN|CZK|CNY|SGD)"
_SYMBOLS = {"$": "USD", "£": "GBP", "€": "EUR", "¥": "JPY"}
_FEE_AMOUNT = [
    re.compile(
        rf"application fee[^.\d$£€¥]{{0,40}}?(?P<cur>[$£€¥]|{_CODES})\s?"
        r"(?P<amt>\d[\d,]*(?:\.\d+)?)",
        re.I,
    ),
    re.compile(
        r"(?P<cur>[$£€¥])\s?(?P<amt>\d[\d,]*(?:\.\d+)?)\s+(?:non-refundable\s+)?application fee",
        re.I,
    ),
]
_WAIVER = re.compile(r"fee waivers?|waive(?:r|d)? (?:of )?(?:the )?(?:application )?fee", re.I)


@dataclass(frozen=True)
class Fee:
    amount: float | None
    currency: str | None
    waiver: bool
    waiver_text: str | None


def fee_info(text: str) -> Fee:
    """Fee 0 only when the page says applying is free. Unknown stays None."""
    waiver_sentence = next((s for s in sentences(text) if _WAIVER.search(s)), None)
    waiver = waiver_sentence is not None
    for pat in _FEE_AMOUNT:
        m = pat.search(text)
        if m:
            cur = m.group("cur")
            code = _SYMBOLS.get(cur, cur.upper() if cur.isalpha() else None)
            try:
                amount = float(m.group("amt").replace(",", ""))
            except ValueError:
                continue
            if 0 < amount < 1e6:
                return Fee(amount, code, waiver, clean(waiver_sentence, 500))
    if _NO_FEE.search(text):
        return Fee(0.0, None, waiver, clean(waiver_sentence, 500))
    return Fee(None, None, waiver, clean(waiver_sentence, 500))


_AMOUNT = re.compile(
    rf"(?:[$£€¥]|\b{_CODES}\s)\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:per|/|a)\s?(?:month|year|annum|week))?"
)


def amount_text(text: str) -> str | None:
    m = _AMOUNT.search(text)
    return clean(m.group(0), MAX_SHORT) if m else None
