"""arXiv / Semantic Scholar / CORE clients, record mapping and merging (no network)."""

import json
import logging
from pathlib import Path

import httpx
import pytest

from mrscholar_backend.research import clients, external
from mrscholar_backend.research.clients import (
    ArxivClient,
    CoreClient,
    RateLimiter,
    SemanticScholarClient,
    SourceError,
    SourceUnavailable,
)
from mrscholar_backend.research.ids import (
    arxiv_from_doi,
    find_arxiv_id,
    normalize_arxiv_id,
    normalize_core_id,
    normalize_s2_id,
    normalize_title,
)

FIX = Path(__file__).parent / "fixtures" / "research"
ARXIV = (FIX / "arxiv_feed.xml").read_bytes()
S2 = json.loads((FIX / "s2_search.json").read_text("utf-8"))
CORE = json.loads((FIX / "core_search.json").read_text("utf-8"))
KEY = "core-sekret-key-12345"


def fast(cls, handler, **kw):
    return cls(
        transport=httpx.MockTransport(handler),
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
        limiter=RateLimiter(),
        **kw,
    )


@pytest.fixture(autouse=True)
def _fresh_core_key(monkeypatch):
    monkeypatch.setattr(clients, "_core_key", "")
    monkeypatch.delenv(clients.CORE_KEY_ENV, raising=False)


# ---------------------------------------------------------------- ids


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("2401.00001", "2401.00001"),
        ("arXiv:2401.00001v3", "2401.00001"),
        ("https://arxiv.org/abs/1706.03762v5", "1706.03762"),
        ("https://arxiv.org/pdf/1706.03762.pdf", "1706.03762"),
        ("hep-th/9901001", "hep-th/9901001"),
        ("math.GT/0309136v2", "math.GT/0309136"),
        ("2401.00001; DROP", None),
        ("../../etc/passwd", None),
        ("2401.00001\x00", None),
        ("https://evil.example/abs/2401.00001", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_arxiv_id(raw, want):
    assert normalize_arxiv_id(raw) == want


def test_other_ids():
    assert find_arxiv_id("see arXiv:2001.00001v2, p. 3") == "2001.00001"
    assert find_arxiv_id("nothing here") is None
    assert arxiv_from_doi("https://doi.org/10.48550/arXiv.2001.00001") == "2001.00001"
    assert arxiv_from_doi("10.1000/x") is None
    assert normalize_s2_id("0123456789abcdef0123456789abcdef01234567")
    assert normalize_s2_id("x" * 40) is None
    assert normalize_core_id(12345) == "12345"
    assert normalize_core_id("1 OR 1") is None
    assert normalize_title("A: Graph-Net!") == normalize_title("a graph net")


# ---------------------------------------------------------------- clients


def test_allow_list_rejects_other_hosts():
    for cls in (ArxivClient, SemanticScholarClient, CoreClient):
        with pytest.raises(ValueError, match="allow-list"):
            cls(base_url="https://evil.example")
    with pytest.raises(ValueError, match="allow-list"):
        ArxivClient(base_url=SemanticScholarClient.BASE_URL)


def test_redirect_is_not_followed():
    seen = []

    def handler(req):
        seen.append(req.url.host)
        return httpx.Response(302, headers={"location": "http://127.0.0.1/x"})

    with pytest.raises(SourceError, match="http 302"):
        fast(ArxivClient, handler).query({"search_query": "all:x"})
    assert seen == ["export.arxiv.org"]


def test_response_size_cap():
    def handler(req):
        return httpx.Response(200, content=b"x" * 5000)

    with pytest.raises(SourceError, match="too large"):
        fast(SemanticScholarClient, handler, max_bytes=1000).search({"query": "x"})


def test_429_is_retried_with_retry_after_then_gives_up():
    calls, slept = [], []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "7"})

    c = ArxivClient(
        transport=httpx.MockTransport(handler),
        min_interval=0,
        sleep=slept.append,
        limiter=RateLimiter(),
    )
    with pytest.raises(SourceError, match="rate limiting"):
        c.query({"search_query": "all:x"})
    assert len(calls) == clients.MAX_RETRIES + 1
    assert slept == [7.0, 7.0]


def test_429_then_success():
    answers = iter([httpx.Response(429), httpx.Response(200, json={"data": []})])
    c = fast(SemanticScholarClient, lambda req: next(answers))
    assert c.search({"query": "x"}) == {"data": []}


