import json
import time
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session

from mrscholar_backend.api.papers import (
    check_router,
    citations_router,
    library_router,
    papers_router,
)
from mrscholar_backend.models import Professor
from mrscholar_backend.professors.openalex import CROSSREF_URL, OpenAlexClient

FIX = Path(__file__).parent / "fixtures" / "research"
OA = json.loads((FIX / "openalex_works.json").read_text("utf-8"))
CR = json.loads((FIX / "crossref_items.json").read_text("utf-8"))


class Net:
    """Offline OpenAlex + Crossref built from the saved fixtures; records every request."""

    def __init__(self) -> None:
        self.seen: list[httpx.Request] = []
        self.fail = False
        self.crossref = dict(CR)

    def _oa(self, req: httpx.Request) -> httpx.Response:
        p = req.url.params
        f = p.get("filter", "")
        if p.get("search"):
            res = [OA["W1001"], OA["W2001"], OA["W3001"]]
        elif f.startswith("doi:"):
            dois = f[4:].split("|")
            res = [
                w for w in OA.values() if (w["doi"] or "").removeprefix("https://doi.org/") in dois
            ]
        elif f.startswith("openalex:"):
            res = [OA[i] for i in f[9:].split("|") if i in OA]
        elif f.startswith("cites:"):
            res = [OA["W3001"]] if f == "cites:W1001" else []
        elif f.startswith("author.id:"):
            res = [OA["W4001"], OA["W3001"]]
        elif f.startswith("topics.id:"):
            res = [OA["W3001"], OA["W2001"]]
        else:
            res = []
        return httpx.Response(200, json={"meta": {"count": len(res)}, "results": res})

    def _cr(self, req: httpx.Request) -> httpx.Response:
        p = req.url.params
        if p.get("filter", "").startswith("doi:"):
            item = self.crossref.get(p["filter"][4:])
            items = [item] if item else []
        else:
            q = set(p.get("query.bibliographic", "").lower().split())
            items = [
                i
                for i in self.crossref.values()
                if len(q & set(i["title"][0].lower().split())) >= 3
            ]
        return httpx.Response(200, json={"message": {"items": items}})

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.seen.append(req)
        if self.fail:
            return httpx.Response(500)
        if req.url.host == "api.openalex.org":
            return self._oa(req)
        assert req.url.host == "api.crossref.org", req.url
        return self._cr(req)


@pytest.fixture
def net(api):
    for r in (papers_router, library_router, citations_router, check_router):
        api.app.include_router(r)
    n = Net()
    api.app.state.openalex_client_factory = lambda: OpenAlexClient(
        transport=httpx.MockTransport(n.handler), min_interval=0, sleep=lambda _s: None
    )
    api.app.state.crossref_client_factory = lambda: OpenAlexClient(
        base_url=CROSSREF_URL,
        transport=httpx.MockTransport(n.handler),
        min_interval=0,
        sleep=lambda _s: None,
    )
    n.api = api
    return n


def collection(api, name="Lib"):
    r = api.post("/library/collections", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def save(api, cid, **body):
    return api.post(f"/library/collections/{cid}/papers", json=body)


def refs(net, text):
    return net.api.post("/research-check/references", json={"text": text})


def sim(net, body):
    return net.api.post("/research-check/similarity", json=body)


# ---------------------------------------------------------------- auth


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/papers/search"),
        ("get", "/papers/doi/10.1000/seed1"),
        ("post", "/papers/similar"),
        ("get", "/library/collections"),
        ("get", "/citations/export?collection_id=1"),
        ("post", "/citations/import"),
        ("post", "/research-check/references"),
        ("post", "/research-check/similarity"),
    ],
)
def test_requires_token(net, anon, method, path):
    anon.app.include_router(papers_router)
    verb = method.upper()
    assert anon.request(verb, path).status_code == 401
    forged = {"Authorization": "Bearer forged"}
    assert anon.request(verb, path, headers=forged).status_code == 401
    assert net.api.request(verb, path).status_code != 401


# ---------------------------------------------------------------- search


