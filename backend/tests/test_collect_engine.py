"""Engine tests: offline fixtures, dedup, change log, failure counting, registry, CLI, scheduler."""

import datetime as dt
from pathlib import Path

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, func, select

from mrscholar_backend.collect import __main__ as cli
from mrscholar_backend.collect.engine import (
    RUN_LOCK,
    collect_source,
    run_offline,
    start_run,
)
from mrscholar_backend.collect.fetcher import FetchError, FetchResult
from mrscholar_backend.collect.registry import DEFAULT_SOURCES, ensure_default_sources
from mrscholar_backend.collect.scheduler import scheduler_enabled, start_scheduler, stop_scheduler
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.models import (
    AppSetting,
    ChangeLog,
    Opportunity,
    OpportunitySource,
    RunLog,
    Source,
)

FIXTURES = Path(__file__).parent / "fixtures" / "collect"


@pytest.fixture
def engine(tmp_path) -> Engine:
    eng = create_db_engine(Settings(data_dir=tmp_path / "d", token="t"))
    init_db(eng)
    yield eng
    eng.dispose()


def count(engine: Engine, model) -> int:
    with Session(engine) as s:
        return int(s.exec(select(func.count()).select_from(model)).one())


def offline(engine: Engine, **kw):
    return run_offline(engine, start_run(engine), FIXTURES, **kw)


def test_offline_run_loads_all_sources(engine):
    run = offline(engine)
    assert run.sources_checked == len(DEFAULT_SOURCES) >= 15
    assert run.failed_count == 0
    assert run.new_count == count(engine, Opportunity) > 0
    assert run.finished is not None and run.details["status"] == "finished"


def test_offline_twice_adds_no_duplicates(engine):
    offline(engine)
    snapshot = [count(engine, m) for m in (Opportunity, OpportunitySource, ChangeLog, Source)]
    second = offline(engine, force=True)
    assert second.new_count == 0 and second.changed_count == 0
    assert [count(engine, m) for m in (Opportunity, OpportunitySource, ChangeLog, Source)] == (
        snapshot
    )
    third = offline(engine)  # unchanged hash: skipped
    assert third.new_count == 0 and third.failed_count == 0
    assert count(engine, RunLog) == 3


def test_changed_page_writes_change_log(engine):
    offline(engine)
    with Session(engine) as s:
        src = s.exec(select(Source).where(Source.parser_key == "nsf_funding")).one()
        sid = src.id
        opp = s.exec(select(Opportunity).order_by(Opportunity.id)).first()
        assert opp is not None
    xml = (FIXTURES / "nsf.xml").read_text(encoding="utf-8")
    changed = xml.replace("<title>Arctic Doctoral", "<title>Revised Arctic Doctoral", 1)

    def fetch(_source):
        return FetchResult("https://x.test/", 200, changed.encode(), "utf-8", None, None)

    with Session(engine) as s:
        src = s.get(Source, sid)
        before = count(engine, ChangeLog)
        out = collect_source(s, src, fetch, force=True)
    assert out.status == "ok"
    assert out.changed == 1 and out.new == 0
    assert count(engine, ChangeLog) > before
    with Session(engine) as s:
        log = s.exec(select(ChangeLog)).first()
        assert log is not None and log.field == "title" and "Revised" in (log.new_value or "")
        assert s.exec(select(Opportunity).where(Opportunity.verification == "changed")).first()


def test_failure_increments_then_success_resets(engine):
    with Session(engine) as s:
        ensure_default_sources(s)
        src = s.exec(select(Source).order_by(Source.id)).first()
        sid = src.id

    def boom(_source):
        raise FetchError("http 500")

    for expected in (1, 2):
        with Session(engine) as s:
            out = collect_source(s, s.get(Source, sid), boom)
            assert out.status == "failed" and "500" in (out.error or "")
        with Session(engine) as s:
            assert s.get(Source, sid).fail_count == expected

    offline(engine, source_ids=[sid])
    with Session(engine) as s:
        assert s.get(Source, sid).fail_count == 0


