import pytest
from helpers import iso, make, opp, uni

# ------------------------------------------------------------------ universities


def test_university_crud_and_filters(api):
    a = uni(api, "Alpha", country="Japan", tier_overall="top", tiers={"CS": "top"}, aliases=["AU"])
    b = uni(api, "Beta_100%", country="Estonia", tier_overall="mid", enabled=False)
    assert api.get(f"/universities/{a['id']}").json()["tiers"] == {"CS": "top"}
    assert api.get("/universities?country=Japan").json()["total"] == 1
    assert api.get("/universities?tier=mid").json()["items"][0]["id"] == b["id"]
    assert api.get("/universities?enabled=false").json()["total"] == 1
    assert api.get("/universities?q=beta_").json()["total"] == 1
    # LIKE wildcards in q are literal
    assert api.get("/universities?q=%25").json()["total"] == 1
    assert api.get("/universities?q=_").json()["total"] == 1
    r = api.patch(f"/universities/{a['id']}", json={"city": "Sendai", "enabled": False})
    assert r.status_code == 200 and r.json()["city"] == "Sendai" and r.json()["name"] == "Alpha"
    assert api.delete(f"/universities/{a['id']}").status_code == 204
    assert api.get(f"/universities/{a['id']}").status_code == 404


def test_university_unique_ror_conflict(api):
    uni(api, "A", ror_id="https://ror.org/1")
    r = api.post("/universities", json={"name": "B", "ror_id": "https://ror.org/1"})
    assert r.status_code == 409
    assert "UNIQUE" not in r.text and "sqlite" not in r.text.lower()


@pytest.mark.parametrize(
    "body",
    [
        {"name": ""},
        {"name": "x" * 501},
        {"name": "a\x00b"},
        {"name": "ok", "tier_overall": "gold"},
        {"name": "ok", "website": "javascript:alert(1)"},
        {"name": "ok", "website": "ftp://example.org"},
        {"name": "ok", "website": "file:///etc/passwd"},
        {"name": "ok", "website": "http://exa mple.org"},
        {"name": "ok", "aliases": ["x"] * 101},
        {"name": "ok", "tiers": {"CS": "platinum"}},
    ],
)
def test_university_validation(api, body):
    assert api.post("/universities", json=body).status_code == 422


def test_patch_cannot_null_required_field(api):
    u = uni(api)
    assert api.patch(f"/universities/{u['id']}", json={"name": None}).status_code == 422
    assert api.patch(f"/universities/{u['id']}", json={"website": "gopher://x"}).status_code == 422


# ------------------------------------------------------------------ sources


def test_source_crud_and_filters(api):
    u = uni(api)
    s1 = make(
        api, "/sources", url="https://a.org/feed", kind="rss", country="UK", university_id=u["id"]
    )
    s2 = make(api, "/sources", url="https://b.org", kind="html", enabled=False)
    assert s1["is_default"] is False and s1["fail_count"] == 0
    assert api.get("/sources?kind=rss").json()["total"] == 1
    assert api.get("/sources?enabled=false").json()["items"][0]["id"] == s2["id"]
    assert api.get(f"/sources?university_id={u['id']}").json()["total"] == 1
    assert api.get("/sources?min_fail_count=1").json()["total"] == 0
    r = api.patch(f"/sources/{s2['id']}", json={"enabled": True, "check_interval_minutes": 60})
    assert r.json()["enabled"] is True
    assert api.delete(f"/sources/{s1['id']}").status_code == 204
    assert api.get("/sources").json()["total"] == 1


@pytest.mark.parametrize(
    "body",
    [
        {"url": "javascript:alert(1)", "kind": "rss"},
        {"url": "https://a.org", "kind": "ftp"},
        {"url": "https://a.org", "kind": "rss", "check_interval_minutes": 1},
        {"url": "https://a.org/" + "a" * 2100, "kind": "rss"},
        {"url": "https://a.org", "kind": "rss", "is_default": True},
        {"url": "https://a.org", "kind": "rss", "fail_count": 5},
    ],
)
def test_source_validation(api, body):
    assert api.post("/sources", json=body).status_code == 422


