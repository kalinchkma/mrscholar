"""Detail extraction, university linking, match score, similar opportunities and professors."""

import datetime as dt
import time
from pathlib import Path

import pytest
from helpers import iso, make, opp, uni
from sqlmodel import Session, select

from mrscholar_backend import migrations
from mrscholar_backend.collect import extract
from mrscholar_backend.collect import normalize as nz
from mrscholar_backend.collect.candidate import Candidate, ParseContext, finalize
from mrscholar_backend.collect.feeds import grants_gov, sedia
from mrscholar_backend.collect.parsers.pages import parse_page
from mrscholar_backend.collect.store import upsert_candidates
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.linking import UniversityIndex, backfill_university_links, host_of
from mrscholar_backend.matching import country_codes, match_opportunity
from mrscholar_backend.models import Opportunity, Source, University
from mrscholar_backend.related import opportunity_similarity

FIX = Path(__file__).parent / "fixtures" / "collect"
NOW = dt.datetime(2026, 12, 14, 12, 0)


def page_candidate() -> Candidate:
    html = (FIX / "details_scholarship.html").read_text()
    ctx = ParseContext(url="https://uni.example.edu/scholarships/global", country="DE")
    cand = finalize(parse_page(html, ctx)[0])
    assert cand is not None
    return cand


# ------------------------------------------------------------------ extraction


def test_fixture_page_yields_details_with_evidence():
    c = page_candidate()
    assert c.funding_type == "full"
    assert c.amount_value == 1500.0 and c.amount_currency == "EUR"
    assert c.eligibility["nationalities"] == ["Kenya", "Ghana", "Nigeria"]
    assert c.eligibility["min_gpa"] == "3.5/4.0"
    assert c.eligibility["degree_required"] == "bachelor"
    assert "35" in c.eligibility["age_limit"]
    assert c.eligibility["work_experience"].startswith("2 years")
    assert c.eligibility["notes"]
    assert c.english_tests == {"IELTS": 6.5, "TOEFL": 90, "PTE": 60}
    assert set(c.documents) >= {
        "CV",
        "Statement of purpose",
        "Reference letters",
        "Transcripts",
        "Research proposal",
        "Passport",
    }
    assert c.how_to_apply.startswith("1. Create an account")
    assert c.apply_url == "https://uni.example.edu/apply/start"  # javascript: link is ignored
    assert c.duration == "2 years"
    assert "September 2027" in c.intake
    assert "Computer Science" in c.fields
    for key in (
        "amount",
        "fields",
        "eligibility_nationalities",
        "eligibility_min_gpa",
        "english_tests",
        "documents",
        "how_to_apply",
        "duration",
        "intake",
        "funding_type",
    ):
        assert c.evidence.get(key), key


def test_fields_use_the_app_vocabulary():
    assert set(extract._FIELD_RES) == set(extract._FIELD_KEYWORDS)  # every name is in the vocab
    c = Candidate(key="https://x.edu/a", title="PhD in Neuroscience")
    extract.enrich_candidate(c, "A funded PhD in neuroscience at our institute.")
    assert c.fields == ["Neuroscience"]


@pytest.mark.parametrize(
    ("text", "value", "currency"),
    [
        ("£1,500 per month", 1500.0, "GBP"),
        ("$20,000 per year", 20000.0, "USD"),
        ("€1,000 - €1,500 a month", 1500.0, "EUR"),
        ("up to USD 30,000", 30000.0, "USD"),
        ("20,000 EUR per year", 20000.0, "EUR"),
        ("GBP 5,000 to GBP 9,000", 9000.0, "GBP"),
        ("$1.5 million", 1_500_000.0, "USD"),
    ],
)
def test_amount_parsing(text, value, currency):
    a = nz.parse_amount(text)
    assert a is not None and (a.value, a.currency) == (value, currency)


@pytest.mark.parametrize(
    "text", ["", "€", "$$$", "€,,,", "£abc", "$-5", "$0", "1e400 USD", "$" + "9" * 40, "USD"]
)
def test_malformed_currency_gives_nothing(text):
    assert nz.parse_amount(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("This is a fully funded award.", "full"),
        ("It covers full tuition and living costs.", "full"),
        ("Includes a monthly stipend.", "stipend"),
        ("A tuition fee waiver is offered.", "tuition_only"),
        ("A partial scholarship is available.", "partial"),
        ("This is not fully funded.", "unknown"),
        ("Nothing about money.", "unknown"),
    ],
)
def test_funding_cues(text, expected):
    assert nz.funding_type(text) == expected


