from datetime import UTC, datetime, timedelta


def today():
    return datetime.now(UTC).date()


def iso(days: int) -> str:
    return (today() + timedelta(days=days)).isoformat()


def make(api, path: str, **body):
    r = api.post(path, json=body)
    assert r.status_code == 201, r.text
    return r.json()


def uni(api, name="Uni A", **kw):
    return make(api, "/universities", name=name, **kw)


def opp(api, title="Opp", **kw):
    kw.setdefault("type", "masters")
    return make(api, "/opportunities", title=title, **kw)


def ids(page) -> list[int]:
    return [i["id"] for i in page["items"]]


def finish_job(api, resp, timeout: float = 15.0) -> dict:
    """Assert ``resp`` is a 202 job start, wait for the job and return its final JSON."""
    from mrscholar_backend import jobs

    assert resp.status_code == 202, resp.text
    body = resp.json()
    assert set(body) == {"job_id", "status"}
    assert jobs.wait(body["job_id"], timeout) is not None
    r = api.get(f"/jobs/{body['job_id']}")
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["status"] in ("done", "failed"), job
    return job
