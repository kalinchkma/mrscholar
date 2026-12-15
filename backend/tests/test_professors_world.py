"""Worldwide professor discovery, enrichment, list filters and the sweep. No network: every
OpenAlex and ORCID call goes to a mock transport."""

import asyncio
import json
import sqlite3

import httpx
import pytest
from helpers import finish_job, make, uni
from sqlmodel import Session, select

from mrscholar_backend import migrations
from mrscholar_backend.collect import scheduler as sched
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.models import AppSetting, DiscoveryRun, Professor
from mrscholar_backend.professors.discovery import normalize_orcid
from mrscholar_backend.professors.enrich import (
    clean_links,
    clean_url,
    contact_routes,
    parse_orcid_person,
    parse_works,
)
from mrscholar_backend.professors.openalex import OpenAlexClient
from mrscholar_backend.research import trends as tr
from mrscholar_backend.research.clients import OrcidClient
from mrscholar_backend.research.professor_discovery import (
    CURSOR_KEY,
    next_batch,
    run_professor_sweep,
)

ROR_A = "https://ror.org/05a28rw58"
ORCID = "0000-0002-8177-0925"


def author(n, *, senior=True, country="CH", orcid=None):
    return {
        "id": f"https://openalex.org/A{1000 + n}",
        "display_name": f"Prof {n}",
        "orcid": f"https://orcid.org/{orcid}" if orcid else None,
        "works_count": 50 if senior else 3,
        "cited_by_count": 5000 - n,
        "summary_stats": {"h_index": 30 if senior else 1},
        "topics": [{"display_name": "Machine Learning"}],
        "last_known_institutions": [{"country_code": country}],
    }


def authors_handler(rows, seen=None, institutions=None):
    """Serves /authors pages from ``rows`` (honours page and per_page), /institutions, /works."""

    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(req)
        name = req.url.path.strip("/")
        q = req.url.params
        if name == "institutions":
            return httpx.Response(200, json={"results": institutions or []})
        if name == "topics":
            return httpx.Response(200, json={"results": [{"id": "https://openalex.org/T1"}]})
        if name == "works":
            return httpx.Response(200, json={"results": WORKS})
        if name == "authors" and q["filter"].startswith("openalex:"):
            aid = q["filter"].split(":")[1]
            hit = [a for a in rows if a["id"].endswith(aid)]
            return httpx.Response(200, json={"results": hit})
        page, per = int(q.get("page", "1")), int(q["per_page"])
        return httpx.Response(200, json={"results": rows[(page - 1) * per : page * per]})

    return handler


WORKS = [
    {
        "id": "https://openalex.org/W1",
        "doi": "https://doi.org/10.1000/old",
        "title": "Older paper",
        "publication_year": 2021,
        "primary_location": {"source": {"display_name": "Journal A"}},
    },
    {
        "id": "https://openalex.org/W2",
        "doi": None,
        "title": "Newest paper",
        "publication_year": 2025,
        "primary_location": {"source": None, "landing_page_url": "javascript:alert(1)"},
        "open_access": {"oa_url": "https://example.org/paper.pdf"},
    },
    {"id": "bad", "title": "No id"},
    {"id": "https://openalex.org/W3", "title": None},
]


def use_oa(api, handler):
    api.app.state.openalex_client_factory = lambda: OpenAlexClient(
        transport=httpx.MockTransport(handler), sleep=lambda _s: None, min_interval=0
    )


ORCID_PERSON = {
    "researcher-urls": {
        "researcher-url": [
            {"url-name": "Home page", "url": {"value": "https://prof.example.org/~a"}},
            {
                "url-name": "Scholar",
                "url": {"value": "https://scholar.google.com/citations?user=AbC123xyZ_&hl=en"},
            },
            {"url-name": "LinkedIn", "url": {"value": "https://www.linkedin.com/in/a"}},
            {"url-name": "Evil", "url": {"value": "javascript:alert(1)"}},
            {"url-name": "Ftp", "url": {"value": "ftp://files.example.org/x"}},
            {"url-name": "Creds", "url": {"value": "https://user:pw@example.org/"}},
            {"url-name": "Data", "url": {"value": "data:text/html,hi"}},
            {"url-name": "Space", "url": {"value": "https://exa mple.org/"}},
        ]
    },
    "emails": {
        "email": [
            {"email": "private@lab.example.org", "visibility": "limited"},
            {"email": "public@lab.example.org", "visibility": "public"},
            {"email": "not an email"},
        ]
    },
    "keywords": {
        "keyword": [
            {"content": "kernel methods"},
            {"content": "Causality"},
            {"content": "kernel methods"},
        ]
    },
}


