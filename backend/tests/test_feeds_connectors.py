"""Feed connector tests: fixtures and httpx.MockTransport only, no network."""

import asyncio
import datetime as dt
import json
import logging
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, select

from mrscholar_backend.collect.candidate import ParseError
from mrscholar_backend.collect.feeds import euraxess, grants_gov, run_feeds, sedia
from mrscholar_backend.collect.feeds.http import FeedHttp
from mrscholar_backend.collect.feeds.runner import FEEDS_LOCK
from mrscholar_backend.collect.fetcher import FetchError
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.models import DiscoveryRun, Opportunity, Source

FIX = Path(__file__).parent / "fixtures" / "feeds"
SECRET = "sekret-key-123456"
TODAY = dt.date(2026, 12, 14)


def resolver(_h, _p):
    return ["93.184.216.34"]


def make_http(handler, **kw):
    return FeedHttp(
        transport=httpx.MockTransport(handler),
        resolver=resolver,
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
        **kw,
    )


def read(name):
    return (FIX / name).read_bytes()


@pytest.fixture
def engine(tmp_path):
    eng = create_db_engine(Settings(data_dir=tmp_path / "d", token="t"))
    init_db(eng)
    yield eng
    eng.dispose()


# ------------------------------------------------------------------ SEDIA


def test_sedia_parse_fixture():
    got = sedia.parse_search(read("sedia_topics.json"), today=dt.date(2026, 1, 1))
    assert got
    assert all(c.key.startswith("https://") and c.country == "EU" for c in got)
    assert got[0].deadlines


def _sedia_server(seen):
    """Stand-in for the portal: ascending order serves long-closed calls first."""

    def handler(req):
        seen.append(req)
        stale = b'"order": "ASC"' in req.content
        name = "sedia_stale.json" if stale else "sedia_current.json"
        return httpx.Response(200, content=read(name), headers={"content-type": "application/json"})

    return handler


def test_sedia_stale_page_alone_keeps_nothing():
    # The old ascending-sort pages: status "open" but every deadline is in the past.
    assert sedia.parse_search(read("sedia_stale.json"), today=dt.date(2026, 12, 14)) == []


def test_sedia_requests_latest_deadlines_first_and_keeps_individual_calls(monkeypatch):
    seen = []
    got = sedia.fetch_all(make_http(_sedia_server(seen)), max_pages=1)
    assert b'"order": "DESC"' in seen[0].content
    assert "MSCA" in seen[0].url.params["text"]
    ids = {c.evidence.get("identifier") for c in got}
    assert any(i and i.startswith("HORIZON-MSCA") for i in ids)
    assert all(c.deadlines for c in got)


def test_sedia_pagination_and_item_caps(monkeypatch):
    seen = []
    big = json.dumps(
        {
            "totalResults": 10_000,
            "results": [
                {
                    "url": f"https://example.eu/t/{i}",
                    "metadata": {
                        "title": [f"T{i}"],
                        "deadlineDate": ["2999-01-01T00:00:00.000+0000"],
                    },
                }
                for i in range(100)
            ],
        }
    ).encode()

    def handler(req):
        seen.append(req)
        n = len(seen)
        body = big.replace(b"/t/", f"/{n}/".encode())
        return httpx.Response(200, content=body, headers={"content-type": "application/json"})

    got = sedia.fetch_all(make_http(handler), max_pages=50)
    assert len(seen) <= 5
    assert len(got) <= sedia.MAX_ITEMS


def test_sedia_oversized_response_rejected():
    def handler(req):
        return httpx.Response(
            200,
            content=b'{"results": [' + b"1," * 20_000_000 + b"1]}",
            headers={"content-type": "application/json"},
        )

    with pytest.raises((FetchError, ParseError)):
        sedia.fetch_all(make_http(handler), max_pages=1)


@pytest.mark.parametrize(
    "body", [b"", b"not json", b"[]", b'{"results": 5}', b"[" * 100000, b'{"results": "x"}']
)
def test_sedia_malformed(body):
    with pytest.raises(ParseError):
        sedia.parse_search(body)


def test_sedia_hostile_items_skipped():
    body = json.dumps(
        {
            "results": [
                1,
                None,
                {"url": "javascript:x", "metadata": {"title": ["t"]}},
                {"metadata": 3},
            ]
        }
    )
    assert sedia.parse_search(body) == []


def test_sedia_fetch_posts_multipart():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(
            200, content=read("sedia_topics.json"), headers={"content-type": "application/json"}
        )

    got = sedia.fetch_all(make_http(handler), max_pages=1)
    assert got
    assert seen[0].method == "POST" and "multipart/form-data" in seen[0].headers["content-type"]
    assert b"31094502" in seen[0].content


