"""/collect routes: auth, background run (mock transport, no network), conflicts."""

import time

import httpx

from mrscholar_backend.collect.engine import RUN_LOCK
from mrscholar_backend.collect.fetcher import Fetcher


def mock_factory():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(503)

    return lambda: Fetcher(
        transport=httpx.MockTransport(handler),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        backoff=0,
        max_retries=0,
        sleep=lambda _s: None,
    )


def wait_idle():
    for _ in range(200):
        if not RUN_LOCK.locked():
            return
        time.sleep(0.05)


def test_collect_requires_auth(anon):
    assert anon.post("/collect/run").status_code == 401
    assert anon.get("/collect/status").status_code == 401
    forged = {"Authorization": "Bearer nope"}
    assert anon.post("/collect/run", headers=forged).status_code == 401
    assert anon.get("/collect/status", headers=forged).status_code == 401


def test_status_shape_when_idle(api):
    r = api.get("/collect/status")
    assert r.status_code == 200
    body = r.json()
    assert body["running"] is False and body["last_run"] is None
    assert body["failing_sources"] == []


def test_run_starts_in_background_and_reports(api):
    api.app.state.collect_fetcher_factory = mock_factory()
    r = api.post("/collect/run", json={"force": True})
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    assert isinstance(run_id, int)
    wait_idle()
    st = api.get("/collect/status").json()
    assert st["last_run"]["id"] == run_id
    assert st["last_run"]["finished"] is not None
    assert st["last_run"]["failed_count"] == st["last_run"]["sources_checked"] > 0
    assert len(st["failing_sources"]) > 0


def test_unknown_source_and_bad_body(api):
    assert api.post("/collect/run", json={"source_id": 99999}).status_code == 404
    assert api.post("/collect/run", json={"source_id": 0}).status_code == 422
    assert api.post("/collect/run", json={"source_id": "x"}).status_code == 422
    assert api.post("/collect/run", json={"evil": 1}).status_code == 422


def test_second_run_conflicts(api):
    assert RUN_LOCK.acquire(blocking=False)
    try:
        assert api.get("/collect/status").json()["running"] is True
        assert api.post("/collect/run").status_code == 409
    finally:
        RUN_LOCK.release()