def test_source_unknown_university_is_422(api):
    r = api.post("/sources", json={"url": "https://a.org", "kind": "rss", "university_id": 999})
    assert r.status_code == 422
    assert "FOREIGN" not in r.text


def test_source_duplicate_url_conflict(api):
    make(api, "/sources", url="https://a.org", kind="rss")
    assert api.post("/sources", json={"url": "https://a.org", "kind": "html"}).status_code == 409


# ------------------------------------------------------------------ webinars


def test_webinar_crud_and_filters(api):
    o = opp(api)
    w = make(
        api,
        "/webinars",
        title="Open day",
        starts_at="2030-01-01T10:00:00+02:00",
        tz="Europe/Tallinn",
        opportunity_id=o["id"],
        join_url="https://zoom.example/j/1",
    )
    assert w["starts_at"] == "2030-01-01T08:00:00Z"
    assert api.get(f"/webinars?opportunity_id={o['id']}").json()["total"] == 1
    assert api.get("/webinars?starts_from=2031-01-01T00:00:00Z").json()["total"] == 0
    assert api.get("/webinars?starts_to=2031-01-01T00:00:00Z").json()["total"] == 1
    r = api.patch(f"/webinars/{w['id']}", json={"recording_url": "https://v.example/1"})
    assert r.json()["recording_url"] == "https://v.example/1"
    assert api.delete(f"/webinars/{w['id']}").status_code == 204
    assert api.post("/webinars", json={"title": "x", "starts_at": "nope"}).status_code == 422
    assert (
        api.post(
            "/webinars",
            json={"title": "x", "starts_at": "2030-01-01T00:00:00", "join_url": "mailto:a@b.c"},
        ).status_code
        == 422
    )


# ------------------------------------------------------------------ professors


def test_professor_crud_filters_and_signals(api):
    u = uni(api, country="Japan")
    p = make(
        api,
        "/professors",
        name="Dr Ada",
        university_id=u["id"],
        topics=["vision", "robotics"],
        accepting_status="accepting",
        email="ada@uni.example",
        orcid="0000-0001",
    )
    make(api, "/professors", name="Dr Bob")
    assert api.get("/professors?accepting_status=accepting").json()["total"] == 1
    assert api.get("/professors?topic=vision").json()["total"] == 1
    assert api.get("/professors?topic=vis").json()["total"] == 0
    assert api.get("/professors?country=Japan").json()["total"] == 1
    assert api.get(f"/professors?university_id={u['id']}").json()["total"] == 1
    assert api.get("/professors?q=ada").json()["items"][0]["id"] == p["id"]
    assert api.get("/professors?q=robotics").json()["total"] == 1
    assert api.patch(f"/professors/{p['id']}", json={"h_index": 40}).json()["h_index"] == 40

    s = make(api, f"/professors/{p['id']}/signals", kind="funded_position", text="PhD funded")
    assert s["professor_id"] == p["id"] and s["observed_at"].endswith("Z")
    assert api.get(f"/professors/{p['id']}/signals").json()["total"] == 1
    assert (
        api.post(f"/professors/{p['id']}/signals", json={"kind": "bogus", "text": "x"}).status_code
        == 422
    )
    assert (
        api.post("/professors/999/signals", json={"kind": "other", "text": "x"}).status_code == 404
    )
    assert api.delete(f"/professors/999/signals/{s['id']}").status_code == 404
    assert api.delete(f"/professors/{p['id']}/signals/{s['id']}").status_code == 204
    assert api.get(f"/professors/{p['id']}/signals").json()["total"] == 0
    assert api.delete(f"/professors/{p['id']}").status_code == 204


@pytest.mark.parametrize(
    "body",
    [
        {"name": "x", "email": "not-an-email"},
        {"name": "x", "email": "a@b.c\nBcc: evil@x.y"},
        {"name": "x", "accepting_status": "maybe"},
        {"name": "x", "h_index": -1},
        {"name": "x", "lab_url": "javascript:1"},
    ],
)
def test_professor_validation(api, body):
    assert api.post("/professors", json=body).status_code == 422


