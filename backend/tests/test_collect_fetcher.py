"""Fetcher and SSRF guard tests. No network: httpx.MockTransport and an injected resolver."""

import httpx
import pytest

from mrscholar_backend.collect.fetcher import USER_AGENT, Fetcher, FetchError
from mrscholar_backend.collect.guard import BlockedUrl, check_url
from mrscholar_backend.collect.robots import Robots

PUBLIC = "93.184.216.34"


def resolver(_host, _port):
    return [PUBLIC]


def make(handler, **kw):
    kw.setdefault("min_interval", 0)
    kw.setdefault("backoff", 0)
    kw.setdefault("sleep", lambda _s: None)
    return Fetcher(transport=httpx.MockTransport(handler), resolver=resolver, **kw)


def site(pages, robots="User-agent: *\nDisallow:\n", seen=None):
    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(req)
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        if req.url.path in pages:
            return httpx.Response(
                200, text=pages[req.url.path], headers={"content-type": "text/html"}
            )
        return httpx.Response(404)

    return handler


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/x",
        "http://127.0.0.1/",
        "http://10.1.2.3/",
        "http://192.168.0.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://0.0.0.0/",
        "file:///etc/passwd",
        "ftp://example.org/",
        "gopher://example.org/",
        "http://user:pw@example.org/",
        "http://foo.localhost/",
        "http:///nohost",
        "http://exa mple.org/",
        "http://example.org/\x00",
    ],
)
def test_guard_blocks(url):
    with pytest.raises(BlockedUrl):
        check_url(url, resolver)


def test_guard_blocks_host_resolving_private():
    with pytest.raises(BlockedUrl):
        check_url("https://evil.example/", lambda h, p: ["10.0.0.5"])
    with pytest.raises(BlockedUrl):
        check_url("https://evil.example/", lambda h, p: [PUBLIC, "127.0.0.1"])


def test_guard_allows_public():
    assert check_url("https://example.org/a", resolver) == ("https", "example.org", 443)


def test_fetch_ok_sends_own_user_agent():
    seen = []
    f = make(site({"/p": "<html>hi</html>"}, seen=seen))
    res = f.fetch("https://example.org/p")
    assert res.status == 200 and b"hi" in res.content
    assert all(r.headers["user-agent"] == USER_AGENT for r in seen)
    assert USER_AGENT == "MrScholar/0.1 (+desktop app)"


def test_fetch_blocks_private_targets():
    f = make(site({}))
    for url in (
        "http://127.0.0.1/",
        "http://169.254.169.254/",
        "file:///etc/passwd",
        "http://[::1]/",
    ):
        with pytest.raises(FetchError, match="blocked"):
            f.fetch(url)


def test_redirect_to_private_ip_blocked():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})

    with pytest.raises(FetchError, match="blocked"):
        make(handler).fetch("https://example.org/start")


def test_too_many_redirects():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "/again"})

    with pytest.raises(FetchError, match="redirects"):
        make(handler).fetch("https://example.org/start")


def test_robots_disallow_honoured():
    seen = []
    f = make(
        site(
            {"/private/x": "secret", "/ok": "fine"},
            robots="User-agent: *\nDisallow: /private/\n",
            seen=seen,
        )
    )
    with pytest.raises(FetchError, match="robots"):
        f.fetch("https://example.org/private/x")
    assert f.fetch("https://example.org/ok").status == 200
    assert not [r for r in seen if r.url.path == "/private/x"]


def test_robots_wildcards_and_specific_agent():
    r = Robots("User-agent: *\nDisallow: /*?s=\nDisallow: /a$\nAllow: /a/b\n")
    assert not r.can_fetch("/x?s=1")
    assert not r.can_fetch("/a")
    assert r.can_fetch("/a/b") and r.can_fetch("/other")
    assert not Robots("User-agent: MrScholar\nDisallow: /\n").can_fetch("/x")


def test_robots_unreachable_means_no_crawl():
    def handler(req):
        return (
            httpx.Response(503) if req.url.path == "/robots.txt" else httpx.Response(200, text="x")
        )

    with pytest.raises(FetchError, match="robots"):
        make(handler, max_retries=0).fetch("https://example.org/p")


def test_oversized_response_rejected():
    big = "x" * 5000
    f = make(site({"/big": big}), max_bytes=1000)
    with pytest.raises(FetchError, match="too large"):
        f.fetch("https://example.org/big")


def test_oversized_without_content_length_streaming():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200, content=iter([b"a" * 600, b"b" * 600]), headers={"content-type": "text/html"}
        )

    with pytest.raises(FetchError, match="too large"):
        make(handler, max_bytes=1000).fetch("https://example.org/s")


def test_retry_then_success_and_failure():
    calls = {"n": 0}

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, text="ok", headers={"content-type": "text/html"})

    assert make(handler).fetch("https://example.org/p").status == 200
    assert calls["n"] == 3

    def always(req):
        return httpx.Response(404) if req.url.path == "/robots.txt" else httpx.Response(500)

    with pytest.raises(FetchError, match="http 500"):
        make(always).fetch("https://example.org/p")


