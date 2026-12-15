"""Background job registry, /jobs API and the endpoints that run as jobs."""

import asyncio
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import finish_job, uni
from sqlmodel import Session
from test_collect_api import mock_factory, wait_idle
from test_professors import ROR, oa_handler, use_openalex, use_pages
from test_trends import handler as trends_handler

from mrscholar_backend import jobs
from mrscholar_backend.api import trends as trends_api
from mrscholar_backend.app import create_app
from mrscholar_backend.collect import automation, scheduler
from mrscholar_backend.collect.engine import RUN_LOCK
from mrscholar_backend.collect.fetcher import Fetcher
from mrscholar_backend.config import Settings
from mrscholar_backend.models import University

# ------------------------------------------------------------------ registry


def done(job_id):
    snap = jobs.wait(job_id, 10)
    assert snap is not None
    return snap


def test_job_runs_and_reports_result_and_progress():
    def fn(h):
        h.progress(1, 4, "one")
        h.progress(2)
        return {"n": 2, "ids": [1, 2], "note": "x" * 1000, "nested": {"a": 1}}

    snap = jobs.start_job("k", "Label", fn, target="7")
    assert snap["status"] in ("queued", "running") and snap["target"] == "7"
    end = done(snap["id"])
    assert end["status"] == "done" and end["error"] is None and end["finished_at"]
    assert end["progress"] == {"done": 4, "total": 4, "message": "one"}  # done sets done=total
    assert end["result"]["n"] == 2 and end["result"]["ids"] == [1, 2]
    assert len(end["result"]["note"]) == jobs.MAX_RESULT_STR
    assert isinstance(end["result"]["nested"], str)  # nested structures are flattened to text


def test_async_job_function_runs_in_its_own_loop():
    async def fn(h):
        await asyncio.sleep(0)
        h.progress(message="async")
        return {"ok": True}

    end = done(jobs.start_job("a", "Async", fn)["id"])
    assert end["status"] == "done" and end["result"] == {"ok": True}
    assert end["progress"]["message"] == "async"


def test_dedupe_returns_the_running_job_and_runs_once():
    gate, runs = threading.Event(), []

    def fn(_h):
        runs.append(1)
        gate.wait(10)

    first = jobs.start_job("k", "A", fn, target="1")
    second = jobs.start_job("k", "A", fn, target="1")
    other_target = jobs.start_job("k", "A", lambda _h: None, target="2")
    other_kind = jobs.start_job("z", "A", lambda _h: None, target="1")
    assert second["id"] == first["id"]
    assert len({first["id"], other_target["id"], other_kind["id"]}) == 3
    gate.set()
    done(first["id"])
    assert runs == [1]
    # once finished a new start creates a new job
    assert jobs.start_job("k", "A", lambda _h: None, target="1")["id"] != first["id"]


def test_dedupe_false_starts_a_second_job():
    gate = threading.Event()
    a = jobs.start_job("k", "A", lambda _h: gate.wait(10))
    b = jobs.start_job("k", "A", lambda _h: gate.wait(10), dedupe=False)
    assert a["id"] != b["id"]
    gate.set()


def test_failure_is_recorded_without_traceback_or_secrets():
    def boom(_h):
        raise RuntimeError("https://x.example/?api_key=SECRET123 /Users/me/secret.txt")

    end = done(jobs.start_job("k", "A", boom)["id"])
    assert end["status"] == "failed" and end["result"] is None
    assert end["error"] == "unexpected error (RuntimeError)"
    assert "SECRET123" not in str(end) and "Traceback" not in str(end)


def test_job_error_message_is_redacted_and_truncated():
    def fn(_h):
        raise jobs.JobError("bad https://x.example/?token=abc123&b=1 " + "y" * 1000)

    end = done(jobs.start_job("k", "A", fn)["id"])
    assert end["status"] == "failed"
    assert "abc123" not in end["error"] and "token=***" in end["error"]
    assert len(end["error"]) <= jobs.MAX_ERROR


def test_retention_keeps_only_the_newest_finished_jobs_and_all_active():
    gate = threading.Event()
    running = jobs.start_job("long", "Long", lambda _h: gate.wait(10))
    first = None
    for i in range(jobs.MAX_FINISHED + 10):
        h = jobs.create_job("many", f"job {i}")
        first = first or h.id
        h.finish()
    all_jobs = jobs.list_jobs(limit=1000)
    finished = [j for j in all_jobs if j["status"] == "done"]
    assert len(finished) == jobs.MAX_FINISHED
    assert jobs.get_job(first) is None  # the oldest were dropped
    assert jobs.get_job(running["id"])["status"] in ("queued", "running")
    assert finished[0]["label"] == f"job {jobs.MAX_FINISHED + 9}"  # newest first
    gate.set()