def test_huge_text_is_bounded():
    text = ("$1," * 40_000) + (" IELTS " * 20_000) + ("a" * 400_000) + "citizens of " * 5_000
    start = time.perf_counter()
    nz.parse_amount(text)
    c = Candidate(key="https://x.edu/a", title="T")
    extract.enrich_candidate(c, text)
    assert time.perf_counter() - start < 5


def test_pathological_patterns_do_not_backtrack():
    start = time.perf_counter()
    for text in (
        "applicants from " + "A, " * 3_000,
        "GPA " + "1" * 50_000,
        "IELTS " + " " * 50_000 + "6",
        "age " + "under " * 10_000,
        "€" + "1,000" * 5_000,
    ):
        extract.enrich_candidate(Candidate(key="https://x.edu/a", title="T"), text)
    assert time.perf_counter() - start < 5


def test_nul_bytes_and_control_characters():
    c = Candidate(key="https://x.edu/a", title="T")
    extract.enrich_candidate(
        c, "Applicants must hold a bachelor\x00's degree. IELTS\x00 6.5 required.\x07 $1,0\x0000"
    )
    fin = finalize(c)
    assert fin is not None
    blob = repr((fin.eligibility, fin.english_tests, fin.documents, fin.how_to_apply))
    assert "\\x00" not in blob and "\x00" not in blob


def test_enrich_never_overwrites_feed_values():
    c = Candidate(
        key="https://x.edu/a",
        title="T",
        funding_type="partial",
        amount_value=5.0,
        amount_currency="EUR",
        english_tests={"IELTS": 7.0},
    )
    extract.enrich_candidate(c, "Fully funded. IELTS 6.0 needed. $9,000 per year.")
    assert (c.funding_type, c.amount_value, c.english_tests) == ("partial", 5.0, {"IELTS": 7.0})


def test_finalize_clamps_detail_fields():
    c = Candidate(
        key="https://x.edu/a",
        title="T",
        amount_value=-3,
        amount_currency="EURO",
        eligibility={"nationalities": ["A" * 999], "evil": "x", "min_gpa": 5},
        english_tests={"IELTS": True, "TOEFL": 90, "X" * 99: 1},
        documents=["CV", "CV", "\x00"],
        apply_url="javascript:alert(1)",
        how_to_apply="x" * 9_999,
    )
    f = finalize(c)
    assert f is not None
    assert f.amount_value is None and f.amount_currency is None
    assert set(f.eligibility) == {"nationalities"} and len(f.eligibility["nationalities"][0]) <= 220
    assert list(f.english_tests) == ["TOEFL", "X" * 30] or "TOEFL" in f.english_tests
    assert "IELTS" not in f.english_tests
    assert f.documents == ["CV"]
    assert f.apply_url is None and len(f.how_to_apply) <= 2_000


def test_grants_gov_and_sedia_set_amounts():
    rows = [
        {
            "opportunity_id": "12345678-1234-1234-1234-123456789abc",
            "opportunity_title": "Doctoral dissertation grant",
            "summary": {"award_ceiling": 50000, "award_floor": 10000, "summary_description": "x"},
        }
    ]
    (g,) = grants_gov._candidates(rows, dt.date(2026, 1, 1))
    assert (g.amount_value, g.amount_currency) == (50000.0, "USD")
    meta = {"budgetOverview": '{"budgetTopicActionMap": {"1": [{"maxContribution": 250000}]}}'}
    assert sedia._budget_value(meta) == 250000.0


# ------------------------------------------------------------------ linking


@pytest.fixture
def engine(tmp_path):
    eng = create_db_engine(Settings(data_dir=tmp_path / "d", token="t"))
    init_db(eng)
    yield eng
    eng.dispose()


def add_unis(session):
    ox = University(
        name="University of Oxford", website="https://www.ox.ac.uk", aliases=["Oxford University"]
    )
    mit = University(name="Massachusetts Institute of Technology", website="https://mit.edu")
    bad = University(name="Registry", website="https://ac.uk")
    session.add_all([ox, mit, bad])
    session.commit()
    return ox, mit


def test_migration_adds_columns(engine):
    with engine.connect() as con:
        cols = {r[1] for r in con.exec_driver_sql("PRAGMA table_info(opportunities)")}
    assert {"how_to_apply", "apply_url", "duration"} <= cols
    assert migrations.latest_version() >= 8


