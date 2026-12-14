"""Offline parser tests: one saved sample page per default source."""

import datetime as dt
from pathlib import Path

import pytest

from mrscholar_backend.collect.candidate import ParseError, finalize
from mrscholar_backend.collect.parsers import PARSERS
from mrscholar_backend.collect.registry import DEFAULT_SOURCES

FIX = Path(__file__).parent / "fixtures" / "collect"


def parse(d):
    cands = PARSERS[d.parser]((FIX / d.fixture).read_bytes(), d.context())
    return [c for c in (finalize(c) for c in cands) if c]


def test_at_least_15_sources_with_fixtures():
    assert len(DEFAULT_SOURCES) >= 15
    assert len({d.url for d in DEFAULT_SOURCES}) == len(DEFAULT_SOURCES)
    for d in DEFAULT_SOURCES:
        assert (FIX / d.fixture).is_file()
        assert d.url.startswith("https://")


@pytest.mark.parametrize("d", DEFAULT_SOURCES, ids=lambda d: d.key)
def test_source_parses(d):
    cands = parse(d)
    assert cands
    for c in cands:
        assert c.title and len(c.title) <= 500
        assert c.key.startswith("http")
        assert c.country == d.country
        assert "\x00" not in c.title


EXPECT = {
    "nsf_funding": {"deadline": dt.date(2026, 12, 15)},
    "eiffel": {"deadline": dt.date(2027, 1, 6)},
    "erasmus_mundus": {"funding": "full"},
    "hungaricum": {"funding": "full"},
    "gks": {"funding": "full", "amount": "KRW"},
    "vanier": {"amount": "$50,000"},
    "swiss_excellence": {"amount": "CHF"},
    "nl_scholarship": {"amount": "5,000"},
}


@pytest.mark.parametrize("key", EXPECT)
def test_extracted_values(key):
    d = next(x for x in DEFAULT_SOURCES if x.key == key)
    c = parse(d)[0]
    exp = EXPECT[key]
    if "deadline" in exp:
        assert exp["deadline"] in [x.date for x in c.deadlines]
    if "funding" in exp:
        assert c.funding_type == exp["funding"]
    if "amount" in exp:
        assert exp["amount"] in (c.amount_text or "")


def test_listing_and_feed_sources_yield_many():
    by = {d.key: len(parse(d)) for d in DEFAULT_SOURCES}
    assert by["commonwealth"] >= 3
    assert by["ukri_opportunities"] >= 10
    assert by["nsf_funding"] >= 2


def test_fee_is_not_invented():
    for d in DEFAULT_SOURCES:
        for c in parse(d):
            assert c.app_fee_amount in (None, 0.0) or c.app_fee_amount > 0
            if c.app_fee_amount == 0.0:
                assert "fee" in " ".join(c.evidence.values()).lower()


def test_malformed_inputs():
    d = next(x for x in DEFAULT_SOURCES if x.parser == "feed")
    with pytest.raises(ParseError):
        PARSERS["feed"](b"<html><body>not a feed</body></html>", d.context())
    with pytest.raises(ParseError):
        PARSERS["feed"](b"<rss><channel><item><title>x", d.context())
    with pytest.raises(ParseError):
        PARSERS["page"](b"", d.context())
    page = next(x for x in DEFAULT_SOURCES if x.parser == "page")
    html = b"<html><body><h1>Title\x00 with NUL</h1><p>Deadline: 31 February 2027. \x00</p></body>"
    c = finalize(PARSERS["page"](html, page.context())[0])
    assert c and "\x00" not in c.title
    assert all(x.date is None or x.date.year < 2100 for x in c.deadlines)
    assert PARSERS["page"](
        b"<<<>>><div", page.context()
    )  # garbage HTML still parses or raises ParseError