def test_rate_limit_gap_is_shared_between_clients():
    now = [100.0]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += s

    shared = RateLimiter()

    def make():
        return ArxivClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, content=ARXIV)),
            limiter=shared,
            sleep=sleep,
            clock=lambda: now[0],
        )

    make().query({"search_query": "all:a"})
    make().query({"search_query": "all:b"})
    assert slept == [3.0]


def test_cache_hit_skips_network(tmp_path):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json={"data": []})

    c = fast(SemanticScholarClient, handler, cache_dir=tmp_path)
    c.search({"query": "x"})
    c.search({"query": "x"})
    assert len(calls) == 1


def test_invalid_json_and_wrong_shape():
    c = fast(SemanticScholarClient, lambda r: httpx.Response(200, content=b"<html>"))
    with pytest.raises(SourceError, match="invalid JSON"):
        c.search({"query": "x"})
    c = fast(SemanticScholarClient, lambda r: httpx.Response(200, json=[1]))
    with pytest.raises(SourceError, match="unexpected"):
        c.search({"query": "x"})


# ---------------------------------------------------------------- CORE key


def test_core_without_key_is_unavailable_and_makes_no_call(monkeypatch):
    calls = []
    c = fast(CoreClient, lambda r: calls.append(r) or httpx.Response(200, json={}))
    assert c.available is False
    with pytest.raises(SourceUnavailable):
        c.search({"q": "x"})
    assert calls == []


def test_core_key_only_in_authorization_header(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv(clients.CORE_KEY_ENV, KEY)
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json=CORE)

    with caplog.at_level(logging.DEBUG):
        c = fast(CoreClient, handler, cache_dir=tmp_path)
        works, total = external.search_core(c, q="graph", author="Ada Lovelace")
    assert c.available
    assert clients.CORE_KEY_ENV not in __import__("os").environ  # taken once, then removed
    req = seen[0]
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert req.url.host == "api.core.ac.uk"
    assert KEY not in str(req.url) and "api_key" not in str(req.url).lower()
    assert all(KEY not in f.name for f in tmp_path.iterdir())
    assert all(KEY not in f.read_text("latin-1") for f in tmp_path.iterdir())
    assert KEY not in caplog.text
    assert total == 9 and len(works) == 2
    # a later client in the same process still has the key
    assert fast(CoreClient, handler).available


def test_core_key_not_sent_to_other_hosts_and_bad_keys_ignored(monkeypatch):
    monkeypatch.setenv(clients.CORE_KEY_ENV, "bad key\r\nX-Evil: 1")
    assert fast(CoreClient, lambda r: httpx.Response(200, json={})).available is False
    seen = []
    monkeypatch.setattr(clients, "_core_key", KEY)
    s2 = fast(SemanticScholarClient, lambda r: seen.append(r) or httpx.Response(200, json={}))
    s2.search({"query": "x"})
    assert "authorization" not in seen[0].headers


def test_core_error_does_not_leak_key(monkeypatch):
    monkeypatch.setenv(clients.CORE_KEY_ENV, KEY)
    c = fast(CoreClient, lambda r: httpx.Response(401))
    with pytest.raises(SourceError) as ei:
        c.search({"q": "x"})
    assert KEY not in str(ei.value)


# ---------------------------------------------------------------- mapping


def test_parse_arxiv_feed():
    works, total = external.parse_arxiv(ARXIV)
    assert total == 42 and len(works) == 2
    w = works[0]
    assert w["arxiv_id"] == "2001.00001"  # version dropped
    assert w["title"] == "Graph neural networks for molecular property prediction"
    assert w["abstract"] == "We study graph networks on arXiv."
    assert [a["name"] for a in w["authors"]] == ["Ada Lovelace", "Bob Stone"]
    assert w["year"] == 2020 and w["venue"] == "J. Graph Learning 3 (2020)"
    assert w["pdf_url"] == "https://arxiv.org/pdf/2001.00001" and w["is_oa"]
    assert w["sources"] == ["arxiv"] and w["openalex_id"] is None
    assert works[1]["doi"] == "10.1000/arxivonly"


def test_parse_arxiv_rejects_garbage():
    with pytest.raises(SourceError):
        external.parse_arxiv(b"this is not a feed at all")


def test_arxiv_query_cannot_be_injected():
    q = external.arxiv_query(
        q='x" OR all:secret ANDNOT (cat:cs.AI) & max_results=999',
        author=None,
        year_from=None,
        year_to=None,
    )
    assert '"' not in q and "(" not in q and "&" not in q
    assert q.count(" AND ") == q.count("all:") - 1
    assert external.terms('a\x00b  "c"') == ["a", "b", "c"]