def test_upsert_links_by_source_domain_and_name(engine):
    with Session(engine) as s:
        ox, mit = add_unis(s)
        by_source = Source(url="https://a.example/feed", kind="html", university_id=mit.id)
        plain = Source(url="https://b.example/feed", kind="html", name="Aggregator")
        s.add_all([by_source, plain])
        s.commit()
        cands = [
            Candidate(key="https://cs.ox.ac.uk/phd", title="PhD"),
            Candidate(
                key="https://other.example/x", title="Scholarship at the University of Oxford"
            ),
            Candidate(key="https://other.example/y", title="General award"),
        ]
        upsert_candidates(s, plain, cands, NOW)
        upsert_candidates(s, by_source, [Candidate(key="https://z.example/1", title="A")], NOW)
        s.commit()
        rows = {o.title: o.university_id for o in s.exec(select(Opportunity))}
        assert rows["PhD"] == ox.id
        assert rows["Scholarship at the University of Oxford"] == ox.id
        assert rows["General award"] is None
        assert rows["A"] == mit.id


def test_store_keeps_existing_university_and_fills_details(engine):
    with Session(engine) as s:
        ox, mit = add_unis(s)
        src = Source(url="https://b.example/feed", kind="html")
        s.add(src)
        s.commit()
        first = Candidate(key="https://cs.ox.ac.uk/phd", title="PhD")
        upsert_candidates(s, src, [first], NOW)
        s.commit()
        row = s.exec(select(Opportunity)).one()
        row.university_id = mit.id  # a person's choice
        s.add(row)
        s.commit()
        again = Candidate(
            key="https://cs.ox.ac.uk/phd", title="PhD", documents=["CV"], duration="3 years"
        )
        again.evidence["documents"] = "Submit your CV."
        upsert_candidates(s, src, [again], NOW)
        s.commit()
        s.refresh(row)
        assert row.university_id == mit.id
        assert row.documents == ["CV"] and row.duration == "3 years"
        assert row.extracted_evidence["documents"] == "Submit your CV."
        assert row.verification == "auto"  # filling in details is not a content change


def test_backfill_is_idempotent(engine):
    with Session(engine) as s:
        ox, _ = add_unis(s)
        src = Source(url="https://s.example", kind="html", university_id=ox.id)
        s.add(src)
        s.add(Opportunity(title="Via domain", type="phd", official_url="https://www.cs.ox.ac.uk/x"))
        s.add(Opportunity(title="Nothing", type="phd", official_url="https://nowhere.example/x"))
        keep = Opportunity(title="Already", type="phd", university_id=ox.id + 1)
        s.add(keep)
        s.commit()
        assert backfill_university_links(s) == 1
        s.commit()
        assert backfill_university_links(s) == 0
        titles = {o.title: o.university_id for o in s.exec(select(Opportunity))}
        assert titles["Via domain"] == ox.id
        assert titles["Nothing"] is None
        assert titles["Already"] == ox.id + 1


@pytest.mark.parametrize(
    "url",
    [
        "https://ox.ac.uk.evil.com/x",
        "https://evilox.ac.uk/x",
        "https://ox.ac.uk@evil.com/x",
        "https://evil.com/?u=ox.ac.uk",
        "https://evil.com/ox.ac.uk",
        "https://ac.uk/x",
        "https://something.ac.uk/x",
        "https://ox.ac.uk\x00.evil.com/x",
        "javascript:alert('ox.ac.uk')",
        "https://[::1/x",
        "https://127.0.0.1/",
        "",
    ],
)
def test_hostile_domains_do_not_link(engine, url):
    with Session(engine) as s:
        add_unis(s)
        assert UniversityIndex.load(s).match_url(url) is None


def test_domain_matches_subdomains_only_on_label_boundaries(engine):
    with Session(engine) as s:
        ox, _ = add_unis(s)
        idx = UniversityIndex.load(s)
        assert idx.match_url("https://www.cs.ox.ac.uk/a") == ox.id
        assert idx.match_url("https://OX.AC.UK:8443/a") == ox.id
        assert host_of("https://ox.ac.uk@evil.com/") == "evil.com"


@pytest.mark.parametrize(
    "name",
    [
        "University",  # one word
        "Oxford",
        "MIT",
        "Massachusetts",
        "University of Oxford and Massachusetts Institute of Technology",  # two universities
        "\x00" * 50,
        "x" * 100_000,
        None,
    ],
)
def test_hostile_names_do_not_link(engine, name):
    with Session(engine) as s:
        add_unis(s)
        assert UniversityIndex.load(s).match_name(name) is None


