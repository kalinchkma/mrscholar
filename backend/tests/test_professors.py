"""Professor discovery, signal scanning and email drafts. No network: mocked transports."""

import json
from pathlib import Path

import httpx
import pytest
from helpers import finish_job, make, uni

from mrscholar_backend.collect.fetcher import Fetcher
from mrscholar_backend.professors.discovery import normalize_orcid
from mrscholar_backend.professors.openalex import OpenAlexClient, OpenAlexError
from mrscholar_backend.professors.signals import find_signals, label_for

FIX = Path(__file__).parent / "fixtures" / "openalex"
ROR = "https://ror.org/05a28rw58"


def fixture(name):
    return json.loads((FIX / f"{name}.json").read_text("utf-8"))


def oa_handler(seen=None, **overrides):
    def handler(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(req)
        name = req.url.path.strip("/")
        if name in overrides:
            return overrides[name](req)
        return httpx.Response(200, json=fixture(name))

    return handler


def use_openalex(api, handler, **kw):
    kw.setdefault("min_interval", 0)
    api.app.state.openalex_client_factory = lambda: OpenAlexClient(
        transport=httpx.MockTransport(handler), sleep=lambda _s: None, **kw
    )


def use_pages(api, pages, resolver=lambda _h, _p: ["93.184.216.34"]):
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow:\n")
        if req.url.path in pages:
            return httpx.Response(
                200, text=pages[req.url.path], headers={"content-type": "text/html"}
            )
        return httpx.Response(404)

    api.app.state.collect_fetcher_factory = lambda: Fetcher(
        transport=httpx.MockTransport(handler),
        resolver=resolver,
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
    )


def start_discover(api, u, **kw):
    return api.post(
        "/professors/discover",
        json={"university_id": u["id"], "topics": ["machine learning"], **kw},
    )


def discover(api, u, **kw):
    """Start a discovery, wait for its job and return the final job."""
    return finish_job(api, start_discover(api, u, **kw))


# ---------------------------------------------------------------- discovery


def test_discovery_creates_professors_and_papers_and_rerun_adds_none(api):
    u = uni(api, "ETH", ror_id=ROR, country="CH")
    use_openalex(api, oa_handler())
    job = discover(api, u)
    assert job["status"] == "done" and job["kind"] == "professors", job
    first = job["result"]
    assert first["created"] == 2 and first["updated"] == 0 and first["papers_linked"] > 0
    profs = api.get("/professors").json()["items"]
    assert len(profs) == 2
    p = next(p for p in profs if p["name"].startswith("Bernhard"))
    assert p["topics"] and p["citations"] > 1000 and p["university_id"] == u["id"]
    assert p["orcid"] == "0000-0002-8177-0925" and p["openalex_id"].startswith(
        "https://openalex.org/A"
    )
    papers = api.get(f"/professors/{p['id']}/papers").json()
    assert 1 <= papers["total"] <= 5 and papers["items"][0]["title"]

    total_papers = api.get("/papers?limit=200").json()["total"]
    second = discover(api, u)["result"]
    assert second["created"] == 0 and second["updated"] == 2 and second["papers_created"] == 0
    assert api.get("/professors").json()["total"] == 2
    assert api.get("/papers?limit=200").json()["total"] == total_papers


def test_rerun_keeps_user_edits_and_dedupes_by_orcid(api):
    u = uni(api, "ETH", ror_id=ROR)
    authors = fixture("authors")["results"]
    # a professor added by hand, known only by ORCID: discovery must not duplicate it
    manual = make(
        api, "/professors", name="Manual Entry", orcid=normalize_orcid(authors[1]["orcid"])
    )
    use_openalex(api, oa_handler())
    discover(api, u)
    assert api.get("/professors").json()["total"] == 2
    again = api.get(f"/professors/{manual['id']}").json()
    assert again["openalex_id"] == authors[1]["id"] and again["name"] == "Manual Entry"
    api.patch(
        f"/professors/{manual['id']}",
        json={"lab_url": "https://lab.example.org/", "position": "Professor"},
    )
    discover(api, u)
    again = api.get(f"/professors/{manual['id']}").json()
    assert again["lab_url"] == "https://lab.example.org/" and again["position"] == "Professor"


@pytest.mark.parametrize(
    "ror",
    [
        "https://ror.org/05a28rw58,works_count:>0",
        "http://ror.org/05a28rw58",
        "https://ror.org/05a28rw5",
        "https://ror.org/05A28RW58",
        "05a28rw58",
    ],
)
def test_discovery_rejects_invalid_ror_before_any_request(api, ror):
    u = uni(api, "Odd", ror_id=ror)
    seen = []
    use_openalex(api, oa_handler(seen))
    assert start_discover(api, u).status_code == 422
    assert seen == []


def test_discovery_filters_juniors_and_requires_ror(api):
    u = uni(api, "No ROR")
    use_openalex(api, oa_handler())
    assert start_discover(api, u).status_code == 422
    u2 = uni(api, "ETH", ror_id=ROR)
    data = fixture("authors")
    data["results"][0]["summary_stats"]["h_index"] = 1  # a student-like profile
    use_openalex(api, oa_handler(authors=lambda _r: httpx.Response(200, json=data)))
    assert discover(api, u2)["result"]["created"] == 1


def test_discovery_sends_mailto_only_when_set_and_never_hardcoded(api):
    u = uni(api, "ETH", ror_id=ROR)
    seen = []
    use_openalex(api, oa_handler(seen))
    discover(api, u)
    assert seen and all("mailto" not in r.url.params for r in seen)
    seen2 = []
    use_openalex(api, oa_handler(seen2), mailto="me@example.org")
    discover(api, u)
    assert all(r.url.params["mailto"] == "me@example.org" for r in seen2)


def test_discovery_validation_and_unknown_university(api):
    assert (
        api.post("/professors/discover", json={"university_id": 999, "topics": ["x"]}).status_code
        == 404
    )
    u = uni(api, "ETH", ror_id=ROR)
    for body in (
        {"university_id": u["id"], "topics": []},
        {"university_id": u["id"], "topics": ["a\x00b"]},
        {"university_id": u["id"], "topics": ["x"], "years": 500},
        {"university_id": u["id"], "topics": ["x"] * 6},
        {"university_id": u["id"], "topics": ["x" * 101]},
        {"university_id": u["id"], "topics": ["x"], "extra": 1},
    ):
        assert api.post("/professors/discover", json=body).status_code == 422, body


@pytest.mark.parametrize(
    "resp",
    [
        lambda _r: httpx.Response(200, content=b"{not json"),
        lambda _r: httpx.Response(200, json=[1, 2]),
        lambda _r: httpx.Response(200, json={"results": "nope"}),
        lambda _r: httpx.Response(200, content=b"x" * 6_000_000),
        lambda _r: httpx.Response(403, json={}),
    ],
)
def test_discovery_bad_openalex_answers_fail_the_job_not_crash(api, resp):
    u = uni(api, "ETH", ror_id=ROR)
    use_openalex(api, oa_handler(topics=resp))
    job = discover(api, u)
    assert job["status"] == "failed" and job["result"] is None
    assert job["error"] and "Traceback" not in str(job) and len(job["error"]) <= 300
    assert api.get("/professors").json()["total"] == 0


def test_discovery_tolerates_malformed_records(api):
    u = uni(api, "ETH", ror_id=ROR)
    authors = {
        "results": [
            "junk",
            {"id": 5},
            {"id": "https://openalex.org/A1"},
            fixture("authors")["results"][0],
        ]
    }
    works = fixture("works")
    works["results"].append({"id": "https://openalex.org/W9", "title": None, "authorships": "x"})
    use_openalex(
        api,
        oa_handler(
            authors=lambda _r: httpx.Response(200, json=authors),
            works=lambda _r: httpx.Response(200, json=works),
        ),
    )
    assert discover(api, u)["result"]["created"] == 1


def test_openalex_client_retries_caches_and_caps(tmp_path):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429) if len(calls) == 1 else httpx.Response(200, json={"results": []})

    c = OpenAlexClient(
        transport=httpx.MockTransport(handler),
        cache_dir=tmp_path,
        min_interval=0,
        sleep=lambda _s: None,
    )
    assert c.get("topics", {"search": "x"}) == {"results": []}
    assert len(calls) == 2
    c.get("topics", {"search": "x"})
    assert len(calls) == 2  # served from the cache
    with pytest.raises(OpenAlexError):
        c.get("../etc", {})


