"""Multi-source search, author search, arXiv save and the arXiv reference check (offline)."""

import json
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, select
from test_research_api import OA, collection

from mrscholar_backend.api.papers import (
    check_router,
    citations_router,
    library_router,
    papers_router,
)
from mrscholar_backend.models import Paper, Professor
from mrscholar_backend.professors.openalex import CROSSREF_URL, OpenAlexClient
from mrscholar_backend.research import clients
from mrscholar_backend.research.clients import (
    ArxivClient,
    CoreClient,
    RateLimiter,
    SemanticScholarClient,
)

FIX = Path(__file__).parent / "fixtures" / "research"
ARXIV = (FIX / "arxiv_feed.xml").read_bytes()
S2 = json.loads((FIX / "s2_search.json").read_text("utf-8"))
CORE = json.loads((FIX / "core_search.json").read_text("utf-8"))
AUTHORS = json.loads((FIX / "openalex_authors.json").read_text("utf-8"))
KEY = "core-sekret-key-12345"


class Multi:
    """Offline OpenAlex, Crossref, arXiv, Semantic Scholar and CORE; records every request."""

    def __init__(self) -> None:
        self.seen: list[httpx.Request] = []
        self.down: set[str] = set()

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.seen.append(req)
        host = req.url.host
        if host in self.down:
            return httpx.Response(500)
        p = req.url.params
        if host == "api.openalex.org":
            if req.url.path == "/authors":
                return httpx.Response(200, json=AUTHORS)
            if p.get("filter", "").startswith("openalex:"):
                res = [OA[i] for i in p["filter"][9:].split("|") if i in OA]
            elif p.get("filter", "").startswith("doi:"):
                res = [w for w in OA.values() if w["doi"].endswith(p["filter"][4:])]
            else:
                res = [OA["W1001"], OA["W2001"]]
            return httpx.Response(200, json={"meta": {"count": len(res)}, "results": res})
        if host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": []}})
        if host == "export.arxiv.org":
            return httpx.Response(200, content=ARXIV)
        if host == "api.semanticscholar.org":
            return httpx.Response(200, json=S2)
        assert host == "api.core.ac.uk", req.url
        return httpx.Response(200, json=CORE)


@pytest.fixture
def multi(api, monkeypatch):
    for r in (papers_router, library_router, citations_router, check_router):
        api.app.include_router(r)
    m = Multi()
    t = httpx.MockTransport(m.handler)
    st = api.app.state
    st.openalex_client_factory = lambda: OpenAlexClient(
        transport=t, min_interval=0, sleep=lambda _s: None
    )
    st.crossref_client_factory = lambda: OpenAlexClient(
        base_url=CROSSREF_URL, transport=t, min_interval=0, sleep=lambda _s: None
    )
    kw = {"transport": t, "min_interval": 0, "backoff": 0, "limiter": RateLimiter()}
    st.arxiv_client_factory = lambda: ArxivClient(sleep=lambda _s: None, **kw)
    st.s2_client_factory = lambda: SemanticScholarClient(sleep=lambda _s: None, **kw)
    st.core_client_factory = lambda: CoreClient(sleep=lambda _s: None, **kw)
    monkeypatch.setattr(clients, "_core_key", "")
    monkeypatch.delenv(clients.CORE_KEY_ENV, raising=False)
    m.api = api
    return m


def search(m, **body):
    body.setdefault("q", "graph neural networks")
    return m.api.post("/papers/search", json=body)


def test_default_search_is_openalex_only_and_backward_compatible(multi):
    r = search(multi)
    assert r.status_code == 200
    body = r.json()
    assert set(body) >= {"items", "total", "limit", "offset"}
    assert {u.url.host for u in multi.seen} == {"api.openalex.org"}
    assert body["items"][0]["sources"] == ["openalex"]
    assert body["source_status"]["openalex"]["status"] == "ok"


def test_single_sources(multi, monkeypatch):
    r = search(multi, source="arxiv").json()
    assert [i["arxiv_id"] for i in r["items"]] == ["2001.00001", "2105.12345"]
    assert r["total"] == 42 and r["items"][0]["sources"] == ["arxiv"]
    r = search(multi, source="semantic_scholar").json()
    assert r["total"] == 7 and r["items"][0]["citations"] == 130
    assert {u.url.host for u in multi.seen} == {"export.arxiv.org", "api.semanticscholar.org"}


def test_core_unavailable_without_key_is_not_an_error(multi):
    r = search(multi, source="core")
    assert r.status_code == 200
    assert r.json()["items"] == []
    assert r.json()["source_status"]["core"]["status"] == "unavailable"
    assert all(u.url.host != "api.core.ac.uk" for u in multi.seen)
    srcs = {
        x["id"]: x["available"] for x in multi.api.get("/papers/search/sources").json()["items"]
    }
    assert srcs == {"openalex": True, "semantic_scholar": True, "arxiv": True, "core": False}


