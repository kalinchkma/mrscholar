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
