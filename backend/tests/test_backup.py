import io
import json
import sqlite3
import stat
import zipfile

import pytest
from conftest import TOKEN
from fastapi.testclient import TestClient
from helpers import make, opp

from mrscholar_backend.api.backup import router as backup_router
from mrscholar_backend.app import create_app
from mrscholar_backend.config import Settings
from mrscholar_backend.export import backup as bk
from mrscholar_backend.migrations import latest_version

AUTH = {"Authorization": f"Bearer {TOKEN}"}


def make_client(data_dir):
    app = create_app(Settings(data_dir=data_dir, token=TOKEN))
    app.include_router(backup_router)
    return TestClient(app, headers=AUTH)


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path / "data") as c:
        yield c


def zip_bytes(members: dict[str, bytes], *, symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            if name == symlink:
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, data)
    return buf.getvalue()


def manifest(version: int | None = None) -> bytes:
    return json.dumps({"schema_version": version or latest_version()}).encode()


def valid_db_bytes(tmp_path) -> bytes:
    with make_client(tmp_path / "src") as src:
        return _db_of(src.post("/backup"))


def _db_of(resp) -> bytes:
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        return zf.read(bk.DB_NAME)


def restore(client, body: bytes, **kw):
    return client.post("/restore", content=body, headers={"Content-Type": "application/zip"}, **kw)


def test_requires_auth(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    app.include_router(backup_router)
    with TestClient(app) as c:
        for headers in ({}, {"Authorization": "Bearer forged"}):
            assert c.post("/backup", headers=headers).status_code == 401
            assert c.post("/restore", content=b"x", headers=headers).status_code == 401


def test_backup_archive_contents(client, tmp_path):
    opp(client, "Keep me")
    r = client.post("/backup")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/zip"
    assert "attachment" in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        assert sorted(zf.namelist()) == [bk.MANIFEST_NAME, bk.DB_NAME]
        m = json.loads(zf.read(bk.MANIFEST_NAME))
        out = tmp_path / "snap.sqlite"
        out.write_bytes(zf.read(bk.DB_NAME))
    assert m["schema_version"] == latest_version() and m["created_at"].endswith("Z")
    assert m["app_version"]
    conn = sqlite3.connect(out)
    try:
        assert conn.execute("SELECT title FROM opportunities").fetchall() == [("Keep me",)]
    finally:
        conn.close()


def test_round_trip_into_fresh_db(client, tmp_path):
    o = opp(client, "Scholarship X", deadlines=[{"date": "2031-02-03"}])
    make(client, "/applications", opportunity_id=o["id"], stage="submitted", notes="n")
    archive = client.post("/backup").content

    with make_client(tmp_path / "fresh") as fresh:
        opp(fresh, "Will be replaced")
        r = restore(fresh, archive)
        assert r.status_code == 200, r.text
        assert r.json() == {"status": "restored", "schema_version": latest_version()}
        titles = [i["title"] for i in fresh.get("/opportunities").json()["items"]]
        assert titles == ["Scholarship X"]
        apps = fresh.get("/applications").json()["items"]
        assert apps[0]["stage"] == "submitted" and apps[0]["notes"] == "n"
        # The same engine keeps working: writes after restore succeed.
        assert opp(fresh, "After restore")["id"]
        assert (tmp_path / "fresh" / "mrscholar.sqlite.pre-restore").exists()
        # pre-restore copy still holds the replaced data
        pre = sqlite3.connect(tmp_path / "fresh" / "mrscholar.sqlite.pre-restore")
        try:
            assert pre.execute("SELECT title FROM opportunities").fetchall() == [
                ("Will be replaced",)
            ]
        finally:
            pre.close()


def test_restore_rejects_traversal_names(client, tmp_path):
    db = valid_db_bytes(tmp_path)
    for bad in ("../evil.sqlite", "/etc/passwd", "sub/mrscholar.sqlite", "..\\x"):
        body = zip_bytes({bk.DB_NAME: db, bk.MANIFEST_NAME: manifest(), bad: b"x"})
        assert restore(client, body).status_code == 422
    body = zip_bytes({"../mrscholar.sqlite": db, bk.MANIFEST_NAME: manifest()})
    assert restore(client, body).status_code == 422
    assert not (tmp_path / "evil.sqlite").exists()


def test_restore_rejects_symlink_member(client, tmp_path):
    db = valid_db_bytes(tmp_path)
    body = zip_bytes({bk.DB_NAME: db, bk.MANIFEST_NAME: manifest()}, symlink=bk.DB_NAME)
    assert restore(client, body).status_code == 422


def test_restore_rejects_missing_member(client, tmp_path):
    assert restore(client, zip_bytes({bk.MANIFEST_NAME: manifest()})).status_code == 422
    db = valid_db_bytes(tmp_path)
    assert restore(client, zip_bytes({bk.DB_NAME: db})).status_code == 422


def test_restore_zip_bomb(client, tmp_path, monkeypatch):
    monkeypatch.setattr(bk, "MAX_UNCOMPRESSED_BYTES", 1024 * 1024)
    bomb = zip_bytes({bk.DB_NAME: b"\x00" * (8 * 1024 * 1024), bk.MANIFEST_NAME: manifest()})
    assert len(bomb) < 100_000
    r = restore(client, bomb)
    assert r.status_code == 422 and "large" in r.json()["detail"]


def test_restore_non_sqlite_and_corrupt(client, tmp_path):
    body = zip_bytes({bk.DB_NAME: b"not a database at all", bk.MANIFEST_NAME: manifest()})
    assert restore(client, body).status_code == 422
    db = valid_db_bytes(tmp_path)
    corrupt = db[:4096] + b"\xff" * (len(db) - 4096)
    body = zip_bytes({bk.DB_NAME: corrupt, bk.MANIFEST_NAME: manifest()})
    assert restore(client, body).status_code == 422


def test_restore_missing_tables(client, tmp_path):
    path = tmp_path / "other.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (a)")
    conn.commit()
    conn.close()
    body = zip_bytes({bk.DB_NAME: path.read_bytes(), bk.MANIFEST_NAME: manifest()})
    assert restore(client, body).status_code == 422