def test_active_jobs_are_bounded():
    for _ in range(jobs.MAX_ACTIVE):
        jobs.create_job("x", "x")
    with pytest.raises(jobs.TooManyJobsError):
        jobs.create_job("x", "x")


def test_handle_is_idempotent_after_the_end():
    h = jobs.create_job("k", "A")
    h.finish({"a": 1})
    h.fail("late")
    h.progress(5, 5, "late")
    h.set_result({"b": 2})
    snap = jobs.get_job(h.id)
    assert snap["status"] == "done" and snap["result"] == {"a": 1} and snap["error"] is None
    assert snap["progress"]["message"] is None


def test_get_job_rejects_malformed_ids():
    for bad in (
        "",
        "x",
        "../etc/passwd",
        "A" * 32,
        "0" * 31,
        "0" * 33,
        "g" * 32,
        "0" * 32 + "\x00",
    ):
        assert jobs.get_job(bad) is None


# ------------------------------------------------------------------------ API


def test_jobs_require_auth(anon):
    assert anon.get("/jobs").status_code == 401
    assert anon.get("/jobs/" + "0" * 32).status_code == 401
    forged = {"Authorization": "Bearer nope"}
    assert anon.get("/jobs", headers=forged).status_code == 401
    assert anon.get("/jobs/" + "0" * 32, headers=forged).status_code == 401


def test_list_and_get_jobs(api):
    assert api.get("/jobs").json() == []
    gate = threading.Event()
    a = jobs.start_job("one", "First", lambda _h: gate.wait(10))
    b = jobs.create_job("two", "Second")
    b.progress(1, 3, "step")
    b.finish({"n": 1})
    listing = api.get("/jobs").json()
    assert [j["id"] for j in listing] == [b.id, a["id"]]  # newest first
    assert [j["id"] for j in api.get("/jobs?active=true").json()] == [a["id"]]
    assert [j["id"] for j in api.get("/jobs?active=false").json()] == [b.id]
    one = api.get(f"/jobs/{b.id}").json()
    assert one == {
        "id": b.id,
        "kind": "two",
        "label": "Second",
        "status": "done",
        "started_at": one["started_at"],
        "finished_at": one["finished_at"],
        "progress": {"done": 3, "total": 3, "message": "step"},
        "result": {"n": 1},
        "error": None,
        "target": None,
    }
    assert one["started_at"].endswith("Z")
    assert api.get("/jobs?active=maybe").status_code == 422
    gate.set()


@pytest.mark.parametrize(
    "job_id",
    [
        "0" * 32,
        "x",
        "A" * 32,
        "0" * 31,
        "0" * 33,
        "..%2f..%2fetc%2fpasswd",
        "%00",
        "g" * 32,
        "9" * 500,
    ],
)
def test_unknown_or_malformed_job_id_is_404(api, job_id):
    r = api.get(f"/jobs/{job_id}")
    assert r.status_code == 404, r.text
    assert "Traceback" not in r.text


# ----------------------------------------------------- converted endpoints


def test_trends_refresh_returns_202_at_once_and_dedupes(api):
    api.app.include_router(trends_api.router)
    gate = threading.Event()

    def slow(req):
        gate.wait(10)
        return trends_handler()(req)

    api.app.state.trends_client_options = {
        "transport": httpx.MockTransport(slow),
        "min_interval": 0,
        "sleep": lambda _s: None,
    }
    t0 = time.time()
    r = api.post("/trends/refresh", json={"field_ids": ["17"], "years": 2})
    assert r.status_code == 202 and time.time() - t0 < 2
    body = r.json()
    assert set(body) == {"job_id", "status"} and body["status"] in ("queued", "running")
    assert "trends" in automation.running_kinds()  # shares the scheduler's claim
    again = api.post("/trends/refresh", json={"field_ids": ["17"], "years": 2})
    assert again.status_code == 202 and again.json()["job_id"] == body["job_id"]
    assert [j["id"] for j in api.get("/jobs?active=true").json()] == [body["job_id"]]
    gate.set()
    assert done(body["job_id"])["status"] == "done"
    assert "trends" not in automation.running_kinds()


def test_trends_refresh_defers_to_a_running_scheduler_job(api):
    api.app.include_router(trends_api.router)
    handle = jobs.create_job("trends", "Scheduled: research trends")
    r = api.post("/trends/refresh", json={"field_ids": ["17"]})
    assert r.status_code == 202 and r.json()["job_id"] == handle.id
    handle.finish()


