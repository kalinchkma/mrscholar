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


def strip_control(value: str) -> str:
    """Remove control characters (including NUL) but keep newlines and tabs."""
    return _CONTROL.sub("", value)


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
_ISO2 = re.compile(r"^[A-Za-z]{2}$")
_ALIASES = {
    "us": "US", "u s": "US", "u s a": "US", "united states of america": "US", "america": "US",
    "uk": "GB", "u k": "GB", "great britain": "GB", "britain": "GB", "wales": "GB",
    "northern ireland": "GB", "uae": "AE", "eu": "EU", "e u": "EU",
    "european union": "EU", "europe": "EU", "pan-european": "EU", "south korea": "KR",
    "russia": "RU", "vietnam": "VN", "iran": "IR", "czech republic": "CZ", "ivory coast": "CI",
}  # fmt: skip
_NAME_TO_CODE: dict[str, str] | None = None
_CODES_SET: frozenset[str] = frozenset()
_NON_ALNUM = re.compile(r"[^a-z0-9\u00c0-\uffff-]+")


def _country_key(value: str) -> str:
    """Lowercase, dots/commas/'the' removed: 'U.S.' -> 'u s', 'The Netherlands' -> 'netherlands'."""
    key = _NON_ALNUM.sub(" ", value.lower()).strip()
    return key.removeprefix("the ") if key.startswith("the ") else key


def _country_tables() -> dict[str, str]:
    global _NAME_TO_CODE, _CODES_SET
    if _NAME_TO_CODE is None:
        from ..vocab_data import COUNTRIES as VOCAB

        table = {_country_key(c["name"]): c["code"] for c in VOCAB}
        _CODES_SET = frozenset(c["code"] for c in VOCAB)
        for name, code in COUNTRIES.items():
            table[_country_key(name)] = code
        for name, code in _ALIASES.items():
            table[_country_key(name)] = code
        _NAME_TO_CODE = table
    return _NAME_TO_CODE


def country_code(value: str | None) -> str | None:
    """ISO-3166 alpha-2 for a country name, alias or code (EU for Europe-wide), else None."""
    if not value:
        return None
    v = _CONTROL.sub("", value).strip()
    if not v or len(v) > MAX_SHORT:
        return None
    table = _country_tables()
    code = table.get(_country_key(v))
    if code:
        return code
    if _ISO2.match(v) and v.upper() in _CODES_SET:
        return v.upper()
    return None


def normalize_country(value: str | None) -> str | None:
    """The ISO code when the value is a known country; otherwise the cleaned value as given."""
    if value is None:
        return None
    return country_code(value) or clean(value, MAX_SHORT)


# --------------------------------------------------------------------------- fields

_FIELD_GROUPS: dict[str, tuple[str, ...]] = {
    "Computer Science": (
        "cs",
        "computing",
        "informatics",
        "artificial intelligence",
        "ai",
        "machine learning",
        "data science",
        "software engineering",
        "it",
        "information technology",
        "cybersecurity",
    ),
    "Mathematics": (
        "maths",
        "math",
        "statistics",
        "applied mathematics",
    ),
    "Physics and Astronomy": (
        "physics",
        "astronomy",
        "astrophysics",
    ),
    "Agricultural and Biological Sciences": (
        "biology",
        "life sciences",
        "agriculture",
        "ecology",
    ),
    "Biochemistry, Genetics and Molecular Biology": (
        "biochemistry",
        "genetics",
        "molecular biology",
        "biotechnology",
    ),
    "Business, Management and Accounting": (
        "business",
        "management",
        "accounting",
        "mba",
    ),
    "Economics, Econometrics and Finance": (
        "economics",
        "finance",
        "econometrics",
    ),
    "Arts and Humanities": (
        "humanities",
        "arts",
        "history",
        "philosophy",
        "literature",
        "linguistics",
        "languages",
    ),
    "Social Sciences": (
        "social science",
        "social sciences",
        "law",
        "sociology",
        "political science",
        "international relations",
        "public policy",
        "education",
        "anthropology",
    ),
    "Engineering": (
        "engineering and technology",
        "mechanical engineering",
        "civil engineering",
        "electrical engineering",
    ),
    "Environmental Science": (
        "environment",
        "environmental studies",
        "climate science",
        "sustainability",
    ),
    "Earth and Planetary Sciences": (
        "earth sciences",
        "geology",
        "geosciences",
    ),
    "Medicine": (
        "health",
        "health sciences",
        "medical sciences",
        "medical",
        "public health",
        "biomedical sciences",
    ),
    "Pharmacology, Toxicology and Pharmaceutics": (
        "pharmacy",
        "pharmacology",
    ),
    "Materials Science": (
        "materials",
        "nanotechnology",
    ),
    "Immunology and Microbiology": (
        "microbiology",
        "immunology",
    ),
    "Chemistry": ("chemical sciences",),
    "Neuroscience": ("neurosciences",),
    "Energy": ("renewable energy",),
    "Veterinary": ("veterinary medicine",),
}
_FIELD_SYNONYMS: dict[str, str] = {k: v for v, ks in _FIELD_GROUPS.items() for k in ks}
_FIELD_TABLE: dict[str, str] | None = None


def _field_key(value: str) -> str:
    return _WS.sub(" ", value.lower().replace("&", " and ")).strip()


