import importlib
import sqlite3

import pytest

from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.matching import match_opportunity


def _labels(result):
    return {r["label"]: r["ok"] for r in result["reasons"]}


def test_migration_0009_backfills_single_nationality(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    mig = importlib.import_module("mrscholar_backend.migrations.0009_profile_nationalities")
    con = sqlite3.connect(s.db_path)
    mig.downgrade(con)  # rollback
    cols = {r[1] for r in con.execute("PRAGMA table_info(profile)")}
    assert "nationalities" not in cols
    con.execute("INSERT OR IGNORE INTO profile (id) VALUES (1)")
    con.execute("UPDATE profile SET nationality='Egypt'")
    con.execute("UPDATE app_meta SET value='8' WHERE key='schema_version'")
    con.commit()
    con.close()
    init_db(engine)  # apply again
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    assert con.execute("SELECT nationalities FROM profile").fetchone()[0] == '["Egypt"]'
    con.close()


def test_migration_0009_fresh_db_defaults_empty(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    assert con.execute("SELECT nationalities FROM profile").fetchone()[0] == "[]"
    con.close()


def test_profile_round_trips_several_nationalities(api):
    r = api.put("/profile", json={"nationalities": [" Egypt ", "Germany", "Egypt"]})
    assert r.status_code == 200, r.text
    assert r.json()["nationalities"] == ["Egypt", "Germany"]
    assert r.json()["nationality"] == "Egypt"
    got = api.get("/profile").json()
    assert got["nationalities"] == ["Egypt", "Germany"] and got["nationality"] == "Egypt"


def test_legacy_nationality_and_precedence(api):
    r = api.put("/profile", json={"nationality": "Kenya"})
    assert r.json()["nationalities"] == ["Kenya"]
    r = api.put("/profile", json={"nationality": "Kenya", "nationalities": ["Chile", "Peru"]})
    assert r.json()["nationality"] == "Chile"
    r = api.put("/profile", json={})
    assert r.json()["nationalities"] == [] and r.json()["nationality"] is None


@pytest.mark.parametrize(
    "bad",
    [[f"C{i}" for i in range(11)], ["x" * 101], [1], [None], [""], ["a\u0000b"], "Egypt"],
)
def test_bad_nationalities_rejected(api, bad):
    assert api.put("/profile", json={"nationalities": bad}).status_code == 422


def test_eligible_if_any_nationality_matches():
    opp = {"eligibility": {"nationalities": ["Brazil"]}}
    ok = match_opportunity(opp, {"nationalities": ["Egypt", "Brazil"]}, {})
    assert _labels(ok)["Your nationality is eligible"] is True
    no = match_opportunity(opp, {"nationalities": ["Egypt", "Peru"]}, {})
    assert _labels(no)["Your nationality is not in the eligible list"] is False
    legacy = match_opportunity(opp, {"nationality": "Brazil"}, {})
    assert _labels(legacy)["Your nationality is eligible"] is True
