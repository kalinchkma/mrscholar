import pytest
from helpers import ids, iso, make, opp, uni


def seed(api):
    top = uni(api, "Top U", country="Japan", tier_overall="top")
    mid = uni(api, "Mid U", country="Estonia", tier_overall="mid")
    a = opp(
        api,
        "Robotics PhD",
        type="phd",
        university_id=top["id"],
        country="Japan",
        fields=["Robotics", "AI"],
        funding_type="full",
        app_fee_amount=0,
        deadlines=[{"date": iso(5), "round": "main"}],
    )
    b = opp(
        api,
        "Data Science MSc",
        type="masters",
        university_id=mid["id"],
        country="Estonia",
        fields=["Data Science"],
        funding_type="partial",
        app_fee_amount=50,
        fee_waiver=True,
        fee_waiver_text="Email admissions",
        deadlines=[{"date": iso(40)}, {"date": iso(100)}],
    )
    c = opp(
        api,
        "Paid Masters",
        type="masters",
        country="Estonia",
        funding_type="self_funded",
        app_fee_amount=90,
        deadlines=[{"date": iso(-10)}],
    )
    d = opp(api, "Unknown fee rolling", type="internship", deadlines=[{"is_rolling": True}])
    return a, b, c, d


def test_create_read_update_delete_with_deadlines_and_sources(api):
    src = make(api, "/sources", url="https://a.org", kind="html")
    o = opp(
        api,
        "MSc AI",
        deadlines=[{"date": iso(30), "round": "R1", "note": "n"}, {"is_rolling": True}],
        source_ids=[src["id"], src["id"]],
        eligibility={"min_gpa": 3.0},
        english_tests={"ielts": 6.5},
        documents=["CV", {"name": "SOP"}],
        extracted_evidence={"deadline": "apply by ..."},
        amount_currency="eur",
    )
    assert o["amount_currency"] == "EUR" and o["first_seen"].endswith("Z")
    assert o["source_ids"] == [src["id"]] and len(o["deadlines"]) == 2
    got = api.get(f"/opportunities/{o['id']}").json()
    assert got["eligibility"] == {"min_gpa": 3.0} and got["documents"] == ["CV", {"name": "SOP"}]

    r = api.patch(f"/opportunities/{o['id']}", json={"title": "MSc AI v2", "funding_type": "full"})
    assert r.status_code == 200 and r.json()["title"] == "MSc AI v2"
    assert len(r.json()["deadlines"]) == 2  # untouched
    r = api.patch(
        f"/opportunities/{o['id']}",
        json={"deadlines": [{"date": iso(50)}], "source_ids": [], "verification": "verified"},
    )
    assert [d["date"] for d in r.json()["deadlines"]] == [iso(50)]
    assert r.json()["source_ids"] == [] and r.json()["verification"] == "verified"

    changes = api.get(f"/opportunities/{o['id']}/changes").json()
    fields = {c["field"]: c for c in changes["items"]}
    assert fields["title"]["old_value"] == "MSc AI" and fields["title"]["new_value"] == "MSc AI v2"
    assert fields["funding_type"]["new_value"] == "full"
    assert fields["deadlines"]["new_value"] == iso(50)
    assert api.get("/opportunities/999/changes").status_code == 404

    assert api.delete(f"/opportunities/{o['id']}").status_code == 204
    assert api.get(f"/opportunities/{o['id']}").status_code == 404
    # source survives
    assert api.get(f"/sources/{src['id']}").status_code == 200


def test_unchanged_patch_writes_no_changelog(api):
    o = opp(api, "Same")
    api.patch(f"/opportunities/{o['id']}", json={"title": "Same"})
    assert api.get(f"/opportunities/{o['id']}/changes").json()["total"] == 0