def test_professor_papers_link(api):
    p = make(api, "/professors", name="P")
    paper = make(api, "/papers", title="T")
    assert api.put(f"/professors/{p['id']}/papers/{paper['id']}").status_code == 204
    assert api.put(f"/professors/{p['id']}/papers/{paper['id']}").status_code == 204  # idempotent
    assert api.get(f"/professors/{p['id']}/papers").json()["total"] == 1
    assert api.put(f"/professors/{p['id']}/papers/999").status_code == 404
    assert api.delete(f"/professors/{p['id']}/papers/{paper['id']}").status_code == 204
    assert api.delete(f"/professors/{p['id']}/papers/{paper['id']}").status_code == 404


# ------------------------------------------------------------------ papers and collections


def test_paper_crud_and_filters(api):
    p = make(api, "/papers", title="Deep nets", doi="10.1/x", year=2024, authors=["A", {"n": "B"}])
    make(api, "/papers", title="Other", year=2020)
    assert api.get("/papers?year=2024").json()["total"] == 1
    assert api.get("/papers?doi=10.1/x").json()["items"][0]["id"] == p["id"]
    assert api.get("/papers?q=deep").json()["total"] == 1
    assert api.patch(f"/papers/{p['id']}", json={"citations": 7}).json()["citations"] == 7
    assert api.post("/papers", json={"title": "dup", "doi": "10.1/x"}).status_code == 409
    assert api.post("/papers", json={"title": "x", "year": 1000}).status_code == 422
    assert (
        api.post("/papers", json={"title": "x", "oa_url": "data:text/html,hi"}).status_code == 422
    )
    assert api.delete(f"/papers/{p['id']}").status_code == 204


def test_collections_with_notes_and_tags(api):
    c = make(api, "/collections", name="Reading list")
    p1, p2 = make(api, "/papers", title="One"), make(api, "/papers", title="Two")
    r = api.put(f"/collections/{c['id']}/papers/{p1['id']}", json={"notes": "good", "tags": ["x"]})
    assert r.status_code == 200 and r.json()["paper"]["title"] == "One"
    api.put(f"/collections/{c['id']}/papers/{p2['id']}", json={"tags": ["y"]})
    assert api.get(f"/collections/{c['id']}/papers").json()["total"] == 2
    assert api.get(f"/collections/{c['id']}/papers?tag=x").json()["total"] == 1
    r = api.put(f"/collections/{c['id']}/papers/{p1['id']}", json={"notes": "changed"})
    assert r.json()["notes"] == "changed" and r.json()["tags"] == []
    assert api.get(f"/collections/{c['id']}/papers").json()["total"] == 2
    assert api.put(f"/collections/{c['id']}/papers/999", json={}).status_code == 404
    assert (
        api.put(
            f"/collections/{c['id']}/papers/{p1['id']}", json={"notes": "x" * 20001}
        ).status_code
        == 422
    )
    assert (
        api.patch(f"/collections/{c['id']}", json={"name": "Renamed"}).json()["name"] == "Renamed"
    )
    assert api.get("/collections").json()["total"] == 1
    assert api.delete(f"/collections/{c['id']}/papers/{p1['id']}").status_code == 204
    assert api.delete(f"/collections/{c['id']}/papers/{p1['id']}").status_code == 404
    # deleting a collection keeps the papers
    assert api.delete(f"/collections/{c['id']}").status_code == 204
    assert api.get(f"/papers/{p2['id']}").status_code == 200


# ------------------------------------------------------------------ outreach and templates


