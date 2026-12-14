"""The OpenAlex API key is sent to OpenAlex only and never leaks into caches or errors."""

import logging
import sys
from pathlib import Path

import httpx
import pytest

from mrscholar_backend import __main__ as entry
from mrscholar_backend.professors import openalex as oa
from mrscholar_backend.professors.openalex import (
    API_KEY_ENV,
    BASE_URL,
    CROSSREF_URL,
    OpenAlexClient,
    OpenAlexError,
)

KEY = "sekret-key-12345"


@pytest.fixture(autouse=True)
def _fresh_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(oa, "_stored_key", "")


def _client(
    monkeypatch: pytest.MonkeyPatch,
    key: str | None,
    seen: list[httpx.Request],
    *,
    base_url: str = BASE_URL,
    cache_dir: Path | None = None,
    status: int = 200,
) -> OpenAlexClient:
    if key is None:
        monkeypatch.delenv(API_KEY_ENV, raising=False)
    else:
        monkeypatch.setenv(API_KEY_ENV, key)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json={"results": []})

    return OpenAlexClient(
        transport=httpx.MockTransport(handler),
        base_url=base_url,
        cache_dir=cache_dir,
        min_interval=0,
        backoff=0,
        sleep=lambda _s: None,
    )


def test_key_added_to_openalex_requests(monkeypatch: pytest.MonkeyPatch):
    seen: list[httpx.Request] = []
    _client(monkeypatch, KEY, seen).get("topics", {"search": "x"})
    assert seen[0].url.params["api_key"] == KEY
    assert seen[0].url.params["search"] == "x"


def test_key_absent_when_unset(monkeypatch: pytest.MonkeyPatch):
    seen: list[httpx.Request] = []
    _client(monkeypatch, None, seen).get("topics", {"search": "x"})
    assert "api_key" not in seen[0].url.params


def test_key_absent_when_blank(monkeypatch: pytest.MonkeyPatch):
    seen: list[httpx.Request] = []
    _client(monkeypatch, "   ", seen).get("topics", {"search": "x"})
    assert "api_key" not in seen[0].url.params


def test_key_not_sent_to_crossref(monkeypatch: pytest.MonkeyPatch):
    seen: list[httpx.Request] = []
    _client(monkeypatch, KEY, seen, base_url=CROSSREF_URL).get("works", {"query": "x"})
    assert "api_key" not in seen[0].url.params
    assert KEY not in str(seen[0].url)


def test_key_not_in_cache_key_or_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    seen: list[httpx.Request] = []
    with_key = _client(monkeypatch, KEY, seen, cache_dir=tmp_path)
    file = with_key._cache_file("topics", {"search": "x"})
    assert file is not None and KEY not in file.name
    with_key.get("topics", {"search": "x"})
    files = list(tmp_path.iterdir())
    assert len(files) == 1
    assert KEY not in files[0].name
    assert KEY not in files[0].read_text("utf-8")
    # Same cache entry with and without a key, so the key never shapes the cache key.
    without = _client(monkeypatch, None, [], cache_dir=tmp_path)
    assert without._cache_file("topics", {"search": "x"}) == file


def test_key_not_in_error_message(monkeypatch: pytest.MonkeyPatch):
    seen: list[httpx.Request] = []
    client = _client(monkeypatch, KEY, seen, status=403)
    with pytest.raises(OpenAlexError) as err:
        client.get("topics", {"search": "x"})
    assert KEY not in str(err.value)
    assert KEY not in repr(err.value)


def test_env_var_removed_and_key_survives_second_client(monkeypatch: pytest.MonkeyPatch):
    import os

    seen: list[httpx.Request] = []
    _client(monkeypatch, KEY, seen)
    assert API_KEY_ENV not in os.environ
    second = OpenAlexClient(
        transport=httpx.MockTransport(lambda r: (seen.append(r), httpx.Response(200, json={}))[1]),
        min_interval=0,
    )
    second.get("topics", {"search": "x"})
    assert seen[-1].url.params["api_key"] == KEY


def test_no_log_record_contains_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv(API_KEY_ENV, KEY)
    entry._setup_logging(tmp_path)
    root = logging.getLogger()
    try:
        _client(monkeypatch, KEY, []).get("topics", {"search": "x"})
        for h in root.handlers:
            h.flush()
        assert KEY not in (tmp_path / "backend.log").read_text("utf-8")
    finally:
        for h in list(root.handlers):
            if isinstance(h, logging.FileHandler) and h.baseFilename.startswith(str(tmp_path)):
                h.close()
                root.removeHandler(h)
        root.handlers = [
            h
            for h in root.handlers
            if not any(isinstance(f, entry.RedactFilter) for f in h.filters)
        ]
        logging.getLogger("httpx").setLevel(logging.NOTSET)
        logging.getLogger("httpcore").setLevel(logging.NOTSET)


def test_redact_filter_masks_api_key():
    f = entry.RedactFilter("topsecretvalue")
    rec = logging.LogRecord(
        "x",
        logging.INFO,
        "p",
        1,
        "GET https://a/b?api_key=SECRET&q=1 and %s",
        ("topsecretvalue",),
        None,
    )
    assert f.filter(rec)
    out = rec.getMessage()
    assert "SECRET" not in out and "topsecretvalue" not in out
    assert "api_key=***&q=1" in out


def test_redact_formatter_masks_traceback_text():
    redactor = entry.RedactFilter("SECRETKEY123")
    fmt = entry.RedactFormatter("%(message)s", redactor)
    try:
        raise RuntimeError("GET https://api.openalex.org/works?api_key=SECRETKEY123 failed")
    except RuntimeError:
        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "boom", None, sys.exc_info())
    out = fmt.format(record)
    assert "SECRETKEY123" not in out
    assert "boom" in out