def test_name_match_ignores_case_and_accents(engine):
    with Session(engine) as s:
        ox, _ = add_unis(s)
        idx = UniversityIndex.load(s)
        assert idx.match_name("PhD at the UNIVERSITY of Oxford!") == ox.id
        assert idx.match_name("oxford university") == ox.id


def test_shared_domain_or_name_is_ambiguous(engine):
    with Session(engine) as s:
        s.add_all(
            [
                University(name="Campus North University", website="https://shared.edu"),
                University(name="Campus South University", website="https://shared.edu"),
                University(name="Twin Name College"),
                University(name="Twin Name College"),
            ]
        )
        s.commit()
        idx = UniversityIndex.load(s)
        assert idx.match_url("https://shared.edu/x") is None
        assert idx.match_name("Twin Name College scholarship") is None


# ------------------------------------------------------------------ match score


INTEREST = {
    "opportunity_types": ["masters"],
    "fields": ["Computer Science"],
    "topics": [],
    "countries": ["Europe"],
    "funding_types": ["full", "partial"],
    "free_only": False,
}
PROFILE = {"degree": "Bachelor of Science", "nationality": "Kenya", "cgpa": 3.6, "cgpa_scale": 4.0}


def reasons(result):
    return {r["label"]: r["ok"] for r in result["reasons"]}


def test_match_good_fit_scores_high():
    o = {
        "type": "masters",
        "country": "DE",
        "fields": ["Computer Science"],
        "funding_type": "full",
        "degree_levels": ["masters"],
        "eligibility": {"nationalities": ["Kenya"], "min_gpa": "3.5/4.0"},
        "title": "Master",
    }
    r = match_opportunity(
        o, PROFILE, INTEREST, deadlines=[{"date": dt.date(2027, 3, 1)}], today=dt.date(2026, 12, 14)
    )
    assert r["score"] == 100
    assert all(x["ok"] is True for x in r["reasons"])


def test_match_unknown_data_is_neutral_not_zero():
    o = {"type": "masters", "title": "Something"}
    r = match_opportunity(o, {}, INTEREST, today=dt.date(2026, 12, 14))
    assert r["score"] > 0
    unknown = [x for x in r["reasons"] if x["ok"] is None]
    assert len(unknown) >= 3
    only_unknown = match_opportunity(
        {"type": "masters"},
        {},
        {"fields": ["Physics and Astronomy"], "countries": ["USA"], "funding_types": ["full"]},
        today=dt.date(2026, 12, 14),
    )
    assert only_unknown["score"] == 50  # nothing known: exactly neutral
    assert all(x["ok"] is None for x in only_unknown["reasons"])


def test_match_known_mismatches_lower_the_score():
    o = {"type": "phd", "country": "US", "fields": ["Medicine"], "funding_type": "self_funded"}
    r = match_opportunity(
        o, PROFILE, INTEREST, deadlines=[{"date": dt.date(2026, 1, 1)}], today=dt.date(2026, 12, 14)
    )
    assert r["score"] < 20
    flags = reasons(r)
    assert flags["Deadline has passed"] is False


def test_match_deadline_too_soon_and_rolling():
    today = dt.date(2026, 12, 14)
    soon = match_opportunity(
        {}, {}, {}, deadlines=[{"date": today + dt.timedelta(days=3)}], today=today
    )
    assert soon["reasons"][0]["ok"] is False
    roll = match_opportunity(
        {}, {}, {}, deadlines=[{"date": None, "is_rolling": True}], today=today
    )
    assert roll["reasons"][0]["ok"] is True


def test_match_free_only_and_gpa_and_nationality():
    interest = {"free_only": True}
    o = {"app_fee_amount": 50.0, "eligibility": {"nationalities": ["Ghana"], "min_gpa": "3.9"}}
    r = match_opportunity(o, PROFILE, interest, today=dt.date(2026, 12, 14))
    flags = reasons(r)
    assert flags["Has an application fee"] is False
    assert flags["Your GPA is below the minimum"] is False
    assert flags["Your nationality is not in the eligible list"] is False
    unreadable = match_opportunity(
        {"eligibility": {"min_gpa": "first class honours"}},
        PROFILE,
        {},
        today=dt.date(2026, 12, 14),
    )
    assert any(x["ok"] is None and "Minimum grade" in x["label"] for x in unreadable["reasons"])