def test_search_arxiv_params():
    seen = []

    def handler(req):
        seen.append(req.url.params)
        return httpx.Response(200, content=ARXIV)

    c = fast(ArxivClient, handler)
    external.search_arxiv(
        c,
        q="graph nets",
        author="Ada Lovelace",
        year_from=2020,
        year_to=2021,
        limit=5,
        page=3,
        sort="newest",
    )
    p = seen[0]
    assert p["search_query"] == (
        "all:graph AND all:nets AND au:Ada AND au:Lovelace "
        "AND submittedDate:[202001010000 TO 202112312359]"
    )
    assert (p["start"], p["max_results"], p["sortBy"]) == ("10", "5", "submittedDate")
    assert external.search_arxiv(c, q=None, author=None) == ([], 0)  # nothing to ask


def test_normalize_semantic_scholar():
    works, total = external.search_semantic_scholar(
        fast(SemanticScholarClient, lambda r: httpx.Response(200, json=S2)), q="graph"
    )
    assert total == 7 and len(works) == 2  # the record with a bad id is dropped
    w = works[0]
    assert w["doi"] == "10.1000/seed1" and w["arxiv_id"] == "2001.00001"
    assert w["citations"] == 130 and w["pdf_url"] == "https://example.org/s2.pdf"
    assert w["semantic_scholar_id"] == "0123456789abcdef0123456789abcdef01234567"
    assert works[1]["pdf_url"] is None and works[1]["is_oa"] is False


def test_semantic_scholar_author_postfilter_and_params():
    seen = []

    def handler(req):
        seen.append(req.url.params)
        return httpx.Response(200, json=S2)

    c = fast(SemanticScholarClient, handler)
    works, _ = external.search_semantic_scholar(
        c, q="graph", author="ada lovelace", year_from=2019, open_access=True, min_citations=3
    )
    assert [w["authors"][0]["name"] for w in works] == ["Ada Lovelace"]
    p = seen[0]
    assert p["year"] == "2019-" and "openAccessPdf" in p and p["minCitationCount"] == "3"
    assert p["query"] == "graph ada lovelace"


def test_normalize_core_drops_insecure_links_and_bad_ids(monkeypatch):
    monkeypatch.setattr(clients, "_core_key", KEY)
    c = fast(CoreClient, lambda r: httpx.Response(200, json=CORE))
    works, total = external.search_core(c, q="graph")
    assert total == 9 and [w["core_id"] for w in works] == ["12345", "777"]
    assert works[0]["pdf_url"] == "https://core.example.org/download/12345.pdf"
    assert works[1]["pdf_url"] is None  # http link is not an acceptable download location
    assert external.core_pdf_for_doi(c, "10.1000/seed1") == works[0]["pdf_url"]
    assert external.core_pdf_for_doi(c, "10.1000/other") is None


def test_core_query_is_sanitised(monkeypatch):
    q = external.core_query('graph" OR doi:1', 'Ada" OR x', 2000, None)
    assert q.count('"') == 2
    assert q == (
        '(graph AND doi AND 1) AND authors:"Ada x" AND yearPublished>=2000 AND yearPublished<=2200'
    )


# ---------------------------------------------------------------- merge


def test_merge_by_doi_arxiv_and_title():
    ax, _ = external.parse_arxiv(ARXIV)
    s2, _ = external.search_semantic_scholar(
        fast(SemanticScholarClient, lambda r: httpx.Response(200, json=S2)), q="g"
    )
    oa = external.blank_work(
        "openalex",
        "Graph Neural Networks for Molecular Property Prediction",
        doi="10.1000/seed1",
        openalex_id="https://openalex.org/W1001",
        year=2020,
    )
    titled = external.blank_work("core", "Semantic Scholar only paper about graphs!", core_id="9")
    merged = external.merge_works([[oa], s2, ax, [titled]])
    by_title = {w["title"]: w for w in merged}
    seed = by_title["Graph Neural Networks for Molecular Property Prediction"]
    assert seed["sources"] == ["openalex", "semantic_scholar", "arxiv"]
    assert seed["arxiv_id"] == "2001.00001" and seed["citations"] == 130
    assert seed["pdf_url"] == "https://example.org/s2.pdf"
    assert seed["openalex_id"] == "https://openalex.org/W1001"
    s2only = by_title["Semantic Scholar only paper about graphs"]
    assert s2only["sources"] == ["semantic_scholar", "core"] and s2only["core_id"] == "9"
    assert len(merged) == 3  # seed, s2-only, arxiv-only
    short = external.merge_works(
        [[external.blank_work("a", "Short"), external.blank_work("b", "short")]]
    )
    assert len(short) == 2  # too-short titles are not a safe merge key
