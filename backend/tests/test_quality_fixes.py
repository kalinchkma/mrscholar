"""Startup backfill off the request path, full-table match ranking, job_id in responses."""

import threading

import httpx
from conftest import TOKEN
from fastapi.testclient import TestClient
from helpers import make
from sqlmodel import Session, select
from test_collect_api import mock_factory, wait_idle
from test_opportunity_details import set_interest

from mrscholar_backend import app as app_mod
from mrscholar_backend.app import create_app
from mrscholar_backend.collect.fetcher import Fetcher
from mrscholar_backend.config import Settings
from mrscholar_backend.models import Opportunity, University

# ------------------------------------------------------------ startup backfill


def test_backfill_runs_off_the_request_path_and_once(tmp_path, monkeypatch):
    started, release, calls = threading.Event(), threading.Event(), []

    def slow(_engine):
        calls.append(threading.current_thread().name)
        started.set()
        release.wait(5)

    monkeypatch.setattr(app_mod, "_link_universities", slow)
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))  # returns while blocked
    assert started.wait(5) and not release.is_set()
    thread = app.state.link_thread
    assert thread is not None and thread.daemon and thread.name == "mrscholar-link-backfill"
    assert calls == ["mrscholar-link-backfill"]
    # a second start for the same engine while one is running does nothing
    assert app_mod.start_link_backfill(app.state.engine) is None
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        assert c.get("/health").json()["status"] == "ok"
    release.set()
    thread.join(5)
    assert calls == ["mrscholar-link-backfill"]
    # once finished, the engine may run it again
    t2 = app_mod.start_link_backfill(app.state.engine)
    assert t2 is not None
    t2.join(5)


def test_backfill_error_is_logged_not_raised(tmp_path, monkeypatch, caplog):
    def boom(*_a, **_k):
        raise RuntimeError("nope")

    monkeypatch.setattr(app_mod, "backfill_university_links", boom)
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    app.state.link_thread.join(5)
    assert "could not link opportunities" in caplog.text
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        assert c.get("/health").status_code == 200


def test_backfill_still_links(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    app.state.link_thread.join(5)
    with Session(app.state.engine) as s:
        u = University(name="Linky", website="https://linky.example.edu")
        s.add(u)
        s.flush()
        s.add(Opportunity(title="o", type="masters", official_url="https://cs.linky.example.edu/x"))
        s.commit()
    t = app_mod.start_link_backfill(app.state.engine)
    t.join(5)
    with Session(app.state.engine) as s:
        assert s.exec(select(Opportunity.university_id)).one() is not None


# ------------------------------------------------------------- match ranking


def test_sort_match_ranks_all_rows_not_just_newest(api):
    set_interest(api)
    best = make(
        api,
        "/opportunities",
        title="best",
        type="masters",
        country="DE",
        fields=["Computer Science"],
        funding_type="full",
    )
    with Session(api.app.state.engine) as s:
        s.add_all(
            [
                Opportunity(title=f"x{i}", type="phd", country="US", funding_type="self_funded")
                for i in range(2100)
            ]
        )
        s.commit()
    page = api.get("/opportunities", params={"sort": "match", "limit": 3}).json()
    assert page["total"] == 2101
    assert page["items"][0]["id"] == best["id"]
    # paging past the old cap still works and keeps newest-first among ties
    last = api.get("/opportunities", params={"sort": "match", "limit": 5, "offset": 2098}).json()
    assert len(last["items"]) == 3 and last["total"] == 2101


# ----------------------------------------------------------------- job_id


def job_ids(api):
    return {j["id"] for j in api.get("/jobs").json()}


def test_collect_run_returns_job_id(api):
    api.app.state.collect_fetcher_factory = mock_factory()
    r = api.post("/collect/run", json={"force": True})
    assert r.status_code == 202
    assert r.json()["job_id"] in job_ids(api)
    wait_idle()


def test_discovery_run_returns_job_id_only_when_started(api):
    api.app.state.discovery_fetcher_factory = lambda: Fetcher(
        transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        sleep=lambda _s: None,
    )
    assert api.post("/discovery/universities/run").json() == {"university_ids": []}
    with Session(api.app.state.engine) as s:
        s.add(University(name="U", website="https://u.example.edu"))
        s.commit()
    r = api.post("/discovery/universities/run?limit=1")
    assert r.status_code == 202 and r.json()["job_id"] in job_ids(api)


def test_bootstrap_returns_job_id(api, monkeypatch):
    from test_ui_contract import stub_jobs
    from test_ui_contract import wait_idle as wait_bootstrap

    stub_jobs(monkeypatch)
    r = api.post("/automation/bootstrap")
    assert r.status_code == 202
    assert r.json()["job_id"] in job_ids(api)
    wait_bootstrap(api)


def test_start_bootstrap_returns_its_job_id(api, monkeypatch):
    from test_ui_contract import stub_jobs
    from test_ui_contract import wait_idle as wait_bootstrap

    from mrscholar_backend.collect.automation import start_bootstrap

    stub_jobs(monkeypatch)
    started, skipped, job_id = start_bootstrap(
        api.app.state.engine, api.app.state.settings.data_dir
    )
    assert started and job_id in job_ids(api)
    wait_bootstrap(api)
    assert [j["kind"] for j in api.get("/jobs").json() if j["id"] == job_id] == ["bootstrap"]