def _field_table() -> dict[str, str]:
    global _FIELD_TABLE
    if _FIELD_TABLE is None:
        from ..vocab_data import FIELDS

        table: dict[str, str] = {}
        for f in FIELDS:
            table[_field_key(f["name"])] = f["name"]
            for sf in f["subfields"]:
                table.setdefault(_field_key(sf["name"]), sf["name"])
        for syn, name in _FIELD_SYNONYMS.items():
            table[_field_key(syn)] = name
        _FIELD_TABLE = table
    return _FIELD_TABLE


def normalize_field(value: str | None) -> str | None:
    """Canonical vocabulary field name for a name or synonym; unknown kept as given."""
    text = clean(value, MAX_SHORT)
    if text is None:
        return None
    return _field_table().get(_field_key(text), text)


def normalize_fields(values: list[str] | None) -> list[str]:
    """Normalise every entry, drop blanks and duplicates, keep order."""
    out = [f for f in (normalize_field(v) for v in (values or []) if isinstance(v, str)) if f]
    return list(dict.fromkeys(out))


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
    r"(?<!not )(?<!non-)fully[- ]funded|full(?:y)? (?:scholarship|funding|financial support)|"
    r"full tuition (?:fee )?(?:waiver|coverage)|covers? (?:all|full) (?:tuition|costs|expenses)|"
    r"full tuition (?:fees? )?(?:and|plus|\+|&|,) (?:a )?(?:living|monthly|stipend|maintenance|"
    r"travel|accommodation)|all expenses paid|full-ride|full scholarships?",
    re.I,
)
_PARTIAL = re.compile(
    r"partial(?:ly)?[- ](?:funded|scholarship|funding)|part-funded|contribution towards|"
    r"partial (?:tuition|waiver|award|support|coverage)|partially (?:covers?|covered)",
    re.I,
)
_TUITION = re.compile(r"tuition (?:fee|fees|waiver)|tuition-free|free tuition", re.I)
_STIPEND = re.compile(
    r"stipend|monthly allowance|living allowance|maintenance allowance|living expenses covered",
    re.I,
)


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
    r"no (?:application )?fees?\b(?: is| are)?(?: (?:required|charged|payable))?|"
    r"free to apply|applying is free|free application|application is free|"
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


# Bounded number patterns: no nested open-ended quantifiers, so no catastrophic backtracking.
_NUM = r"(?:\d{1,3}(?:,\d{3}){1,4}(?:\.\d{1,2})?|\d{1,12}(?:\.\d{1,2})?)(?!\d)"
_MULT = r"(?:[kKmM]\b|\s(?:million|thousand)\b)?"
_PERIOD = r"(?:\s?(?:per|/|a)\s?(?:month|year|annum|week))?"
_AMOUNT = re.compile(
    rf"(?:[$£€¥]|\b{_CODES}\s)\s?(?:{_NUM}){_MULT}"
    rf"(?:\s?(?:-|–|—|to)\s?(?:[$£€¥]|{_CODES}\s?)?\s?(?:{_NUM}){_MULT})?{_PERIOD}"
)
_AMOUNT_TRAIL = re.compile(rf"\b(?:{_NUM}){_MULT}\s?{_CODES}\b{_PERIOD}")
_MONEY = re.compile(
    rf"(?:(?P<sym>[$£€¥])|\b(?P<code>{_CODES})\s?)\s?(?P<num>{_NUM})(?P<mult>{_MULT})"
)
_MONEY_TRAIL = re.compile(rf"\b(?P<num>{_NUM})(?P<mult>{_MULT})\s?(?P<code>{_CODES})\b")
_MULTIPLIERS = {"k": 1e3, "m": 1e6, "million": 1e6, "thousand": 1e3}
MAX_AMOUNT = 1e12
MAX_AMOUNT_SCAN = 5_000
MAX_AMOUNT_MATCHES = 20


def amount_text(text: str) -> str | None:
    text = text[:MAX_TEXT]
    m = _AMOUNT.search(text) or _AMOUNT_TRAIL.search(text)
    return clean(m.group(0), MAX_SHORT) if m else None


@dataclass(frozen=True)
class Amount:
    value: float
    currency: str


def parse_amount(text: str | None) -> Amount | None:
    """The largest money figure in ``text`` (so a range gives its upper end), with its currency.

    Handles $, £, €, ¥ and ISO codes before or after the number, thousands separators and
    k/M/million suffixes. Returns None for anything that is not a plausible amount.
    """
    if not text:
        return None
    text = strip_control(text)[:MAX_AMOUNT_SCAN]
    best: Amount | None = None
    seen = 0
    for pat in (_MONEY, _MONEY_TRAIL):
        for m in pat.finditer(text):
            seen += 1
            if seen > MAX_AMOUNT_MATCHES:
                break
            try:
                value = float(m.group("num").replace(",", ""))
            except ValueError:
                continue
            mult = (m.group("mult") or "").strip().lower()
            value *= _MULTIPLIERS.get(mult, 1.0)
            groups = m.groupdict()
            code = _SYMBOLS.get(groups.get("sym") or "") or (groups.get("code") or "").upper()
            if not code or not (0 < value < MAX_AMOUNT):
                continue
            if best is None or value > best.value:
                best = Amount(value, code)
    return best