def test_new_routes_need_auth(anon):
    for method, path, body in (
        ("post", "/professors/discover", {"university_id": 1, "topics": ["x"]}),
        ("post", "/professors/1/scan-signals", {}),
        ("post", "/professors/1/draft-email", {"template_key": "x"}),
    ):
        assert getattr(anon, method)(path, json=body).status_code == 401
        r = getattr(anon, method)(path, json=body, headers={"Authorization": "Bearer wrong"})
        assert r.status_code == 401


# ---------------------------------------------------------------- signals


def test_find_signals_phrases_and_negation():
    yes = find_signals("About me. I am looking for PhD students to join the group in 2027.")
    assert [f.kind for f in yes] == ["accepting_students"] and "PhD students" in yes[0].quote
    no = find_signals("I am not accepting new PhD students this year.")
    assert [f.kind for f in no] == ["not_accepting"]
    assert [f.kind for f in find_signals("We are not hiring at the moment.")] == ["not_accepting"]
    assert [f.kind for f in find_signals("Open positions: see below.")] == ["accepting_students"]
    assert find_signals("Our group studies kernels and causality.") == []
    assert label_for([]) == "unknown"
    mixed = find_signals("We are accepting students. We are not hiring postdocs.")
    assert label_for(mixed) == "unknown"