def test_outreach_crud_and_filters(api):
    p = make(api, "/professors", name="P")
    e = make(
        api,
        "/outreach-emails",
        professor_id=p["id"],
        subject="Hello",
        body="Dear",
        follow_up_at="2030-01-01T00:00:00Z",
    )
    make(api, "/outreach-emails", professor_id=p["id"], subject="S2", body="B", status="sent")
    assert e["status"] == "draft"
    assert api.get("/outreach-emails?status=sent").json()["total"] == 1
    assert api.get(f"/outreach-emails?professor_id={p['id']}").json()["total"] == 2
    assert api.get("/outreach-emails?follow_up_before=2031-01-01T00:00:00Z").json()["total"] == 1
    assert api.get("/outreach-emails?follow_up_before=2029-01-01T00:00:00Z").json()["total"] == 0
    r = api.patch(f"/outreach-emails/{e['id']}", json={"status": "replied_positive"})
    assert r.json()["status"] == "replied_positive"
    assert api.patch(f"/outreach-emails/{e['id']}", json={"status": "bad"}).status_code == 422
    assert (
        api.post(
            "/outreach-emails", json={"professor_id": 999, "subject": "s", "body": "b"}
        ).status_code
        == 422
    )
    assert (
        api.post(
            "/outreach-emails", json={"professor_id": p["id"], "subject": "s", "body": "x" * 20001}
        ).status_code
        == 422
    )
    # deleting the professor removes their emails
    api.delete(f"/professors/{p['id']}")
    assert api.get("/outreach-emails").json()["total"] == 0


def test_templates_crud_and_built_in_protection(api, tmp_path):
    # built-in content templates are loaded at startup, so count relative to that baseline
    base_pro = api.get("/templates?kind=professor_email").json()["total"]
    base_fu = api.get("/templates?kind=follow_up").json()["total"]
    t = make(
        api,
        "/templates",
        kind="professor_email",
        name="Mine",
        subject="Hi {name}",
        body="Dear {name}",
    )
    assert t["built_in"] is False
    assert api.get("/templates?kind=professor_email").json()["total"] == base_pro + 1
    assert api.get("/templates?kind=follow_up").json()["total"] == base_fu
    assert api.patch(f"/templates/{t['id']}", json={"body": "New"}).json()["body"] == "New"
    assert (
        api.post(
            "/templates", json={"kind": "other", "name": "x", "body": "b", "built_in": True}
        ).status_code
        == 422
    )
    assert api.delete(f"/templates/{t['id']}").status_code == 204


def test_built_in_template_is_read_only(api):
    from sqlmodel import Session

    from mrscholar_backend.models import Template

    with Session(api.app.state.engine) as s:
        s.add(Template(kind="other", name="B", body="b", built_in=True))
        s.commit()
    tid = api.get("/templates").json()["items"][0]["id"]
    assert api.patch(f"/templates/{tid}", json={"body": "x"}).status_code == 403
    assert api.delete(f"/templates/{tid}").status_code == 403
    assert api.get("/templates").json()["items"][0]["built_in"] is True


# ------------------------------------------------------------------ user data


def test_profile_get_put(api):
    r = api.get("/profile")
    assert r.status_code == 200 and r.json()["degree"] is None and r.json()["tests"] == {}
    r = api.put(
        "/profile",
        json={
            "degree": "BSc",
            "cgpa": 3.6,
            "cgpa_scale": 4,
            "tests": {"ielts": 7.5},
            "start_year": 2027,
        },
    )
    assert r.status_code == 200 and r.json()["tests"] == {"ielts": 7.5}
    assert api.get("/profile").json()["cgpa"] == 3.6
    r = api.put("/profile", json={"degree": "MSc"})  # PUT replaces
    assert r.json()["cgpa"] is None and r.json()["degree"] == "MSc"
    for bad in (
        {"cgpa": -1},
        {"cgpa_scale": 0},
        {"start_year": 1800},
        {"tests": {"k": "x" * 30000}},
        {"id": 2},
    ):
        assert api.put("/profile", json=bad).status_code == 422


def test_interest_profiles_crud(api):
    ip = make(
        api,
        "/interest-profiles",
        name="CS Masters in Europe",
        opportunity_types=["masters"],
        fields=["CS"],
        countries=["Germany"],
        tiers=["top"],
        free_only=True,
    )
    make(api, "/interest-profiles", name="Other", active=False)
    assert api.get("/interest-profiles?active=true").json()["total"] == 1
    assert (
        api.patch(f"/interest-profiles/{ip['id']}", json={"funding_need": "full_only"}).json()[
            "funding_need"
        ]
        == "full_only"
    )
    assert (
        api.post(
            "/interest-profiles", json={"name": "x", "opportunity_types": ["nope"]}
        ).status_code
        == 422
    )
    assert (
        api.post("/interest-profiles", json={"name": "x", "funding_need": "rich"}).status_code
        == 422
    )
    assert api.delete(f"/interest-profiles/{ip['id']}").status_code == 204