def test_post_requires_https_and_blocks_private():
    http = make_http(lambda r: httpx.Response(200, json={}))
    with pytest.raises(FetchError):
        http.post_json("http://api.example.com/x", json={})
    private = FeedHttp(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})),
        resolver=lambda h, p: ["10.0.0.1"],
        min_interval=0,
    )
    with pytest.raises(FetchError):
        private.post_json("https://api.example.com/x", json={})


def test_post_size_cap_and_redirect_and_type():
    big = make_http(
        lambda r: httpx.Response(
            200, content=b"{" + b" " * 200, headers={"content-type": "application/json"}
        )
    )
    with pytest.raises(FetchError):
        big.post_json("https://a.example.com/x", json={}, max_bytes=50)
    redir = make_http(lambda r: httpx.Response(302, headers={"location": "http://127.0.0.1/"}))
    with pytest.raises(FetchError):
        redir.post_json("https://a.example.com/x", json={})
    html = make_http(
        lambda r: httpx.Response(200, text="<html>", headers={"content-type": "text/html"})
    )
    with pytest.raises(FetchError):
        html.post_json("https://a.example.com/x", json={})


# ------------------------------------------------------------------ Grants.gov


def test_grants_parse_fixture():
    got = grants_gov.parse_search(read("grants_search.json"), today=dt.date(2026, 12, 14))
    assert len(got) == 2  # bad ids are dropped
    first = got[0]
    assert (
        first.key == "https://simpler.grants.gov/opportunity/3f2c6d1e-5b7a-4c1e-9d3a-0a1b2c3d4e5f"
    )
    assert first.deadlines[0].date == dt.date(2027, 3, 15)
    assert first.type == "postdoc" and "<" not in (first.description or "")
    assert "250,000" in (first.amount_text or "")
    assert got[1].deadlines == []


@pytest.mark.parametrize("body", [b"nope", b"{}", b'{"data": {}}', b"[]"])
def test_grants_malformed(body):
    with pytest.raises(ParseError):
        grants_gov.parse_search(body)


def test_grants_key_taken_from_env(monkeypatch):
    monkeypatch.setattr(grants_gov, "_key", "")
    monkeypatch.setenv(grants_gov.KEY_ENV, SECRET)
    assert grants_gov.take_key() == SECRET
    import os

    assert grants_gov.KEY_ENV not in os.environ
    assert grants_gov.take_key() == SECRET
    monkeypatch.setattr(grants_gov, "_key", "")
    monkeypatch.setenv(grants_gov.KEY_ENV, "bad key with spaces")
    assert grants_gov.take_key() == ""


# ------------------------------------------------------------------ Euraxess


def test_euraxess_links_clean_only():
    urls = euraxess.job_links(read("euraxess_search.html"))
    assert len(urls) == 10
    assert all("?" not in u and u.startswith(euraxess.BASE + "/jobs/") for u in urls)


def test_euraxess_parse_job():
    c = euraxess.parse_job(read("euraxess_job.html"), euraxess.BASE + "/jobs/487243", today=TODAY)
    assert c.title.startswith("Assistant (didactic group)")
    assert c.country == "Poland" and c.type == "phd"
    assert c.deadlines[0].date == dt.date(2027, 1, 13)
    assert c.fields == ["Medical sciences", "Medicine"]


def test_euraxess_closed_or_untitled_dropped():
    html = read("euraxess_job.html").replace(b"2027-01-13", b"2026-01-13")
    assert euraxess.parse_job(html, euraxess.BASE + "/jobs/1", today=TODAY) is None
    assert euraxess.parse_job(b"<html></html>", euraxess.BASE + "/jobs/1") is None
    assert euraxess.parse_job(b"\x00\xff<<<", "javascript:x") is None


def test_euraxess_json_ld_job_posting():
    html = (
        '<html><head><script type="application/ld+json">{"@type":"JobPosting","title":"PhD in X",'
        '"description":"<p>Hi</p>","validThrough":"2027-05-01"}</script></head></html>'
    )
    c = euraxess.parse_job(html, euraxess.BASE + "/jobs/2", today=TODAY)
    assert c.title == "PhD in X" and c.deadlines[0].date == dt.date(2027, 5, 1)


def euraxess_site(seen):
    def handler(req):
        seen.append(req.url)
        if req.url.path == "/robots.txt":
            return httpx.Response(
                200, text="User-agent: *\nDisallow: /*?\nAllow: /jobs/search?page=\nAllow: /jobs\n"
            )
        if req.url.path == "/jobs/search":
            return httpx.Response(
                200, content=read("euraxess_search.html"), headers={"content-type": "text/html"}
            )
        return httpx.Response(
            200, content=read("euraxess_job.html"), headers={"content-type": "text/html"}
        )

    return handler


