import sqlite3

import pytest

from mrscholar_backend import migrations
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine

CATEGORIES = [
    "official_body",
    "university_page",
    "job_board",
    "funding_api",
    "professor_lab",
    "paper_source",
    "other",
]


def _cols(con, table):
    return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}


def test_migration_0005_applies_to_existing_v4_database(tmp_path, monkeypatch):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    all_mods = list(migrations.MIGRATION_MODULES)
    monkeypatch.setattr(migrations, "MIGRATION_MODULES", all_mods[:3])
    assert migrations.migrate(engine) == 4
    con = sqlite3.connect(s.db_path)
    con.execute(
        "INSERT INTO universities (id, name, aliases, tiers, enabled, created_at) "
        "VALUES (1, 'U', '[]', '{}', 1, '2026-01-01')"
    )
    for url, uid, default, key in [
        ("https://a", None, 1, "fulbright"),
        ("https://b", None, 1, "edinburgh_funding"),
        ("https://c", 1, 0, None),
        ("https://d", None, 0, None),
    ]:
        con.execute(
            "INSERT INTO sources (url, kind, university_id, is_default, parser_key, created_at) "
            "VALUES (?, 'html', ?, ?, ?, '2026-01-01')",
            (url, uid, default, key),
        )
    con.commit()
    assert "category" not in _cols(con, "sources")
    con.close()
    monkeypatch.undo()
    assert migrations.migrate(engine) == migrations.latest_version() >= 5
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    assert {"category", "origin", "confidence", "etag", "last_modified"} <= _cols(con, "sources")
    rows = con.execute(
        "SELECT url, category, origin, confidence FROM sources ORDER BY id"
    ).fetchall()
    assert rows == [
        ("https://a", "official_body", "builtin", None),
        ("https://b", "university_page", "builtin", None),
        ("https://c", "university_page", "manual", None),
        ("https://d", "other", "manual", None),
    ]
    assert {"kind", "target", "started_at", "finished_at", "status", "found", "added", "error"} <= (
        _cols(con, "discovery_runs")
    )
    con.execute(
        "INSERT INTO trend_topics (field_id, topic_id, topic_name, year, works_count, "
        "computed_at) VALUES ('f', 't', 'T', 2025, 3, '2026-01-01')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO trend_topics (field_id, topic_id, topic_name, year, works_count, "
            "computed_at) VALUES ('f', 't', 'T2', 2025, 4, '2026-01-01')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE sources SET category = 'bogus'")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE sources SET confidence = 1.5")
    con.close()


def test_migration_0005_downgrade_then_upgrade(tmp_path):
    import importlib

    mod = importlib.import_module("mrscholar_backend.migrations.0005_discovery_contract")
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    migrations.migrate(engine)
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    con.execute("INSERT INTO sources (url, kind, created_at) VALUES ('https://x', 'rss', 'now')")
    mod.downgrade(con)
    assert "category" not in _cols(con, "sources")
    assert "discovery_runs" not in {
        r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    mod.upgrade(con)
    assert con.execute("SELECT url, category, origin FROM sources").fetchall() == [
        ("https://x", "other", "manual")
    ]
    con.close()


@pytest.fixture
def seeded(api):
    def add(url, **kw):
        r = api.post("/sources", json={"url": url, "kind": "html", **kw})
        assert r.status_code == 201, r.text
        return r.json()

    add("https://a.example/1", category="job_board")
    add("https://a.example/2", category="funding_api")
    add("https://a.example/3")
    return add


def test_create_defaults_and_read_fields(api, seeded):
    items = api.get("/sources").json()["items"]
    by_url = {i["url"]: i for i in items}
    assert by_url["https://a.example/3"]["category"] == "other"
    one = by_url["https://a.example/1"]
    assert one["origin"] == "manual"
    assert one["confidence"] is None and one["etag"] is None and one["last_modified"] is None


def test_filter_category_repeatable(api, seeded):
    r = api.get("/sources", params=[("category", "job_board"), ("category", "funding_api")])
    assert r.status_code == 200
    assert {i["url"] for i in r.json()["items"]} == {"https://a.example/1", "https://a.example/2"}
    assert r.json()["total"] == 2
    r = api.get("/sources", params={"category": "job_board"})
    assert [i["url"] for i in r.json()["items"]] == ["https://a.example/1"]


def test_filter_origin_and_builtin(api, seeded):
    from sqlmodel import Session

    from mrscholar_backend.collect.registry import ensure_default_sources
    from mrscholar_backend.models import Source

    with Session(api.app.state.engine) as session:
        ensure_default_sources(session)
        session.add(Source(url="https://auto.example", kind="html", origin="auto", confidence=0.7))
        session.commit()
    origins = {}
    for i in api.get("/sources", params={"limit": 100}).json()["items"]:
        origins.setdefault(i["origin"], []).append(i)
    assert len(origins["manual"]) == 3
    assert len(origins["builtin"]) >= 15 and all(i["is_default"] for i in origins["builtin"])
    assert [i["confidence"] for i in origins["auto"]] == [0.7]
    r = api.get(
        "/sources", params=[("origin", "auto"), ("origin", "manual"), ("category", "other")]
    )
    assert {i["origin"] for i in r.json()["items"]} == {"auto", "manual"}
    assert all(i["category"] == "other" for i in r.json()["items"])


@pytest.mark.parametrize(
    "params",
    [
        {"category": "nope"},
        {"origin": "nope"},
        {"category": "job_board' OR '1'='1"},
        {"origin": "builtin;DROP TABLE sources"},
        {"category": ""},
    ],
)
def test_filter_invalid_values_422(api, seeded, params):
    assert api.get("/sources", params=params).status_code == 422
    assert api.get("/sources").json()["total"] == 3


def test_create_rejects_invalid_category(api):
    r = api.post("/sources", json={"url": "https://z.example", "kind": "html", "category": "x"})
    assert r.status_code == 422


@pytest.mark.parametrize("category", CATEGORIES)
def test_every_category_accepted(api, category):
    r = api.post(
        "/sources",
        json={"url": f"https://{category}.example", "kind": "html", "category": category},
    )
    assert r.status_code == 201 and r.json()["category"] == category