def test_trends_refresh_unreachable_service_fails_the_job(api):
    api.app.include_router(trends_api.router)
    api.app.state.trends_client_options = {
        "transport": httpx.MockTransport(lambda _r: httpx.Response(200, json={"results": []})),
        "min_interval": 0,
        "sleep": lambda _s: None,
    }
    job = finish_job(api, api.post("/trends/refresh", json={"field_ids": ["17"], "years": 2}))
    assert job["kind"] == "trends"
    assert job["status"] == "failed" and job["error"]
    assert job["result"]["status"] == "error"
    assert "trends" not in automation.running_kinds()


def test_professor_discover_runs_in_background_and_dedupes(api):
    u = uni(api, "ETH", ror_id=ROR)
    gate = threading.Event()

    def slow(req):
        gate.wait(10)
        return oa_handler()(req)

    use_openalex(api, slow)
    body = {"university_id": u["id"], "topics": ["machine learning"]}
    r = api.post("/professors/discover", json=body)
    assert r.status_code == 202 and set(r.json()) == {"job_id", "status"}
    again = api.post("/professors/discover", json=body)
    assert again.status_code == 202 and again.json()["job_id"] == r.json()["job_id"]
    assert api.get("/professors").json()["total"] == 0  # not finished yet
    gate.set()
    job = done(r.json()["job_id"])
    assert job["status"] == "done" and job["result"]["created"] == 2
    assert api.get("/professors").json()["total"] == 2


def test_professor_discover_releases_its_lock_after_failure(api):
    u = uni(api, "ETH", ror_id=ROR)
    use_openalex(api, oa_handler(topics=lambda _r: httpx.Response(403, json={})))
    body = {"university_id": u["id"], "topics": ["x"]}
    assert finish_job(api, api.post("/professors/discover", json=body))["status"] == "failed"
    assert finish_job(api, api.post("/professors/discover", json=body))["status"] == "failed"


def test_scan_signals_dedupes_per_professor(api):
    from helpers import make

    u = uni(api, "ETH", ror_id=ROR)
    p = make(
        api, "/professors", name="Jane", university_id=u["id"], lab_url="https://lab.example.org/"
    )
    q = make(
        api, "/professors", name="John", university_id=u["id"], lab_url="https://lab.example.org/"
    )
    gate = threading.Event()
    inner = {}

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        gate.wait(10)
        return httpx.Response(
            200,
            text="<html><body>We are looking for PhD students.</body></html>",
            headers={"content-type": "text/html"},
        )

    inner["f"] = lambda: Fetcher(
        transport=httpx.MockTransport(handler),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
    )
    api.app.state.collect_fetcher_factory = inner["f"]
    a = api.post(f"/professors/{p['id']}/scan-signals", json={})
    a2 = api.post(f"/professors/{p['id']}/scan-signals", json={})
    b = api.post(f"/professors/{q['id']}/scan-signals", json={})
    assert a.status_code == a2.status_code == b.status_code == 202
    assert a.json()["job_id"] == a2.json()["job_id"] != b.json()["job_id"]
    gate.set()
    assert done(a.json()["job_id"])["result"]["accepting_status"] == "accepting"
    assert done(b.json()["job_id"])["status"] == "done"


def test_scan_signals_validation_errors_stay_synchronous(api):
    use_pages(api, {"/": "x"})
    assert api.post("/professors/999/scan-signals", json={}).status_code == 404
    assert api.get("/jobs").json() == []


# ------------------------------------------- existing runs show up as jobs


def test_collect_run_is_registered_with_progress_and_result(api):
    api.app.state.collect_fetcher_factory = mock_factory()
    r = api.post("/collect/run", json={"force": True})
    assert r.status_code == 202 and set(r.json()) == {"run_id", "job_id"}
    wait_idle()
    (job,) = [j for j in api.get("/jobs").json() if j["kind"] == "collect"]
    snap = done(job["id"])
    assert snap["status"] == "done" and snap["result"]["run_id"] == r.json()["run_id"]
    assert snap["result"]["failed"] == snap["result"]["sources_checked"]
    assert RUN_LOCK.locked() is False


def test_collect_conflict_still_409_and_registers_no_second_job(api):
    assert RUN_LOCK.acquire(blocking=False)
    try:
        assert api.post("/collect/run").status_code == 409
    finally:
        RUN_LOCK.release()
    assert api.get("/jobs").json() == []