def use_orcid(api, doc=ORCID_PERSON, status=200, seen=None):
    def handler(req):
        if seen is not None:
            seen.append(req)
        return httpx.Response(status, json=doc)

    api.app.state.orcid_client_factory = lambda: OrcidClient(
        transport=httpx.MockTransport(handler), sleep=lambda _s: None, min_interval=0
    )


def start(api, **body):
    return api.post("/professors/discovery", json=body)


# ------------------------------------------------------------------ discovery


def test_university_discovery_pages_and_caps(api):
    u = uni(api, "ETH", ror_id=ROR_A, country="CH")
    rows = [author(i, senior=i % 2 == 0) for i in range(40)]  # half are students
    seen: list = []
    use_oa(api, authors_handler(rows, seen))
    job = finish_job(api, start(api, university_id=u["id"], max_authors=12))
    assert job["status"] == "done", job
    res = job["result"]
    assert res["mode"] == "university" and res["created"] == 12
    # per_page is 24: page 1 has 12 seniors, so one page already reaches the cap
    pages = [r.url.params["page"] for r in seen if r.url.path == "/authors"]
    assert pages == ["1"]
    assert "last_known_institutions.ror:" + ROR_A in seen[0].url.params["filter"]
    assert seen[0].url.params["sort"] == "cited_by_count:desc"
    items = api.get("/professors?limit=200").json()["items"]
    assert len(items) == 12 and all(p["country_code"] == "CH" for p in items)
    assert all(p["university_id"] == u["id"] for p in items)
    assert all(p["works_count"] == 50 for p in items)
    # a second run adds nobody
    job2 = finish_job(api, start(api, university_id=u["id"], max_authors=12))
    assert job2["result"]["created"] == 0 and job2["result"]["updated"] == 12


def test_university_discovery_walks_several_pages(api):
    u = uni(api, "ETH", ror_id=ROR_A, country="CH")
    rows = [author(i, senior=i % 3 == 0) for i in range(90)]
    seen: list = []
    use_oa(api, authors_handler(rows, seen))
    job = finish_job(api, start(api, university_id=u["id"], max_authors=20, sort="works"))
    assert job["status"] == "done", job
    assert job["result"]["created"] == 20
    pages = [r.url.params["page"] for r in seen if r.url.path == "/authors"]
    assert pages == ["1", "2"]  # about 14 seniors per 40-row page: two pages reach 20
    assert seen[0].url.params["sort"] == "works_count:desc"


def test_university_without_ror_is_found_by_name(api):
    u = uni(api, "Universitaet Basel", country="CH")
    seen: list = []
    inst = [
        {
            "id": "https://openalex.org/I123",
            "ror": "https://ror.org/02s6k3f65",
            "country_code": "CH",
        }
    ]
    use_oa(api, authors_handler([author(1)], seen, institutions=inst))
    job = finish_job(api, start(api, university_id=u["id"]))
    assert job["status"] == "done" and job["result"]["created"] == 1, job
    assert [r.url.path for r in seen][:2] == ["/institutions", "/authors"]
    assert "ror.org/02s6k3f65" in seen[1].url.params["filter"]


def test_university_not_found_by_name_stores_nothing(api):
    u = uni(api, "Nowhere Institute")
    use_oa(api, authors_handler([author(1)], institutions=[]))
    job = finish_job(api, start(api, university_id=u["id"]))
    assert job["status"] == "done" and job["result"]["created"] == 0
    assert api.get("/professors").json()["total"] == 0