def test_timeout_maps_to_error():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ReadTimeout("slow")

    with pytest.raises(FetchError, match="timeout"):
        make(handler, max_retries=1).fetch("https://example.org/p")


def test_conditional_get_and_304():
    seen = []

    def handler(req):
        seen.append(req)
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text="x", headers={"etag": '"v1"', "content-type": "text/html"})

    f = make(handler)
    first = f.fetch("https://example.org/p")
    assert first.etag == '"v1"'
    second = f.fetch("https://example.org/p", etag=first.etag)
    assert second.not_modified


def test_rate_limit_waits_between_requests_to_same_host():
    sleeps, now = [], {"t": 100.0}
    f = make(
        site({"/a": "a", "/b": "b"}), min_interval=3.0, sleep=sleeps.append, clock=lambda: now["t"]
    )
    f.fetch("https://example.org/a")
    f.fetch("https://example.org/b")
    assert sleeps and max(sleeps) == pytest.approx(3.0)


def test_unsupported_content_type():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200, content=b"\x00\x01", headers={"content-type": "application/octet-stream"}
        )

    with pytest.raises(FetchError, match="content type"):
        make(handler).fetch("https://example.org/p")


def test_robots_redos_rule_is_fast():
    import time

    rules = "User-agent: *\n" + "Disallow: *a*a*a*a*a*a*a*ab\n" * 50
    r = Robots(rules)
    started = time.monotonic()
    assert r.can_fetch("/" + "a" * 300)
    assert r.can_fetch("/" + "a" * 100_000)  # path is capped
    assert time.monotonic() - started < 0.5
    assert not Robots("User-agent: *\nDisallow: *a*a*b\n").can_fetch("/xaxab")


def test_robots_limits_and_wildcards():
    assert not Robots("User-agent: *\nDisallow: /a**b$\n").can_fetch("/a/x/b")
    assert Robots("User-agent: *\nDisallow: /a**b$\n").can_fetch("/a/x/bc")
    long_rule = "/" + "x" * 600
    assert Robots(f"User-agent: *\nDisallow: {long_rule}\n").can_fetch(long_rule)  # rule ignored
    many = "User-agent: *\n" + "".join(f"Disallow: /p{i}\n" for i in range(1000)) + "Disallow: /z\n"
    assert Robots(many).can_fetch("/z")  # beyond the rule cap


def test_dns_answer_is_pinned_and_not_resolved_again():
    answers = [[PUBLIC], ["127.0.0.1"], ["127.0.0.1"]]
    calls = []

    def rebinding(host, port):
        calls.append(host)
        return answers[min(len(calls) - 1, len(answers) - 1)]

    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, text="ok", headers={"content-type": "text/html"})

    f = Fetcher(
        transport=httpx.MockTransport(handler),
        resolver=rebinding,
        min_interval=0,
        respect_robots=False,
        sleep=lambda _s: None,
    )
    assert f.fetch("https://example.org/p").status == 200
    assert calls == ["example.org"]
    assert [r.url.host for r in seen] == [PUBLIC]
    assert seen[0].headers["host"] == "example.org"
    assert seen[0].extensions["sni_hostname"] == "example.org"
    # the next hop resolves again and now sees the private address: blocked
    with pytest.raises(FetchError, match="blocked"):
        f.fetch("https://example.org/q")
    assert all(r.url.host == PUBLIC for r in seen)


def test_robots_and_page_use_the_checked_address():
    seen = []

    def handler(req):
        seen.append(req)
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="ok", headers={"content-type": "text/html"})

    calls = []

    def once(host, port):
        calls.append(host)
        return [PUBLIC] if len(calls) == 1 else ["10.0.0.1"]

    f = Fetcher(transport=httpx.MockTransport(handler), resolver=once, min_interval=0)
    assert f.fetch("http://example.org:8080/p").status == 200
    assert {r.url.host for r in seen} == {PUBLIC}
    assert all(r.headers["host"] == "example.org:8080" for r in seen)


@pytest.mark.parametrize(
    "addr",
    [
        "64:ff9b::7f00:1",  # NAT64 -> 127.0.0.1
        "64:ff9b::a00:1",  # NAT64 -> 10.0.0.1
        "64:ff9b:1::1",
        "2002:7f00:1::1",  # 6to4 -> 127.0.0.1
        "2002:0a00:0001::1",  # 6to4 -> 10.0.0.1
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",  # Teredo
        "::127.0.0.1",
        "::ffff:10.0.0.1",
        "fe80::1",
        "fc00::1",
    ],
)
def test_guard_blocks_embedded_ipv4_forms(addr):
    with pytest.raises(BlockedUrl):
        check_url("https://evil.example/", lambda h, p: [addr])


def test_guard_allows_nat64_of_public_address():
    assert check_url("https://ok.example/", lambda h, p: ["64:ff9b::808:808"])


def test_client_ignores_proxy_environment(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    f = make(site({"/p": "x"}))
    assert f._client.trust_env is False