def test_search_filters_and_professor_link(net):
    with Session(net.api.app.state.engine) as s:
        s.add(Professor(name="Ada Lovelace", openalex_id="https://openalex.org/A1"))
        s.commit()
    r = net.api.post(
        "/papers/search",
        json={
            "q": "graph networks",
            "year_from": 2018,
            "year_to": 2022,
            "open_access": True,
            "min_citations": 10,
            "work_type": "article",
            "sort": "citations",
            "limit": 10,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["total"], body["limit"], body["offset"]) == (3, 10, 0)
    req = net.seen[-1].url.params
    assert req["filter"] == "publication_year:2018-2022,is_oa:true,cited_by_count:>9,type:article"
    assert req["sort"] == "cited_by_count:desc"
    first = body["items"][0]
    assert first["title"].startswith("Graph neural networks")
    assert first["abstract"].startswith("We study")
    assert first["authors"][0]["professor_id"] is not None
    assert first["authors"][1]["professor_id"] is None
    assert first["institutions"] == ["MIT"]
    assert {u.url.host for u in net.seen} == {"api.openalex.org"}


def test_search_doi_query_does_direct_lookup(net):
    r = net.api.post("/papers/search", json={"q": "https://doi.org/10.1000/SEED1"})
    assert r.json()["total"] == 1
    assert net.seen[-1].url.params["filter"] == "doi:10.1000/seed1"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"q": ""},
        {"q": "x" * 301},
        {"q": "a\x00b"},
        {"q": "a", "year_from": 2022, "year_to": 2000},
        {"q": "a", "work_type": "article,is_oa:false"},
        {"q": "a", "limit": 51},
        {"q": "a", "page": 0},
        {"q": "a", "sort": "random"},
        {"q": "a", "min_citations": -1},
        {"q": "a", "extra": 1},
    ],
)
def test_search_rejects_bad_input(net, body):
    assert net.api.post("/papers/search", json=body).status_code == 422
    assert net.seen == []


def test_search_upstream_failure_is_502_without_internals(net):
    net.fail = True
    r = net.api.post("/papers/search", json={"q": "x"})
    assert r.status_code == 502
    assert "500" not in r.text and "http" not in r.text.lower()


def test_doi_lookup(net):
    ok = net.api.get("/papers/doi/10.1000/seed1")
    assert ok.status_code == 200 and ok.json()["doi"] == "10.1000/seed1"
    assert net.api.get("/papers/doi/10.1000/missing").status_code == 404
    n = len(net.seen)
    for bad in ["10.1000/a,b", "10.1000/a%7Cb", "nonsense", "10.1000/a%00", "10.1000/a&x=1"]:
        assert net.api.get(f"/papers/doi/{bad}").status_code == 422, bad
    assert len(net.seen) == n  # nothing hostile reached the network


# ---------------------------------------------------------------- similar


