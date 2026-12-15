"""Research trends: OpenAlex group_by parsing, growth, budget, cache endpoint. No network."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from helpers import finish_job
from sqlmodel import Session, select

from mrscholar_backend.api import trends as trends_api
from mrscholar_backend.models import DiscoveryRun, TrendTopic
from mrscholar_backend.professors.openalex import OpenAlexError
from mrscholar_backend.research import trends as tr

FIX = Path(__file__).parent / "fixtures" / "trends"
BY_YEAR = {y: json.loads((FIX / f"group_by_{y}.json").read_text("utf-8")) for y in (2023, 2024)}


def handler(seen=None, *, bad=False):
    def h(req: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(req)
        assert req.url.path == "/works"
        assert req.url.params["group_by"] == "primary_topic.id"
        filt = req.url.params["filter"]
        assert filt.startswith("primary_topic.field.id:17,publication_year:")
        if bad:
            return httpx.Response(200, json={"results": []})
        year = int(filt.rsplit(":", 1)[1])
        return httpx.Response(200, json=BY_YEAR.get(year, BY_YEAR[2024]))

    return h


def client(h, max_requests=None):
    return tr.make_client(
        max_requests=max_requests,
        transport=httpx.MockTransport(h),
        min_interval=0,
        sleep=lambda _s: None,
    )


def run(api, h, years=(2023, 2024), max_requests=None, fields=("17",)):
    c = client(h, max_requests)
    out = asyncio.run(tr.compute_trends(api.app.state.engine, fields, years, client=c))
    c.close()
    return out


def rows(api):
    with Session(api.app.state.engine) as s:
        return s.exec(select(TrendTopic)).all()


def test_compute_stores_counts_and_growth(api):
    seen: list = []
    r = run(api, handler(seen))
    assert r.kind == "trends" and r.status == "ok" and r.found == 12 and r.added == 12
    assert len(seen) == 2
    got = {(t.topic_id, t.year): t for t in rows(api)}
    top = got[("T10036", 2024)]
    assert top.works_count == 25994 and top.field_id == "17"
    assert top.growth == pytest.approx((25994 - 20747) / 20747)
    assert got[("T10036", 2023)].growth is None  # no earlier year fetched
    # re-run updates in place (unique field/topic/year), adds nothing
    again = run(api, handler())
    assert again.added == 0 and len(rows(api)) == 12


def test_growth_uses_max_of_last_year_and_one(api):
    h23 = {"group_by": [{"key": "https://openalex.org/T1", "key_display_name": "A", "count": 0}]}
    h24 = {"group_by": [{"key": "https://openalex.org/T1", "key_display_name": "A", "count": 7}]}

    def h(req):
        year = int(req.url.params["filter"].rsplit(":", 1)[1])
        return httpx.Response(200, json=h23 if year == 2023 else h24)

    run(api, h)
    t = next(t for t in rows(api) if t.year == 2024)
    assert t.growth == 7.0


def test_budget_cap_is_enforced(api):
    seen: list = []
    r = run(api, handler(seen), max_requests=1)
    assert len(seen) == 1
    assert r.status == "partial" and "budget" in (r.error or "")
    assert rows(api) == []  # the field was not finished, nothing half-stored


def test_default_budget_is_small_keyless():
    c = client(handler())
    assert c.max_requests == (tr.DEFAULT_BUDGET_KEYED if c.has_key else tr.DEFAULT_BUDGET_KEYLESS)


def test_bad_document_is_recorded_as_error(api):
    r = run(api, handler(bad=True))
    assert r.status == "error" and r.error and "Traceback" not in r.error
    with Session(api.app.state.engine) as s:
        assert s.exec(select(DiscoveryRun)).one().status == "error"


def test_parse_groups_skips_malformed():
    data = {
        "group_by": [
            {"key": "https://openalex.org/T5", "key_display_name": "Ok\x00 x", "count": 3},
            {"key": "https://openalex.org/not-an-id", "key_display_name": "Bad", "count": 3},
            {"key": "https://openalex.org/T7", "key_display_name": "Neg", "count": -1},
            {"key": "https://openalex.org/T8", "key_display_name": "Bool", "count": True},
            "junk",
        ]
    }
    assert tr.parse_groups(data) == [("T5", "Ok x", 3)]
    with pytest.raises(OpenAlexError):
        tr.parse_groups({})


def test_invalid_input_rejected(api):
    with pytest.raises(ValueError):
        run(api, handler(), fields=("17; DROP",))
    with pytest.raises(ValueError):
        run(api, handler(), years=())


@pytest.fixture
def web(api):
    api.app.include_router(trends_api.router)
    return api


def seed(api):
    with Session(api.app.state.engine) as s:
        for tid, name, y, c, g in (
            ("T1", "Slow", 2024, 100, 0.1),
            ("T2", "Fast", 2024, 50, 2.0),
            ("T2", "Fast", 2023, 20, None),
            ("T3", "Old growth", 2023, 9, 5.0),
        ):
            s.add(
                TrendTopic(
                    field_id="17", topic_id=tid, topic_name=name, year=y, works_count=c, growth=g
                )
            )
        s.add(
            TrendTopic(
                field_id="27",
                topic_id="T9",
                topic_name="Other",
                year=2024,
                works_count=1,
                growth=0.5,
            )
        )
        s.commit()


def test_get_trends_top_growing_from_cache(web):
    seed(web)
    items = web.get("/trends?field_id=17&limit=5").json()
    assert [i["topic_name"] for i in items] == ["Fast", "Slow"]  # newest year only
    assert [i["topic_id"] for i in web.get("/trends?limit=2").json()] == ["T2", "T9"]
    assert len(web.get("/trends?field_id=17&limit=1").json()) == 1
    assert web.get("/trends?field_id=99").json() == []


@pytest.mark.parametrize(
    "q", ["field_id=abc", "field_id=1;2", "limit=0", "limit=101", "field_id=%00"]
)
def test_get_trends_validates_query(web, q):
    assert web.get(f"/trends?{q}").status_code == 422


def test_trends_need_auth(web, anon):
    anon.app.include_router(trends_api.router)
    assert anon.get("/trends").status_code == 401
    assert anon.post("/trends/refresh", json={}).status_code == 401


def test_refresh_endpoint_runs_budgeted(web):
    seen: list = []
    web.app.state.trends_client_options = {
        "transport": httpx.MockTransport(handler(seen)),
        "min_interval": 0,
        "sleep": lambda _s: None,
    }
    r = web.post("/trends/refresh", json={"field_ids": ["17"], "years": 2, "max_requests": 1})
    job = finish_job(web, r)
    assert job["status"] == "done" and job["kind"] == "trends", job
    assert job["result"]["status"] == "partial" and len(seen) == 1
    r = web.post("/trends/refresh", json={"field_ids": ["17"], "years": 2})
    job = finish_job(web, r)
    assert job["result"]["status"] == "ok" and job["result"]["added"] > 0
    assert web.get("/trends?field_id=17").json()[0]["growth"] is not None


def test_refresh_validates_and_needs_fields(web):
    assert web.post("/trends/refresh", json={"field_ids": ["x"]}).status_code == 422
    assert web.post("/trends/refresh", json={"years": 99}).status_code == 422
    assert web.post("/trends/refresh", json={"extra": 1}).status_code == 422
    assert web.post("/trends/refresh", json={}).status_code == 422  # no fields anywhere


def test_vocab_field_ids_match_profile_names_without_network():
    ids, rest = tr.vocab_field_ids(
        ["Computer Science and Engineering", "computer science", "Cyber Security", " "]
    )
    assert ids == ["17"] and rest == ["Cyber Security", " "]


def test_resolve_profile_fields_uses_vocab_before_the_network():
    calls: list = []

    def h(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.params["search"])
        return httpx.Response(200, json={"results": [{"id": "https://openalex.org/fields/27"}]})

    c = client(h)
    try:
        out = tr.resolve_profile_fields(
            c, ["Computer Science and Engineering", "Quantum basket weaving"]
        )
    finally:
        c.close()
    assert out == ["17", "27"] and calls == ["Quantum basket weaving"]


def test_last_full_year_is_the_previous_calendar_year():
    from datetime import datetime

    assert tr.last_full_year(datetime(2026, 12, 15)) == 2025


def test_scheduled_trends_job_skips_the_incomplete_current_year(api, monkeypatch):
    """The weekly job compared a full year with the part-filled current one (all growth < 0)."""
    from mrscholar_backend.collect import scheduler
    from mrscholar_backend.models import InterestProfile

    with Session(api.app.state.engine) as s:
        s.add(InterestProfile(name="p", fields=["Computer Science and Engineering"]))
        s.commit()
    years: list[int] = []

    def h(req: httpx.Request) -> httpx.Response:
        years.append(int(req.url.params["filter"].rsplit(":", 1)[1]))
        return httpx.Response(200, json=BY_YEAR[2024])

    monkeypatch.setattr(
        scheduler,
        "_openalex_client",
        lambda _e, _d: tr.make_client(
            max_requests=None,
            transport=httpx.MockTransport(h),
            min_interval=0,
            sleep=lambda _s: None,
        ),
    )
    asyncio.run(scheduler._job_trends(api.app.state.engine, Path(".")))
    this_year = tr.last_full_year() + 1
    assert years and this_year not in years
    assert sorted(set(years)) == [this_year - 2, this_year - 1]


def test_first_trends_run_is_scheduled_soon_until_one_exists(api):
    from mrscholar_backend.collect import scheduler

    class Rec:
        def __init__(self):
            self.starts = {}

        def add_job(self, _f, _t, **kw):
            self.starts[kw["id"]] = kw["start_date"]

    def delay(rec):
        import datetime as dt

        return (rec.starts["trends-weekly"] - dt.datetime.now(dt.UTC)).total_seconds() / 60

    rec = Rec()
    scheduler._add_automation_jobs(rec, api.app.state.engine, Path("."))
    assert delay(rec) < scheduler.FIRST_TRENDS_DELAY_MIN + 1
    with Session(api.app.state.engine) as s:
        s.add(DiscoveryRun(kind="trends", status="ok"))
        s.commit()
    rec = Rec()
    scheduler._add_automation_jobs(rec, api.app.state.engine, Path("."))
    assert delay(rec) > 50


def test_status_never_ran(web):
    r = web.get("/trends/status")
    assert r.status_code == 200
    assert r.json() == {
        "last_run_at": None,
        "last_status": None,
        "next_run_at": None,
        "running": False,
    }


def test_status_after_run_and_running(web):
    from datetime import UTC, datetime, timedelta

    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    with Session(web.app.state.engine) as s:
        s.add(DiscoveryRun(kind="trends", status="ok", started_at=t0 - timedelta(days=30)))
        s.add(DiscoveryRun(kind="trends", status="partial", started_at=t0))
        s.add(DiscoveryRun(kind="feeds", status="ok", started_at=t0 + timedelta(days=1)))
        s.commit()
    body = web.get("/trends/status").json()
    assert body["last_status"] == "partial"
    assert body["last_run_at"].startswith("2026-01-01T12:00")
    assert body["next_run_at"].startswith("2026-01-08T12:00")
    assert body["running"] is False
    from mrscholar_backend.collect.automation import mark_done, try_mark_running

    assert try_mark_running("trends")
    try:
        assert web.get("/trends/status").json()["running"] is True
    finally:
        mark_done("trends")