def test_country_discovery_only_that_country_capped_and_empty_first(api):
    ch = [
        uni(api, f"CH Uni {i}", ror_id=f"https://ror.org/0abcd{i:04d}", country="CH")
        for i in range(3)
    ]
    uni(api, "DE Uni", ror_id="https://ror.org/0abcd9999", country="DE")
    seen: list = []
    use_oa(api, authors_handler([author(1), author(2)], seen))
    job = finish_job(api, start(api, country_code="CH", max_universities=2, max_authors=5))
    assert job["status"] == "done", job
    assert job["result"]["mode"] == "country" and job["result"]["universities"] == 2
    filters = [r.url.params["filter"] for r in seen if r.url.path == "/authors"]
    assert len(filters) == 2 and not any("0abcd9999" in f for f in filters)
    # the same two professors upsert once; they belong to the first university
    assert {p["university_id"] for p in api.get("/professors").json()["items"]} == {ch[0]["id"]}
    # a second run goes to a university that still has none
    seen.clear()
    finish_job(api, start(api, country_code="CH", max_universities=1, max_authors=5))
    assert (
        "0abcd0001" in seen[0].url.params["filter"] or "0abcd0002" in seen[0].url.params["filter"]
    )


def test_country_by_name_stored_universities_match_code(api):
    uni(api, "Swiss Uni", ror_id="https://ror.org/0abcd0001", country="Switzerland")
    use_oa(api, authors_handler([author(1)]))
    job = finish_job(api, start(api, country_code="CH"))
    assert job["result"]["created"] == 1


def test_openalex_failure_fails_the_job_cleanly(api):
    u = uni(api, "ETH", ror_id=ROR_A)
    use_oa(api, lambda req: httpx.Response(403, text="secret internals"))
    job = finish_job(api, start(api, university_id=u["id"]))
    assert job["status"] == "failed" and "secret" not in json.dumps(job)
    # the lock is released: a new run can start
    use_oa(api, authors_handler([author(1)]))
    assert finish_job(api, start(api, university_id=u["id"]))["status"] == "done"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"university_id": 1, "country_code": "CH"},
        {"country_code": "ch"},
        {"country_code": "CHE"},
        {"country_code": "C"},
        {"country_code": "1A"},
        {"country_code": "C\x00"},
        {"country_code": "CH\n"},
        {"university_id": 0},
        {"university_id": -3},
        {"university_id": "x"},
        {"university_id": 1, "max_authors": 10**6},
        {"university_id": 1, "max_authors": 0},
        {"country_code": "CH", "max_universities": 500},
        {"university_id": 1, "sort": "name; drop table"},
        {"university_id": 1, "topics": ["a\x00b"]},
        {"university_id": 1, "topics": ["x"] * 6},
        {"university_id": 1, "topics": ["x" * 101]},
        {"university_id": 1, "evil": True},
    ],
)
def test_discovery_rejects_bad_input(api, body):
    assert start(api, **body).status_code == 422


def test_discovery_unknown_targets_are_404(api):
    assert start(api, university_id=99999).status_code == 404
    assert start(api, country_code="ZZ").status_code == 404
    uni(api, "Disabled", country="CH", enabled=False)
    assert start(api, country_code="CH").status_code == 404


def test_discovery_requires_token(anon):
    assert anon.post("/professors/discovery", json={"country_code": "CH"}).status_code == 401
    assert anon.get("/professors/discovery").status_code == 401
    assert anon.post("/professors/1/enrich").status_code == 401


def test_discovery_status_reports_coverage(api):
    u = uni(api, "ETH", ror_id=ROR_A, country="CH")
    uni(api, "Other", ror_id="https://ror.org/0abcd0002", country="CH")
    use_oa(api, authors_handler([author(1), author(2)]))
    finish_job(api, start(api, university_id=u["id"]))
    st = api.get("/professors/discovery").json()
    assert st["active"] is None and st["last_sweep"] is None
    assert st["coverage"]["professors"] == 2
    assert st["coverage"]["universities"] == 2
    assert st["coverage"]["universities_with_professors"] == 1
    assert st["coverage"]["with_email"] == 0 and st["coverage"]["enriched"] == 0
    assert [j["kind"] for j in st["recent_jobs"]] == ["professors"]


# ------------------------------------------------------------------ enrichment


def make_prof(api, **kw):
    kw.setdefault("name", "Ada Prof")
    return make(api, "/professors", **kw)


