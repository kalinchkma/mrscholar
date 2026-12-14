"""Small HTML helpers on top of selectolax (lexbor) and trafilatura."""

import re

import trafilatura
from selectolax.lexbor import LexborHTMLParser

from . import normalize as nz
from .candidate import ParseError

MAX_HTML_CHARS = 8_000_000
_NOISE_TAGS = ["script", "style", "noscript", "svg", "iframe", "template"]


def parse_html(html: str) -> LexborHTMLParser:
    if not html or not html.strip():
        raise ParseError("empty document")
    if len(html) > MAX_HTML_CHARS:
        raise ParseError("document too large")
    try:
        tree = LexborHTMLParser(html)
    except Exception as exc:  # selectolax raises plain exceptions on unparsable input
        raise ParseError("cannot parse HTML") from exc
    if tree.body is None:
        raise ParseError("no HTML body")
    return tree


def meta(tree: LexborHTMLParser, *selectors: str) -> str | None:
    for sel in selectors:
        node = tree.css_first(sel)
        if node is not None:
            value = nz.clean(node.attributes.get("content"))
            if value:
                return value
    return None


def node_text(node) -> str:
    return nz.clean(node.text(separator=" ", strip=True)) or ""


def body_text(tree: LexborHTMLParser) -> str:
    """Visible text with scripts and styles removed (also used for change detection)."""
    tree.strip_tags(_NOISE_TAGS)
    body = tree.body
    return nz.clean(body.text(separator=" ", strip=True), 5_000_000) or "" if body else ""


def main_text(html: str) -> str:
    """Main article text via trafilatura; falls back to the visible body text."""
    try:
        extracted = trafilatura.extract(
            html, include_comments=False, include_tables=True, favor_recall=True
        )
    except Exception:
        extracted = None
    if extracted and len(extracted) > 200:
        return _CTRL.sub("", extracted)
    tree = parse_html(html)
    return body_text(tree)


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def page_title(tree: LexborHTMLParser, prefer: str = "h1") -> str | None:
    h1 = next((node_text(n) for n in tree.css("h1") if node_text(n)), None)
    og = meta(tree, 'meta[property="og:title"]')
    title_tag = tree.css_first("title")
    title = node_text(title_tag) if title_tag is not None else None
    order = {"h1": (h1, og, title), "og": (og, h1, title), "title": (title, og, h1)}[prefer]
    for candidate in order:
        if candidate:
            return re.split(r"\s+[|｜]\s+", candidate)[0].strip() or None
    return None
