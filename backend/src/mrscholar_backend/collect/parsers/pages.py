"""HTML parsers: a single programme page, and a WordPress-style list of posts."""

from urllib.parse import urljoin

from .. import normalize as nz
from ..candidate import (
    MAX_CANDIDATES_PER_SOURCE,
    Candidate,
    Deadline,
    ParseContext,
    ParseError,
    safe_http_url,
)
from ..htmlutil import main_text, meta, node_text, page_title, parse_html

DESCRIPTION_FALLBACK_CHARS = 600


def _decode(content: bytes | str) -> str:
    if isinstance(content, str):
        return content
    return content.decode("utf-8", errors="replace")


def _evidence_sentence(text: str, predicate) -> str | None:
    return next((s for s in nz.sentences(text) if len(s) < 600 and predicate(s)), None)


def _fill_from_text(cand: Candidate, text: str, ctx: ParseContext) -> None:
    """Fields that come from reading the sentences of the page."""
    cand.degree_levels = list(ctx.degree_hint) or nz.degree_levels(text)
    cand.funding_type = nz.funding_type(text)
    if cand.funding_type != "unknown":
        ev = _evidence_sentence(text, lambda s: nz.funding_type(s) == cand.funding_type)
        if ev:
            cand.evidence["funding_type"] = ev
    cand.amount_text = nz.amount_text(text)
    fee = nz.fee_info(text)
    cand.app_fee_amount, cand.app_fee_currency = fee.amount, fee.currency
    cand.fee_waiver, cand.fee_waiver_text = fee.waiver, fee.waiver_text
    if fee.amount is not None:
        ev = _evidence_sentence(text, lambda s: "fee" in s.lower())
        if ev:
            cand.evidence["app_fee"] = ev
    for d in nz.find_deadlines(text):
        cand.deadlines.append(Deadline(d.date, d.is_rolling, d.note))
    if cand.deadlines and cand.deadlines[0].note:
        cand.evidence["deadline"] = cand.deadlines[0].note


def parse_page(content: bytes | str, ctx: ParseContext) -> list[Candidate]:
    """One page describes one opportunity (programme overview pages, funding pages)."""
    html = _decode(content)
    tree = parse_html(html)
    title = ctx.title or page_title(tree, ctx.title_from)
    if not title:
        raise ParseError("page has no title")
    text = main_text(html)
    description = meta(
        tree, 'meta[name="description"]', 'meta[property="og:description"]'
    ) or nz.clean(text, DESCRIPTION_FALLBACK_CHARS)
    cand = Candidate(
        key=ctx.url,
        title=title,
        type=ctx.type,
        country=ctx.country,
        description=description,
        official_url=ctx.url,
    )
    _fill_from_text(cand, f"{title}. {text}", ctx)
    return [cand]


def parse_wp_posts(content: bytes | str, ctx: ParseContext) -> list[Candidate]:
    """An archive page of ``<article>`` posts with a linked heading and an excerpt."""
    tree = parse_html(_decode(content))
    out: list[Candidate] = []
    for article in tree.css("article")[:MAX_CANDIDATES_PER_SOURCE]:
        link = article.css_first("h2 a[href], h3 a[href]")
        if link is None:
            continue
        href = safe_http_url(urljoin(ctx.url, link.attributes.get("href") or ""))
        title = node_text(link)
        if not href or not title:
            continue
        excerpt_node = article.css_first(".post-content-inner p, .entry-content p")
        excerpt = node_text(excerpt_node) if excerpt_node is not None else ""
        cand = Candidate(
            key=href,
            title=title,
            type=ctx.type,
            country=ctx.country,
            description=excerpt or None,
            official_url=href,
        )
        _fill_from_text(cand, f"{title}. {excerpt}", ctx)
        out.append(cand)
    if not out:
        raise ParseError("no posts found")
    return out
