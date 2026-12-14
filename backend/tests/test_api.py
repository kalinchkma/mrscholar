import sqlite3

import pytest
from fastapi.testclient import TestClient

from mrscholar_backend.app import create_app
from mrscholar_backend.config import ALLOWED_ORIGINS, Settings
from mrscholar_backend.migrations import latest_version

TOKEN = "s3cret-token"


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "data", token=TOKEN))
    with TestClient(app) as c:
        yield c


def auth(value=TOKEN):
    return {"Authorization": f"Bearer {value}"}


def test_health_ok(client):
    r = client.get("/health", headers=auth())
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["version"]


def test_sqlite_created_wal_with_schema_version(client, tmp_path):
    db = tmp_path / "data" / "mrscholar.sqlite"
    assert db.exists()
    con = sqlite3.connect(db)
    try:
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        row = con.execute("SELECT value FROM app_meta WHERE key='schema_version'").fetchone()
        assert row == (str(latest_version()),)
    finally:
        con.close()


def test_init_is_idempotent(tmp_path):
    s = Settings(data_dir=tmp_path, token=TOKEN)
    create_app(s)
    create_app(s)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": f"Basic {TOKEN}"},
        {"Authorization": TOKEN},
        {"Authorization": f"Token {TOKEN}"},
        {"Authorization": f"Bearer {TOKEN}x"},
        {"Authorization": f"Bearer {TOKEN[:-1]}"},
    ],
)
def test_health_rejects_bad_auth(client, headers):
    r = client.get("/health", headers=headers)
    assert r.status_code == 401


def test_unknown_route_requires_auth(client):
    assert client.get("/nope").status_code == 401
    assert client.get("/docs").status_code == 401
    assert client.get("/openapi.json").status_code == 401


def test_non_ascii_header_does_not_crash(client):
    r = client.get("/health", headers={"Authorization": "Bearer ü".encode("latin-1")})
    assert r.status_code == 401


def test_cors_allowed_origin(client):
    for origin in ALLOWED_ORIGINS:
        r = client.get("/health", headers={**auth(), "Origin": origin})
        assert r.headers["access-control-allow-origin"] == origin


def test_cors_disallowed_origin_gets_no_allow_header(client):
    r = client.get("/health", headers={**auth(), "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers
    r = client.options(
        "/health",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert "access-control-allow-origin" not in r.headers


def test_cors_preflight_allowed_origin_without_token(client):
    r = client.options(
        "/health",
        headers={
            "Origin": "tauri://localhost",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "tauri://localhost"


def test_empty_token_settings_rejected(tmp_path):
    with pytest.raises(ValueError):
        Settings(data_dir=tmp_path, token="")
