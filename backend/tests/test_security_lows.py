"""Batch-5 security LOWs: PDF locking and sweep, download address fallback, PDFs in backups."""

import hashlib
import io
import os
import threading
import time
import zipfile

import httpx
import pytest
from conftest import TOKEN
from fastapi.testclient import TestClient
from helpers import make
from test_backup import make_client, manifest, restore, valid_db_bytes, zip_bytes

from mrscholar_backend.api.papers import library_router, papers_router
from mrscholar_backend.app import create_app
from mrscholar_backend.config import Settings
from mrscholar_backend.export import backup as bk
from mrscholar_backend.research import download, pdfstore

PUBLIC = "93.184.216.34"
PUBLIC2 = "93.184.216.35"
HDR = {"Content-Type": "application/pdf"}


def pdf(tag: str = "a") -> bytes:
    return b"%PDF-1.4\n" + tag.encode() * 50 + b"\n%%EOF\n"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- a. sweep + threadpool


def test_sweep_removes_only_stale_incoming_files(tmp_path):
    folder = pdfstore.folder(tmp_path)
    folder.mkdir(parents=True)
    old = folder / ".incoming-0123456789abcdef.tmp"
    new = folder / ".incoming-fedcba9876543210.tmp"
    keep = folder / f"{sha(b'x')}.pdf"
    odd = folder / ".incoming-notours.tmp"
    for f in (old, new, keep, odd):
        f.write_bytes(b"x")
    past = time.time() - 3600
    os.utime(old, (past, past))
    os.utime(odd, (past, past))
    target = tmp_path / "victim"
    target.write_bytes(b"x")
    link = folder / ".incoming-aaaaaaaaaaaaaaaa.tmp"
    link.symlink_to(target)
    os.utime(link, (past, past), follow_symlinks=False)
    assert pdfstore.sweep_incoming(tmp_path) == 1
    assert not old.exists() and new.exists() and keep.exists() and odd.exists()
    assert link.is_symlink() and target.exists()
    assert pdfstore.sweep_incoming(tmp_path / "missing") == 0


@pytest.fixture
def web(api):
    for r in (papers_router, library_router):
        api.app.include_router(r)
    api.data = api.app.state.settings.data_dir
    return api


def upload(web, path, body: bytes):
    return web.post(path, content=body, headers={"Content-Type": "application/pdf"})


def test_upload_disk_writes_leave_the_event_loop(web, monkeypatch):
    import asyncio

    on_loop: list[bool] = []
    real = pdfstore.PdfSink.write

    def spy(self, chunk):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
        return real(self, chunk)

    monkeypatch.setattr(pdfstore.PdfSink, "write", spy)
    r = upload(web, "/library/papers/import-pdf?title=T", pdf())
    assert r.status_code == 201, r.text
    assert on_loop and not any(on_loop)


def test_invalid_upload_leaves_no_temp_file(web):
    r = upload(web, "/library/papers/import-pdf?title=T", b"not a pdf at all")
    assert r.status_code == 422
    assert not list(pdfstore.folder(web.data).glob(".incoming-*"))


# ---------------------------------------------------------------- b. release/attach race


def test_concurrent_release_and_attach_of_same_sha_keeps_the_file(web, monkeypatch):
    body = pdf("race")
    one = upload(web, "/library/papers/import-pdf?title=One", body).json()["paper_id"]
    two = make(web, "/papers", title="Two")["id"]
    path = pdfstore.path_for(web.data, sha(body))
    real = pdfstore.remove_file

    def slow_remove(data_dir, s):
        time.sleep(0.2)  # widen the window between "nobody refers to it" and the delete
        real(data_dir, s)

    monkeypatch.setattr(pdfstore, "remove_file", slow_remove)
    results: dict[str, int] = {}

    def delete():
        results["delete"] = web.delete(f"/library/papers/{one}/pdf").status_code

    def attach():
        time.sleep(0.05)
        results["attach"] = upload(web, f"/library/papers/{two}/pdf", body).status_code

    threads = [threading.Thread(target=delete), threading.Thread(target=attach)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert results == {"delete": 204, "attach": 201}
    assert web.get(f"/library/papers/{two}/pdf").status_code == 200
    assert path is not None and path.read_bytes() == body


def test_file_survives_while_another_paper_still_refers_to_it(web):
    body = pdf("shared")
    one = upload(web, "/library/papers/import-pdf?title=One", body).json()["paper_id"]
    two = make(web, "/papers", title="Two")["id"]
    assert upload(web, f"/library/papers/{two}/pdf", body).status_code == 201
    assert web.delete(f"/library/papers/{one}/pdf").status_code == 204
    assert web.get(f"/library/papers/{two}/pdf").content == body
    assert web.delete(f"/library/papers/{two}/pdf").status_code == 204
    assert not pdfstore.path_for(web.data, sha(body)).exists()


def test_attach_to_missing_paper_does_not_leak_a_file(web):
    body = pdf("leak")
    one = make(web, "/papers", title="Gone")["id"]
    assert upload(web, f"/library/papers/{one}/pdf", body).status_code == 201
    web.delete(f"/library/papers/{one}/pdf")
    assert upload(web, "/library/papers/999999/pdf", body).status_code == 404
    assert not list(pdfstore.folder(web.data).glob("*.pdf"))


# ---------------------------------------------------------------- c. address fallback


def run_download(addresses, handler):
    seen: list[str] = []

    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.host)
        return handler(req)

    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        sink = pdfstore.PdfSink(Path(d))
        try:
            download.download_pdf(
                "https://repo.example.org/p.pdf",
                sink,
                transport=httpx.MockTransport(h),
                resolver=lambda host, port: addresses,
            )
            sink.finish()
        except Exception:
            sink.abort()
            raise
    return seen


