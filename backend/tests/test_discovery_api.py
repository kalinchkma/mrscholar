"""Discovery API. The router is not registered in the app yet, so tests mount it themselves."""

import time

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from mrscholar_backend.api.discovery import router
from mrscholar_backend.app import create_app
from mrscholar_backend.collect.fetcher import Fetcher
from mrscholar_backend.config import Settings
from mrscholar_backend.models import University

TOKEN = "test-token-123"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    if not any(getattr(r, "path", "").startswith("/discovery") for r in app.routes):
        app.include_router(router)

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        if req.url.path == "/funding":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><title>Funding</title><body><h1>Scholarship funding</h1>"
                "<p>Stipend $20,000. Deadline: 1 March 2027</p>"
                "<a href='/a'>Apply</a></body></html>",
            )
        return httpx.Response(404)

    app.state.discovery_fetcher_factory = lambda: Fetcher(
        transport=httpx.MockTransport(handler),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        sleep=lambda _s: None,
    )
    with TestClient(app, headers=H) as c:
        yield c


def test_requires_auth(client):
    assert client.post(
        "/discovery/universities/run", headers={"Authorization": "Bearer no"}
    ).status_code in (401, 403)
    assert client.get("/discovery/runs", headers={"Authorization": "Bearer no"}).status_code in (
        401,
        403,
    )


def test_run_and_list(client):
    with Session(client.app.state.engine) as s:
        u = University(name="U", website="https://u.example.edu")
        s.add(u)
        s.commit()
        uid = u.id
    r = client.post(f"/discovery/universities/run?university_id={uid}")
    assert r.status_code == 202 and r.json()["university_ids"] == [uid] and r.json()["job_id"]
    for _ in range(50):
        runs = client.get("/discovery/runs?kind=university_pages").json()
        if runs["total"] and runs["items"][0]["status"] != "running":
            break
        time.sleep(0.1)
    item = runs["items"][0]
    assert (item["status"], item["added"], item["target"]) == ("ok", 1, f"university:{uid}")
    assert client.get("/discovery/runs?kind=other").json()["total"] == 0


def test_bad_input(client):
    assert client.post("/discovery/universities/run?university_id=999").status_code == 404
    assert client.post("/discovery/universities/run?university_id=abc").status_code == 422
    assert client.post("/discovery/universities/run?university_id=0").status_code == 422
    assert client.get("/discovery/runs?limit=9999").status_code == 422
    assert client.get("/discovery/runs?kind=" + "x" * 60).status_code == 422
    assert client.post("/discovery/universities/run").json() == {"university_ids": []}


def test_discovery_settings_validation(client):
    ok = [("discovery_scope", v) for v in ("all", "targets", "off")] + [
        ("discovery_batch_size", v) for v in ("1", "15", "50")
    ]
    for key, v in ok:
        assert client.put(f"/settings/{key}", json={"value": v}).status_code == 200
    bad = [("discovery_scope", v) for v in ("ALL", "", "none", "all\x00", " all", '"all"')] + [
        ("discovery_batch_size", v)
        for v in ("0", "-1", "51", "1000", "abc", "", "1.5", "+5", " 5", "٥", "5\n", "99999999")
    ]
    for key, v in bad:
        r = client.put(f"/settings/{key}", json={"value": v})
        assert r.status_code == 422, (key, v)
    assert client.get("/settings/discovery_batch_size").json()["value"] == "50"
    assert client.put("/settings/discovery_batch_size", json={"value": 5}).status_code == 422


def test_status_exposes_discovery_progress(client):
    d = client.get("/automation/status").json()["discovery"]
    assert d["scope"] == "all" and d["batch_size"] == 15
    assert set(d) == {
        "scope",
        "batch_size",
        "universities_total",
        "universities_checked",
        "pages_found",
    }