def setup_prof(api, **kw):
    u = uni(api, "ETH", ror_id=ROR)
    return make(api, "/professors", name="Jane Doe", university_id=u["id"], **kw)


def test_scan_signals_stores_quote_url_date_and_sets_label(api):
    p = setup_prof(api, lab_url="https://lab.example.org/")
    use_pages(
        api,
        {
            "/": "<html><body><p>Welcome.</p>"
            "<p>I am looking for PhD students for Fall 2027.</p></body></html>"
        },
    )
    job = finish_job(api, api.post(f"/professors/{p['id']}/scan-signals", json={}))
    assert job["status"] == "done" and job["kind"] == "professor_signals", job
    assert job["target"] == str(p["id"])
    out = job["result"]
    assert out["accepting_status"] == "accepting" and out["signals_added"] == 1
    sig = api.get(f"/professors/{p['id']}/signals").json()["items"][0]
    assert sig["id"] == out["signal_ids"][0]
    assert sig["kind"] == "accepting_students" and "PhD students" in sig["text"]
    assert sig["source_url"] == "https://lab.example.org/" and sig["observed_at"]
    assert api.get(f"/professors/{p['id']}").json()["accepting_status"] == "accepting"
    # rescanning adds no duplicate evidence
    again = finish_job(api, api.post(f"/professors/{p['id']}/scan-signals", json={}))
    assert again["result"]["signals_added"] == 0
    assert api.get(f"/professors/{p['id']}/signals").json()["total"] == 1


def test_scan_signals_none_found_is_unknown_and_not_accepting(api):
    p = setup_prof(api, accepting_status="likely")
    use_pages(
        api,
        {
            "/a": "<html><body>Publications and teaching.</body></html>",
            "/b": "<html><body>I am not taking any new students.</body></html>",
        },
    )
    r = api.post(f"/professors/{p['id']}/scan-signals", json={"url": "https://lab.example.org/a"})
    job = finish_job(api, r)
    assert job["status"] == "done"
    assert job["result"] == {"accepting_status": "unknown", "signals_added": 0, "signal_ids": []}
    assert api.get(f"/professors/{p['id']}").json()["accepting_status"] == "unknown"
    r = api.post(f"/professors/{p['id']}/scan-signals", json={"url": "https://lab.example.org/b"})
    assert finish_job(api, r)["result"]["accepting_status"] == "not_accepting"


BLOCKED_AT_FETCH = [
    "http://127.0.0.1/",
    "http://10.0.0.5/x",
    "http://169.254.169.254/latest/meta-data/",
    "http://[::1]/",
    "http://user@localhost:8080/",
]
REJECTED_BY_VALIDATOR = ["file:///etc/passwd", "ftp://example.org/", "javascript:alert(1)"]


@pytest.mark.parametrize("url", BLOCKED_AT_FETCH)
def test_scan_signals_ssrf_targets_fail_the_job_and_store_nothing(api, url):
    p = setup_prof(api)
    use_pages(api, {"/": "x"}, resolver=lambda _h, _p: ["10.0.0.1"])
    job = finish_job(api, api.post(f"/professors/{p['id']}/scan-signals", json={"url": url}))
    assert job["status"] == "failed" and job["result"] is None and job["error"], job
    assert "Traceback" not in str(job)
    assert api.get(f"/professors/{p['id']}/signals").json()["total"] == 0


@pytest.mark.parametrize("url", REJECTED_BY_VALIDATOR)
def test_scan_signals_bad_schemes_are_422_and_start_no_job(api, url):
    p = setup_prof(api)
    use_pages(api, {"/": "x"}, resolver=lambda _h, _p: ["10.0.0.1"])
    assert api.post(f"/professors/{p['id']}/scan-signals", json={"url": url}).status_code == 422
    assert api.get("/jobs").json() == []
    assert api.get(f"/professors/{p['id']}/signals").json()["total"] == 0


def test_scan_signals_private_dns_blocked_and_input_errors(api):
    p = setup_prof(api)
    use_pages(api, {"/": "x"}, resolver=lambda _h, _p: ["192.168.1.9"])
    job = finish_job(
        api,
        api.post(f"/professors/{p['id']}/scan-signals", json={"url": "https://evil.example.org/"}),
    )
    assert job["status"] == "failed" and job["error"] and "192.168" not in job["error"]
    assert api.get(f"/professors/{p['id']}/signals").json()["total"] == 0
    assert (
        api.post(f"/professors/{p['id']}/scan-signals", json={}).status_code == 422
    )  # no url, no lab_url
    assert (
        api.post(
            f"/professors/{p['id']}/scan-signals", json={"url": "https://a.org/\x00"}
        ).status_code
        == 422
    )
    assert (
        api.post(
            f"/professors/{p['id']}/scan-signals", json={"url": "https://a.org/" + "a" * 3000}
        ).status_code
        == 422
    )
    assert (
        api.post("/professors/999/scan-signals", json={"url": "https://a.org/"}).status_code == 404
    )


