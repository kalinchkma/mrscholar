"""Builtin sources: startup upsert, user state kept, EURAXESS off by default, Scholars4Dev feed."""

import asyncio
import importlib
import sqlite3
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from mrscholar_backend.app import create_app
from mrscholar_backend.collect.candidate import ParseError
from mrscholar_backend.collect.feeds import FEED_SOURCES, run_feeds, scholars4dev
from mrscholar_backend.collect.feeds.http import FeedHttp
from mrscholar_backend.collect.registry import DEFAULT_SOURCES
from mrscholar_backend.config import Settings
from mrscholar_backend.models import Opportunity, Source

TOKEN = "t-builtin"
FIX = Path(__file__).parent / "fixtures" / "feeds"
NEW_KEYS = {
    "chevening", "swedish_institute", "moe_singapore", "astar_scholarships", "study_in_taiwan",
    "aga_khan_isp", "gates_cambridge", "rhodes", "schwarzman", "knight_hennessy",
}  # fmt: skip


@pytest.fixture(autouse=True)
def _with_builtin(monkeypatch):
    monkeypatch.delenv("MRSCHOLAR_SKIP_BUILTIN_SOURCES", raising=False)


def start(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    return app, app.state.engine


def builtin_rows(engine):
    with Session(engine) as s:
        return {r.parser_key: r for r in s.exec(select(Source).where(Source.origin == "builtin"))}


def test_fresh_db_has_all_builtin_sources(tmp_path):
    _app, engine = start(tmp_path)
    rows = builtin_rows(engine)
    assert NEW_KEYS <= set(rows)
    assert {d.key for d in DEFAULT_SOURCES} <= set(rows)
    assert {d.key for d in FEED_SOURCES} <= set(rows)
    assert rows["feed_scholars4dev"].url == scholars4dev.FEED_URL
    assert all(r.is_default for r in rows.values())
    engine.dispose()


def test_existing_db_gets_new_rows_and_keeps_user_state(tmp_path):
    _app, engine = start(tmp_path)
    with Session(engine) as s:
        for key in ("chevening", "feed_euraxess"):
            row = s.exec(select(Source).where(Source.parser_key == key)).one()
            row.enabled = key == "feed_euraxess"  # user disabled one, re-enabled the other
            row.name = "user renamed " + key
            s.add(row)
        # simulate an older install: new rows absent
        for key in ("rhodes", "feed_scholars4dev"):
            s.delete(s.exec(select(Source).where(Source.parser_key == key)).one())
        s.commit()
    engine.dispose()
    _app2, engine2 = start(tmp_path)  # restart on the same data dir
    rows = builtin_rows(engine2)
    assert "rhodes" in rows and "feed_scholars4dev" in rows
    assert rows["chevening"].enabled is False and rows["chevening"].name.startswith("user")
    assert rows["feed_euraxess"].enabled is True
    with Session(engine2) as s:
        urls = [r.url for r in s.exec(select(Source)).all()]
    assert len(urls) == len(set(urls))
    engine2.dispose()


def test_startup_is_idempotent_and_serves_sources(tmp_path):
    app, engine = start(tmp_path)
    n = len(builtin_rows(engine))
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        assert c.get("/sources?origin=builtin&limit=200").json()["total"] == n
    engine.dispose()
    _a, engine2 = start(tmp_path)
    assert len(builtin_rows(engine2)) == n
    engine2.dispose()


def test_euraxess_disabled_by_default(tmp_path):
    _app, engine = start(tmp_path)
    rows = builtin_rows(engine)
    assert rows["feed_euraxess"].enabled is False
    assert all(r.enabled for k, r in rows.items() if k != "feed_euraxess")
    engine.dispose()


def test_migration_0007_disables_only_euraxess_that_never_worked():
    mod = importlib.import_module("mrscholar_backend.migrations.0007_euraxess_disabled_by_default")
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE sources (url TEXT, parser_key TEXT, origin TEXT, enabled INT, "
        "last_success TEXT)"
    )
    con.executemany(
        "INSERT INTO sources VALUES (?,?,?,?,?)",
        [
            ("a", "feed_euraxess", "builtin", 1, None),
            ("b", "feed_euraxess", "builtin", 1, "2026-12-01"),  # worked: keep
            ("c", "feed_euraxess", "manual", 1, None),  # not builtin: keep
            ("d", "feed_sedia", "builtin", 1, None),
        ],
    )
    mod.upgrade(con)
    got = dict(con.execute("SELECT url, enabled FROM sources"))
    assert got == {"a": 0, "b": 1, "c": 1, "d": 1}


# ------------------------------------------------------------------ Scholars4Dev parsing


def feed(*items: str, head: str = "") -> bytes:
    body = "".join(f"<item>{i}</item>" for i in items)
    return (
        f'<?xml version="1.0"?>{head}<rss version="2.0"><channel><title>t</title>'
        f"{body}</channel></rss>"
    ).encode()


def test_fixture_yields_title_link_date_only():
    cands = scholars4dev.parse_feed((FIX / "scholars4dev.xml").read_bytes())
    assert len(cands) == 6
    first = cands[0]
    assert first.title.startswith("New Scholarships in the Netherlands")
    assert (
        first.key
        == "https://www.scholars4dev.com/new-scholarships-in-the-netherlands-korea-singapore-and-sweden/"
    )
    assert first.description == "Listed by Scholars4Dev, published 2026-12-14"
    assert first.evidence == {"source": "Scholars4Dev", "published": "2026-12-14"}
    for c in cands:
        # nothing from the feed's excerpt is kept, and nothing is extracted from text
        assert "latest scholarships added" not in (c.description or "")
        assert c.deadlines == [] and c.amount_text is None and c.fields == []
        assert c.funding_type == "unknown" and c.degree_levels == []
        assert c.key.startswith("https://www.scholars4dev.com/")


def test_item_cap_and_field_lengths():
    items = [f"<title>{'T' * 5000}{i}</title><link>https://x.test/{i}</link>" for i in range(80)]
    cands = scholars4dev.parse_feed(feed(*items))
    assert len(cands) == scholars4dev.MAX_ITEMS
    assert all(len(c.title) <= 500 for c in cands)


def test_unsafe_links_dropped_and_duplicates_collapsed():
    cands = scholars4dev.parse_feed(
        feed(
            "<title>js</title><link>javascript:alert(1)</link>",
            "<title>data</title><link>data:text/html,x</link>",
            "<title>file</title><link>file:///etc/passwd</link>",
            "<title>ws</title><link>https://x.test/a b</link>",
            "<title>ok</title><link>https://x.test/ok</link>",
            "<title>dup</title><link>https://x.test/ok</link>",
            "<title></title><link>https://x.test/notitle</link>",
        )
    )
    assert [c.key for c in cands] == ["https://x.test/ok"]


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not xml at all",
        b"<html><body>hello</body></html>",
        b"<rss version='2.0'><channel><item><title>x",
        b"\x00\x01\x02" * 50,
    ],
)
def test_malformed_feed_raises_parse_error_or_returns_nothing(body):
    try:
        got = scholars4dev.parse_feed(body)
    except ParseError:
        return
    assert got == []