def test_country_aliases():
    assert country_codes("USA") == {"US"}
    assert country_codes("UK") == {"GB"}
    assert {"DE", "FR", "EU"} <= country_codes("Europe")
    assert country_codes("Germany") == {"DE"}
    assert country_codes("de") == {"DE"}
    assert country_codes("Atlantis") == frozenset()
    assert country_codes("\x00" * 5) == frozenset()


def test_match_survives_garbage_input():
    garbage = {
        "type": 5,
        "fields": [1, None, {"a": 1}],
        "eligibility": ["x"],
        "country": 7,
        "degree_levels": [3],
    }
    r = match_opportunity(
        garbage, {"nationality": 3, "cgpa": "x"}, {"countries": [1], "fields": [2]}
    )
    assert 0 <= r["score"] <= 100


def test_similarity_is_symmetric_and_bounded():
    a = {
        "type": "phd",
        "country": "DE",
        "fields": ["Physics and Astronomy"],
        "title": "PhD physics Berlin",
    }
    b = {
        "type": "phd",
        "country": "DE",
        "fields": ["physics and astronomy"],
        "title": "Physics PhD at Berlin",
    }
    c = {"type": "masters", "country": "US", "fields": [], "title": "Law"}
    assert opportunity_similarity(a, b) == opportunity_similarity(b, a) > 0.7
    assert opportunity_similarity(a, c) < 0.2


# ------------------------------------------------------------------ API