def ok(req):
    return httpx.Response(200, content=pdf(), headers=HDR)


def test_download_falls_back_to_next_address_on_connect_failure():
    def handler(req):
        if req.url.host == PUBLIC:
            raise httpx.ConnectError("refused")
        return ok(req)

    assert run_download([PUBLIC, PUBLIC2], handler) == [PUBLIC, PUBLIC2]


def test_download_fails_when_every_address_refuses():
    def handler(req):
        raise httpx.ConnectError("refused")

    with pytest.raises(download.DownloadError, match="connect"):
        run_download([PUBLIC, PUBLIC2], handler)


def test_download_does_not_try_another_address_after_http_error():
    def handler(req):
        return httpx.Response(503)

    seen: list[str] = []
    with pytest.raises(download.DownloadError):
        seen = run_download([PUBLIC, PUBLIC2], handler)
    assert seen == []  # raised before returning; count requests separately
    calls: list[str] = []

    def counting(req):
        calls.append(req.url.host)
        return httpx.Response(503)

    with pytest.raises(download.DownloadError):
        run_download([PUBLIC, PUBLIC2], counting)
    assert calls == [PUBLIC]


@pytest.mark.parametrize(
    "addresses",
    [
        [PUBLIC, "10.0.0.5"],
        ["10.0.0.5", PUBLIC],
        [PUBLIC, "127.0.0.1"],
        [PUBLIC, "169.254.169.254"],
        [PUBLIC, "::1"],
        [PUBLIC, "::ffff:192.168.1.1"],
    ],
)
def test_download_never_connects_when_any_address_is_private(addresses):
    calls: list[str] = []

    def handler(req):
        calls.append(req.url.host)
        return ok(req)

    with pytest.raises(download.DownloadError, match="blocked"):
        run_download(addresses, handler)
    assert calls == []


# ---------------------------------------------------------------- d. PDFs in backups