def test_restore_newer_schema_and_bad_manifest(client, tmp_path):
    db = valid_db_bytes(tmp_path)
    newer = zip_bytes({bk.DB_NAME: db, bk.MANIFEST_NAME: manifest(latest_version() + 1)})
    assert restore(client, newer).status_code == 422
    for bad in (b"{", b"[]", b'{"schema_version": "2"}', b'{"schema_version": true}'):
        assert (
            restore(client, zip_bytes({bk.DB_NAME: db, bk.MANIFEST_NAME: bad})).status_code == 422
        )
    mismatch = zip_bytes({bk.DB_NAME: db, bk.MANIFEST_NAME: manifest(1)})
    assert restore(client, mismatch).status_code == 422


def test_restore_not_a_zip_and_empty(client):
    assert restore(client, b"hello").status_code == 422
    assert restore(client, b"").status_code == 422


def test_restore_oversized_body(client, monkeypatch):
    monkeypatch.setattr(bk, "MAX_UPLOAD_BYTES", 1000)
    assert restore(client, b"x" * 2000).status_code == 413


def test_failed_restore_leaves_data_and_no_temp_files(client, tmp_path):
    opp(client, "Survivor")
    assert restore(client, b"junk").status_code == 422
    titles = [i["title"] for i in client.get("/opportunities").json()["items"]]
    assert titles == ["Survivor"]
    leftovers = [p.name for p in (tmp_path / "data").glob("*.restore")]
    assert leftovers == []


def _modified_db(tmp_path, *statements: str) -> bytes:
    path = tmp_path / "mod.sqlite"
    path.write_bytes(valid_db_bytes(tmp_path))
    conn = sqlite3.connect(path)
    try:
        for stmt in statements:
            conn.execute(stmt)
        conn.commit()
        conn.execute("PRAGMA journal_mode=DELETE")
    finally:
        conn.close()
    return path.read_bytes()


def test_restore_rejects_hostile_trigger_and_view(client, tmp_path):
    trig = _modified_db(
        tmp_path,
        "CREATE TRIGGER evil AFTER INSERT ON opportunities BEGIN DELETE FROM applications; END",
    )
    assert (
        restore(client, zip_bytes({bk.DB_NAME: trig, bk.MANIFEST_NAME: manifest()})).status_code
        == 422
    )
    view = _modified_db(tmp_path, "CREATE VIEW v AS SELECT 1")
    assert (
        restore(client, zip_bytes({bk.DB_NAME: view, bk.MANIFEST_NAME: manifest()})).status_code
        == 422
    )


def test_restore_rejects_missing_column(client, tmp_path):
    db = _modified_db(tmp_path, "ALTER TABLE applications DROP COLUMN notes")
    r = restore(client, zip_bytes({bk.DB_NAME: db, bk.MANIFEST_NAME: manifest()}))
    assert r.status_code == 422 and "column" in r.json()["detail"]


def test_requests_get_503_during_restore(client):
    gate = client.app.state.gate
    assert gate.close_and_drain(own=0)
    try:
        r = client.get("/opportunities")
        assert r.status_code == 503 and r.headers["retry-after"]
    finally:
        gate.open()
    assert client.get("/opportunities").status_code == 200


def test_restore_waits_for_inflight_then_times_out(client, tmp_path, monkeypatch):
    gate = client.app.state.gate
    assert gate.enter()  # a stuck in-flight request
    try:
        archive = client.post("/backup").content
        monkeypatch.setattr(
            gate, "close_and_drain", lambda: gate.__class__.close_and_drain(gate, timeout=0.2)
        )
        r = restore(client, archive)
        assert r.status_code == 503
    finally:
        gate.leave()
    assert not gate.closed


def test_restore_conflicts_with_running_collection(client):
    from mrscholar_backend.collect.engine import RUN_LOCK

    archive = client.post("/backup").content
    assert RUN_LOCK.acquire(blocking=False)
    try:
        assert restore(client, archive).status_code == 409
    finally:
        RUN_LOCK.release()
    assert restore(client, archive).status_code == 200