def test_enrich_fills_links_email_works_keywords_and_drops_bad_urls(api):
    p = make_prof(api, openalex_id="https://openalex.org/A1001", orcid=ORCID)
    use_oa(api, authors_handler([author(1, orcid=ORCID)]))
    seen: list = []
    use_orcid(api, seen=seen)
    job = finish_job(api, api.post(f"/professors/{p['id']}/enrich"))
    assert job["status"] == "done", job
    assert seen[0].url.path == f"/v3.0/{ORCID}/person"
    assert seen[0].headers["accept"] == "application/json"
    got = api.get(f"/professors/{p['id']}").json()
    urls = [link["url"] for link in got["links"]]
    assert urls == [
        "https://prof.example.org/~a",
        "https://scholar.google.com/citations?user=AbC123xyZ_&hl=en",
        "https://www.linkedin.com/in/a",
    ]
    assert got["email"] == "public@lab.example.org"  # the public one only
    assert got["homepage_url"] == "https://prof.example.org/~a"
    assert got["scholar_id"] == "AbC123xyZ_"
    assert got["keywords"] == ["kernel methods", "Causality"]
    assert got["country_code"] == "CH" and got["works_count"] == 50
    assert [w["title"] for w in got["recent_works"]] == ["Newest paper", "Older paper"]
    assert got["recent_works"][0]["url"] == "https://example.org/paper.pdf"
    assert got["recent_works"][1]["url"] == "https://doi.org/10.1000/old"
    assert got["recent_works"][1]["venue"] == "Journal A"
    assert got["enriched_at"] and got["has_contact"] is True
    kinds = [r["kind"] for r in got["contact"]]
    assert kinds == ["email", "homepage", "orcid", "openalex"]
    assert job["result"]["emails"] == 1 and job["result"]["links"] == 3


def test_enrich_never_overwrites_user_edits(api):
    p = make_prof(
        api,
        openalex_id="https://openalex.org/A1001",
        orcid=ORCID,
        email="mine@lab.example.org",
        homepage_url="https://mine.example.org/",
    )
    use_oa(api, authors_handler([author(1)]))
    use_orcid(api)
    finish_job(api, api.post(f"/professors/{p['id']}/enrich"))
    got = api.get(f"/professors/{p['id']}").json()
    assert got["email"] == "mine@lab.example.org"
    assert got["homepage_url"] == "https://mine.example.org/"


def test_enrich_survives_orcid_failure_with_warning(api):
    p = make_prof(api, openalex_id="https://openalex.org/A1001", orcid=ORCID)
    use_oa(api, authors_handler([author(1)]))
    use_orcid(api, status=404)
    job = finish_job(api, api.post(f"/professors/{p['id']}/enrich"))
    assert job["status"] == "done" and job["result"]["warnings"]
    got = api.get(f"/professors/{p['id']}").json()
    assert got["recent_works"] and got["links"] == [] and got["email"] is None


def test_enrich_fails_when_no_source_works(api):
    p = make_prof(api, orcid=ORCID)
    use_oa(api, authors_handler([]))
    use_orcid(api, status=500)
    job = finish_job(api, api.post(f"/professors/{p['id']}/enrich"))
    assert job["status"] == "failed"
    assert api.get(f"/professors/{p['id']}").json()["enriched_at"] is None


def test_enrich_validation(api):
    assert api.post("/professors/99999/enrich").status_code == 404
    assert api.post("/professors/abc/enrich").status_code == 422
    p = make_prof(api)  # no ids at all
    assert api.post(f"/professors/{p['id']}/enrich").status_code == 422


def test_bad_orcid_never_reaches_the_network(api):
    p = make_prof(api, openalex_id="https://openalex.org/A1001", orcid="../../etc/passwd")
    use_oa(api, authors_handler([author(1)]))
    seen: list = []
    use_orcid(api, seen=seen)
    job = finish_job(api, api.post(f"/professors/{p['id']}/enrich"))
    assert job["status"] == "done" and seen == []