def set_interest(api, **kw):
    body = {"name": "Me", **INTEREST, **kw}
    body.pop("topics", None)
    r = api.post("/interest-profiles", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_new_fields_round_trip_and_list_has_match(api):
    set_interest(api)
    o = opp(
        api,
        "Cloud Master",
        country="DE",
        fields=["Computer Science"],
        funding_type="full",
        how_to_apply="Apply online.",
        apply_url="https://x.example/apply",
        duration="2 years",
        deadlines=[{"date": iso(60)}],
    )
    assert (o["how_to_apply"], o["apply_url"], o["duration"]) == (
        "Apply online.",
        "https://x.example/apply",
        "2 years",
    )
    assert o["match"]["score"] >= 85
    listed = api.get("/opportunities").json()["items"][0]
    assert listed["match"]["score"] == o["match"]["score"]
    assert {"label", "ok"} == set(listed["match"]["reasons"][0])


def test_no_interest_profile_means_no_match(api):
    o = opp(api, "A")
    assert o["match"] is None
    assert api.get("/opportunities/" + str(o["id"])).json()["match"] is None


def test_sort_match_orders_by_score_and_pages(api):
    set_interest(api)
    worst = opp(api, "worst", type="phd", country="US", funding_type="self_funded")
    best = opp(api, "best", country="DE", fields=["Computer Science"], funding_type="full")
    mid = opp(api, "mid", country="DE")
    page = api.get("/opportunities", params={"sort": "match"}).json()
    assert [i["id"] for i in page["items"]] == [best["id"], mid["id"], worst["id"]]
    assert page["total"] == 3
    second = api.get("/opportunities", params={"sort": "match", "limit": 1, "offset": 1}).json()
    assert [i["id"] for i in second["items"]] == [mid["id"]] and second["total"] == 3
    assert api.get("/opportunities", params={"sort": "bogus"}).status_code == 422


def test_sort_match_without_interest_keeps_newest_first(api):
    a, b = opp(api, "a"), opp(api, "b")
    page = api.get("/opportunities", params={"sort": "match"}).json()
    assert [i["id"] for i in page["items"]] == [b["id"], a["id"]]


def test_detail_has_sources_and_university(api):
    u = uni(api, "Detail Uni", country="DE", city="Berlin", website="https://detail.example")
    src = make(api, "/sources", name="Uni feed", url="https://detail.example/feed", kind="html")
    o = opp(api, "With source", university_id=u["id"], source_ids=[src["id"]])
    d = api.get(f"/opportunities/{o['id']}").json()
    assert d["source_ids"] == [src["id"]]
    assert d["sources"][0]["name"] == "Uni feed" and d["sources"][0]["url"] == src["url"]
    assert set(d["sources"][0]) == {
        "id",
        "name",
        "url",
        "found_url",
        "last_checked",
        "last_success",
    }
    assert d["university"] == {
        "id": u["id"],
        "name": "Detail Uni",
        "country": "DE",
        "city": "Berlin",
        "website": "https://detail.example",
        "tier_overall": None,
    }
    plain = opp(api, "Plain")
    pd = api.get(f"/opportunities/{plain['id']}").json()
    assert pd["sources"] == [] and pd["university"] is None
    assert "sources" not in api.get("/opportunities").json()["items"][0]


def test_similar_ranks_and_excludes(api):
    u = uni(api, "U")
    base = opp(api, "Machine learning PhD Berlin", type="phd", country="DE", university_id=u["id"])
    close = opp(api, "Machine learning PhD Munich", type="phd", country="DE", university_id=u["id"])
    far = opp(api, "Other", type="phd", country="FR")
    unrelated = opp(api, "Zebra law", type="masters", country="US")
    expired = opp(
        api, "Machine learning PhD old", type="phd", country="DE", deadlines=[{"date": iso(-5)}]
    )
    archived = opp(
        api, "Machine learning PhD archived", type="phd", country="DE", status="archived"
    )
    r = api.get(f"/opportunities/{base['id']}/similar")
    assert r.status_code == 200
    got = [i["id"] for i in r.json()]
    assert got[0] == close["id"]
    assert far["id"] in got
    for excluded in (base, unrelated, expired, archived):
        assert excluded["id"] not in got
    assert 0 < r.json()[0]["similarity"] <= 1
    assert len(api.get(f"/opportunities/{base['id']}/similar", params={"limit": 1}).json()) == 1


def test_similar_and_professors_404_and_limit_validation(api):
    o = opp(api, "A")
    for path in ("similar", "professors"):
        assert api.get(f"/opportunities/9999/{path}").status_code == 404
        for bad in (0, 21, -1, "x", ""):
            r = api.get(f"/opportunities/{o['id']}/{path}", params={"limit": bad})
            assert r.status_code == 422, (path, bad)
        assert api.get(f"/opportunities/{o['id']}/{path}", params={"limit": 20}).status_code == 200
    assert api.get("/opportunities/abc/similar").status_code == 422


def test_similar_requires_token(anon):
    assert anon.get("/opportunities/1/similar").status_code == 401
    assert anon.get("/opportunities/1/professors").status_code == 401


def test_professors_at_the_linked_university(api):
    u1, u2 = uni(api, "U1"), uni(api, "U2")
    o = opp(
        api, "Deep learning PhD", type="phd", fields=["Computer Science"], university_id=u1["id"]
    )
    topic_match = make(
        api, "/professors", name="Ada", university_id=u1["id"], topics=["deep learning"]
    )
    field_match = make(
        api,
        "/professors",
        name="Bob",
        university_id=u1["id"],
        topics=["Artificial Intelligence"],
        h_index=50,
    )
    no_overlap = make(
        api, "/professors", name="Cy", university_id=u1["id"], topics=["Marine biology"]
    )
    elsewhere = make(
        api, "/professors", name="Di", university_id=u2["id"], topics=["deep learning"]
    )
    r = api.get(f"/opportunities/{o['id']}/professors")
    assert r.status_code == 200
    ids = [p["id"] for p in r.json()]
    assert ids == [field_match["id"], topic_match["id"]]
    assert no_overlap["id"] not in ids and elsewhere["id"] not in ids
    assert len(api.get(f"/opportunities/{o['id']}/professors", params={"limit": 1}).json()) == 1


def test_professors_empty_without_university(api):
    o = opp(api, "No uni", fields=["Computer Science"])
    make(api, "/professors", name="Ada", topics=["computer science"])
    assert api.get(f"/opportunities/{o['id']}/professors").json() == []


def test_startup_backfill_links_existing_rows(tmp_path):
    from conftest import TOKEN
    from fastapi.testclient import TestClient

    from mrscholar_backend.app import create_app

    settings = Settings(data_dir=tmp_path / "bf", token=TOKEN)
    app = create_app(settings)
    with Session(app.state.engine) as s:
        s.add(University(name="University of Oxford", website="https://ox.ac.uk"))
        s.add(Opportunity(title="PhD", type="phd", official_url="https://cs.ox.ac.uk/x"))
        s.commit()
    app.state.engine.dispose()
    app2 = create_app(settings)
    app2.state.link_thread.join(5)  # the backfill runs in the background
    with TestClient(app2, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        item = c.get("/opportunities").json()["items"][0]
        assert item["university_name"] == "University of Oxford"