def put_pdf(data_dir, body: bytes) -> str:
    folder = pdfstore.folder(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    s = sha(body)
    (folder / f"{s}.pdf").write_bytes(body)
    return s


def test_backup_includes_pdfs_and_restore_brings_them_back(tmp_path):
    body = pdf("kept")
    with make_client(tmp_path / "src") as src:
        s = put_pdf(tmp_path / "src", body)
        (pdfstore.folder(tmp_path / "src") / ".incoming-0123456789abcdef.tmp").write_bytes(b"x")
        (pdfstore.folder(tmp_path / "src") / "notes.txt").write_bytes(b"x")
        archive = src.post("/backup").content
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        assert sorted(zf.namelist()) == sorted([bk.MANIFEST_NAME, bk.DB_NAME, f"papers/{s}.pdf"])
    with make_client(tmp_path / "fresh") as fresh:
        r = restore(fresh, archive)
        assert r.status_code == 200, r.text
    assert (pdfstore.folder(tmp_path / "fresh") / f"{s}.pdf").read_bytes() == body
    assert not list(pdfstore.folder(tmp_path / "fresh").glob(".incoming-*"))


def test_restore_keeps_existing_pdfs(tmp_path):
    with make_client(tmp_path / "d") as c:
        keep = put_pdf(tmp_path / "d", pdf("existing"))
        archive = zip_bytes({bk.DB_NAME: valid_db_bytes(tmp_path), bk.MANIFEST_NAME: manifest()})
        assert restore(c, archive).status_code == 200
    assert (pdfstore.folder(tmp_path / "d") / f"{keep}.pdf").exists()


def bad_archive(tmp_path, members: dict[str, bytes]) -> bytes:
    base = {bk.DB_NAME: valid_db_bytes(tmp_path), bk.MANIFEST_NAME: manifest()}
    return zip_bytes({**base, **members})


GOOD = pdf("good")
GOOD_SHA = sha(GOOD)


@pytest.mark.parametrize(
    "name",
    [
        f"papers/../{GOOD_SHA}.pdf",
        f"../papers/{GOOD_SHA}.pdf",
        f"/papers/{GOOD_SHA}.pdf",
        f"papers/sub/{GOOD_SHA}.pdf",
        f"papers\\{GOOD_SHA}.pdf",
        f"papers/{GOOD_SHA.upper()}.pdf",
        f"papers/{GOOD_SHA[:-1]}.pdf",
        f"papers/{GOOD_SHA}0.pdf",
        f"papers/{GOOD_SHA}.pdf ",
        f"papers/{GOOD_SHA}.PDF",
        "papers/evil.pdf",
        "papers/..",
        f"papers/{GOOD_SHA}.pdf/",
        f"other/{GOOD_SHA}.pdf",
    ],
)
def test_restore_rejects_bad_pdf_names(tmp_path, name):
    with make_client(tmp_path / "d") as c:
        assert restore(c, bad_archive(tmp_path, {name: GOOD})).status_code == 422
    assert (
        not any(pdfstore.folder(tmp_path / "d").glob("*"))
        if (tmp_path / "d" / "papers").exists()
        else True
    )
    assert not (tmp_path / "evil.pdf").exists()


def test_restore_rejects_pdf_with_wrong_hash_or_magic(tmp_path):
    with make_client(tmp_path / "d") as c:
        wrong = bad_archive(tmp_path, {f"papers/{sha(b'other')}.pdf": GOOD})
        assert restore(c, wrong).status_code == 422
        nomagic = b"MZ" + b"x" * 100
        assert (
            restore(c, bad_archive(tmp_path, {f"papers/{sha(nomagic)}.pdf": nomagic})).status_code
            == 422
        )
    papers = pdfstore.folder(tmp_path / "d")
    assert not papers.exists() or not list(papers.iterdir())


def test_restore_rejects_oversized_pdf_entry(tmp_path, monkeypatch):
    monkeypatch.setattr(bk, "MAX_PDF_BYTES", 100)
    big = b"%PDF-" + b"x" * 500
    with make_client(tmp_path / "d") as c:
        r = restore(c, bad_archive(tmp_path, {f"papers/{sha(big)}.pdf": big}))
    assert r.status_code == 422
    papers = pdfstore.folder(tmp_path / "d")
    assert not papers.exists() or not list(papers.iterdir())


def test_restore_rejects_inconsistent_size_header(tmp_path, monkeypatch):
    """A header that lies about the size makes the CRC check fail: 422, nothing installed."""
    big = b"%PDF-" + b"x" * 500
    members = {f"papers/{sha(big)}.pdf": big}
    archive = bad_archive(tmp_path, members)
    monkeypatch.setattr(bk, "MAX_PDF_BYTES", 100)
    real = zipfile.ZipFile.infolist

    def lying(self):
        infos = real(self)
        for i in infos:
            if i.filename.startswith("papers/"):
                i.file_size = 10
        return infos

    monkeypatch.setattr(zipfile.ZipFile, "infolist", lying)
    with make_client(tmp_path / "d") as c:
        assert restore(c, archive).status_code == 422
    papers = pdfstore.folder(tmp_path / "d")
    assert not papers.exists() or not list(papers.iterdir())


def test_restore_rejects_too_many_pdfs_and_total_size(tmp_path, monkeypatch):
    a, b = pdf("1"), pdf("2")
    members = {f"papers/{sha(a)}.pdf": a, f"papers/{sha(b)}.pdf": b}
    archive = bad_archive(tmp_path, members)
    with make_client(tmp_path / "d") as c:
        monkeypatch.setattr(bk, "MAX_PDF_FILES", 1)
        assert restore(c, archive).status_code == 422
        monkeypatch.setattr(bk, "MAX_PDF_FILES", 10)
        monkeypatch.setattr(bk, "MAX_UNCOMPRESSED_BYTES", 4 * 1024 * 1024)
        monkeypatch.setattr(bk, "MAX_PDF_BYTES", 10)
        assert restore(c, archive).status_code == 422


def test_restore_rejects_duplicate_pdf_entries(tmp_path):
    name = f"papers/{GOOD_SHA}.pdf"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(bk.MANIFEST_NAME, manifest())
        zf.writestr(bk.DB_NAME, valid_db_bytes(tmp_path))
        zf.writestr(name, GOOD)
        zf.writestr(name, GOOD)
    with make_client(tmp_path / "d") as c:
        assert restore(c, buf.getvalue()).status_code == 422


def test_backup_endpoints_still_need_auth(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "x", token=TOKEN))
    from mrscholar_backend.api.backup import router

    app.include_router(router)
    with TestClient(app) as c:
        assert c.post("/backup").status_code == 401