def test_collect_failure_marks_job_failed_and_releases_lock(api, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("secret /tmp/x")

    monkeypatch.setattr("mrscholar_backend.api.collect.run_online", boom)
    assert api.post("/collect/run").status_code == 202
    (job,) = api.get("/jobs").json()
    assert job["status"] == "failed" and "secret" not in job["error"]
    assert RUN_LOCK.locked() is False


def test_discovery_run_is_registered_with_progress(api):
    api.app.state.discovery_fetcher_factory = lambda: Fetcher(
        transport=httpx.MockTransport(lambda _r: httpx.Response(404)),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        sleep=lambda _s: None,
    )
    with Session(api.app.state.engine) as s:
        rows = [University(name=f"U{i}", website=f"https://u{i}.example.edu") for i in range(3)]
        s.add_all(rows)
        s.commit()
    r = api.post("/discovery/universities/run?limit=3")
    assert r.status_code == 202 and set(r.json()) == {"university_ids", "job_id"}
    (job,) = [j for j in api.get("/jobs").json() if j["kind"] == "discovery"]
    snap = done(job["id"])
    assert snap["status"] == "done"
    assert snap["progress"]["total"] == len(r.json()["university_ids"]) == 3
    assert snap["progress"]["done"] == 3 and snap["result"]["universities"] == 3


def test_bootstrap_is_one_job_with_progress_per_kind(api, monkeypatch):
    from test_ui_contract import stub_jobs

    stub_jobs(monkeypatch)

    async def boom(*_a):
        raise RuntimeError("x")

    monkeypatch.setattr(scheduler, "_job_universities", boom)
    assert api.post("/automation/bootstrap").status_code == 202
    (job,) = [j for j in api.get("/jobs").json() if j["kind"] == "bootstrap"]
    snap = done(job["id"])
    assert snap["status"] == "done"
    assert snap["progress"]["total"] == 4 and snap["progress"]["done"] == 4
    assert snap["result"]["failed"] == ["universities"]


def test_scheduled_run_appears_as_a_job(api):
    async def work():
        await asyncio.sleep(0)

    scheduler._guarded("trends-weekly", api.app.state.engine, work)
    (job,) = api.get("/jobs").json()
    assert job["kind"] == "trends" and job["label"] == "Scheduled: research trends"
    assert job["status"] == "done"

    async def bad():
        raise RuntimeError("https://x/?key=SECRET")

    scheduler._guarded("feeds-daily", api.app.state.engine, bad)
    failed = [j for j in api.get("/jobs").json() if j["kind"] == "feeds"]
    assert failed[0]["status"] == "failed" and "SECRET" not in failed[0]["error"]
    assert automation.running_kinds() == []


def test_app_still_serves_jobs_after_restart_with_empty_registry(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "d", token="t"))
    with TestClient(app, headers={"Authorization": "Bearer t"}) as c:
        assert c.get("/jobs").json() == []


def test_thread_start_failure_fails_the_job_and_raises(monkeypatch):
    def boom(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", boom)
    with pytest.raises(RuntimeError):
        jobs.start_job("k", "Label", lambda h: None)
    snaps = jobs.list_jobs()
    assert snaps and snaps[0]["status"] == "failed"
    assert snaps[0]["error"] == "could not start the job"


def test_professor_discover_releases_lock_when_job_cannot_start(api, monkeypatch):
    from mrscholar_backend.api import professors_discover

    u = uni(api, "ETH", ror_id=ROR)
    use_openalex(api, oa_handler())

    def boom(self):
        raise RuntimeError("can't start new thread")

    monkeypatch.setattr(threading.Thread, "start", boom)
    with pytest.raises(RuntimeError):
        api.post("/professors/discover", json={"university_id": u["id"], "topics": ["x"]})
    assert not professors_discover._DISCOVER_LOCK.locked()


def test_cancelled_discovery_fails_the_job_and_releases_the_lock(monkeypatch):
    from mrscholar_backend.api import discovery as discovery_api

    async def hang(*_a, **_k):
        await asyncio.sleep(60)

    monkeypatch.setattr(discovery_api, "run_university_discovery", hang)

    class App:
        class state:
            engine = None

    handle = jobs.create_job("discovery", "Discover", running=True)
    assert discovery_api._RUN_LOCK.acquire(blocking=False)

    async def main():
        task = asyncio.ensure_future(discovery_api._background(App, [1], handle))
        await asyncio.sleep(0.05)  # now waiting inside the try block
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())
    assert not discovery_api._RUN_LOCK.locked()
    snap = jobs.get_job(handle.id)
    assert snap["status"] == "failed" and snap["error"] == "discovery was cancelled"