def test_euraxess_fetch_caps_and_skips_known():
    seen = []
    known = {euraxess.BASE + "/jobs/487230"}
    got = euraxess.fetch_all(
        make_http(euraxess_site(seen)), known=known, max_search_pages=1, max_jobs=4
    )
    jobs = [u for u in seen if u.path.startswith("/jobs/4")]
    assert len(jobs) == 4 and len(got) == 4
    assert all(not u.query for u in jobs)


def test_euraxess_robots_block():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200, text="x")

    with pytest.raises(FetchError):
        euraxess.fetch_all(make_http(handler))


# ------------------------------------------------------------------ run_feeds


def full_handler(req):
    host = req.headers["host"]
    if host == "api.tech.ec.europa.eu":
        return httpx.Response(
            200, content=read("sedia_topics.json"), headers={"content-type": "application/json"}
        )
    if host == "api.simpler.grants.gov":
        assert req.headers["x-api-key"] == SECRET
        return httpx.Response(
            200, content=read("grants_search.json"), headers={"content-type": "application/json"}
        )
    if host == "www.scholars4dev.com":
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /wp-admin/\n")
        return httpx.Response(
            200, content=read("scholars4dev.xml"), headers={"content-type": "application/rss+xml"}
        )
    return euraxess_site([])(req)


def factory(handler):
    return lambda interval: make_http(handler)


def test_run_feeds_end_to_end_and_idempotent(engine, caplog):
    caplog.set_level(logging.DEBUG)
    res = asyncio.run(run_feeds(engine, http_factory=factory(full_handler), grants_api_key=SECRET))
    assert res.status == "finished"
    assert {o.key: o.status for o in res.outcomes} == {
        "feed_sedia": "ok",
        "feed_grants_gov": "ok",
        "feed_euraxess": "skipped",  # builtin and disabled by default
        "feed_scholars4dev": "ok",
    }
    with Session(engine) as s:
        n = len(s.exec(select(Opportunity)).all())
        runs = s.exec(select(DiscoveryRun)).all()
        cats = {x.category for x in s.exec(select(Source)).all()}
    assert n > 0 and len(runs) == 4 and {r.kind for r in runs} == {"feeds"}
    assert {"funding_api", "job_board", "other"} <= cats
    asyncio.run(run_feeds(engine, http_factory=factory(full_handler), grants_api_key=SECRET))
    with Session(engine) as s:
        assert len(s.exec(select(Opportunity)).all()) == n
    assert SECRET not in caplog.text


def test_run_feeds_skips_grants_without_key(engine, monkeypatch):
    monkeypatch.setattr(grants_gov, "_key", "")
    monkeypatch.delenv(grants_gov.KEY_ENV, raising=False)
    res = asyncio.run(
        run_feeds(engine, only=["feed_grants_gov"], http_factory=factory(full_handler))
    )
    assert res.outcomes[0].status == "skipped"
    with Session(engine) as s:
        run = s.exec(select(DiscoveryRun)).one()
    assert run.status == "skipped" and run.error == "no API key configured"


def test_run_feeds_failure_isolated_and_key_not_leaked(engine, caplog):
    caplog.set_level(logging.DEBUG)

    def handler(req):
        if req.headers["host"] == "api.simpler.grants.gov":
            raise httpx.ConnectError(f"boom {SECRET}")
        return full_handler(req)

    res = asyncio.run(run_feeds(engine, http_factory=factory(handler), grants_api_key=SECRET))
    by = {o.key: o for o in res.outcomes}
    assert by["feed_grants_gov"].status == "failed"
    assert by["feed_sedia"].status == "ok"
    assert SECRET not in (by["feed_grants_gov"].error or "")
    assert SECRET not in caplog.text
    with Session(engine) as s:
        assert SECRET not in " ".join(r.error or "" for r in s.exec(select(DiscoveryRun)).all())
        src = s.exec(select(Source).where(Source.parser_key == "feed_grants_gov")).one()
        assert src.fail_count == 1


def test_run_feeds_malformed_and_busy(engine):
    def bad(req):
        return httpx.Response(
            200, content=b"{" * 1000, headers={"content-type": "application/json"}
        )

    res = asyncio.run(run_feeds(engine, only=["feed_sedia"], http_factory=factory(bad)))
    assert res.outcomes[0].status == "failed"
    assert FEEDS_LOCK.acquire()
    try:
        assert asyncio.run(run_feeds(engine)).status == "busy"
    finally:
        FEEDS_LOCK.release()
