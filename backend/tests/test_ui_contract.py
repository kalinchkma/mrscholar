"""Vocab, targets, automation bootstrap/status and the batch-6 security LOW fixes. No network."""

import asyncio
import threading
import time

import httpx
import pytest
from conftest import TOKEN
from fastapi.testclient import TestClient
from sqlmodel import select
from test_backup import make_client as backup_client
from test_backup import restore
from test_security_lows import pdf, put_pdf

from mrscholar_backend.api import backup as backup_api
from mrscholar_backend.app import create_app
from mrscholar_backend.collect import automation, scheduler
from mrscholar_backend.collect.discovery.targets import auto_suggestion, effective_target_ids
from mrscholar_backend.collect.discovery.universities import select_targets
from mrscholar_backend.collect.fetcher import Fetcher, FetchError
from mrscholar_backend.config import Settings
from mrscholar_backend.models import DiscoveryRun, University, utcnow
from mrscholar_backend.research import pdfstore, professor_discovery


@pytest.fixture(autouse=True)
def _no_auto_bootstrap(monkeypatch):
    monkeypatch.setenv(automation.ENV_FLAG, "0")
    yield
    with automation._state:
        automation._running.clear()


def seed_unis(api, n=60):
    """Insert n universities: GB and US interleaved, first third 'top', rest 'mid'."""
    from sqlmodel import Session

    with Session(api.app.state.engine) as s:
        for i in range(n):
            s.add(
                University(
                    name=f"Uni {i}",
                    country="GB" if i % 2 else "US",
                    tier_overall="top" if i < n // 3 else "mid",
                    ror_id=f"https://ror.org/0abcd{i:04d}",
                    website=f"https://u{i}.example.edu",
                )
            )
        s.commit()


def session_of(api):
    from sqlmodel import Session

    return Session(api.app.state.engine)


# ------------------------------------------------------------------- auth


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/vocab"),
        ("GET", "/targets/universities"),
        ("PUT", "/targets/universities"),
        ("POST", "/automation/bootstrap"),
        ("GET", "/automation/status"),
    ],
)
def test_new_endpoints_need_the_token(anon, method, path):
    assert anon.request(method, path, json={"ids": []}).status_code == 401
    forged = anon.request(method, path, json={"ids": []}, headers={"Authorization": "Bearer x"})
    assert forged.status_code == 401


# ------------------------------------------------------------------- vocab


def test_vocab_shape(api):
    v = api.get("/vocab").json()
    assert set(v) == {"fields", "countries", "funding_types", "opportunity_types"}
    assert len(v["fields"]) == 26
    f = v["fields"][0]
    assert set(f) == {"id", "name", "subfields"} and f["subfields"]
    assert set(f["subfields"][0]) == {"id", "name"}
    assert sum(len(x["subfields"]) for x in v["fields"]) == 252
    codes = {c["code"] for c in v["countries"]}
    assert {"US", "GB", "PK"} <= codes and all(len(c) == 2 for c in codes)
    assert "full" in v["funding_types"] and "phd" in v["opportunity_types"]


# ------------------------------------------------------------------- targets


def test_auto_suggestion_when_nothing_stored(api):
    seed_unis(api)
    r = api.get("/targets/universities").json()
    assert r["auto"] is True and len(r["ids"]) == 20
    assert [u["id"] for u in r["universities"]] == r["ids"]
    assert {"id", "name", "country", "city", "tier"} <= set(r["universities"][0])
    assert all(u["tier"] == "top" for u in r["universities"])  # global top first


def test_auto_suggestion_follows_profile_countries(api):
    seed_unis(api)
    api.post(
        "/interest-profiles",
        json={"name": "p", "countries": ["gb", "Germany"], "fields": ["Physics"]},
    )
    r = api.get("/targets/universities").json()
    assert r["auto"] and r["ids"]
    assert {u["country"] for u in r["universities"]} == {"GB"}


def test_put_get_roundtrip_dedupes_and_keeps_order(api):
    seed_unis(api, 10)
    with session_of(api) as s:
        ids = list(s.exec(select(University.id).order_by(University.id)))
    r = api.put("/targets/universities", json={"ids": [ids[3], ids[1], ids[3]]})
    assert r.status_code == 200
    assert r.json()["ids"] == [ids[3], ids[1]] and r.json()["auto"] is False
    assert api.get("/targets/universities").json()["ids"] == [ids[3], ids[1]]
    assert api.get("/settings/target_university_ids").status_code == 200
    # Empty list clears the choice and turns the suggestion back on.
    assert api.put("/targets/universities", json={"ids": []}).json()["auto"] is True


