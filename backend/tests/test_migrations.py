import sqlite3
import types

import pytest

from mrscholar_backend import migrations, models
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db


def version(path) -> str:
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT value FROM app_meta WHERE key='schema_version'").fetchone()[0]
    finally:
        con.close()


def make_v1(path) -> None:
    """A database exactly as the pre-migration code created it."""
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE app_meta (key VARCHAR NOT NULL, value VARCHAR NOT NULL, PRIMARY KEY (key))"
    )
    con.execute("INSERT INTO app_meta VALUES ('schema_version', '1')")
    con.execute("INSERT INTO app_meta VALUES ('marker', 'keep-me')")
    con.commit()
    con.close()


def tables(path) -> set[str]:
    con = sqlite3.connect(path)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        con.close()


def test_fresh_db_migrates_to_latest(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    engine.dispose()
    assert version(s.db_path) == str(migrations.latest_version())
    t = tables(s.db_path)
    assert {"opportunities", "universities", "professors", "papers", "run_log"} <= t
    assert {"opportunities_fts", "professors_fts", "papers_fts"} <= t


def test_v1_database_upgrades_and_keeps_data(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    make_v1(s.db_path)
    engine = create_db_engine(s)
    init_db(engine)
    engine.dispose()
    assert version(s.db_path) == str(migrations.latest_version())
    assert "opportunities" in tables(s.db_path)
    con = sqlite3.connect(s.db_path)
    assert con.execute("SELECT value FROM app_meta WHERE key='marker'").fetchone() == ("keep-me",)
    con.close()


def test_running_twice_is_noop(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    con = sqlite3.connect(s.db_path)
    con.execute("INSERT INTO universities (name, created_at) VALUES ('Keep', CURRENT_TIMESTAMP)")
    con.commit()
    before = con.execute("SELECT type, name FROM sqlite_master ORDER BY 1, 2").fetchall()
    con.close()
    assert init_db(engine) is None
    init_db(engine)
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    assert con.execute("SELECT name FROM universities").fetchall() == [("Keep",)]
    assert con.execute("SELECT type, name FROM sqlite_master ORDER BY 1, 2").fetchall() == before
    assert con.execute("SELECT count(*) FROM profile").fetchone() == (1,)
    con.close()


def test_failed_migration_rolls_back_and_keeps_version(tmp_path, monkeypatch):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    good = migrations.load_migrations()
    current = max(m.VERSION for m in good)

    def boom(conn):
        conn.execute("CREATE TABLE half_done (id INTEGER)")
        raise RuntimeError("boom")

    bad = types.SimpleNamespace(VERSION=current + 1, upgrade=boom, __name__="bad")
    monkeypatch.setattr(migrations, "load_migrations", lambda: [*good, bad])
    monkeypatch.setattr(migrations, "latest_version", lambda: current + 1)
    with pytest.raises(RuntimeError, match="boom"):
        migrations.migrate(engine)
    engine.dispose()
    assert version(s.db_path) == str(current)
    assert "half_done" not in tables(s.db_path)


def test_newer_database_is_refused(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    con = sqlite3.connect(s.db_path)
    con.execute("UPDATE app_meta SET value='999' WHERE key='schema_version'")
    con.commit()
    con.close()
    with pytest.raises(RuntimeError, match="newer"):
        init_db(engine)
    engine.dispose()


def test_migrated_schema_matches_models(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    for table in models.SQLModel.metadata.sorted_tables:
        cols = {r[0] for r in con.execute("SELECT name FROM pragma_table_info(?)", (table.name,))}
        assert cols == {c.name for c in table.columns}, table.name
        idx = {r[0] for r in con.execute("SELECT name FROM pragma_index_list(?)", (table.name,))}
        for i in table.indexes:
            assert i.name in idx, (table.name, i.name)
    con.close()


def test_fts_triggers_keep_index_in_sync(tmp_path):
    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    init_db(engine)
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    con.execute("INSERT INTO papers (title, abstract) VALUES ('Quantum widgets', 'about gizmos')")

    def hits(term):
        return con.execute(
            "SELECT rowid FROM papers_fts WHERE papers_fts MATCH ?", (term,)
        ).fetchall()

    assert hits("gizmos") == [(1,)]
    con.execute("UPDATE papers SET abstract = 'about sprockets' WHERE id = 1")
    assert hits("gizmos") == []
    assert hits("sprockets") == [(1,)]
    con.execute("DELETE FROM papers WHERE id = 1")
    assert hits("sprockets") == []
    con.close()