def test_applications_crud(api):
    o = opp(api)
    a = make(
        api,
        "/applications",
        opportunity_id=o["id"],
        steps=[{"title": "SOP", "due": "2030-01-01"}],
        documents=[{"name": "Transcript"}],
    )
    assert a["stage"] == "interested" and a["steps"][0]["done"] is False
    assert api.get(f"/applications?stage=interested&opportunity_id={o['id']}").json()["total"] == 1
    assert api.get("/applications?stage=rejected").json()["total"] == 0
    r = api.patch(f"/applications/{a['id']}", json={"stage": "submitted", "notes": "sent"})
    assert r.json()["stage"] == "submitted" and r.json()["steps"][0]["title"] == "SOP"
    assert api.post("/applications", json={"opportunity_id": o["id"]}).status_code == 409
    assert api.post("/applications", json={"opportunity_id": 999}).status_code == 422
    assert (
        api.post("/applications", json={"opportunity_id": o["id"], "stage": "won"}).status_code
        == 422
    )
    bad_step = {"opportunity_id": o["id"], "steps": [{"title": "x", "due": "tomorrow"}]}
    assert api.post("/applications", json=bad_step).status_code == 422
    assert (
        api.post(
            "/applications", json={"opportunity_id": o["id"], "notes": "n" * 20001}
        ).status_code
        == 422
    )
    # deleting the opportunity removes the application
    api.delete(f"/opportunities/{o['id']}")
    assert api.get("/applications").json()["total"] == 0


def test_saved_searches_crud(api):
    ss = make(
        api,
        "/saved-searches",
        name="Japan PhD",
        query={"country": "Japan", "type": "phd"},
        notify=True,
    )
    assert api.get("/saved-searches").json()["total"] == 1
    assert (
        api.patch(f"/saved-searches/{ss['id']}", json={"notify": False}).json()["notify"] is False
    )
    assert (
        api.post("/saved-searches", json={"name": "x", "query": {"k": "v" * 30000}}).status_code
        == 422
    )
    assert (
        api.post("/saved-searches", json={"name": "x", "query": ["not", "a", "dict"]}).status_code
        == 422
    )
    assert api.delete(f"/saved-searches/{ss['id']}").status_code == 204


def test_settings_crud_and_secret_rejection(api):
    assert api.put("/settings/theme", json={"value": "dark"}).json() == {
        "key": "theme",
        "value": "dark",
    }
    api.put("/settings/theme", json={"value": "light"})
    assert api.get("/settings/theme").json()["value"] == "light"
    assert api.get("/settings").json()["total"] == 1
    assert api.delete("/settings/theme").status_code == 204
    assert api.get("/settings/theme").status_code == 404
    for key in (
        "openai_api_key",
        "API-KEY",
        "my.token",
        "db_password",
        "client_secret",
        "private_key",
    ):
        assert api.put(f"/settings/{key}", json={"value": "x"}).status_code == 422, key
    for key in ("a b", "a%00b", "x" * 101, "a;b"):
        assert api.put(f"/settings/{key}", json={"value": "x"}).status_code == 422, key
    assert api.put("/settings/k", json={"value": "x" * 20001}).status_code == 422
    assert api.put("/settings/k", json={"value": "a\x00b"}).status_code == 422
    assert api.get("/settings").json()["total"] == 0


def test_run_log_list(api):
    from datetime import datetime

    from sqlmodel import Session

    from mrscholar_backend.models import RunLog

    with Session(api.app.state.engine) as s:
        s.add(RunLog(started=datetime(2030, 1, 1), new_count=2, details={"a": 1}))
        s.add(RunLog(started=datetime(2030, 1, 2), failed_count=1))
        s.commit()
    r = api.get("/run-log").json()
    assert r["total"] == 2 and r["items"][0]["failed_count"] == 1
    assert r["items"][1]["details"] == {"a": 1}
    assert api.get(f"/run-log/{r['items'][0]['id']}").status_code == 200
    assert api.get("/run-log/999").status_code == 404
    assert iso(0)