def test_put_rejects_bad_input(api):
    seed_unis(api, 5)
    with session_of(api) as s:
        first = s.exec(select(University.id)).first()
    bad = [
        {"ids": [999999]},
        {"ids": [first, 999999]},
        {"ids": list(range(1, 202))},
        {"ids": ["1"]},
        {"ids": [1.5]},
        {"ids": [True]},
        {"ids": "1"},
        {"ids": [None]},
        {"ids": [first], "extra": 1},
        {},
    ]
    for body in bad:
        assert api.put("/targets/universities", json=body).status_code == 422, body
    assert api.get("/settings/target_university_ids").status_code == 404
    assert api.put("/targets/universities", content=b"not json").status_code == 422


def test_exactly_200_ids_is_accepted(api):
    seed_unis(api, 200)
    with session_of(api) as s:
        ids = list(s.exec(select(University.id).order_by(University.id)))
    assert len(ids) == 200
    assert api.put("/targets/universities", json={"ids": ids}).status_code == 200


def test_stale_stored_ids_are_ignored(api):
    seed_unis(api, 3)
    api.put("/settings/target_university_ids", json={"value": '[999999, true, "x"]'})
    with session_of(api) as s:
        ids, auto = effective_target_ids(s)
    assert auto is True and ids  # nothing valid stored: fall back to the suggestion


def test_discovery_uses_auto_targets_without_a_choice(api):
    seed_unis(api, 60)
    with session_of(api) as s:
        auto = auto_suggestion(s)
        picked = select_targets(s, None, 20)
    assert len(auto) == 20 and picked == auto


def test_discovery_prefers_stored_targets(api):
    seed_unis(api, 60)
    with session_of(api) as s:
        last = s.exec(select(University.id).order_by(University.id.desc())).first()
    api.put("/targets/universities", json={"ids": [last]})
    with session_of(api) as s:
        assert select_targets(s, None, 5)[0] == last


def test_professor_discovery_uses_effective_targets(api, monkeypatch):
    seed_unis(api, 60)
    seen: list[int] = []

    def fake_discover(session, client, uni, fields, **kw):
        seen.append(uni.id)
        raise professor_discovery.DiscoveryError("stop")

    monkeypatch.setattr(professor_discovery, "discover", fake_discover)
    asyncio.run(
        professor_discovery.run_professor_discovery(
            api.app.state.engine, client=object(), fields=["Physics"]
        )
    )
    with session_of(api) as s:
        assert sorted(seen) == sorted(auto_suggestion(s))  # the daily rotation reorders


# ------------------------------------------------------------------- bootstrap


def stub_jobs(monkeypatch, gate: threading.Event | None = None):
    calls: list[str] = []

    def make_job(name):
        async def job(*_a):
            calls.append(name)
            if gate is not None and name == "feeds":
                await asyncio.to_thread(gate.wait, 10)

        return job

    for name, attr in (
        ("feeds", "_job_feeds"),
        ("universities", "_job_universities"),
        ("professors", "_job_professors"),
        ("trends", "_job_trends"),
    ):
        monkeypatch.setattr(scheduler, attr, make_job(name))
    return calls