def test_entity_expansion_and_doctype_refused_fast():
    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaaaa">'
        b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
        b'<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
        b"<rss version='2.0'><channel><item><title>&c;</title>"
        b"<link>https://x.test/1</link></item></channel></rss>"
    )
    started = time.monotonic()
    with pytest.raises(ParseError):
        scholars4dev.parse_feed(bomb)
    xxe = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss/>'
    with pytest.raises(ParseError):
        scholars4dev.parse_feed(xxe)
    assert time.monotonic() - started < 2


def test_utf16_entity_declaration_refused():
    doc = (
        '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE r [<!ENTITY a "AAAA">]>'
        "<rss version='2.0'><channel><item><title>T &a;</title>"
        "<link>https://x.test/1</link></item></channel></rss>"
    )
    for encoding in ("utf-16", "utf-16-le", "utf-32"):
        with pytest.raises(ParseError):
            scholars4dev.parse_feed(doc.encode(encoding))


def test_oversized_feed_refused():
    with pytest.raises(ParseError):
        scholars4dev.parse_feed(b"<rss>" + b"x" * (scholars4dev.MAX_BYTES + 1))


def test_nul_and_odd_dates_do_not_crash():
    cands = scholars4dev.parse_feed(
        feed(
            "<title>nul\x00title</title><link>https://x.test/1</link>"
            "<pubDate>Mon, 99 Foo 99999 99:99:99 +0000</pubDate>",
            "<title>old</title><link>https://x.test/2</link>"
            "<pubDate>Mon, 01 Jan 1970 00:00:00 +0000</pubDate>",
        )
    )
    assert all("\x00" not in c.title for c in cands)
    assert all(c.description == "Listed by Scholars4Dev" for c in cands)


# ------------------------------------------------------------------ run_feeds wiring


def _http(handler):
    return lambda _interval: FeedHttp(
        transport=httpx.MockTransport(handler),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
    )


def test_run_feeds_stores_scholars4dev_records_and_skips_disabled_euraxess(tmp_path):
    _app, engine = start(tmp_path)

    def handler(req):
        assert req.headers["host"] == "www.scholars4dev.com"
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /wp-admin/\n")
        return httpx.Response(
            200, content=(FIX / "scholars4dev.xml").read_bytes(),
            headers={"content-type": "application/rss+xml"},
        )  # fmt: skip

    res = asyncio.run(
        run_feeds(
            engine,
            only=["feed_scholars4dev", "feed_euraxess"],
            http_factory=_http(handler),
        )
    )
    assert {o.key: o.status for o in res.outcomes} == {
        "feed_euraxess": "skipped",
        "feed_scholars4dev": "ok",
    }
    with Session(engine) as s:
        opps = s.exec(select(Opportunity)).all()
    assert len(opps) == 6 and all("Scholars4Dev" in (o.description or "") for o in opps)
    engine.dispose()