# ---------------------------------------------------------------- drafts

TEMPLATE = {
    "kind": "professor_email",
    "name": "test_first_contact",
    "subject": "PhD inquiry ({your_name})",
    "body": 'Dear {professor_name},\n\nI read "{professor_recent_paper_title}". '
    "{why_it_connects}\n\n"
    "I have a {your_degree}. Thanks, {your_name} ({intake})",
}


def seeded_prof(api):
    u = uni(api, "ETH", ror_id=ROR)
    use_openalex(api, oa_handler())
    discover(api, u)
    return next(p for p in api.get("/professors").json()["items"] if p["name"].startswith("Gunnar"))


def test_draft_uses_real_recent_paper_and_marks_gap(api):
    p = seeded_prof(api)
    make(api, "/templates", **TEMPLATE)
    api.put("/profile", json={"degree": "BSc in Physics"})
    latest = api.get(f"/professors/{p['id']}/papers").json()["items"][0]["title"]
    r = api.post(
        f"/professors/{p['id']}/draft-email",
        json={
            "template_key": TEMPLATE["name"],
            "values": {"your_name": "Sam Student"},
            "follow_up_days": 12,
        },
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "draft" and d["sent_at"] is None and d["follow_up_at"]
    assert f'"{latest}"' in d["body"] and "Dear Dr. Rätsch," in d["body"]
    assert "[[WRITE THIS" in d["body"] and "{why_it_connects}" not in d["body"]
    assert "BSc in Physics" in d["body"] and "Sam Student" in d["subject"]
    assert "[[FILL: intake]]" in d["body"]
    assert set(d["gaps"]) == {"why_it_connects", "intake"}
    stored = api.get(f"/outreach-emails/{d['id']}").json()
    assert stored["body"] == d["body"] and stored["professor_id"] == p["id"]


def test_draft_does_not_reexpand_values(api):
    p = seeded_prof(api)
    make(api, "/templates", **TEMPLATE)
    api.put("/profile", json={"degree": "{your_name} {why_it_connects} {{x}}"})
    r = api.post(
        f"/professors/{p['id']}/draft-email",
        json={
            "template_key": TEMPLATE["name"],
            "values": {"your_name": "{intake}", "intake": "Fall"},
        },
    )
    body = r.json()["body"]
    assert "I have a {your_name} {why_it_connects} {{x}}." in body
    assert "Thanks, {intake} (Fall)" in body
    assert r.json()["subject"] == "PhD inquiry ({intake})"
    assert r.json()["gaps"] == ["why_it_connects"]


def test_draft_user_supplied_why_fills_the_gap(api):
    p = seeded_prof(api)
    make(api, "/templates", **TEMPLATE)
    r = api.post(
        f"/professors/{p['id']}/draft-email",
        json={
            "template_key": TEMPLATE["name"],
            "values": {"why_it_connects": "It matches my thesis."},
        },
    )
    assert "It matches my thesis." in r.json()["body"] and "why_it_connects" not in r.json()["gaps"]


def test_draft_without_papers_marks_the_title_as_gap(api):
    p = setup_prof(api)
    make(api, "/templates", **TEMPLATE)
    r = api.post(f"/professors/{p['id']}/draft-email", json={"template_key": TEMPLATE["name"]})
    assert "[[FILL: professor_recent_paper_title]]" in r.json()["body"]


def test_draft_errors(api):
    p = setup_prof(api)
    make(api, "/templates", **TEMPLATE)
    url = f"/professors/{p['id']}/draft-email"
    assert api.post(url, json={"template_key": "nope"}).status_code == 404
    assert (
        api.post("/professors/999/draft-email", json={"template_key": TEMPLATE["name"]}).status_code
        == 404
    )
    for body in (
        {},
        {"template_key": ""},
        {"template_key": "x" * 101},
        {"template_key": TEMPLATE["name"], "values": {"Bad Key": "x"}},
        {"template_key": TEMPLATE["name"], "values": {"your_name": "a\x00b"}},
        {"template_key": TEMPLATE["name"], "values": {"your_name": "x" * 2001}},
        {"template_key": TEMPLATE["name"], "follow_up_days": 0},
        {"template_key": TEMPLATE["name"], "sent_at": "2030-01-01T00:00:00Z"},
    ):
        assert api.post(url, json=body).status_code == 422, body
    assert api.get("/outreach-emails").json()["total"] == 0