def test_failed_migration_after_swap_rolls_back(client, tmp_path, monkeypatch):
    from mrscholar_backend.api import backup as api_backup

    with make_client(tmp_path / "other") as other:
        opp(other, "From backup")
        archive = other.post("/backup").content
    opp(client, "Original")

    def boom(_engine):
        raise RuntimeError("migration exploded")

    monkeypatch.setattr(api_backup, "init_db", boom)
    r = restore(client, archive)
    assert r.status_code == 500 and "exploded" not in r.text
    titles = [i["title"] for i in client.get("/opportunities").json()["items"]]
    assert titles == ["Original"]
    assert not client.app.state.gate.closed


def test_gate_reopens_when_restore_fails_after_closing(client, monkeypatch):
    gate = client.app.state.gate
    archive = client.post("/backup").content

    def close_then_fail(**_kw):
        assert gate.__class__.close_and_drain(gate, timeout=1.0)
        raise RuntimeError("cancelled mid-drain")

    monkeypatch.setattr(gate, "close_and_drain", close_then_fail)
    with pytest.raises(RuntimeError, match="cancelled mid-drain"):
        restore(client, archive)
    assert not gate.closed
    assert client.get("/opportunities").status_code == 200


def _pdf(body: bytes) -> tuple[str, bytes]:
    import hashlib

    data = b"%PDF-1.4\n" + body
    return hashlib.sha256(data).hexdigest(), data


def _restore_archive(tmp_path, pdfs: dict[str, bytes]) -> bytes:
    members = {bk.DB_NAME: valid_db_bytes(tmp_path), bk.MANIFEST_NAME: manifest()}
    members.update({f"papers/{sha}.pdf": data for sha, data in pdfs.items()})
    return zip_bytes(members)


def _no_restore_dirs(data_dir) -> None:
    assert not [p for p in (data_dir / "papers").iterdir() if p.name.startswith(".restore-")]
    assert not [p for p in (data_dir / "tmp").iterdir() if p.name.startswith("restore-pdfs-")]


def test_db_swap_failure_restores_overwritten_and_removes_added_pdfs(client, tmp_path, monkeypatch):
    from mrscholar_backend.api import backup as api_backup

    data_dir = tmp_path / "data"
    papers = data_dir / "papers"
    papers.mkdir(parents=True, exist_ok=True)
    old_sha, old_data = _pdf(b"old")
    new_sha, new_data = _pdf(b"new")
    live = papers / f"{old_sha}.pdf"
    live.write_bytes(b"%PDF-LOCAL-DIFFERENT-BYTES")  # same name, other content
    before = live.read_bytes()
    archive = _restore_archive(tmp_path, {old_sha: old_data, new_sha: new_data})

    def boom(_engine):
        raise RuntimeError("migration exploded")

    monkeypatch.setattr(api_backup, "init_db", boom)
    assert restore(client, archive).status_code == 500
    assert live.read_bytes() == before
    assert not (papers / f"{new_sha}.pdf").exists()
    _no_restore_dirs(data_dir)


def test_successful_restore_leaves_no_staging_or_rollback_dirs(client, tmp_path):
    data_dir = tmp_path / "data"
    papers = data_dir / "papers"
    papers.mkdir(parents=True, exist_ok=True)
    sha, data = _pdf(b"one")
    (papers / f"{sha}.pdf").write_bytes(b"%PDF-stale")
    assert restore(client, _restore_archive(tmp_path, {sha: data})).status_code == 200
    assert (papers / f"{sha}.pdf").read_bytes() == data
    _no_restore_dirs(data_dir)


def test_restore_pdf_traversal_names_rejected(client, tmp_path):
    sha, data = _pdf(b"x")
    base = {bk.DB_NAME: valid_db_bytes(tmp_path), bk.MANIFEST_NAME: manifest()}
    for bad in (
        f"papers/../{sha}.pdf",
        f"/papers/{sha}.pdf",
        f"papers/{sha}\x00.pdf",
        f"papers/sub/{sha}.pdf",
    ):
        assert restore(client, zip_bytes({**base, bad: data})).status_code == 422
    assert not (tmp_path / f"{sha}.pdf").exists()


def test_startup_sweep_recovers_crash_leftover_rollback_dir(tmp_path):
    from mrscholar_backend.research import pdfstore

    papers = tmp_path / "papers"
    rb = papers / ".restore-rollback-0123456789abcdef"
    rb.mkdir(parents=True)
    sha, data = _pdf(b"orig")
    (rb / f"{sha}.pdf").write_bytes(data)
    (rb / "not-a-hash.txt").write_bytes(b"ignored")
    (papers / f"{sha}.pdf").write_bytes(b"%PDF-half-written")
    stage = tmp_path / "tmp" / "restore-pdfs-abc_123"
    stage.mkdir(parents=True)
    import os

    os.utime(stage, (1, 1))
    pdfstore.sweep_incoming(tmp_path)
    assert (papers / f"{sha}.pdf").read_bytes() == data
    assert not rb.exists()
    assert not stage.exists()