def test_orcid_client_path_and_host_are_fixed():
    c = OrcidClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    from mrscholar_backend.research.clients import SourceError

    for bad in (
        "../x",
        "v3.0/abc/person",
        "v3.0/0000-0002-8177-092/person",
        "v3.0/0000-0002-8177-0925/../x",
    ):
        with pytest.raises(SourceError):
            c.get_json(bad, {})
    with pytest.raises(ValueError):
        OrcidClient(base_url="https://evil.example.org")
    c.close()


def test_parse_orcid_person_unit():
    links, emails, kws = parse_orcid_person(ORCID_PERSON)
    assert len(links) == 3 and emails == ["public@lab.example.org"] and len(kws) == 2
    assert parse_orcid_person({}) == ([], [], [])
    assert parse_orcid_person({"emails": {"email": "x"}, "keywords": None}) == ([], [], [])


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "ftp://a.example.org/",
        "file:///etc/passwd",
        "data:text/html,x",
        "//example.org",
        "https://u:p@example.org/",
        "https://exa mple.org/",
        "https://example.org/\x00",
        "https://example.org/a\nb",
        "https://localhost/",
        "https://example.org:99999/",
        "https://example.org/" + "a" * 2100,
        None,
        5,
        "",
    ],
)
def test_clean_url_drops_unsafe(url):
    assert clean_url(url) is None


def test_clean_links_dedupes_and_caps():
    items = [{"label": "a", "url": f"https://e{i}.example.org/"} for i in range(40)]
    out = clean_links(items + items)
    assert len(out) == 20 and len({o["url"] for o in out}) == 20
    assert clean_links([{"url": "https://x.example.org"}])[0]["label"] == "x.example.org"
    assert clean_links(["str", {"url": "ftp://x.example.org"}]) == []


def test_parse_works_falls_back_to_openalex_url():
    out = parse_works([{"id": "https://openalex.org/W9", "title": "T", "publication_year": 2024}])
    assert out == [
        {"title": "T", "year": 2024, "venue": None, "doi": None, "url": "https://openalex.org/W9"}
    ]


def test_contact_routes_never_invent_an_email():
    p = Professor(name="No Mail", openalex_id="https://openalex.org/A5")
    routes = contact_routes(p)
    assert [r["kind"] for r in routes] == ["openalex"]
    assert not any("mailto" in r["url"] for r in routes)


# ------------------------------------------------------------------ list filters


def seed_list(api):
    ch = uni(api, "ETH", country="CH")
    de = uni(api, "TUM", country="Germany")
    a = make_prof(
        api,
        name="Anna",
        university_id=ch["id"],
        citations=100,
        h_index=10,
        email="a@x.example.org",
        topics=["optics"],
    )
    b = make_prof(
        api,
        name="Bert",
        university_id=de["id"],
        citations=900,
        h_index=5,
        homepage_url="https://bert.example.org",
        country_code="DE",
    )
    c = make_prof(
        api,
        name="Cleo",
        university_id=ch["id"],
        citations=500,
        h_index=40,
        lab_url="https://lab.example.org/",
    )
    d = make_prof(api, name="Dora", citations=None)
    with Session(api.app.state.engine) as s:
        for pid, year, kw in (
            (a["id"], 2020, ["photonics"]),
            (b["id"], 2025, []),
            (c["id"], 2023, ["lasers"]),
        ):
            row = s.get(Professor, pid)
            row.recent_works = [{"title": "w", "year": year}]
            row.keywords = kw
            row.works_count = year - 1900
            s.add(row)
        s.commit()
    return ch, de, a, b, c, d


def names(api, **params):
    r = api.get("/professors", params={"limit": 50, **params})
    assert r.status_code == 200, r.text
    return [p["name"] for p in r.json()["items"]]


