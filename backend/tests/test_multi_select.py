"""Multi-value filters, options/facets, university search, targets preview, funding_types."""

import sqlite3

import pytest
from helpers import ids, make, opp, uni

from mrscholar_backend import migrations
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.migrations import load_migrations


@pytest.fixture
def data(api):
    jp = uni(api, "Tokyo Tech", country="JP", city="Tokyo", tier_overall="top", aliases=["TIT"])
    ee = uni(api, "Tartu U", country="Estonia", city="Tartu", tier_overall="mid")
    src = make(api, "/sources", name="Feed A", url="https://a.example/feed", kind="rss")
    a = opp(
        api,
        "A",
        type="phd",
        country="JP",
        fields=["Computer Science", "Robotics"],
        degree_levels=["master"],
        funding_type="full",
        university_id=jp["id"],
        source_ids=[src["id"]],
    )
    b = opp(
        api,
        "B",
        type="masters",
        country="Estonia",
        fields=["Medicine"],
        funding_type="partial",
        university_id=ee["id"],
    )
    c = opp(api, "C", type="postdoc", country="DE", fields=["Robotics"], funding_type="full")
    return {"jp": jp, "ee": ee, "src": src, "a": a, "b": b, "c": c}


def q(api, query: str) -> set[int]:
    r = api.get("/opportunities?" + query)
    assert r.status_code == 200, r.text
    return set(ids(r.json()))


def test_opportunity_or_within_and_across(api, data):
    a, b, c = data["a"]["id"], data["b"]["id"], data["c"]["id"]
    assert q(api, "types=phd&types=masters") == {a, b}
    assert q(api, "types=phd&types=masters&funding_types=full") == {a}
    assert q(api, "countries=jp&countries=EE") == {a, b}  # code or stored name, any case
    assert q(api, "countries=DE&types=postdoc") == {c}
    assert q(api, "countries=DE&types=phd") == set()
    assert q(api, "degree_levels=Master") == {a}
    assert q(api, f"source_ids={data['src']['id']}&source_ids=9999") == {a}
    assert q(api, f"university_ids={data['jp']['id']}&university_ids={data['ee']['id']}") == {a, b}
    assert q(api, "tiers=top") == {a}
    assert q(api, "statuses=expired") == set()


def test_opportunity_field_ids_match_names_and_subfields(api, data):
    a, b, c = data["a"]["id"], data["b"]["id"], data["c"]["id"]
    vocab = api.get("/vocab").json()
    cs = next(f for f in vocab["fields"] if f["name"] == "Computer Science")
    med = next(f for f in vocab["fields"] if f["name"] == "Medicine")
    assert q(api, f"field_ids={cs['id']}") == {a}
    assert q(api, f"field_ids={cs['id']}&field_ids={med['id']}") == {a, b}
    robotics = next(sf for sf in cs["subfields"] if sf["name"] == "Artificial Intelligence")
    assert q(api, f"subfield_ids={robotics['id']}") == set()
    assert c not in q(api, f"field_ids={cs['id']}")


def test_single_value_params_still_work(api, data):
    assert q(api, "type=phd") == {data["a"]["id"]}
    assert q(api, "country=Estonia") == {data["b"]["id"]}
    assert q(api, "type=phd&types=masters") == set()  # both given: AND


@pytest.mark.parametrize(
    "query",
    [
        "types=nope",
        "funding_types=rich",
        "countries=USA",
        "countries=1",
        "countries=%00x",
        "field_ids=abc",
        "field_ids=0",
        "field_ids=999999",
        "subfield_ids=999999",
        "source_ids=1.5",
        "university_ids=-1",
        "tiers=gold",
        "statuses=x",
        "degree_levels=" + "x" * 201,
        "degree_levels=%00",
        "&".join(["types=phd"] * 51),
        "&".join(["source_ids=1"] * 51),
        "&".join(["countries=US"] * 51),
    ],
)
def test_opportunity_filter_validation(api, query):
    assert api.get("/opportunities?" + query).status_code == 422


