"""Parser registry: ``parser_key`` on a source selects the function that reads its content."""

from collections.abc import Callable

from ..candidate import Candidate, ParseContext, ParseError
from .feeds import parse_feed
from .pages import parse_page, parse_wp_posts

ParserFn = Callable[[bytes | str, ParseContext], list[Candidate]]

PARSERS: dict[str, ParserFn] = {
    "feed": parse_feed,
    "page": parse_page,
    "wp_posts": parse_wp_posts,
}


def get_parser(parser_key: str | None, kind: str) -> ParserFn:
    """Named parser, else the generic one for the source kind (custom sources)."""
    if parser_key and parser_key in PARSERS:
        return PARSERS[parser_key]
    if kind in ("rss", "api"):
        return parse_feed
    return parse_page


__all__ = ["PARSERS", "ParseError", "ParserFn", "get_parser"]