def test_list_filters_and_sort(api):
    ch, de, *_ = seed_list(api)
    assert names(api) == ["Anna", "Bert", "Cleo", "Dora"]
    assert names(api, sort="citations") == ["Bert", "Cleo", "Anna", "Dora"]
    assert names(api, sort="h_index") == ["Cleo", "Anna", "Bert", "Dora"]
    assert names(api, sort="recent") == ["Bert", "Cleo", "Anna", "Dora"]
    assert names(api, sort="works") == ["Bert", "Cleo", "Anna", "Dora"]
    assert names(api, country="CH") == ["Anna", "Cleo"]
    assert names(api, country="Switzerland") == ["Anna", "Cleo"]
    assert names(api, country="DE") == ["Bert"]
    assert names(api, country="Germany") == ["Bert"]
    assert names(api, countries="CH") == ["Anna", "Cleo"]
    assert names(api, university_id=ch["id"]) == ["Anna", "Cleo"]
    assert names(api, has_contact="true") == ["Anna", "Bert", "Cleo"]
    assert names(api, has_contact="false") == ["Dora"]
    assert names(api, topic="optics") == ["Anna"]
    assert names(api, q="photonics") == ["Anna"]  # keywords are searchable
    assert names(api, q="lasers", country="CH") == ["Cleo"]
    assert names(api, q="Bert", has_contact="true", sort="citations") == ["Bert"]


def test_list_paging_with_sort(api):
    seed_list(api)
    r = api.get("/professors", params={"sort": "citations", "limit": 2, "offset": 1}).json()
    assert r["total"] == 4 and [p["name"] for p in r["items"]] == ["Cleo", "Anna"]


@pytest.mark.parametrize(
    "params",
    [
        {"sort": "bogus"},
        {"sort": "name; DROP TABLE professors"},
        {"has_contact": "maybe"},
        {"country": "C\x00H"},
        {"country": "x" * 101},
        {"country": ""},
        {"topic": "a\x00b"},
        {"q": "x" * 201},
        {"limit": 10000},
        {"limit": 0},
        {"offset": -1},
        {"university_id": "abc"},
        {"university_id": 0},
    ],
)
def test_list_rejects_bad_params(api, params):
    assert api.get("/professors", params=params).status_code == 422


def test_list_unknown_university_is_empty_and_injection_is_inert(api):
    seed_list(api)
    assert names(api, university_id=99999) == []
    assert names(api, q='") OR 1=1 --') == []
    assert names(api, country="CH' OR '1'='1") == []


def test_detail_has_new_fields_and_write_schema_keeps_them_read_only(api):
    p = make_prof(api, country_code="CH", homepage_url="https://a.example.org")
    got = api.get(f"/professors/{p['id']}").json()
    for key in (
        "country_code",
        "homepage_url",
        "links",
        "works_count",
        "recent_works",
        "keywords",
        "enriched_at",
        "contact",
        "has_contact",
    ):
        assert key in got
    assert got["links"] == [] and got["contact"][0]["kind"] == "homepage"
    assert (
        api.post(
            "/professors", json={"name": "X", "links": [{"label": "a", "url": "https://a.org"}]}
        ).status_code
        == 422
    )
    assert api.post("/professors", json={"name": "X", "country_code": "ch"}).status_code == 422
    assert (
        api.post("/professors", json={"name": "X", "homepage_url": "javascript:1"}).status_code
        == 422
    )


# ------------------------------------------------------------------ sweep


class Boom(Exception):
    pass


def sweep_client(handler, max_requests=None):
    return tr.make_client(
        max_requests=max_requests,
        transport=httpx.MockTransport(handler),
        min_interval=0,
        sleep=lambda _s: None,
    )


def run_sweep(api, handler, max_requests=None, orcid=None, **kw):
    c = sweep_client(handler, max_requests)
    out = asyncio.run(run_professor_sweep(api.app.state.engine, client=c, orcid=orcid, **kw))
    c.close()
    return out


def make_unis(api, n, country="CH"):
    return [
        uni(api, f"U{i}", ror_id=f"https://ror.org/0abc{i:05d}", country=country) for i in range(n)
    ]


def test_sweep_rotates_through_all_universities_and_wraps(api):
    us = make_unis(api, 5)
    seen: list = []
    handler = authors_handler([author(1)], seen)
    targets = []
    for _ in range(4):
        seen.clear()
        run = run_sweep(api, handler, batch=2, enrich=0)
        assert run.kind == "professors_sweep" and run.status == "ok"
        targets.append([r.url.params["filter"].split("ror:")[1].split(",")[0][-5:] for r in seen])
    assert targets == [
        ["00000", "00001"],
        ["00002", "00003"],
        ["00004", "00000"],
        ["00001", "00002"],
    ]
    assert len(us) == 5


