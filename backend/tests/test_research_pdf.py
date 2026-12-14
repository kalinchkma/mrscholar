"""Open-access PDF download, PDF import, serving and deletion (offline)."""

import hashlib
import json
from pathlib import Path

import httpx
import pytest
from sqlmodel import Session, select
from test_research_api import OA, collection

from mrscholar_backend.api.papers import library_router, papers_router
from mrscholar_backend.collect.guard import BlockedUrl
from mrscholar_backend.models import Paper
from mrscholar_backend.professors.openalex import OpenAlexClient
from mrscholar_backend.research import clients, download, pdfstore
from mrscholar_backend.research.clients import ArxivClient, CoreClient, RateLimiter

FIX = Path(__file__).parent / "fixtures" / "research"
ARXIV = (FIX / "arxiv_feed.xml").read_bytes()
PDF = b"%PDF-1.4\n% metadata doi:10.1234/abc.def-5 end\n" + b"x" * 200 + b"\n%%EOF\n"
SHA = hashlib.sha256(PDF).hexdigest()
PUBLIC = "93.184.216.34"
HDR = {"Content-Type": "application/pdf"}


class Web:
    """Mock internet for downloads: host -> response. Records every request."""

    def __init__(self) -> None:
        self.seen: list[httpx.Request] = []
        self.responses: dict[str, httpx.Response] = {}
        self.oa_pdf_url: str | None = "https://repo.example.org/p.pdf"
        self.core_results: list[dict] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.seen.append(req)
        host = req.headers.get("host", req.url.host)
        if host == "api.openalex.org":
            w = {**OA["W1001"], "best_oa_location": {"pdf_url": self.oa_pdf_url}}
            return httpx.Response(200, json={"meta": {"count": 1}, "results": [w]})
        if host == "export.arxiv.org":
            return httpx.Response(200, content=ARXIV)
        if host == "api.core.ac.uk":
            return httpx.Response(200, json={"results": self.core_results})
        if host in self.responses:
            return self.responses[host]
        return httpx.Response(200, content=PDF, headers=HDR)


@pytest.fixture
def web(api, monkeypatch):
    for r in (papers_router, library_router):
        api.app.include_router(r)
    w = Web()
    t = httpx.MockTransport(w.handler)
    st = api.app.state
    kw = {"transport": t, "min_interval": 0, "limiter": RateLimiter(), "sleep": lambda _s: None}
    st.openalex_client_factory = lambda: OpenAlexClient(
        transport=t, min_interval=0, sleep=lambda _s: None
    )
    st.arxiv_client_factory = lambda: ArxivClient(**kw)
    st.core_client_factory = lambda: CoreClient(**kw)
    st.pdf_download_options = {"transport": t, "resolver": lambda host, port: [PUBLIC]}
    monkeypatch.setattr(clients, "_core_key", "")
    w.api = api
    w.data = api.app.state.settings.data_dir
    return w


def files(w: Web) -> list[str]:
    d = w.data / "papers"
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


def new_paper(w, **fields) -> int:
    with Session(w.api.app.state.engine) as s:
        p = Paper(title=fields.pop("title", "A paper"), **fields)
        s.add(p)
        s.commit()
        return p.id


def put(w, path, body=PDF, ctype="application/pdf", **kw):
    return w.api.post(path, content=body, headers={"Content-Type": ctype}, **kw)


# ---------------------------------------------------------------- import


