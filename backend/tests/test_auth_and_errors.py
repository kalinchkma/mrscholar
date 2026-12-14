import pytest

ROUTES = [
    "/universities",
    "/sources",
    "/webinars",
    "/opportunities",
    "/opportunities/closing-soon",
    "/opportunities/new",
    "/professors",
    "/papers",
    "/collections",
    "/outreach-emails",
    "/templates",
    "/profile",
    "/interest-profiles",
    "/applications",
    "/saved-searches",
    "/settings",
    "/run-log",
    "/stats/summary",
]


@pytest.mark.parametrize("path", ROUTES)
def test_every_route_requires_token(anon, path):
    assert anon.get(path).status_code == 401
    assert anon.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert anon.post(path, json={}).status_code == 401


@pytest.mark.parametrize("path", ROUTES)
def test_list_routes_work_when_empty(api, path):
    assert api.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/universities", "/opportunities", "/professors", "/papers"])
@pytest.mark.parametrize(
    "qs", ["limit=0", "limit=201", "limit=-1", "offset=-1", "limit=abc", "offset=99999999999"]
)
def test_pagination_limits_enforced(api, path, qs):
    assert api.get(f"{path}?{qs}").status_code == 422


def test_pagination_envelope_and_paging(api):
    for i in range(5):
        api.post("/universities", json={"name": f"U{i}"})
    r = api.get("/universities?limit=2&offset=2").json()
    assert (r["total"], r["limit"], r["offset"], len(r["items"])) == (5, 2, 2, 2)
    assert [u["name"] for u in r["items"]] == ["U2", "U3"]
    assert api.get("/universities?limit=200").status_code == 200


def test_unknown_id_is_404_without_internals(api):
    r = api.get("/opportunities/999")
    assert r.status_code == 404
    assert r.json() == {"detail": "opportunity not found"}
    assert api.patch("/universities/999", json={"name": "x"}).status_code == 404
    assert api.delete("/sources/999").status_code == 404
    assert api.get("/opportunities/abc").status_code == 422


def test_extra_fields_rejected(api):
    r = api.post("/universities", json={"name": "A", "is_admin": True})
    assert r.status_code == 422