def wait_idle(api, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        if not api.get("/automation/status").json()["running"]:
            return
        time.sleep(0.02)
    raise AssertionError("bootstrap did not finish")


def test_bootstrap_returns_202_and_runs_in_background(api, monkeypatch):
    gate = threading.Event()
    calls = stub_jobs(monkeypatch, gate)
    t0 = time.time()
    r = api.post("/automation/bootstrap")
    assert r.status_code == 202 and time.time() - t0 < 2
    body = r.json()
    assert body.pop("job_id")
    assert body == {
        "started": ["feeds", "universities", "professors", "trends"],
        "skipped": [],
    }
    st = api.get("/automation/status").json()
    assert st["running"] == ["feeds", "universities", "professors", "trends"]
    assert st["kinds"]["feeds"]["status"] == "running"
    gate.set()
    wait_idle(api)
    assert calls == ["feeds", "universities", "professors", "trends"]


def test_two_bootstraps_run_once(api, monkeypatch):
    gate = threading.Event()
    calls = stub_jobs(monkeypatch, gate)
    first = api.post("/automation/bootstrap").json()
    second = api.post("/automation/bootstrap")
    assert second.status_code == 202
    assert second.json() == {
        "started": [],
        "skipped": ["feeds", "universities", "professors", "trends"],
    }
    gate.set()
    wait_idle(api)
    assert first["started"] and calls.count("feeds") == 1
    # After it finished a new bootstrap may start again.
    assert api.post("/automation/bootstrap").json()["started"]
    wait_idle(api)


def test_kind_already_running_is_skipped(api, monkeypatch):
    calls = stub_jobs(monkeypatch)
    assert automation.try_mark_running("professors")
    r = api.post("/automation/bootstrap").json()
    assert r["skipped"] == ["professors"] and "professors" not in r["started"]
    wait_idle_except(api, "professors")
    assert "professors" not in calls
    automation.mark_done("professors")


def wait_idle_except(api, kind, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        if api.get("/automation/status").json()["running"] == [kind]:
            return
        time.sleep(0.02)
    raise AssertionError("bootstrap did not finish")


def test_failing_job_does_not_stop_the_others(api, monkeypatch):
    calls = stub_jobs(monkeypatch)

    async def boom(*_a):
        raise RuntimeError("https://secret.example/?key=SECRET")

    monkeypatch.setattr(scheduler, "_job_universities", boom)
    api.post("/automation/bootstrap")
    wait_idle(api)
    assert calls == ["feeds", "professors", "trends"]


def test_scheduler_guard_respects_running_registry(api, monkeypatch):
    ran: list[int] = []

    async def work():
        ran.append(1)

    assert automation.try_mark_running("feeds")
    scheduler._guarded("feeds-daily", api.app.state.engine, work)
    assert ran == []
    automation.mark_done("feeds")
    scheduler._guarded("feeds-daily", api.app.state.engine, work)
    assert ran == [1] and automation.running_kinds() == []


# ------------------------------------------------------------------- status


def test_status_empty(api):
    st = api.get("/automation/status").json()
    assert set(st) == {"kinds", "counts", "running", "discovery"}
    assert set(st["kinds"]) == {"feeds", "universities", "professors", "trends"}
    assert st["kinds"]["feeds"] == {
        "last_started": None,
        "last_finished": None,
        "status": "never",
        "found": 0,
        "added": 0,
        "error_type": None,
        "sources": [],
    }
    assert st["counts"] == {
        "opportunities": 0,
        "sources_auto": 0,
        "professors": 0,
        "trend_topics": 0,
    }
    assert st["running"] == []


def test_status_reflects_runs_and_hides_raw_errors(api):
    now = utcnow()
    with session_of(api) as s:
        s.add(DiscoveryRun(kind="feeds", status="ok", found=5, added=2, finished_at=now))
        s.add(DiscoveryRun(kind="feeds", status="ok", found=3, added=1, finished_at=now))
        s.add(
            DiscoveryRun(
                kind="professors",
                status="error",
                error="HTTPError https://api.example/x?api_key=SECRET123",
                finished_at=now,
            )
        )
        s.add(DiscoveryRun(kind="trends", status="running"))  # no live job: interrupted
        s.commit()
    st = api.get("/automation/status").json()
    feeds = st["kinds"]["feeds"]
    assert feeds["status"] == "ok" and feeds["found"] == 8 and feeds["added"] == 3
    assert feeds["last_started"].endswith("Z") and feeds["last_finished"].endswith("Z")
    prof = st["kinds"]["professors"]
    assert prof["status"] == "error" and prof["error_type"] == "error"
    assert "SECRET123" not in api.get("/automation/status").text
    assert st["kinds"]["trends"]["status"] == "interrupted"


def test_one_failing_feed_is_partial_with_per_source_status(api):
    now = utcnow()
    with session_of(api) as s:
        s.add(
            DiscoveryRun(
                kind="feeds", target="feed_sedia", status="ok", found=4, added=4, finished_at=now
            )
        )
        s.add(
            DiscoveryRun(
                kind="feeds",
                target="feed_grants_gov",
                status="skipped",
                error="no API key configured",
                finished_at=now,
            )
        )
        s.add(
            DiscoveryRun(
                kind="feeds",
                target="feed_euraxess",
                status="failed",
                error="http 403",
                finished_at=now,
            )
        )
        s.commit()
    feeds = api.get("/automation/status").json()["kinds"]["feeds"]
    assert feeds["status"] == "partial" and feeds["error_type"] == "blocked"
    by_name = {x["name"]: x for x in feeds["sources"]}
    assert by_name["EU Funding & Tenders"]["status"] == "ok"
    assert by_name["EURAXESS"] == {"name": "EURAXESS", "status": "failed", "error_type": "blocked"}


def test_all_feeds_failing_stays_failed(api):
    with session_of(api) as s:
        s.add(
            DiscoveryRun(
                kind="feeds",
                target="feed_euraxess",
                status="failed",
                error="http 500",
                finished_at=utcnow(),
            )
        )
        s.commit()
    assert api.get("/automation/status").json()["kinds"]["feeds"]["status"] == "failed"


def test_error_codes_are_fixed_words():
    assert automation.error_code("partial", "request budget used up after 3 pairs") == (
        "budget_exhausted"
    )
    assert automation.error_code("failed", "no reachable pages (site unreachable)") == "unreachable"
    assert automation.error_code("ok", "whatever") is None
    assert automation.error_code("failed", None) == "error"


# ------------------------------------------------------------------- first start


def test_first_start_condition(api):
    eng = api.app.state.engine
    assert automation.should_auto_bootstrap(eng) is False  # onboarding not done
    api.put("/settings/onboarding_done", json={"value": "true"})
    assert automation.should_auto_bootstrap(eng) is True
    with session_of(api) as s:
        s.add(DiscoveryRun(kind="feeds", status="ok"))
        s.commit()
    assert automation.should_auto_bootstrap(eng) is False  # something already ran


def test_first_start_bootstrap_fires_once_when_enabled(tmp_path, monkeypatch):
    monkeypatch.delenv(automation.ENV_FLAG)
    calls = stub_jobs(monkeypatch)
    monkeypatch.setattr(automation, "AUTO_BOOTSTRAP_DELAY_SECONDS", 0.05)
    monkeypatch.setattr(automation.schedule_first_start_bootstrap, "__defaults__", (0.05,))
    data = tmp_path / "d"
    app = create_app(Settings(data_dir=data, token=TOKEN))
    from sqlmodel import Session

    from mrscholar_backend.models import AppSetting

    with Session(app.state.engine) as s:
        s.add(AppSetting(key="onboarding_done", value="true"))
        s.commit()
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        end = time.time() + 10
        while len(calls) < 4 and time.time() < end:
            time.sleep(0.02)
        wait_idle(c)
    assert sorted(calls) == ["feeds", "professors", "trends", "universities"]


def test_env_flag_disables_first_start(api, monkeypatch):
    monkeypatch.setenv(automation.ENV_FLAG, "off")
    assert (
        automation.schedule_first_start_bootstrap(
            api.app.state.engine, api.app.state.settings.data_dir
        )
        is None
    )


# ------------------------------------------------------------------- redirects (LOW a)


def make_fetcher(handler):
    return Fetcher(
        transport=httpx.MockTransport(handler),
        resolver=lambda _h, _p: ["93.184.216.34"],
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
    )


def redirecting(location, seen):
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.headers["host"])
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": location})

    return handler


def test_fetcher_does_not_follow_a_refused_redirect():
    seen: list[str] = []
    f = make_fetcher(redirecting("https://evil.example.org/x", seen))
    with pytest.raises(FetchError, match="disallowed"):
        f.fetch("https://www.example.ac.uk/a", allow_url=lambda u: "example.ac.uk" in u)
    assert "evil.example.org" not in seen


def test_discovery_crawl_skips_off_domain_redirect():
    from mrscholar_backend.collect.discovery.universities import _Crawl

    seen: list[str] = []
    f = make_fetcher(redirecting("https://evil.example.org/funding", seen))
    assert _Crawl(f, "example.ac.uk").get("https://www.example.ac.uk/study") is None
    assert "evil.example.org" not in seen


@pytest.mark.parametrize(
    "target", ["http://127.0.0.1/x", "http://169.254.169.254/latest", "http://10.0.0.5/"]
)
def test_redirect_to_private_host_is_never_requested(target):
    seen: list[str] = []
    f = make_fetcher(redirecting(target, seen))
    with pytest.raises(FetchError):
        f.fetch("https://www.example.ac.uk/a")
    assert not any(h.startswith(("127.", "169.", "10.")) for h in seen)


# ------------------------------------------------------------------- restore (LOW c)


def test_failed_swap_removes_staged_pdfs(tmp_path, monkeypatch):
    with backup_client(tmp_path / "src") as src:
        put_pdf(tmp_path / "src", pdf("fresh"))
        archive = src.post("/backup").content

    def broken(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(backup_api, "_swap_database", broken)
    with backup_client(tmp_path / "dst") as dst:
        keep_sha = put_pdf(tmp_path / "dst", pdf("existing"))
        r = restore(dst, archive)
        assert r.status_code == 500
        assert "disk full" not in r.text
    names = sorted(p.name for p in pdfstore.folder(tmp_path / "dst").iterdir())
    assert names == [f"{keep_sha}.pdf"]  # the restored PDF was removed, the old one kept