def test_filters_work_on_closing_soon_and_new(api, data):
    assert api.get("/opportunities/new?types=phd&types=postdoc").status_code == 200
    assert api.get("/opportunities/closing-soon?types=nope").status_code == 422


def test_sql_metacharacters_in_values_are_inert(api, data):
    assert q(api, "degree_levels=" + "x'%20OR%201=1--") == set()
    assert q(api, "degree_levels=%25") == set()


def test_professor_multi_filters(api, data):
    p1 = make(
        api,
        "/professors",
        name="P1",
        university_id=data["jp"]["id"],
        topics=["Robotics", "AI"],
        accepting_status="accepting",
        position="Professor",
    )
    p2 = make(
        api,
        "/professors",
        name="P2",
        university_id=data["ee"]["id"],
        topics=["Biology"],
        position="Lecturer",
    )

    def pq(query):
        r = api.get("/professors?" + query)
        assert r.status_code == 200, r.text
        return set(ids(r.json()))

    assert pq("countries=JP&countries=EE") == {p1["id"], p2["id"]}
    assert pq("countries=EE") == {p2["id"]}
    assert pq(f"university_ids={data['jp']['id']}") == {p1["id"]}
    assert pq("topics=robotics&topics=biology") == {p1["id"], p2["id"]}
    assert pq("topics=robotics&countries=EE") == set()
    assert pq("accepting_statuses=accepting&accepting_statuses=likely") == {p1["id"]}
    assert pq("positions=lecturer") == {p2["id"]}
    for bad in ("accepting_statuses=maybe", "countries=ZZZ", "university_ids=x", "topics=%00"):
        assert api.get("/professors?" + bad).status_code == 422
    assert api.get("/professors?" + "&".join(["topics=a"] * 51)).status_code == 422


def test_trends_field_ids_list(api):
    assert api.get("/trends?field_ids=11&field_ids=12").status_code == 200
    assert api.get("/trends?field_ids=x").status_code == 422
    assert api.get("/trends?" + "&".join(["field_ids=1"] * 51)).status_code == 422


def test_paper_search_field_ids_validated(api):
    assert api.post("/papers/search", json={"q": "x", "field_ids": ["abc"]}).status_code == 422
    assert api.post("/papers/search", json={"q": "x", "field_ids": ["1"] * 51}).status_code == 422


def test_paper_search_field_ids_become_openalex_filter(api):
    from mrscholar_backend.research import sources

    seen = {}

    class C:
        def get(self, path, params):
            seen.update(params)
            return {"results": [], "meta": {"count": 0}}

        def close(self):
            pass

    sources.search_works(C(), q="x", field_ids=["11", "12", "bad"])
    assert "primary_topic.field.id:11|12" in seen.get("filter", "")


def test_vocab_options(api):
    r = api.get("/vocab/options")
    assert r.status_code == 200
    v = r.json()
    assert {"phd", "masters"} <= set(v["opportunity_types"])
    assert "full" in v["funding_types"] and "master" in v["degree_levels"]
    assert "interested" in v["application_stages"] and "accepting" in v["accepting_statuses"]
    assert set(api.get("/vocab").json()) == {
        "fields",
        "countries",
        "funding_types",
        "opportunity_types",
    }


def test_facets(api, data):
    f = api.get("/facets/opportunities").json()
    assert {x["value"]: x["count"] for x in f["types"]} == {"phd": 1, "masters": 1, "postdoc": 1}
    assert {x["value"]: x["count"] for x in f["funding_types"]} == {"full": 2, "partial": 1}
    assert {x["value"]: x["count"] for x in f["fields"]}["Robotics"] == 2
    jp = next(x for x in f["countries"] if x["value"] == "JP")
    assert jp["count"] == 1 and jp["label"] == "Japan"
    assert f["sources"] == [{"value": str(data["src"]["id"]), "count": 1, "label": "Feed A"}]
    assert [x["value"] for x in f["degree_levels"]] == ["master"]
    assert len(api.get("/facets/opportunities?limit=1").json()["types"]) == 1
    assert api.get("/facets/opportunities?limit=0").status_code == 422
    assert api.get("/facets/opportunities?limit=201").status_code == 422


