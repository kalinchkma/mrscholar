"""Batch-6 wiring: routes behind the token, scheduler jobs, startup hooks, source selection."""

import datetime as dt
import os

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from mrscholar_backend.app import create_app
from mrscholar_backend.collect import scheduler as sched
from mrscholar_backend.collect.engine import _select_sources
from mrscholar_backend.collect.feeds import ensure_feed_sources
from mrscholar_backend.config import Settings
from mrscholar_backend.models import DiscoveryRun, Source, utcnow

TOKEN = "test-token-123"

ROUTES = [
    ("GET", "/discovery/runs"),
    ("POST", "/discovery/universities/run"),
    ("GET", "/trends"),
    ("POST", "/trends/refresh"),
]


@pytest.mark.parametrize(("method", "path"), ROUTES)
def test_new_routes_require_token(anon, method, path):
    assert anon.request(method, path).status_code == 401
    r = anon.request(method, path, headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401


def test_new_routes_registered(api):
    assert api.get("/discovery/runs").status_code == 200
    assert api.get("/trends").status_code == 200


def test_grants_key_removed_from_environ_at_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("MRSCHOLAR_GRANTS_API_KEY", "super-secret-grants-key-123")
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    with TestClient(app):
        assert "MRSCHOLAR_GRANTS_API_KEY" not in os.environ


def test_startup_sweeps_incoming_once(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr("mrscholar_backend.app.sweep_incoming", lambda d: calls.append(d))
    settings = Settings(data_dir=tmp_path / "d", token=TOKEN)
    with TestClient(create_app(settings)):
        assert calls == [settings.data_dir]


def test_sweep_failure_does_not_block_startup(tmp_path, monkeypatch):
    def boom(_d):
        raise OSError("disk")

    monkeypatch.setattr("mrscholar_backend.app.sweep_incoming", boom)
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        assert c.get("/health").status_code == 200


def test_scheduler_has_staggered_single_instance_jobs(tmp_path, monkeypatch):
    monkeypatch.delenv(sched.ENV_FLAG, raising=False)
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    s = sched.start_scheduler(app.state.engine, data_dir=tmp_path)
    try:
        assert s is not None
        jobs = {j.id: j for j in s.get_jobs()}
        assert set(sched.AUTOMATION_JOBS) <= set(jobs)
        starts = []
        for job_id in sched.AUTOMATION_JOBS:
            job = jobs[job_id]
            assert job.max_instances == 1
            assert job.coalesce is True
            starts.append(job.next_run_time)
        assert len(set(starts)) == len(starts)
        assert jobs["feeds-daily"].trigger.interval == dt.timedelta(days=1)
        assert jobs["professors-daily"].trigger.interval == dt.timedelta(days=1)
        assert jobs["universities-crawl"].trigger.interval == dt.timedelta(minutes=30)
        assert jobs["trends-weekly"].trigger.interval == dt.timedelta(days=7)
    finally:
        sched.stop_scheduler(s)
        app.state.engine.dispose()


def test_failing_job_is_logged_without_secret_and_does_not_raise(tmp_path, caplog):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))

    async def boom():
        raise RuntimeError("https://x.test/?api_key=SECRETVALUE")

    with caplog.at_level("ERROR", logger="mrscholar.collect"):
        sched._guarded("feeds-daily", app.state.engine, boom)
    assert "feeds-daily failed" in caplog.text
    assert "SECRETVALUE" not in caplog.text
    app.state.engine.dispose()


def test_job_skipped_when_it_ran_recently(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    with Session(app.state.engine) as session:
        session.add(DiscoveryRun(kind="feeds", started_at=utcnow(), status="ok"))
        session.commit()
    ran = []

    async def work():
        ran.append(1)

    sched._guarded("feeds-daily", app.state.engine, work)
    assert ran == []
    sched._guarded("trends-weekly", app.state.engine, work)
    assert ran == [1]
    app.state.engine.dispose()


def test_select_sources_excludes_feed_sources(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    with Session(app.state.engine) as session:
        ensure_feed_sources(session)
        session.add(Source(name="plain", url="https://plain.test/", kind="html", parser_key=None))
        session.add(Source(name="gen", url="https://gen.test/", kind="html", parser_key="generic"))
        session.commit()
        everything = session.exec(select(Source)).all()
        assert any((s.parser_key or "").startswith("feed_") for s in everything)
        rows = _select_sources(session, None, False, utcnow())
        assert not any((s.parser_key or "").startswith("feed_") for s in rows)
        assert {s.name for s in rows} >= {"plain", "gen"}
    app.state.engine.dispose()