def test_filters(api):
    a, b, c, d = seed(api)

    def q(qs):
        return set(ids(api.get(f"/opportunities?{qs}").json()))

    assert q("country=Japan") == {a["id"]}
    assert q("country=Estonia") == {b["id"], c["id"]}
    assert q("type=masters") == {b["id"], c["id"]}
    assert q("type=phd&country=Japan") == {a["id"]}
    assert q("field=Robotics") == {a["id"]}
    assert q("field=Robot") == set()
    assert q("funding_type=partial") == {b["id"]}
    assert q(f"deadline_from={iso(0)}&deadline_to={iso(10)}") == {a["id"]}
    assert q(f"deadline_from={iso(30)}") == {b["id"]}
    assert q(f"deadline_to={iso(-1)}") == {c["id"]}
    assert q("free_to_apply=true") == {a["id"], b["id"]}  # zero fee, or waiver
    assert q("free_to_apply=false") == {c["id"]}  # known paid, no waiver
    assert q("tier=top") == {a["id"]}
    assert q("tier=mid") == {b["id"]}
    assert q("status=active") == {a["id"], b["id"], c["id"], d["id"]}
    assert q("status=archived") == set()
    assert q("verification=auto&tier=top&country=Japan&type=phd") == {a["id"]}
    assert q(f"university_id={a['university_id']}") == {a["id"]}
    assert q("country=Japan&type=masters") == set()
    assert api.get("/opportunities?type=wizard").status_code == 422
    assert api.get("/opportunities?tier=gold").status_code == 422
    assert api.get("/opportunities?deadline_from=yesterday").status_code == 422
    assert api.get("/opportunities?status=deleted").status_code == 422
    assert api.get("/opportunities?country=" + "x" * 101).status_code == 422


def test_read_includes_university_info(api):
    a, *_ = seed(api)
    assert (a["university_name"], a["university_tier"]) == ("Top U", "top")


def test_sorting(api):
    a, b, c, d = seed(api)
    by_deadline = ids(api.get("/opportunities?sort=deadline").json())
    # soonest upcoming first; past/rolling/no deadline last
    assert by_deadline[:2] == [a["id"], b["id"]]
    assert set(by_deadline[2:]) == {c["id"], d["id"]}
    assert ids(api.get("/opportunities?sort=newest").json()) == [d["id"], c["id"], b["id"], a["id"]]
    assert api.get("/opportunities?sort=random").status_code == 422
    assert api.get("/opportunities?sort=first_seen;drop").status_code == 422


def test_closing_soon_and_new_views(api):
    a, b, c, d = seed(api)
    soon = api.get("/opportunities/closing-soon?days=14").json()
    assert ids(soon) == [a["id"]]
    assert ids(api.get("/opportunities/closing-soon?days=60").json()) == [a["id"], b["id"]]
    default = api.get("/opportunities/closing-soon").json()  # 14 days
    assert ids(default) == [a["id"]]
    # filters combine, archived excluded
    assert ids(api.get("/opportunities/closing-soon?days=60&country=Estonia").json()) == [b["id"]]
    api.patch(f"/opportunities/{a['id']}", json={"status": "archived"})
    assert ids(api.get("/opportunities/closing-soon?days=60").json()) == [b["id"]]
    new = api.get("/opportunities/new?days=1").json()
    assert set(ids(new)) == {b["id"], c["id"], d["id"]}
    for bad in ("days=0", "days=366", "days=abc"):
        assert api.get(f"/opportunities/closing-soon?{bad}").status_code == 422
        assert api.get(f"/opportunities/new?{bad}").status_code == 422


def test_new_view_respects_first_seen(api):
    from datetime import datetime, timedelta

    from sqlmodel import Session

    from mrscholar_backend.models import Opportunity

    old = opp(api, "Old")
    fresh = opp(api, "Fresh")
    with Session(api.app.state.engine) as s:
        row = s.get(Opportunity, old["id"])
        row.first_seen = datetime.now() - timedelta(days=30)
        s.add(row)
        s.commit()
    assert ids(api.get("/opportunities/new?days=7").json()) == [fresh["id"]]
    assert set(ids(api.get("/opportunities/new?days=60").json())) == {old["id"], fresh["id"]}


def test_stats_summary(api):
    a, b, c, d = seed(api)
    api.patch(f"/opportunities/{d['id']}", json={"status": "expired"})
    st = api.get("/stats/summary").json()
    assert st["total_active"] == 3

    def m(key):
        return {i["key"]: i["count"] for i in st[key]}

    assert m("by_country") == {"Estonia": 2, "Japan": 1}
    assert m("by_funding_type") == {"full": 1, "partial": 1, "self_funded": 1}
    assert m("free_vs_paid") == {"free": 2, "paid": 1}
    assert m("by_tier") == {"top": 1, "mid": 1, "unknown": 1}
    months = m("by_deadline_month")  # future deadlines only; past one excluded
    assert sum(months.values()) >= 3 and iso(-10)[:7] not in {k for k in months if k < iso(0)[:7]}
    assert list(months) == sorted(months)