def test_professor_facets(api, data):
    make(api, "/professors", name="P1", university_id=data["jp"]["id"], topics=["AI", "ML"])
    make(api, "/professors", name="P2", university_id=data["jp"]["id"], topics=["AI"])
    f = api.get("/facets/professors").json()
    assert f["countries"][0]["value"] == "JP" and f["countries"][0]["count"] == 2
    assert f["universities"][0]["label"] == "Tokyo Tech"
    assert {x["value"]: x["count"] for x in f["topics"]} == {"AI": 2, "ML": 1}


def test_facets_empty_db(api):
    f = api.get("/facets/opportunities").json()
    assert all(v == [] for v in f.values())
    assert all(v == [] for v in api.get("/facets/professors").json().values())


def test_university_search(api, data):
    r = api.get("/universities/search?q=tokyo").json()
    assert r == [
        {
            "id": data["jp"]["id"],
            "name": "Tokyo Tech",
            "country": "JP",
            "city": "Tokyo",
            "tier": "top",
        }
    ]
    assert [u["name"] for u in api.get("/universities/search?q=tartu").json()] == ["Tartu U"]
    assert [u["name"] for u in api.get("/universities/search?q=tit").json()] == [
        "Tokyo Tech"
    ]  # alias
    assert [u["name"] for u in api.get("/universities/search?country=EE").json()] == ["Tartu U"]
    both = api.get("/universities/search?country=JP&country=Estonia").json()
    assert [u["name"] for u in both] == ["Tokyo Tech", "Tartu U"]  # tier order
    assert len(api.get("/universities/search?limit=1").json()) == 1
    assert len(api.get("/universities/search").json()) == 2
    assert api.get("/universities/1").status_code == 200  # /{item_id} still routed


def test_university_search_wildcards_are_literal(api, data):
    uni(api, "100% Real U", city="a_b")
    assert [u["name"] for u in api.get("/universities/search?q=%25").json()] == ["100% Real U"]
    assert [u["name"] for u in api.get("/universities/search?q=_").json()] == ["100% Real U"]
    assert api.get("/universities/search?q=T_kyo").json() == []
    assert api.get("/universities/search?q=Tok%25").json() == []
    assert api.get("/universities/search?q=%5C").json() == []
    assert api.get("/universities/search?q=' OR 1=1 --").json() == []


@pytest.mark.parametrize(
    "query", ["limit=101", "limit=0", "q=" + "x" * 101, "q=a%00b", "country=" + "x" * 101]
)
def test_university_search_validation(api, query):
    assert api.get("/universities/search?" + query).status_code == 422


def test_new_routes_require_token(anon):
    for path in (
        "/facets/opportunities",
        "/facets/professors",
        "/vocab/options",
        "/universities/search",
        "/targets/universities/preview",
        "/opportunities?types=phd",
    ):
        assert anon.get(path).status_code == 401
    assert anon.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_targets_preview_persists_nothing(api, data):
    before = api.get("/targets/universities").json()
    r = api.get("/targets/universities/preview?countries=EE").json()
    assert r["auto"] is True and r["ids"] == [data["ee"]["id"]]
    assert r["universities"][0]["name"] == "Tartu U"
    r2 = api.get("/targets/universities/preview?countries=JP&countries=EE").json()
    assert r2["ids"] == [data["jp"]["id"], data["ee"]["id"]]
    assert api.get("/targets/universities").json() == before
    assert api.get("/targets/universities").json()["auto"] is True
    with api.app.state.engine.connect() as con:
        n = con.exec_driver_sql(
            "SELECT count(*) FROM settings WHERE key = 'target_university_ids'"
        ).scalar()
    assert n == 0