def test_sweep_starts_with_target_universities(api):
    us = make_unis(api, 4)
    from mrscholar_backend.collect.discovery import targets as tg

    with Session(api.app.state.engine) as s:
        assert tg.stored_ids  # the stored-targets helper exists
        s.add(AppSetting(key=tg.TARGETS_SETTING, value=json.dumps([us[3]["id"]])))
        s.commit()
    seen: list = []
    run_sweep(api, authors_handler([author(1)], seen), batch=2, enrich=0)
    assert "00003" in seen[0].url.params["filter"]


def test_sweep_batch_is_hard_capped(api):
    make_unis(api, 30)
    seen: list = []
    run_sweep(api, authors_handler([author(1)], seen), batch=999, enrich=0)
    assert len([r for r in seen if r.url.path == "/authors"]) == 10
    with Session(api.app.state.engine) as s:
        assert s.get(AppSetting, CURSOR_KEY).value == "10"


def test_sweep_request_budget_is_a_hard_cap(api):
    make_unis(api, 6)
    seen: list = []
    run = run_sweep(api, authors_handler([author(1)], seen), max_requests=2, batch=5, enrich=0)
    assert len(seen) <= 2 and run.status == "partial" and "budget" in (run.error or "")


def test_sweep_enriches_most_cited_first_and_is_capped(api):
    make_unis(api, 1)
    rows = [author(i, orcid=None) for i in range(1, 6)]
    seen: list = []
    handler = authors_handler(rows, seen)
    run = run_sweep(api, handler, batch=1, enrich=2)
    assert run.status == "ok" and run.found == 5 and run.added == 5
    with Session(api.app.state.engine) as s:
        done = s.exec(select(Professor).where(Professor.enriched_at.is_not(None))).all()
    assert sorted(p.name for p in done) == ["Prof 1", "Prof 2"]  # the two most cited
    assert "enriched 2" in (run.target or "")
    run_sweep(api, handler, batch=1, enrich=2)  # next run continues with the next two
    with Session(api.app.state.engine) as s:
        assert len(s.exec(select(Professor).where(Professor.enriched_at.is_not(None))).all()) == 4


def test_sweep_survives_openalex_error_and_records_it(api):
    make_unis(api, 2)
    run = run_sweep(api, lambda req: httpx.Response(500), batch=1, enrich=0)
    assert run.status == "error" and run.finished_at
    with Session(api.app.state.engine) as s:
        assert s.exec(select(DiscoveryRun).where(DiscoveryRun.kind == "professors_sweep")).one()


def test_next_batch_without_universities(api):
    with Session(api.app.state.engine) as s:
        assert next_batch(s, 3) == ([], 0)


def test_sweep_job_is_registered_staggered_and_single_instance(tmp_path, monkeypatch):
    from mrscholar_backend.app import create_app

    monkeypatch.delenv(sched.ENV_FLAG, raising=False)
    app = create_app(Settings(data_dir=tmp_path / "d", token="t"))
    s = sched.start_scheduler(app.state.engine, data_dir=tmp_path)
    try:
        assert s is not None
        job = {j.id: j for j in s.get_jobs()}["professors-sweep"]
        assert job.max_instances == 1 and job.coalesce is True
        assert job.trigger.interval.total_seconds() == 30 * 60
        starts = [j.next_run_time for j in s.get_jobs() if j.id in sched.AUTOMATION_JOBS]
        assert len(set(starts)) == len(starts)
        assert "professors-sweep" in sched.BATCH_JOBS
    finally:
        sched.stop_scheduler(s)
        app.state.engine.dispose()


def test_guarded_sweep_runs_and_marks_done(tmp_path):
    from mrscholar_backend.app import create_app
    from mrscholar_backend.collect import automation

    app = create_app(Settings(data_dir=tmp_path / "d", token="t"))
    ran = []

    async def work():
        ran.append(1)

    sched._guarded("professors-sweep", app.state.engine, work)
    sched._guarded(
        "professors-sweep", app.state.engine, work
    )  # not "ran recently": it is a batch job
    assert ran == [1, 1]
    assert automation.try_mark_running("professors_sweep") is True
    automation.mark_done("professors_sweep")
    app.state.engine.dispose()


