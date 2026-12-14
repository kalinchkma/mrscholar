"""University page discovery. No network: httpx.MockTransport and an injected resolver."""

import asyncio
import gzip
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, select

from mrscholar_backend.collect.discovery import run_university_discovery
from mrscholar_backend.collect.discovery.scoring import rank_urls, score_page
from mrscholar_backend.collect.discovery.sitemap import (
    MAX_SITEMAP_BYTES,
    SitemapError,
    parse_sitemap,
)
from mrscholar_backend.collect.discovery.universities import discover_university
from mrscholar_backend.collect.fetcher import Fetcher
from mrscholar_backend.collect.registry import DEFAULT_SOURCES, ensure_default_sources
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.models import DiscoveryRun, Source, University

FX = Path(__file__).parent / "fixtures" / "discovery"
HOST = "www.example.ac.uk"


def fx(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


@pytest.fixture
def engine(tmp_path):
    eng = create_db_engine(Settings(data_dir=tmp_path / "d", token="t"))
    init_db(eng)
    yield eng
    eng.dispose()


def add_uni(engine, website=f"https://{HOST}/", name="Example University") -> int:
    with Session(engine) as s:
        u = University(name=name, website=website, country="GB")
        s.add(u)
        s.commit()
        return u.id


def site(pages: dict, seen: list | None = None, robots="User-agent: *\nDisallow:\n"):
    """pages maps 'host/path' -> str | bytes | (status, headers, body)."""

    def handler(req: httpx.Request) -> httpx.Response:
        host = req.headers["host"]
        if seen is not None:
            seen.append((host, req.url.path, dict(req.headers)))
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        page = pages.get(host + req.url.path)
        if page is None:
            return httpx.Response(404)
        if isinstance(page, tuple):
            return httpx.Response(page[0], headers=page[1], content=page[2])
        body = page.encode() if isinstance(page, str) else page
        ctype = "application/xml" if req.url.path.endswith(".xml") else "text/html"
        return httpx.Response(200, headers={"content-type": ctype, "etag": '"v1"'}, content=body)

    return handler


def factory(handler):
    return lambda: Fetcher(
        transport=httpx.MockTransport(handler),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
    )


def run(engine, handler, **kw):
    return asyncio.run(run_university_discovery(engine, fetcher_factory=factory(handler), **kw))


def sources(engine) -> list[Source]:
    with Session(engine) as s:
        return list(s.exec(select(Source).order_by(Source.id)))


GOOD = {
    f"{HOST}/sitemap.xml": fx("sitemap.xml"),
    f"{HOST}/study/funding": fx("funding.html"),
    f"{HOST}/news/funding-announced": fx("news.html"),
    "admissions.example.ac.uk/scholarships": fx("funding.html"),
    "evil.example.org/funding": fx("funding.html"),
}


def test_discovers_from_sitemap_and_stays_on_domain(engine):
    uid = add_uni(engine)
    seen: list = []
    ids = run(engine, site(GOOD, seen), university_ids=[uid])
    rows = sources(engine)
    assert {r.url for r in rows} == {
        f"https://{HOST}/study/funding",
        "https://admissions.example.ac.uk/scholarships",
    }
    for r in rows:
        assert (r.category, r.origin, r.university_id, r.kind) == (
            "university_page",
            "auto",
            uid,
            "html",
        )
        assert r.confidence is not None and r.confidence >= 0.5
        assert r.etag == '"v1"' and r.country == "GB"
    hosts = {h for h, _p, _hd in seen}
    assert hosts <= {HOST, "admissions.example.ac.uk"}  # no evil host, no private IP
    assert not any(p == "/news/funding-announced" for _h, p, _ in seen)
    with Session(engine) as s:
        runs = s.exec(select(DiscoveryRun)).all()
    assert [r.id for r in runs] == ids
    assert runs[0].kind == "university_pages" and runs[0].status == "ok"
    assert (runs[0].found, runs[0].added) == (2, 2)
    assert runs[0].finished_at is not None


def test_rerun_adds_nothing_and_sends_conditional_get(engine):
    uid = add_uni(engine)
    run(engine, site(GOOD), university_ids=[uid])
    seen: list = []
    pages = dict(GOOD)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.headers.get("if-none-match") == '"v1"':
            seen.append(req.url.path)
            return httpx.Response(304, headers={"etag": '"v1"'})
        return site(pages)(req)

    run(engine, handler, university_ids=[uid])
    assert len(sources(engine)) == 2
    assert "/study/funding" in seen
    with Session(engine) as s:
        last = s.exec(select(DiscoveryRun).order_by(DiscoveryRun.id.desc())).first()
    assert (last.found, last.added, last.status) == (2, 0, "ok")


def test_existing_manual_and_builtin_rows_are_never_changed(engine):
    uid = add_uni(engine)
    with Session(engine) as s:
        ensure_default_sources(s)
        s.add(Source(url=f"https://{HOST}/study/funding", kind="html", name="Mine"))
        s.commit()
    before = {r.url: (r.name, r.origin, r.confidence, r.category) for r in sources(engine)}
    seen: list = []
    run(engine, site(GOOD, seen), university_ids=[uid])
    after = {r.url: (r.name, r.origin, r.confidence, r.category) for r in sources(engine)}
    assert before.items() <= after.items()
    assert ("/study/funding") not in [p for _h, p, _ in seen]  # not even fetched


def test_no_sitemap_probes_common_paths(engine):
    uid = add_uni(engine)
    pages = {f"{HOST}/funding": fx("funding.html"), f"{HOST}/scholarships": fx("news.html")}
    run(engine, site(pages), university_ids=[uid])
    assert [r.url for r in sources(engine)] == [f"https://{HOST}/funding"]


def test_low_score_pages_are_not_saved(engine):
    uid = add_uni(engine)
    pages = {f"{HOST}/sitemap.xml": fx("sitemap.xml"), f"{HOST}/study/funding": fx("news.html")}
    run(engine, site(pages), university_ids=[uid])
    assert sources(engine) == []


def test_robots_disallow_is_respected(engine):
    uid = add_uni(engine)
    seen: list = []
    ids = run(
        engine,
        site(GOOD, seen, robots="User-agent: *\nDisallow: /\n"),
        university_ids=[uid],
    )
    assert sources(engine) == []
    assert [p for _h, p, _ in seen] == ["/robots.txt", "/robots.txt"] or all(
        p == "/robots.txt" for _h, p, _ in seen
    )
    with Session(engine) as s:
        assert s.get(DiscoveryRun, ids[0]).status == "failed"


def test_sitemap_listed_in_robots_is_used(engine):
    uid = add_uni(engine)
    robots = f"User-agent: *\nDisallow: /private\nSitemap: https://{HOST}/maps/site.xml\n"
    pages = {
        f"{HOST}/maps/site.xml": fx("sitemap.xml"),
        f"{HOST}/study/funding": fx("funding.html"),
    }
    run(engine, site(pages, robots=robots), university_ids=[uid])
    assert f"https://{HOST}/study/funding" in {r.url for r in sources(engine)}


def test_doctype_entity_sitemap_rejected(engine):
    with pytest.raises(SitemapError):
        parse_sitemap(fx("sitemap_doctype.xml").encode())
    uid = add_uni(engine)
    pages = {f"{HOST}/sitemap.xml": fx("sitemap_doctype.xml")}
    run(engine, site(pages), university_ids=[uid])
    assert sources(engine) == []


def test_oversized_and_gzip_bomb_sitemaps_rejected():
    big = b"<urlset>" + b"<url><loc>https://a.test/x</loc></url>" * 200_000 + b"</urlset>"
    assert len(big) > MAX_SITEMAP_BYTES
    with pytest.raises(SitemapError):
        parse_sitemap(big)
    bomb = gzip.compress(b"<urlset>" + b" " * (MAX_SITEMAP_BYTES * 20) + b"</urlset>")
    assert len(bomb) < 100_000
    with pytest.raises(SitemapError):
        parse_sitemap(bomb)
    with pytest.raises(SitemapError):
        parse_sitemap(b"\x1f\x8bnot gzip")
    ok = gzip.compress(fx("sitemap.xml").encode())
    assert parse_sitemap(ok)[0] == "urlset"


def test_sitemap_url_cap():
    xml = "<urlset>" + "".join(f"<url><loc>https://a.test/{i}</loc></url>" for i in range(6000))
    assert len(parse_sitemap((xml + "</urlset>").encode())[1]) == 5000


def test_malformed_sitemaps():
    for bad in (b"", b"<html/>", b"<urlset><url>", b"\x00\x01"):
        with pytest.raises(SitemapError):
            parse_sitemap(bad)


def test_private_ip_or_localhost_website_is_blocked(engine):
    a = add_uni(engine, website="http://10.0.0.5/", name="A")
    b = add_uni(engine, website="http://localhost/", name="B")
    c = add_uni(engine, website="ftp://example.ac.uk/", name="C")
    d = add_uni(engine, website=None, name="D")
    seen: list = []
    ids = run(engine, site(GOOD, seen), university_ids=[a, b, c, d])
    assert seen == []
    with Session(engine) as s:
        runs = [s.get(DiscoveryRun, i) for i in ids]
    assert all(r.status == "failed" and r.error for r in runs)


def test_resolver_returning_private_address_is_blocked(engine):
    uid = add_uni(engine)
    seen: list = []
    f = lambda: Fetcher(  # noqa: E731
        transport=httpx.MockTransport(site(GOOD, seen)),
        resolver=lambda _h, _p: ["127.0.0.1"],
        min_interval=0,
        sleep=lambda _s: None,
    )
    asyncio.run(run_university_discovery(engine, university_ids=[uid], fetcher_factory=f))
    assert seen == [] and sources(engine) == []


def test_redirect_off_domain_is_ignored(engine):
    uid = add_uni(engine)

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        if req.url.path == "/funding":
            return httpx.Response(302, headers={"location": "https://evil.example.org/funding"})
        if req.headers["host"] == "evil.example.org":
            return httpx.Response(
                200, headers={"content-type": "text/html"}, text=fx("funding.html")
            )
        return httpx.Response(404)

    run(engine, handler, university_ids=[uid])
    assert sources(engine) == []


def test_targets_first_then_default_and_limit(engine):
    from mrscholar_backend.models import AppSetting

    a = add_uni(engine, name="A", website="https://a.example.ac.uk")
    b = add_uni(engine, name="B", website="https://b.example.ac.uk")
    c = add_uni(engine, name="C", website="https://c.example.ac.uk")
    with Session(engine) as s:
        s.add(AppSetting(key="target_university_ids", value=f'[{c}, "x", true]'))
        s.commit()
    ids = run(engine, site({}), limit=2)
    with Session(engine) as s:
        targets = [s.get(DiscoveryRun, i).target for i in ids]
    assert targets == [f"university:{c}", f"university:{a}"]
    assert b not in (a, c)


def test_unknown_ids_skipped(engine):
    assert run(engine, site({}), university_ids=[9999]) == []


def test_rank_and_score_units():
    urls = [
        "https://x.edu/news/funding-2026",
        "https://x.edu/about",
        "https://x.edu/graduate/funding",
        "https://x.edu/files/funding.pdf",
        "https://x.edu/奖学金/申请",
        "https://x.edu/fees",
    ]
    ranked = rank_urls(urls, 5)
    assert "https://x.edu/about" not in ranked and "https://x.edu/files/funding.pdf" not in ranked
    assert "https://x.edu/news/funding-2026" not in ranked
    assert ranked[0] == "https://x.edu/graduate/funding" or ranked[0] == "https://x.edu/fees"
    assert "https://x.edu/奖学金/申请" in ranked
    good, title = score_page(fx("funding.html"), "https://x.edu/funding")
    bad, _ = score_page(fx("news.html"), "https://x.edu/funding")
    assert good >= 0.8 and bad < 0.2 and title
    assert score_page("", "https://x.edu/") == (0.0, None)


def test_seeded_default_categories():
    cats = {d.key: d.category for d in DEFAULT_SOURCES}
    assert cats["edinburgh_funding"] == cats["cambridge_funding"] == "university_page"
    assert {v for k, v in cats.items() if "funding" not in k or k in ("nsf_funding",)} == {
        "official_body"
    }


def test_ensure_default_sources_sets_category_and_origin(engine):
    with Session(engine) as s:
        ensure_default_sources(s)
        rows = {r.parser_key: r for r in s.exec(select(Source))}
    assert rows["fulbright"].category == "official_body"
    assert rows["edinburgh_funding"].category == "university_page"
    assert all(r.origin == "builtin" for r in rows.values())


def test_discover_university_handles_junk_html(engine):
    uid = add_uni(engine)
    pages = {f"{HOST}/funding": "<html>\x00\x00 junk", f"{HOST}/sitemap.xml": "nope"}
    with Session(engine) as s, factory(site(pages))() as f:
        res = discover_university(s, s.get(University, uid), f)
    assert res.added == 0


# ------------------------------------------------------------- crawl queue (all universities)


def _set(engine, key, value):
    from mrscholar_backend.models import AppSetting

    with Session(engine) as s:
        s.add(AppSetting(key=key, value=value))
        s.commit()


def _targets(engine, ids):
    with Session(engine) as s:
        return [int(s.get(DiscoveryRun, i).target.split(":")[1]) for i in ids]


def _many(engine, n, country="GB"):
    out = []
    for k in range(n):
        with Session(engine) as s:
            u = University(name=f"U{k}", website=f"https://u{k}.example.ac.uk", country=country)
            s.add(u)
            s.commit()
            out.append(u.id)
    return out


def test_default_scope_walks_whole_list_in_priority_order(engine):
    from mrscholar_backend.models import InterestProfile

    ids = _many(engine, 4)
    with Session(engine) as s:
        extra = University(name="DE", website="https://de.example.de", country="DE")
        s.add(extra)
        s.add(InterestProfile(name="p", countries=["DE"], active=True))
        s.commit()
        de = extra.id
    _set(engine, "target_university_ids", f"[{ids[2]}]")
    _set(engine, "discovery_batch_size", "2")
    seen_hosts: list = []
    order: list[int] = []
    for _ in range(4):
        order += _targets(engine, run(engine, site({}, seen_hosts)))
    # target, then interest country, then the rest by id; each exactly once
    assert order == [ids[2], de, ids[0], ids[1], ids[3]]
    assert run(engine, site({})) == []  # everything is recent now


def test_recently_checked_skipped_until_recheck_interval(engine):
    from datetime import timedelta

    a, b = _many(engine, 2)
    first = run(engine, site({}), limit=1)
    assert _targets(engine, first) == [a]
    assert _targets(engine, run(engine, site({}), limit=5)) == [b]
    assert run(engine, site({})) == []
    with Session(engine) as s:
        for r in s.exec(select(DiscoveryRun)):
            r.started_at -= timedelta(days=31)
            s.add(r)
        s.commit()
    assert sorted(_targets(engine, run(engine, site({}), limit=5))) == [a, b]


def test_failed_sites_retry_after_a_week(engine):
    from datetime import timedelta

    (a,) = _many(engine, 1)
    assert run(engine, site({}))  # unreachable -> failed run
    with Session(engine) as s:
        r = s.exec(select(DiscoveryRun)).one()
        assert r.status == "failed"
        r.started_at -= timedelta(days=8)
        s.add(r)
        s.commit()
    assert _targets(engine, run(engine, site({}))) == [a]


def test_scope_targets_only_and_off(engine):
    from mrscholar_backend.models import AppSetting

    ids = _many(engine, 3)
    _set(engine, "target_university_ids", f"[{ids[1]}]")
    _set(engine, "discovery_scope", "targets")
    assert _targets(engine, run(engine, site({}))) == [ids[1]]
    assert run(engine, site({})) == []  # nothing else is walked
    with Session(engine) as s:
        row = s.get(AppSetting, "discovery_scope")
        row.value = "off"
        s.add(row)
        s.commit()
    seen: list = []
    assert run(engine, site({}, seen)) == []
    assert seen == []


def test_off_scope_fetches_nothing_and_skips_websiteless(engine):
    _many(engine, 2)
    add_uni(engine, website=None, name="NoSite")
    _set(engine, "discovery_scope", "off")
    seen: list = []
    assert run(engine, site({}, seen)) == []
    assert seen == []


def test_batch_size_setting_and_websiteless_excluded(engine):
    _many(engine, 5)
    add_uni(engine, website=" ", name="Blank")
    _set(engine, "discovery_batch_size", "3")
    assert len(run(engine, site({}))) == 3
    assert len(run(engine, site({}))) == 2


def test_redirect_off_domain_never_fetched_during_queue(engine):
    _many(engine, 1)
    seen: list = []

    def handler(req):
        seen.append(req.headers["host"])
        if req.headers["host"].startswith("u0."):
            return httpx.Response(302, headers={"location": "https://evil.example.org/x"})
        return httpx.Response(200, text="x")

    run(engine, handler)
    assert "evil.example.org" not in seen


def test_found_university_page_is_collected(engine):
    from mrscholar_backend.collect.engine import _select_sources
    from mrscholar_backend.models import utcnow

    add_uni(engine)
    run(engine, site(GOOD))
    with Session(engine) as s:
        auto = {r.id for r in s.exec(select(Source)) if r.origin == "auto"}
        assert auto
        picked = {r.id for r in _select_sources(s, None, False, utcnow())}
    assert auto <= picked


def test_progress_in_status(engine):
    from mrscholar_backend.collect.automation import automation_status

    _many(engine, 3)
    add_uni(engine, website=None, name="NoSite")
    st = automation_status(engine)["discovery"]
    assert st == {
        "scope": "all",
        "batch_size": 15,
        "universities_total": 3,
        "universities_checked": 0,
        "pages_found": 0,
    }
    run(engine, site({}), limit=2)
    st = automation_status(engine)["discovery"]
    assert st["universities_checked"] == 2 and st["universities_total"] == 3