def test_targets_preview_fields_rank_and_limit(api, data):
    med = next(f for f in api.get("/vocab").json()["fields"] if f["name"] == "Medicine")
    r = api.get(f"/targets/universities/preview?fields={med['id']}").json()
    assert r["ids"][0] == data["ee"]["id"]  # the only one with a Medicine opportunity
    assert len(api.get("/targets/universities/preview?limit=1").json()["ids"]) == 1
    assert api.get("/targets/universities/preview?countries=NOPE").status_code == 422
    assert api.get("/targets/universities/preview?fields=999999").status_code == 422
    assert api.get("/targets/universities/preview?limit=0").status_code == 422
    assert (
        api.get("/targets/universities/preview?" + "&".join(["fields=11"] * 51)).status_code == 422
    )


def test_interest_profile_funding_types_roundtrip(api):
    r = api.post(
        "/interest-profiles", json={"name": "p", "funding_types": ["full", "stipend", "full"]}
    )
    assert r.status_code == 201
    ip = r.json()
    assert ip["funding_types"] == ["full", "stipend"] and ip["funding_need"] == "partial_ok"
    got = api.get(f"/interest-profiles/{ip['id']}").json()
    assert got["funding_types"] == ["full", "stipend"]
    only_full = api.patch(f"/interest-profiles/{ip['id']}", json={"funding_types": ["full"]}).json()
    assert only_full["funding_need"] == "full_only"
    sf = api.patch(
        f"/interest-profiles/{ip['id']}", json={"funding_types": ["partial", "self_funded"]}
    ).json()
    assert sf["funding_need"] == "self_funded_ok"
    old = api.patch(f"/interest-profiles/{ip['id']}", json={"funding_need": "full_only"}).json()
    assert old["funding_types"] == ["full"]


def test_interest_profile_legacy_funding_need_derives_types(api):
    ip = make(api, "/interest-profiles", name="old", funding_need="self_funded_ok")
    assert "self_funded" in ip["funding_types"] and "full" in ip["funding_types"]
    d = make(api, "/interest-profiles", name="default")
    assert d["funding_need"] == "partial_ok" and "partial" in d["funding_types"]
    both = make(
        api, "/interest-profiles", name="b", funding_need="full_only", funding_types=["partial"]
    )
    assert both["funding_types"] == ["partial"] and both["funding_need"] == "full_only"
    empty = make(api, "/interest-profiles", name="e", funding_types=[])
    assert empty["funding_types"] == []


@pytest.mark.parametrize(
    "bad",
    [["gold"], "full", [1], [None]],
)
def test_interest_profile_funding_types_validation(api, bad):
    assert (
        api.post("/interest-profiles", json={"name": "x", "funding_types": bad}).status_code == 422
    )


def test_interest_profile_funding_types_max_20(api):
    assert (
        api.post(
            "/interest-profiles", json={"name": "x", "funding_types": ["full"] * 21}
        ).status_code
        == 422
    )


def test_migration_0006_preserves_and_derives_funding(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    mod = next(m for m in load_migrations() if m.VERSION == 6)
    assert mod.VERSION == 6 <= migrations.latest_version()
    mod.downgrade(con)
    cols = [r[1] for r in con.execute("PRAGMA table_info(interest_profiles)")]
    assert "funding_types" not in cols
    for need in ("full_only", "partial_ok", "self_funded_ok"):
        con.execute(
            "INSERT INTO interest_profiles (name, funding_need) VALUES (?, ?)", (need, need)
        )
    con.commit()
    con.execute("BEGIN")
    mod.upgrade(con)
    con.commit()
    rows = dict(con.execute("SELECT name, funding_types FROM interest_profiles"))
    assert rows["full_only"] == '["full"]'
    assert rows["partial_ok"] == '["full","partial","tuition_only","stipend"]'
    assert '"self_funded"' in rows["self_funded_ok"]
    assert dict(con.execute("SELECT name, funding_need FROM interest_profiles")) == {
        n: n for n in ("full_only", "partial_ok", "self_funded_ok")
    }
    con.close()