def test_import_new_paper_stores_by_hash_and_suggests_doi(web):
    cid = collection(web.api)
    r = put(
        web,
        "/library/papers/import-pdf",
        params={"title": "../../etc/passwd", "collection_id": cid},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["sha256"] == SHA and body["size"] == len(PDF) and body["source"] == "import"
    assert body["suggested_doi"] == "10.1234/abc.def-5"
    assert body["path"] == f"papers/{SHA}.pdf"
    assert body["paper"]["title"] == "../../etc/passwd" and body["paper"]["has_pdf"]
    assert files(web) == [f"{SHA}.pdf"]  # nothing named after the title, no temp files left
    assert (web.data / "papers" / f"{SHA}.pdf").read_bytes() == PDF
    members = web.api.get(f"/library/collections/{cid}/papers").json()
    assert members["total"] == 1
    # the DOI is only suggested, never applied
    assert body["paper"]["doi"] is None


def test_serve_and_delete(web):
    pid = put(web, "/library/papers/import-pdf", params={"title": 'Evil "name"\r\n/../x'}).json()[
        "paper_id"
    ]
    r = web.api.get(f"/library/papers/{pid}/pdf")
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    cd = r.headers["content-disposition"]
    assert cd == f'attachment; filename="evil-name-x-{pid}.pdf"'
    assert r.headers["x-content-type-options"] == "nosniff"
    assert web.api.delete(f"/library/papers/{pid}/pdf").status_code == 204
    assert files(web) == []
    assert web.api.get(f"/library/papers/{pid}/pdf").status_code == 404
    assert web.api.delete(f"/library/papers/{pid}/pdf").status_code == 404


def test_attach_to_existing_then_conflict(web):
    pid = new_paper(web)
    r = put(web, f"/library/papers/{pid}/pdf")
    assert r.status_code == 201 and r.json()["paper_id"] == pid
    again = put(web, f"/library/papers/{pid}/pdf")
    assert again.status_code == 409
    assert files(web) == [f"{SHA}.pdf"]


def test_identical_files_are_shared_until_last_reference_is_removed(web):
    a, b = new_paper(web), new_paper(web)
    put(web, f"/library/papers/{a}/pdf")
    put(web, f"/library/papers/{b}/pdf")
    assert files(web) == [f"{SHA}.pdf"]
    web.api.delete(f"/library/papers/{a}/pdf")
    assert files(web) == [f"{SHA}.pdf"]
    web.api.delete(f"/library/papers/{b}/pdf")
    assert files(web) == []


def test_attach_unknown_paper_is_404(web):
    assert put(web, "/library/papers/999/pdf").status_code == 404
    assert files(web) == []


@pytest.mark.parametrize(
    ("body", "ctype", "status"),
    [
        (b"<html>not a pdf</html>", "application/pdf", 422),
        (b"%PDX-1.4 nope", "application/pdf", 422),
        (b"%PD", "application/pdf", 422),
        (b"", "application/pdf", 422),
        (PDF, "text/html", 422),
        (PDF, "application/json", 422),
        (b"\x00" * 10 + PDF, "application/pdf", 422),
    ],
)
def test_import_rejects_non_pdf(web, body, ctype, status):
    pid = new_paper(web)
    assert put(web, f"/library/papers/{pid}/pdf", body, ctype).status_code == status
    assert put(
        web, "/library/papers/import-pdf", body, ctype, params={"title": "t"}
    ).status_code == (status)
    assert files(web) == []  # rejected uploads leave nothing behind
    with Session(web.api.app.state.engine) as s:
        assert len(s.exec(select(Paper)).all()) == 1


def test_octet_stream_with_pdf_magic_is_accepted(web):
    r = put(
        web, "/library/papers/import-pdf", PDF, "application/octet-stream", params={"title": "t"}
    )
    assert r.status_code == 201


def test_oversized_body_is_413(web, monkeypatch):
    monkeypatch.setattr(pdfstore, "MAX_PDF_BYTES", 100)
    pid = new_paper(web)
    assert put(web, f"/library/papers/{pid}/pdf").status_code == 413  # by Content-Length
    assert files(web) == []


def test_sink_stops_streaming_past_the_cap(tmp_path):
    sink = pdfstore.PdfSink(tmp_path, max_bytes=20)
    sink.write(b"%PDF-1.4 ")
    with pytest.raises(pdfstore.PdfRejected) as ei:
        sink.write(b"y" * 50)
    assert ei.value.status == 413
    sink.abort()
    assert list((tmp_path / "papers").iterdir()) == []


def test_sink_rejects_wrong_magic_early(tmp_path):
    sink = pdfstore.PdfSink(tmp_path)
    with pytest.raises(pdfstore.PdfRejected):
        sink.write(b"PK\x03\x04zip")
    sink.abort()


@pytest.mark.parametrize("title", ["", "a\x00b", "x" * 501])
def test_import_title_validation(web, title):
    r = put(web, "/library/papers/import-pdf", params={"title": title})
    assert r.status_code == 422 and files(web) == []
    assert put(web, "/library/papers/import-pdf").status_code == 422


def test_forged_hash_in_database_never_leaves_the_papers_folder(web):
    secret = web.data / "secret.txt"
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.write_text("top secret")
    pid = new_paper(web, pdf_sha256="../secret.txt", pdf_path="../secret.txt")
    assert web.api.get(f"/library/papers/{pid}/pdf").status_code == 404
    web.api.delete(f"/library/papers/{pid}/pdf")
    assert secret.read_text() == "top secret"
    assert pdfstore.path_for(web.data, "../secret.txt") is None
    assert pdfstore.path_for(web.data, "A" * 64) is None


def test_suggest_doi_is_best_effort(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.4 \x00\xff no identifier here")
    assert pdfstore.suggest_doi(f) is None
    f.write_bytes(b"%PDF-1.4 (see https://doi.org/10.5555/AbC.123).")
    assert pdfstore.suggest_doi(f) == "10.5555/abc.123"
    assert pdfstore.suggest_doi(tmp_path / "missing.pdf") is None


# ---------------------------------------------------------------- download


def test_download_from_arxiv_pins_the_checked_address(web):
    pid = new_paper(web, arxiv_id="2001.00001")
    r = web.api.post(f"/library/papers/{pid}/pdf/download")
    assert r.status_code == 201, r.text
    assert r.json()["sha256"] == SHA and r.json()["source"] == "download"
    assert files(web) == [f"{SHA}.pdf"]
    req = web.seen[-1]
    assert req.url.host == PUBLIC  # connected to the address that passed the guard
    assert req.headers["host"] == "arxiv.org" and req.url.path == "/pdf/2001.00001"
    assert req.url.scheme == "https"
    assert web.api.post(f"/library/papers/{pid}/pdf/download").status_code == 409


def test_download_from_openalex_location(web):
    pid = new_paper(web, openalex_id="https://openalex.org/W1001")
    r = web.api.post(f"/library/papers/{pid}/pdf/download")
    assert r.status_code == 201, r.text
    assert web.seen[-1].headers["host"] == "repo.example.org"


def test_download_from_core_location(web, monkeypatch):
    monkeypatch.setattr(clients, "_core_key", "core-sekret-key-12345")
    web.oa_pdf_url = None  # OpenAlex has no location, so CORE is the one asked
    web.core_results = [
        {
            "id": 5,
            "doi": "10.1000/zzz",
            "title": "T",
            "downloadUrl": "https://core.example.org/d.pdf",
        }
    ]
    pid = new_paper(web, doi="10.1000/zzz")
    assert web.api.post(f"/library/papers/{pid}/pdf/download").status_code == 201
    assert web.seen[-1].headers["host"] == "core.example.org"


def test_download_without_open_access_location_is_422(web):
    pid = new_paper(web)
    assert web.api.post(f"/library/papers/{pid}/pdf/download").status_code == 422
    web.oa_pdf_url = None
    pid2 = new_paper(web, openalex_id="https://openalex.org/W1001")
    assert web.api.post(f"/library/papers/{pid2}/pdf/download").status_code == 422
    assert files(web) == []


def test_stored_oa_url_column_is_not_a_download_source(web):
    pid = new_paper(web, oa_url="https://evil.example/x.pdf")
    assert web.api.post(f"/library/papers/{pid}/pdf/download").status_code == 422
    assert web.seen == []


def test_download_unknown_paper_404(web):
    assert web.api.post("/library/papers/999/pdf/download").status_code == 404


def test_download_refuses_private_addresses(web):
    web.api.app.state.pdf_download_options["resolver"] = lambda h, p: ["10.0.0.5"]
    pid = new_paper(web, arxiv_id="2001.00001")
    r = web.api.post(f"/library/papers/{pid}/pdf/download")
    assert r.status_code == 502 and "10.0.0.5" not in r.text
    assert all(u.url.host != "10.0.0.5" for u in web.seen) and files(web) == []


def test_download_refuses_redirects(web):
    web.responses["arxiv.org"] = httpx.Response(
        302, headers={"location": "http://169.254.169.254/latest"}
    )
    pid = new_paper(web, arxiv_id="2001.00001")
    r = web.api.post(f"/library/papers/{pid}/pdf/download")
    assert r.status_code == 502
    assert all(u.url.host != "169.254.169.254" for u in web.seen) and files(web) == []


@pytest.mark.parametrize(
    "resp",
    [
        httpx.Response(200, content=b"<html>login</html>", headers={"Content-Type": "text/html"}),
        httpx.Response(200, content=b"<html>x</html>", headers=HDR),  # wrong magic
        httpx.Response(200, content=b"PK\x03\x04", headers={"Content-Type": "application/zip"}),
        httpx.Response(404),
        httpx.Response(500),
    ],
)
def test_download_rejects_non_pdf_responses(web, resp):
    web.responses["arxiv.org"] = resp
    pid = new_paper(web, arxiv_id="2001.00001")
    assert web.api.post(f"/library/papers/{pid}/pdf/download").status_code == 502
    assert files(web) == []
    with Session(web.api.app.state.engine) as s:
        assert s.get(Paper, pid).pdf_sha256 is None


def test_download_accepts_octet_stream_with_magic(web):
    web.responses["arxiv.org"] = httpx.Response(
        200, content=PDF, headers={"Content-Type": "application/octet-stream"}
    )
    pid = new_paper(web, arxiv_id="2001.00001")
    assert web.api.post(f"/library/papers/{pid}/pdf/download").status_code == 201


def test_download_pdf_unit_checks(tmp_path):
    def ok(url, **kw):
        sink = pdfstore.PdfSink(tmp_path)
        try:
            download.download_pdf(
                url,
                sink,
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(200, content=PDF, headers=HDR)
                ),
                resolver=lambda h, p: [PUBLIC],
                **kw,
            )
        finally:
            sink.abort()

    ok("https://arxiv.org/pdf/2001.00001")
    for bad in (
        "http://arxiv.org/pdf/1",
        "ftp://arxiv.org/x",
        "https://user:pw@arxiv.org/x",
        "https://localhost/x",
        "https://127.0.0.1/x",
        "https://[::1]/x",
        "https://arxiv.org/x\x00.pdf",
        "https://arxiv.org/a b",
        "file:///etc/passwd",
        "",
    ):
        with pytest.raises(download.DownloadError):
            ok(bad)
    with pytest.raises(download.DownloadError, match="blocked"):
        download.download_pdf(
            "https://rebind.example/x",
            pdfstore.PdfSink(tmp_path),
            resolver=lambda h, p: (_ for _ in ()).throw(BlockedUrl("no")),
        )


def test_download_declared_oversize_and_timeout(tmp_path):
    big = httpx.Response(200, content=PDF, headers={**HDR, "Content-Length": str(10**9)})
    sink = pdfstore.PdfSink(tmp_path)
    with pytest.raises(pdfstore.PdfRejected) as ei:
        download.download_pdf(
            "https://arxiv.org/pdf/1",
            sink,
            transport=httpx.MockTransport(lambda r: big),
            resolver=lambda h, p: [PUBLIC],
        )
    assert ei.value.status == 413
    sink.abort()

    def slow(request):
        raise httpx.ConnectTimeout("t")

    sink = pdfstore.PdfSink(tmp_path)
    with pytest.raises(download.DownloadError, match="timed out"):
        download.download_pdf(
            "https://arxiv.org/pdf/1",
            sink,
            transport=httpx.MockTransport(slow),
            resolver=lambda h, p: [PUBLIC],
        )
    sink.abort()


# ---------------------------------------------------------------- auth


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/library/papers/1/pdf"),
        ("get", "/library/papers/1/pdf"),
        ("delete", "/library/papers/1/pdf"),
        ("post", "/library/papers/1/pdf/download"),
        ("post", "/library/papers/import-pdf?title=t"),
    ],
)
def test_pdf_routes_require_token(web, anon, method, path):
    anon.app.include_router(library_router)
    assert anon.request(method.upper(), path, content=PDF).status_code == 401
    forged = {"Authorization": "Bearer forged", "Content-Type": "application/pdf"}
    assert anon.request(method.upper(), path, headers=forged, content=PDF).status_code == 401
    assert not (anon.app.state.settings.data_dir / "papers").exists()


def test_schema_mentions_new_routes(web):
    paths = web.api.app.openapi()["paths"]
    assert "/library/papers/{pid}/pdf" in paths
    json.dumps(paths)
