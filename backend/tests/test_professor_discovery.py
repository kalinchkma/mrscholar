"""Automatic professor discovery within a request budget. No network."""

import asyncio
import json
from pathlib import Path

import httpx
from helpers import make, uni
from sqlmodel import Session, select

from mrscholar_backend.models import DiscoveryRun, Professor
from mrscholar_backend.research import trends as tr
from mrscholar_backend.research.professor_discovery import run_professor_discovery

FIX = Path(__file__).parent / "fixtures" / "openalex"
ROR1 = "https://ror.org/05a28rw58"
ROR2 = "https://ror.org/00f54p054"


def handler(seen):
    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        name = req.url.path.strip("/")
        return httpx.Response(200, json=json.loads((FIX / f"{name}.json").read_text("utf-8")))

    return h


def go(api, seen, max_requests=None, **kw):
    c = tr.make_client(
        max_requests=max_requests,
        transport=httpx.MockTransport(handler(seen)),
        min_interval=0,
        sleep=lambda _s: None,
    )
    out = asyncio.run(run_professor_discovery(api.app.state.engine, client=c, **kw))
    c.close()
    return out


def setup(api, *, second_uni=False):
    uni(api, "ETH", ror_id=ROR1)
    if second_uni:
        uni(api, "Other", ror_id=ROR2)
    uni(api, "No ROR")  # skipped
    make(api, "/interest-profiles", name="p", fields=["machine learning"])


def test_discovers_professors_and_records_run(api):
    setup(api)
    seen: list = []
    r = go(api, seen)
    assert r.kind == "professors" and r.status == "ok" and r.added == 2 and r.finished_at
    assert len(seen) == 3  # topics, authors, works: one pair
    assert api.get("/professors").json()["total"] == 2
    with Session(api.app.state.engine) as s:
        assert s.exec(select(DiscoveryRun)).one().target == "1 universities x 1 fields"


def test_rerun_never_overwrites_user_edits(api):
    setup(api)
    go(api, [])
    pid = api.get("/professors").json()["items"][0]["id"]
    api.patch(f"/professors/{pid}", json={"email": "me@lab.example.org", "position": "Prof"})
    with Session(api.app.state.engine) as s:
        before = s.get(Professor, pid).name
    r = go(api, [])
    assert r.added == 0
    got = api.get(f"/professors/{pid}").json()
    assert got["email"] == "me@lab.example.org" and got["position"] == "Prof"
    assert got["name"] == before and api.get("/professors").json()["total"] == 2


def test_request_budget_is_a_hard_cap(api):
    setup(api, second_uni=True)
    seen: list = []
    r = go(api, seen, max_requests=4)
    assert len(seen) <= 4
    assert r.status == "partial" and "budget" in (r.error or "")
    seen2: list = []
    r = go(api, seen2, max_requests=0)
    assert seen2 == [] and r.status == "partial" and r.added == 0


def test_nothing_to_do_without_fields_or_universities(api):
    seen: list = []
    r = go(api, seen)
    assert r.status == "ok" and seen == [] and r.found == 0


def test_upstream_failure_is_recorded_without_internals(api):
    setup(api)
    c = tr.make_client(
        max_requests=10,
        transport=httpx.MockTransport(lambda req: httpx.Response(400, text="secret internals")),
        min_interval=0,
        sleep=lambda _s: None,
    )
    r = asyncio.run(run_professor_discovery(api.app.state.engine, client=c))
    assert r.status == "error" and "secret" not in (r.error or "")


def test_disabled_university_is_skipped(api):
    u = uni(api, "ETH", ror_id=ROR1)
    api.patch(f"/universities/{u['id']}", json={"enabled": False})
    make(api, "/interest-profiles", name="p", fields=["x"])
    seen: list = []
    go(api, seen)
    assert seen == []
