"""Keyword filtering of URLs and validation scoring of fetched pages."""

import re
from urllib.parse import unquote, urlsplit

from selectolax.lexbor import LexborHTMLParser

from ..candidate import ParseError
from ..htmlutil import node_text, page_title, parse_html

# Multilingual stems matched against the lower-cased URL path (and page title / h1).
KEYWORDS = (
    "scholarship", "funding", "fellowship", "studentship", "bursar", "financial-aid",
    "financial aid", "tuition", "fees", "stipend", "grant", "assistantship", "phd",
    "doctoral", "postgraduate", "graduate", "bourse", "financement", "beca", "financiaci",
    "stipendi", "borsa", "finanzierung", "bolsa", "beurs", "studiebidrag", "stipendium",
    "förderung", "foerderung", "奖学金", "助学金", "奨学金", "장학금", "стипенд", "منح",
)  # fmt: skip
PATH_KEYWORDS = (
    "/funding", "/scholarship", "/fees", "/studentship", "/graduate/funding", "/financial-aid",
    "/fellowship", "/bursar", "/bourse", "/beca", "/stipend", "/finanzierung", "/borsa",
    "/postgraduate/fees", "/phd", "/tuition",
)  # fmt: skip
NEGATIVE_PATH = (
    "/news", "/blog", "/event", "/press", "/media", "/archive", "/people", "/staff",
    "/profile", "/login", "/search", "/tag/", "/category/", "/author", "/calendar",
)  # fmt: skip
SKIP_EXT = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".zip", ".doc", ".docx", ".xls", ".xlsx",
    ".ppt", ".pptx", ".mp4", ".mp3", ".css", ".js", ".xml", ".gz",
)  # fmt: skip

# Probed when there is no usable sitemap.
COMMON_PATHS = (
    "/funding", "/scholarships", "/study/fees-and-funding", "/admissions/funding",
    "/graduate/funding", "/fees-funding", "/financial-aid", "/international/scholarships",
)  # fmt: skip

_MONEY = re.compile(
    r"(?:[£€$¥]\s?\d[\d,.]*|\b\d[\d,.]*\s?(?:usd|eur|gbp|cad|aud|chf|sek|nok|dkk|jpy|cny|rmb)\b)",
    re.I,
)
_DEADLINE = re.compile(
    r"(?:deadline|closing date|apply by|applications? close|bewerbungsfrist|date limite|"
    r"fecha l[ií]mite|plazo|scadenza|截止|締切|마감)",
    re.I,
)
_DATE = re.compile(
    r"(?:\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"
    r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b"
    r"|\b20\d\d-\d\d-\d\d\b|\b\d{1,2}[./]\d{1,2}[./]20\d\d\b|20\d\d年\d{1,2}月)",
    re.I,
)
_APPLY = re.compile(
    r"(?:\bapply\b|application|how to apply|bewerb|postuler|candidatur|solicitar|inscri|"
    r"申请|申請|応募|지원)",
    re.I,
)
THRESHOLD = 0.5


def url_score(url: str) -> float:
    """Heuristic 0..1 relevance of a URL; 0 means not worth fetching."""
    path = unquote(urlsplit(url).path).lower()
    if not path or path.endswith(SKIP_EXT):
        return 0.0
    if any(n in path for n in NEGATIVE_PATH):
        return 0.0
    score = 0.0
    if any(k in path for k in PATH_KEYWORDS):
        score += 0.6
    hits = sum(1 for k in KEYWORDS if k in path)
    score += min(hits, 3) * 0.1
    if score == 0.0:
        return 0.0
    depth = path.strip("/").count("/")
    return max(0.05, score - 0.03 * max(0, depth - 2))


def rank_urls(urls: list[str], limit: int) -> list[str]:
    scored = [(url_score(u), -len(u), u) for u in urls]
    scored = [t for t in scored if t[0] > 0]
    scored.sort(reverse=True)
    return [u for _, _, u in scored[:limit]]


def _has_keyword(text: str) -> bool:
    low = text.lower()
    return any(k in low for k in KEYWORDS)


def score_page(html: str, url: str) -> tuple[float, str | None]:
    """Return (confidence 0..1, title). Confidence is 0 when the page cannot be read."""
    try:
        tree: LexborHTMLParser = parse_html(html)
    except ParseError:
        return 0.0, None
    title = page_title(tree)
    h1 = next((node_text(n) for n in tree.css("h1") if node_text(n)), "")
    score = 0.0
    if _has_keyword(h1):
        score += 0.25
    if title and _has_keyword(title):
        score += 0.15
    for n in tree.css("script,style,noscript,svg"):
        n.decompose()
    text = tree.body.text(separator=" ", strip=True)[:300_000] if tree.body else ""
    if _MONEY.search(text):
        score += 0.2
    m = _DEADLINE.search(text)
    if m and _DATE.search(text[max(0, m.start() - 80) : m.end() + 160]):
        score += 0.2
    elif m or _DATE.search(text):
        score += 0.05
    for a in tree.css("a[href]"):
        if _APPLY.search(node_text(a)):
            score += 0.15
            break
    score += min(url_score(url), 0.6) * 0.15
    return round(min(score, 1.0), 3), (title[:300] if title else None)