def test_core_with_key(multi, monkeypatch):
    monkeypatch.setattr(clients, "_core_key", KEY)
    r = search(multi, source="core", author="Ada Lovelace", year_from=2019)
    assert r.json()["items"][0]["core_id"] == "12345"
    req = multi.seen[-1]
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert KEY not in str(req.url)
    assert 'authors:"Ada Lovelace"' in req.url.params["q"]
    srcs = {
        x["id"]: x["available"] for x in multi.api.get("/papers/search/sources").json()["items"]
    }
    assert srcs["core"] is True


def test_all_sources_merged_and_deduplicated(multi, monkeypatch):
    monkeypatch.setattr(clients, "_core_key", KEY)
    r = search(multi, source="all", limit=50)
    assert r.status_code == 200
    body = r.json()
    seed = next(i for i in body["items"] if i["doi"] == "10.1000/seed1")
    assert seed["sources"] == ["openalex", "semantic_scholar", "arxiv", "core"]
    assert seed["arxiv_id"] == "2001.00001" and seed["core_id"] == "12345"
    assert len({i["title"].lower() for i in body["items"]}) == len(body["items"])
    assert {v["status"] for v in body["source_status"].values()} == {"ok"}
    assert body["total"] >= len(body["items"])


def test_all_sources_limit_caps_merged_list(multi):
    r = search(multi, source="all", limit=2).json()
    assert len(r["items"]) == 2


def test_all_survives_one_source_down_but_single_source_failure_is_502(multi):
    multi.down.add("export.arxiv.org")
    r = search(multi, source="all")
    assert r.status_code == 200
    st = r.json()["source_status"]
    assert st["arxiv"] == {
        "status": "error",
        "message": "the source could not be reached",
        "count": 0,
    }
    assert st["openalex"]["status"] == "ok"
    bad = search(multi, source="arxiv")
    assert bad.status_code == 502
    assert "export.arxiv.org" not in bad.text


def test_unsupported_filters_are_skipped_not_errors(multi):
    r = search(multi, source="arxiv", min_citations=5)
    assert r.status_code == 200 and r.json()["source_status"]["arxiv"]["status"] == "skipped"
    assert multi.seen == []


def test_author_filter_openalex_uses_resolved_author_ids(multi):
    r = search(multi, author="Ada Lovelace", q="graph")
    assert r.status_code == 200
    works = [u for u in multi.seen if u.url.path == "/works"]
    assert works[-1].url.params["filter"] == "author.id:A1|A99"
    assert works[-1].url.params["search"] == "graph"


def test_author_only_search_without_q(multi):
    r = multi.api.post("/papers/search", json={"author": "Ada Lovelace", "source": "arxiv"})
    assert r.status_code == 200
    assert multi.seen[-1].url.params["search_query"] == "au:Ada AND au:Lovelace"


def test_doi_query_goes_to_openalex_only_in_all(multi):
    r = search(multi, q="10.1000/seed1", source="all").json()
    st = r["source_status"]
    assert st["openalex"]["status"] == "ok"
    assert {st[k]["status"] for k in ("arxiv", "semantic_scholar")} == {"skipped"}


def test_arxiv_id_query(multi):
    search(multi, q="arXiv:2001.00001v2", source="arxiv")
    assert multi.seen[-1].url.params["id_list"] == "2001.00001"


def test_search_marks_papers_already_in_library(multi):
    cid = collection(multi.api)
    r = multi.api.post(
        f"/library/collections/{cid}/papers",
        json={"manual": {"title": "An arXiv only paper", "arxiv_id": "arxiv:2105.12345"}},
    )
    assert r.status_code == 201, r.text
    assert r.json()["paper"]["arxiv_id"] == "2105.12345"
    items = search(multi, source="arxiv").json()["items"]
    assert items[1]["library_paper_id"] == r.json()["paper_id"]
    assert items[0]["library_paper_id"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"q": "x", "source": "google"},
        {"source": "arxiv"},
        {"q": "x", "author": "a"},
        {"q": "x", "author": "a\x00b"},
        {"author": "x" * 201},
        {"q": "x\x00", "source": "arxiv"},
        {"q": "x", "source": "all", "limit": 51},
    ],
)
def test_search_rejects_bad_input(multi, body):
    assert multi.api.post("/papers/search", json=body).status_code == 422
    assert multi.seen == []


def test_hostile_query_text_stays_inside_the_query(multi):
    search(multi, q='a" OR all:b&max_results=999 (x)', source="arxiv")
    p = multi.seen[-1].url.params
    assert p["max_results"] == "25"
    assert "&" not in p["search_query"] and '"' not in p["search_query"]


# ---------------------------------------------------------------- authors