# ------------------------------------------------------------------ migration


def test_migration_0011_is_idempotent_and_keeps_data(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    con = sqlite3.connect(s.db_path)
    con.execute(
        "INSERT INTO professors (name, topics, accepting_status) "
        "VALUES ('Keep Me', '[\"optics\"]', 'unknown')"
    )
    con.commit()
    con.close()
    init_db(engine)
    init_db(engine)
    mig = migrations.load_migrations()[-1]
    assert mig.VERSION == migrations.latest_version() == 11
    raw = engine.raw_connection()
    try:
        conn = raw.driver_connection
        mig.upgrade(conn)  # running the step again changes nothing and does not fail
        mig.upgrade(conn)
        conn.commit()
    finally:
        raw.close()
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    cols = {r[1] for r in con.execute("PRAGMA table_info(professors)")}
    assert {
        "country_code",
        "homepage_url",
        "links",
        "works_count",
        "recent_works",
        "keywords",
        "enriched_at",
    } <= cols
    assert con.execute("SELECT name, links, keywords FROM professors").fetchall() == [
        ("Keep Me", "[]", "[]")
    ]
    assert con.execute(
        "SELECT rowid FROM professors_fts WHERE professors_fts MATCH 'optics'"
    ).fetchall() == [(1,)]
    con.execute("UPDATE professors SET keywords = '[\"photonics\"]' WHERE id = 1")
    assert con.execute(
        "SELECT rowid FROM professors_fts WHERE professors_fts MATCH 'photonics'"
    ).fetchall() == [(1,)]
    con.close()


# ------------------------------------------------------------------ review fixes


@pytest.mark.parametrize(
    "addr",
    [
        "a@b.org?bcc=x@evil.tld",
        "a@b.org?bcc=x",
        "a#x@b.org",
        "a&b@b.org",
        "a%40x@b.org",
        "a/b@b.org",
        "a b@b.org",
        "a@b .org",
    ],
)
def test_unsafe_emails_are_dropped_and_get_no_mailto(api, addr):
    doc = {"emails": {"email": [{"email": addr, "visibility": "public"}]}}
    assert parse_orcid_person(doc)[1] == []
    assert not any(r["kind"] == "email" for r in contact_routes(Professor(name="X", email=addr)))
    assert api.post("/professors", json={"name": "X", "email": addr}).status_code == 422


def test_plain_email_still_works():
    doc = {"emails": {"email": [{"email": "a.b+c@lab.example.org", "visibility": "public"}]}}
    assert parse_orcid_person(doc)[1] == ["a.b+c@lab.example.org"]
    routes = contact_routes(Professor(name="X", email="a@b.org"))
    assert routes[0]["url"] == "mailto:a@b.org"


def test_non_ascii_digits_are_not_an_orcid(api):
    fake = "٠٠٠٠-0002-8177-0925"  # Arabic-Indic zeros
    assert normalize_orcid(fake) is None
    assert not any(r["kind"] == "orcid" for r in contact_routes(Professor(name="X", orcid=fake)))
    from mrscholar_backend.research.clients import SourceError

    c = OrcidClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(SourceError):
        c.get_json(f"v3.0/{fake}/person", {})
    c.close()


def test_sweep_stamps_professors_whose_enrichment_fails(api):
    make_unis(api, 1)
    rows = [author(i) for i in range(1, 4)]
    base = authors_handler(rows)

    def handler(req):
        if req.url.path in ("/works",) or req.url.params.get("filter", "").startswith("openalex:"):
            return httpx.Response(500)
        return base(req)

    run = run_sweep(api, handler, batch=1, enrich=2)
    assert run.status == "ok"
    with Session(api.app.state.engine) as s:
        stamped = s.exec(select(Professor).where(Professor.enriched_at.is_not(None))).all()
    assert sorted(p.name for p in stamped) == ["Prof 1", "Prof 2"]
    run_sweep(api, handler, batch=1, enrich=2)  # the next run moves on to the others
    with Session(api.app.state.engine) as s:
        assert len(s.exec(select(Professor).where(Professor.enriched_at.is_not(None))).all()) == 3
