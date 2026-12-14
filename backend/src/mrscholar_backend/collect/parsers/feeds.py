"""RSS / Atom feeds (feedparser). Each entry becomes one candidate."""

import feedparser
from selectolax.lexbor import LexborHTMLParser

from .. import normalize as nz
from ..candidate import (
    MAX_CANDIDATES_PER_SOURCE,
    Candidate,
    Deadline,
    ParseContext,
    ParseError,
    safe_http_url,
)
from ..htmlutil import node_text


def _plain(html: str | None) -> str:
    if not html:
        return ""
    try:
        tree = LexborHTMLParser(f"<div>{html}</div>")
    except Exception:
        return nz.clean(html) or ""
    return node_text(tree.body) if tree.body is not None else ""


def parse_feed(content: bytes | str, ctx: ParseContext) -> list[Candidate]:
    parsed = feedparser.parse(content)
    if not parsed.get("version"):
        raise ParseError("not an RSS or Atom feed")
    if parsed.get("bozo") and not parsed.entries:
        raise ParseError("malformed feed")
    out: list[Candidate] = []
    for entry in parsed.entries[:MAX_CANDIDATES_PER_SOURCE]:
        link = safe_http_url(entry.get("link"))
        title = nz.clean(entry.get("title"), nz.MAX_TITLE)
        if not link or not title:
            continue
        summary = _plain(entry.get("summary") or entry.get("description"))
        text = f"{title}. {summary}"
        cand = Candidate(
            key=link,
            title=title,
            type=ctx.type,
            country=ctx.country,
            description=summary or None,
            degree_levels=list(ctx.degree_hint) or nz.degree_levels(text),
            funding_type=nz.funding_type(text),
            amount_text=nz.amount_text(text),
        )
        fee = nz.fee_info(text)
        cand.app_fee_amount, cand.app_fee_currency = fee.amount, fee.currency
        cand.fee_waiver, cand.fee_waiver_text = fee.waiver, fee.waiver_text
        for d in nz.find_deadlines(text):
            cand.deadlines.append(Deadline(d.date, d.is_rolling, d.note))
            cand.evidence.setdefault("deadline", d.note or "")
        out.append(cand)
    if not out and parsed.get("bozo"):
        raise ParseError("malformed feed")
    return out
