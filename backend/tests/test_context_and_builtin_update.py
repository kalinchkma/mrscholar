import pytest
from sqlmodel import Session, select

from mrscholar_backend.ai.context import build_context
from mrscholar_backend.collect.registry import BY_KEY, ensure_builtin_sources
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.models import Profile, Source


@pytest.fixture
def session(tmp_path):
    engine = create_db_engine(Settings(data_dir=tmp_path / "d", token="t"))
    init_db(engine)
    with Session(engine) as s:
        yield s
    engine.dispose()


def test_context_lists_all_nationalities(session):
    p = session.get(Profile, 1)
    p.nationality, p.nationalities = "Egypt", ["Egypt", "Germany"]
    session.add(p)
    session.commit()
    text = build_context(session)
    assert "Egypt" in text and "Germany" in text


def test_context_falls_back_to_single_nationality(session):
    p = session.get(Profile, 1)
    p.nationality, p.nationalities = "Kenya", []
    session.add(p)
    session.commit()
    assert "Kenya" in build_context(session)


def test_builtin_source_url_is_updated_and_user_state_kept(session):
    ensure_builtin_sources(session)
    gates = session.exec(select(Source).where(Source.parser_key == "gates_cambridge")).one()
    rhodes = session.exec(select(Source).where(Source.parser_key == "rhodes")).one()
    gates.url = "https://www.gatescambridge.org/"
    gates.enabled = False
    rhodes.enabled = False
    session.add(gates)
    session.add(rhodes)
    session.add(Source(name="Mine", url="https://example.org/x", kind="html", origin="manual"))
    session.commit()
    total = len(session.exec(select(Source)).all())

    ensure_builtin_sources(session)
    session.expire_all()

    gates = session.exec(select(Source).where(Source.parser_key == "gates_cambridge")).one()
    assert gates.url == BY_KEY["gates_cambridge"].url
    assert gates.enabled is False
    assert session.exec(select(Source).where(Source.parser_key == "rhodes")).one().enabled is False
    mine = session.exec(select(Source).where(Source.url == "https://example.org/x")).one()
    assert mine.is_default is False
    assert len(session.exec(select(Source)).all()) == total


def test_default_source_keys_unique():
    from mrscholar_backend.collect.registry import DEFAULT_SOURCES

    keys = [d.key for d in DEFAULT_SOURCES]
    assert len(keys) == len(set(keys))


def test_old_builtin_row_disabled_when_new_url_row_exists(session):
    ensure_builtin_sources(session)
    new = session.exec(select(Source).where(Source.parser_key == "gates_cambridge")).one()
    old = Source(
        name="Gates old",
        url="https://www.gatescambridge.org/",
        kind="html",
        parser_key="gates_cambridge",
        is_default=True,
        origin="builtin",
    )
    session.add(old)
    session.commit()
    total = len(session.exec(select(Source)).all())

    for _ in range(2):  # idempotent
        ensure_builtin_sources(session)
        session.expire_all()
        old_row = session.exec(select(Source).where(Source.url == old.url)).one()
        new_row = session.exec(select(Source).where(Source.url == new.url)).one()
        assert old_row.enabled is False
        assert new_row.enabled is True
        assert len(session.exec(select(Source)).all()) == total