def test_similar_ranks_with_reasons(net):
    r = net.api.post("/papers/similar", json={"dois": ["10.1000/seed1"], "limit": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [s["openalex_id"] for s in body["seeds"]] == ["https://openalex.org/W1001"]
    items = {i["openalex_id"].rsplit("/", 1)[1]: i for i in body["items"]}
    assert set(items) == {"W2001", "W3001", "W4001"}
    assert any("cited by seed" in x for x in items["W2001"]["reasons"])
    assert any("cites seed" in x for x in items["W3001"]["reasons"])
    assert any("shared author Ada Lovelace" in x for x in items["W4001"]["reasons"])
    scores = [i["score"] for i in body["items"]]
    assert scores == sorted(scores, reverse=True)
    assert body["items"][0]["openalex_id"].endswith("W3001")  # cites + author + topic


def test_similar_from_library_paper_and_errors(net):
    api = net.api
    cid = collection(api)
    pid = save(api, cid, doi="10.1000/seed1").json()["paper_id"]
    ok = api.post("/papers/similar", json={"paper_ids": [pid]})
    assert ok.status_code == 200 and ok.json()["items"]
    assert api.post("/papers/similar", json={"paper_ids": [9999]}).status_code == 404
    assert api.post("/papers/similar", json={"dois": ["10.1000/nothing"]}).status_code == 404
    for body in [
        {},
        {"dois": ["10.1000/a,b"]},
        {"openalex_ids": ["W1,W2"]},
        {"openalex_ids": ["W1", "W2", "W3", "W4", "W5", "W6"]},
        {"dois": ["bad"]},
    ]:
        assert api.post("/papers/similar", json=body).status_code == 422, body


# ---------------------------------------------------------------- library


def test_library_save_update_filter_remove(net):
    api = net.api
    cid = collection(api)
    r = save(api, cid, doi="10.1000/seed1", tags=["gnn", "gnn", "read"], notes="key paper")
    assert r.status_code == 201, r.text
    entry = r.json()
    assert entry["tags"] == ["gnn", "read"] and entry["paper"]["title"].startswith("Graph")
    pid = entry["paper_id"]
    again = save(api, cid, openalex_id="W1001", tags=["x"])
    assert again.status_code == 200 and again.json()["paper_id"] == pid  # upserted, not duplicated
    assert api.get("/papers", params={"doi": "10.1000/seed1"}).json()["total"] == 1
    save(api, cid, manual={"title": "My own note", "year": 2024, "authors": ["Me Too"]})
    listing = api.get(f"/library/collections/{cid}/papers", params={"tag": "x"}).json()
    assert listing["total"] == 1 and listing["items"][0]["paper_id"] == pid
    p = api.patch(f"/library/collections/{cid}/papers/{pid}", json={"notes": "new"})
    assert p.status_code == 200 and p.json()["notes"] == "new" and p.json()["tags"] == ["x"]
    cols = api.get("/library/collections").json()
    assert cols["items"][0]["paper_count"] == 2
    assert api.delete(f"/library/collections/{cid}/papers/{pid}").status_code == 204
    assert api.delete(f"/library/collections/{cid}/papers/{pid}").status_code == 404


def test_library_save_errors(net):
    api = net.api
    cid = collection(api)
    assert save(api, 999, doi="10.1000/seed1").status_code == 404
    assert save(api, cid, doi="10.1000/missing").status_code == 404
    assert save(api, cid, doi="10.1000/a,b").status_code == 422
    assert save(api, cid, openalex_id="W1,W2").status_code == 422
    assert save(api, cid).status_code == 422
    assert save(api, cid, doi="10.1000/seed1", manual={"title": "x"}).status_code == 422
    assert save(api, cid, manual={"title": "x", "doi": "bad"}).status_code == 422
    assert save(api, cid, doi="10.1000/seed1", notes="a\x00b").status_code == 422
    assert api.patch(f"/library/collections/{cid}/papers/5", json={}).status_code == 404


def test_analysis(net):
    api = net.api
    cid = collection(api)
    for oid in ("W1001", "W2001", "W3001", "W4001"):
        assert save(api, cid, openalex_id=oid).status_code == 201
    with Session(api.app.state.engine) as s:
        s.add(Professor(name="Bob Stone", openalex_id="https://openalex.org/A2"))
        s.commit()
    a = api.get(f"/library/collections/{cid}/analysis")
    assert a.status_code == 200, a.text
    body = a.json()
    assert body["paper_count"] == 4
    authors = {x["name"]: x for x in body["top_authors"]}
    assert authors["Ada Lovelace"]["papers"] == 2 and authors["Bob Stone"]["papers"] == 2
    assert authors["Bob Stone"]["professor_id"] is not None
    assert body["top_venues"][0] == {"name": "Journal of Graph Learning", "papers": 4}
    assert {i["name"] for i in body["top_institutions"]} == {"MIT", "ETH"}
    assert [t["year"] for t in body["timeline"]] == [2017, 2019, 2020, 2022]
    assert body["most_cited"][0]["citations"] == 900
    kw = {k["name"]: k["papers"] for k in body["keywords"]}
    assert kw["Graph Neural Networks"] == 3 and kw["molecules"] == 4
    edges = {(e["from"], e["to"]) for e in body["network"]["edges"]}
    ids = {n["title"][:5]: n["paper_id"] for n in body["network"]["nodes"]}
    assert (ids["Graph"], ids["Messa"]) in edges  # W1001 cites W2001
    assert (ids["Pretr"], ids["Graph"]) in edges and len(edges) == 3
    assert api.get("/library/collections/999/analysis").status_code == 404


# ---------------------------------------------------------------- citations


def test_export_and_format(net):
    api = net.api
    cid = collection(api)
    pid = save(api, cid, doi="10.1000/seed1").json()["paper_id"]
    bib = api.get("/citations/export", params={"collection_id": cid})
    assert bib.status_code == 200 and "@article{Lovelace2020graph," in bib.text
    assert "doi = {10.1000/seed1}" in bib.text
    ris = api.get("/citations/export", params={"format": "ris", "paper_ids": str(pid)})
    assert ris.text.startswith("TY  - JOUR") and "DO  - 10.1000/seed1" in ris.text
    for bad in (
        {},
        {"collection_id": cid, "paper_ids": "1"},
        {"format": "docx", "collection_id": cid},
        {"paper_ids": "1;drop"},
    ):
        assert api.get("/citations/export", params=bad).status_code == 422, bad
    assert api.get("/citations/export", params={"collection_id": 999}).status_code == 404
    assert api.get("/citations/export", params={"paper_ids": "999"}).status_code == 404
    for style in ("apa", "ieee", "harvard", "vancouver"):
        r = api.post("/citations/format", json={"style": style, "paper_ids": [pid]})
        assert r.status_code == 200 and "Graph neural networks" in r.json()["items"][0]["text"]
    bad_style = api.post("/citations/format", json={"style": "mla", "paper_ids": [pid]})
    assert bad_style.status_code == 422


def test_bibtex_import_roundtrip(net):
    api = net.api
    cid = collection(api)
    save(api, cid, doi="10.1000/seed1")
    bib = api.get("/citations/export", params={"collection_id": cid}).text
    new = api.post("/library/collections", json={"name": "Other"}).json()["id"]
    r = api.post("/citations/import", json={"bibtex": bib, "collection_id": new})
    assert r.status_code == 201 and r.json()["imported"] == 1
    assert api.get("/papers", params={"doi": "10.1000/seed1"}).json()["total"] == 1
    typed = "@article{x, title={Typed {Entry}}, year={2021}, author={Doe, Jane}}"
    for _ in range(2):
        assert api.post("/citations/import", json={"bibtex": typed}).json()["imported"] == 1
    assert api.get("/papers", params={"year": 2021}).json()["total"] == 1  # title+year dedupe
    missing = api.post("/citations/import", json={"bibtex": typed, "collection_id": 999})
    assert missing.status_code == 404


def test_bibtex_import_hostile(net):
    api = net.api
    start = time.monotonic()
    for text in (
        "@article{k, title = " + "{" * 100_000 + "}",
        "@article{" * 50_000,
        "@a{b,c=" + '"' * 400_000,
        "garbage with no entries at all",
    ):
        r = api.post("/citations/import", json={"bibtex": text})
        assert r.status_code == 201 and r.json()["imported"] == 0, text[:20]
    assert time.monotonic() - start < 15
    assert api.post("/citations/import", json={"bibtex": "x" * 500_001}).status_code == 422
    assert api.post("/citations/import", json={"bibtex": "@a{b,\x00}"}).status_code == 422
    assert api.post("/citations/import", json={"bibtex": ""}).status_code == 422
    nested = "@article{k, title = " + "{" * 5000 + "x" + "}" * 5000 + "}"
    assert api.post("/citations/import", json={"bibtex": nested}).json()["imported"] == 0


# ---------------------------------------------------------------- reference checker


def test_reference_checker_statuses(net):
    text = "\n".join(
        [
            '[1] A. Lovelace, "Graph neural networks for molecular property prediction," 2020. '
            "doi:10.1000/seed1",
            '[2] B. Stone, "Totally different claims about graphs," 2020. doi:10.1000/other',
            '[3] C. Made, "A paper nobody ever wrote about nothing," 2021. doi:10.1000/ghost',
            "[4] C. Gauss (2017). Message passing for quantum chemistry. Some Journal.",
            "[5] Z. Nobody (2019). Zebra stripes in lunar cheese. Fantasy J.",
            '[6] A. Lovelace, "Graph neural networks for molecular property prediction," 1999. '
            "doi:10.1000/seed1",
        ]
    )
    r = refs(net, text)
    assert r.status_code == 200, r.text
    body = r.json()
    status = [i["status"] for i in body["items"]]
    assert status == ["verified", "mismatch", "not_found", "verified", "not_found", "mismatch"]
    assert body["counts"] == {"verified": 2, "mismatch": 2, "not_found": 2}
    items = body["items"]
    assert items[0]["match"]["source"] == "crossref" and items[0]["match"]["doi"] == "10.1000/seed1"
    assert any("different title" in x for x in items[1]["reasons"])
    assert items[2]["match"] is None and items[2]["reasons"]
    assert any("year 1999" in x for x in items[5]["reasons"])


def test_reference_checker_bibtex_and_openalex_fallback(net):
    del net.crossref["10.1000/ref1"]  # Crossref misses it, OpenAlex has it
    bib = (
        "@article{r, title={Message passing for quantum chemistry}, year={2017}, "
        "doi={10.1000/ref1}}"
    )
    item = refs(net, bib).json()["items"][0]
    assert item["status"] == "verified" and item["match"]["source"] == "openalex"


def test_reference_checker_services_down_is_unchecked(net):
    net.fail = True
    r = refs(net, "[1] Some Paper Title Here (2020).")
    assert r.status_code == 200 and r.json()["items"][0]["status"] == "unchecked"


def test_reference_checker_input_limits(net):
    assert refs(net, "").status_code == 422
    assert refs(net, "a\x00b").status_code == 422
    assert refs(net, "x" * 100_001).status_code == 422
    many = "\n".join(f"[{i}] Paper number {i} about things (2020)." for i in range(200))
    assert refs(net, many).json()["total"] == 50
    assert net.api.post("/research-check/references", json={}).status_code == 422


# ---------------------------------------------------------------- similarity check


def test_similarity_check_against_library(net):
    api = net.api
    cid = collection(api)
    save(api, cid, openalex_id="W1001", notes="Remember: baseline for my thesis chapter")
    save(api, cid, manual={"title": "Reefs", "abstract": "Coral reefs shelter fish in warm seas"})
    abstract = OA["W1001"]["abstract_inverted_index"]
    words = [w for _, w in sorted((p[0], w) for w, p in abstract.items())]
    draft = "My review begins here. " + " ".join(words[:20]) + " and then I continue alone."
    r = sim(net, {"text": draft, "collection_id": cid})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["passages"] and body["passages"][0]["paper_title"].startswith("Graph neural")
    assert body["passages"][0]["text"].startswith(words[0])
    assert body["overlap_ratio"] > 0.4
    whole = sim(net, {"text": draft})
    assert whole.status_code == 200 and whole.json()["passages"]
    assert sim(net, {"text": "Entirely original prose."}).json()["passages"] == []


def test_similarity_check_limits(net):
    assert sim(net, {"text": "x" * 200_001}).status_code == 422
    assert sim(net, {"text": ""}).status_code == 422
    assert sim(net, {"text": "a\x00"}).status_code == 422
    assert sim(net, {"text": "ok", "threshold": 1.5}).status_code == 422
    assert sim(net, {"text": "ok", "collection_id": 999}).status_code == 404
    start = time.monotonic()
    big = "alpha beta gamma delta epsilon zeta eta theta iota kappa " * 3500
    assert len(big) <= 200_000
    assert sim(net, {"text": big}).status_code == 200
    assert time.monotonic() - start < 15


def test_research_columns_are_stored(net):
    r = save(net.api, collection(net.api), openalex_id="W2001").json()
    assert r["paper"]["topics"] and r["paper"]["work_type"] == "article"


def test_accent_whitespace_redos_is_fast_on_both_endpoints(net):
    hostile = '@a{k,t={\\" ' + " " * 99_000 + "}}"
    start = time.monotonic()
    imp = net.api.post("/citations/import", json={"bibtex": hostile})
    chk = refs(net, hostile)
    assert imp.status_code == 201 and chk.status_code == 200
    assert time.monotonic() - start < 0.5