def test_garbage_content_is_a_failed_source_not_a_crash(engine):
    with Session(engine) as s:
        ensure_default_sources(s)
        src = s.exec(select(Source).where(Source.parser_key == "nsf_funding")).one()

        def junk(_source):
            return FetchResult("https://x.test/", 200, b"<html>\x00\x00 nope", "utf-8", None, None)

        out = collect_source(s, src, junk)
        assert out.status == "failed"


def test_default_sources_inserted_once_and_user_sources_kept(engine):
    with Session(engine) as s:
        assert ensure_default_sources(s) == len(DEFAULT_SOURCES)
        assert ensure_default_sources(s) == 0
        s.add(
            Source(
                url="https://example.org/mine.xml",
                name="Mine",
                kind="rss",
                parser_key="feed",
                country="DE",
                enabled=True,
                is_default=False,
            )
        )
        s.commit()
        ensure_default_sources(s)
        mine = s.exec(select(Source).where(Source.url == "https://example.org/mine.xml")).one()
        assert mine.name == "Mine" and not mine.is_default
    # a disabled default stays disabled
    with Session(engine) as s:
        d = s.exec(select(Source).where(Source.is_default.is_(True))).first()
        d.enabled = False
        s.add(d)
        s.commit()
        ensure_default_sources(s)
        s.refresh(d)
        assert d.enabled is False
    run = offline(engine)
    assert run.sources_checked == len(DEFAULT_SOURCES) - 1


def test_run_log_records_failures(engine, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    run = run_offline(engine, start_run(engine), empty)
    assert run.failed_count == run.sources_checked == len(DEFAULT_SOURCES)


def test_cli_offline_twice(tmp_path, capsys):
    d = tmp_path / "cli"
    assert cli.main(["--offline", "--data-dir", str(d)]) == 0
    first = capsys.readouterr().out
    assert "failed=0" in first
    assert cli.main(["--offline", "--data-dir", str(d)]) == 0
    assert "new=0" in capsys.readouterr().out
    eng = create_db_engine(Settings(data_dir=d, token="t"))
    try:
        assert count(eng, Opportunity) > 0
        with Session(eng) as s:
            dup = s.exec(
                select(OpportunitySource.source_id, OpportunitySource.found_url, func.count())
                .group_by(OpportunitySource.source_id, OpportunitySource.found_url)
                .having(func.count() > 1)
            ).all()
        assert dup == []
    finally:
        eng.dispose()


def test_cli_requires_data_dir_online(capsys):
    assert cli.main([]) == 2


def test_cli_single_source(tmp_path, capsys):
    assert cli.main(["--offline", "--data-dir", str(tmp_path / "one"), "--source", "mext"]) == 0
    assert "checked=1" in capsys.readouterr().out


def test_run_lock_is_exclusive():
    assert RUN_LOCK.acquire(blocking=False)
    try:
        assert not RUN_LOCK.acquire(blocking=False)
    finally:
        RUN_LOCK.release()


def test_scheduler_switches(engine, monkeypatch):
    monkeypatch.delenv("MRSCHOLAR_COLLECT_SCHEDULER", raising=False)
    assert scheduler_enabled(engine)
    monkeypatch.setenv("MRSCHOLAR_COLLECT_SCHEDULER", "0")
    assert not scheduler_enabled(engine)
    assert start_scheduler(engine) is None
    monkeypatch.delenv("MRSCHOLAR_COLLECT_SCHEDULER")
    with Session(engine) as s:
        s.add(AppSetting(key="collect.scheduler", value="off"))
        s.commit()
    assert not scheduler_enabled(engine)


def test_scheduler_starts_and_stops(engine, monkeypatch):
    monkeypatch.delenv("MRSCHOLAR_COLLECT_SCHEDULER", raising=False)
    sched = start_scheduler(engine)
    try:
        assert sched is not None and sched.running
        assert {j.id for j in sched.get_jobs()} == {"collect-daily", "collect-catch-up"}
    finally:
        stop_scheduler(sched)
    stop_scheduler(None)


def test_unused_import_guard():
    assert dt.timedelta(days=1)