@pytest.mark.parametrize(
    "body",
    [
        {"title": ""},
        {"title": "x" * 501},
        {"title": "a\x00b"},
        {"title": "ok", "type": "bogus"},
        {"title": "ok", "type": "masters", "funding_type": "free"},
        {"title": "ok", "type": "masters", "status": "gone"},
        {"title": "ok", "type": "masters", "verification": "trusted"},
        {"title": "ok", "type": "masters", "official_url": "javascript:alert(1)"},
        {"title": "ok", "type": "masters", "official_url": "ftp://x.org/a"},
        {"title": "ok", "type": "masters", "official_url": "https://x.org/\x00"},
        {"title": "ok", "type": "masters", "description": "x" * 20001},
        {"title": "ok", "type": "masters", "fee_waiver_text": "x" * 20001},
        {"title": "ok", "type": "masters", "amount_currency": "EURO"},
        {"title": "ok", "type": "masters", "app_fee_amount": -1},
        {"title": "ok", "type": "masters", "fields": ["x"] * 101},
        {"title": "ok", "type": "masters", "fields": [1]},
        {"title": "ok", "type": "masters", "eligibility": {"k": "x" * 21000}},
        {"title": "ok", "type": "masters", "eligibility": "string"},
        {"title": "ok", "type": "masters", "deadlines": [{"date": "31/12/2030"}]},
        {"title": "ok", "type": "masters", "deadlines": [{"note": "x" * 20001}]},
        {"title": "ok", "type": "masters", "deadlines": [{}] * 51},
        {"title": "ok", "type": "masters", "first_seen": "2020-01-01T00:00:00"},
        {"title": "ok", "type": "masters", "id": 5},
        {"title": "ok", "type": "masters", "university_id": 12345},
        {"title": "ok", "type": "masters", "source_ids": [12345]},
    ],
)
def test_opportunity_validation(api, body):
    r = api.post("/opportunities", json=body)
    assert r.status_code == 422, r.text
    assert api.get("/opportunities").json()["total"] == 0  # nothing half-written


def test_patch_validation_and_atomicity(api):
    o = opp(api, "Keep", deadlines=[{"date": iso(5)}])
    for body in (
        {"title": None},
        {"type": None},
        {"title": "x" * 501},
        {"official_url": "javascript:1"},
        {"status": "nope"},
        {"deadlines": [{"date": "bad"}]},
        {"first_seen": "2020-01-01T00:00:00"},
    ):
        assert api.patch(f"/opportunities/{o['id']}", json=body).status_code == 422, body
    # a bad source id fails the whole patch; title must not change
    r = api.patch(f"/opportunities/{o['id']}", json={"title": "Changed", "source_ids": [999]})
    assert r.status_code == 422
    got = api.get(f"/opportunities/{o['id']}").json()
    assert got["title"] == "Keep" and len(got["deadlines"]) == 1
    assert api.get(f"/opportunities/{o['id']}/changes").json()["total"] == 0


def test_enums_cover_all_documented_types(api):
    for t in (
        "masters",
        "phd",
        "ra",
        "postdoc",
        "internship",
        "exchange",
        "short_course",
        "undergrad",
        "scholarship",
    ):
        opp(api, t, type=t)
    assert api.get("/opportunities").json()["total"] == 9


def test_include_unknown_country_keeps_unknown_rows_but_default_stays_strict(api):
    us = opp(api, "US one", type="scholarship", country="US", fields=[], funding_type="unknown")
    gb = opp(api, "GB one", type="scholarship", country="GB")
    jp = opp(api, "JP one", type="scholarship", country="JP")
    nul = opp(api, "No country", type="scholarship")

    def q(qs):
        return set(ids(api.get(f"/opportunities?{qs}").json()))

    assert q("countries=US&countries=GB") == {us["id"], gb["id"]}  # strict by default
    assert q("countries=US&countries=GB&include_unknown_country=true") == {
        us["id"],
        gb["id"],
        nul["id"],
    }
    assert jp["id"] not in q("countries=US&include_unknown_country=true")
    # Profile defaults (types + countries, no field/funding/free filters) are non-empty.
    assert q("types=scholarship&countries=US&countries=GB&include_unknown_country=true")