def test_author_search_links_professors(multi):
    with Session(multi.api.app.state.engine) as s:
        s.add(Professor(name="Ada Lovelace", openalex_id="https://openalex.org/A1"))
        s.commit()
        pid = s.exec(select(Professor.id)).first()
    r = multi.api.get("/papers/search/authors", params={"q": "Ada Lovelace"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["limit"], body["offset"], body["total"]) == (10, 0, 2)
    first, second = body["items"]  # the record with a bad id is dropped
    assert first["openalex_id"] == "https://openalex.org/A1"
    assert first["institution"] == "MIT" and first["works_count"] == 40
    assert first["professor_id"] == pid and second["professor_id"] is None
    assert multi.seen[-1].url.params["search"] == "Ada Lovelace"


@pytest.mark.parametrize("q", ["", "a", "x" * 201, "ab\x00c", "   "])
def test_author_search_rejects_bad_names(multi, q):
    assert multi.api.get("/papers/search/authors", params={"q": q}).status_code == 422
    assert multi.seen == []


def test_author_search_upstream_failure(multi):
    multi.down.add("api.openalex.org")
    r = multi.api.get("/papers/search/authors", params={"q": "Ada"})
    assert r.status_code == 502 and "openalex.org" not in r.text


# ---------------------------------------------------------------- save by arXiv id


def test_save_by_arxiv_id(multi):
    cid = collection(multi.api)
    r = multi.api.post(f"/library/collections/{cid}/papers", json={"arxiv_id": "2001.00001v2"})
    assert r.status_code == 201, r.text
    paper = r.json()["paper"]
    assert paper["arxiv_id"] == "2001.00001" and paper["title"].startswith("Graph neural")
    again = multi.api.post(f"/library/collections/{cid}/papers", json={"arxiv_id": "2001.00001"})
    assert again.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"arxiv_id": "../etc/passwd"},
        {"arxiv_id": "2001.00001", "doi": "10.1000/x"},
        {"manual": {"title": "t", "arxiv_id": "bad id"}},
        {"manual": {"title": "t", "semantic_scholar_id": "xyz"}},
        {"manual": {"title": "t", "core_id": "1;2"}},
        {"manual": {"title": "t\x00"}},
    ],
)
def test_save_rejects_bad_ids(multi, body):
    cid = collection(multi.api)
    assert multi.api.post(f"/library/collections/{cid}/papers", json=body).status_code == 422


def test_saving_does_not_steal_an_arxiv_id(multi):
    cid = collection(multi.api)
    multi.api.post(f"/library/collections/{cid}/papers", json={"arxiv_id": "2001.00001"})
    r = multi.api.post(
        f"/library/collections/{cid}/papers",
        json={"doi": "10.1000/seed1"},
    )
    assert r.status_code == 201
    with Session(multi.api.app.state.engine) as s:
        owners = s.exec(select(Paper.id).where(Paper.arxiv_id == "2001.00001"))
        assert len(owners.all()) == 1


# ---------------------------------------------------------------- reference check


def refs(m, text):
    return m.api.post("/research-check/references", json={"text": text})


def test_reference_checker_uses_arxiv_ids(multi):
    text = (
        "[1] A. Lovelace, B. Stone (2020). Graph neural networks for molecular property "
        "prediction. arXiv:2001.00001.\n"
        "[2] Nobody (2021). A made up paper on nothing. arXiv:2999.99999."
    )
    r = refs(multi, text)
    assert r.status_code == 200, r.text
    first, second = r.json()["items"]
    assert first["arxiv_id"] == "2001.00001" and first["status"] == "verified"
    assert first["match"]["source"] == "arxiv"
    assert second["status"] in ("not_found", "mismatch")
    arxiv_calls = [u for u in multi.seen if u.url.host == "export.arxiv.org"]
    assert len(arxiv_calls) == 1  # one batched lookup for all ids
    assert arxiv_calls[0].url.params["id_list"] == "2001.00001,2999.99999"


def test_reference_checker_bibtex_eprint_and_wrong_title(multi):
    bib = """@article{x, title={Completely different title about cooking}, year={2020},
      author={A. Person}, eprint={2001.00001}, archivePrefix={arXiv}}"""
    item = refs(multi, bib).json()["items"][0]
    assert item["arxiv_id"] == "2001.00001"
    assert item["status"] == "mismatch"
    assert "arXiv id belongs to a paper with a different title" in " ".join(item["reasons"])


def test_reference_checker_arxiv_down_still_checks_others(multi):
    multi.down.add("export.arxiv.org")
    text = (
        "[1] A. Lovelace (2020). Graph neural networks for molecular property "
        "prediction. arXiv:2001.00001"
    )
    item = refs(multi, text).json()["items"][0]
    assert item["status"] == "verified"  # OpenAlex still answered
    assert "arXiv could not be reached" in item["reasons"]


def test_reference_checker_without_arxiv_ids_does_not_call_arxiv(multi):
    refs(multi, "[1] A. Lovelace (2020). Graph neural networks for molecular property prediction.")
    assert all(u.url.host != "export.arxiv.org" for u in multi.seen)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/papers/search"),
        ("get", "/papers/search/authors?q=ada"),
        ("get", "/papers/search/sources"),
    ],
)
def test_new_search_routes_require_token(multi, anon, method, path):
    anon.app.include_router(papers_router)
    assert anon.request(method.upper(), path).status_code == 401
    forged = {"Authorization": "Bearer forged"}
    assert anon.request(method.upper(), path, headers=forged).status_code == 401
