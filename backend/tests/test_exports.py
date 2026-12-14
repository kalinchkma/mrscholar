from datetime import date

import pytest
from conftest import TOKEN
from fastapi.testclient import TestClient
from helpers import iso, make, opp

from mrscholar_backend.api.exports import router as export_router
from mrscholar_backend.app import create_app
from mrscholar_backend.config import Settings
from mrscholar_backend.export.csv_export import safe_cell
from mrscholar_backend.export.ics import DeadlineEvent, escape_text, fold, render_calendar


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(data_dir=tmp_path / "data", token=TOKEN))
    app.include_router(export_router)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as c:
        yield c


@pytest.mark.parametrize(
    "path", ["/export/opportunities.csv", "/export/applications.csv", "/export/deadlines.ics"]
)
def test_requires_auth(tmp_path, path):
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    app.include_router(export_router)
    with TestClient(app) as c:
        assert c.get(path).status_code == 401
        assert c.get(path, headers={"Authorization": "Bearer forged"}).status_code == 401


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_safe_cell_prefixes(prefix):
    assert safe_cell(f"{prefix}SUM(A1)") == f"'{prefix}SUM(A1)"


def test_safe_cell_plain_and_numbers():
    assert safe_cell("hello") == "hello"
    assert safe_cell(None) == ""
    assert safe_cell(-5.5) == "-5.5"


def _csv(client, path, **params) -> str:
    r = client.get(path, params=params)
    assert r.status_code == 200, r.text
    return r.content.decode("utf-8-sig")


def test_opportunities_csv_filters_and_injection(client):
    opp(client, '=HYPERLINK("http://evil")', country="Germany", degree_levels=["msc"])
    opp(client, 'Normal, with "quotes"', country="France", degree_levels=["phd"])
    r = client.get("/export/opportunities.csv")
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="opportunities.csv"'
    body = r.content.decode("utf-8-sig")
    assert "'=HYPERLINK" in body
    assert '"Normal, with ""quotes"""' in body
    only = _csv(client, "/export/opportunities.csv", country="France")
    assert "Normal" in only and "HYPERLINK" not in only
    deg = _csv(client, "/export/opportunities.csv", degree="msc")
    assert "HYPERLINK" in deg and "Normal" not in deg


def test_opportunities_csv_saved_only_and_bad_filter(client):
    a = opp(client, "Tracked")
    opp(client, "Untracked")
    make(client, "/applications", opportunity_id=a["id"])
    body = _csv(client, "/export/opportunities.csv", saved_only="true")
    assert "Tracked" in body and "Untracked" not in body
    assert client.get("/export/opportunities.csv", params={"type": "bogus"}).status_code == 422


def test_applications_csv(client):
    o = opp(client, "+cmd|calc", deadlines=[{"date": iso(10)}])
    make(client, "/applications", opportunity_id=o["id"], notes="@notes", stage="preparing")
    r = client.get("/export/applications.csv")
    assert "applications.csv" in r.headers["content-disposition"]
    body = r.content.decode("utf-8-sig")
    assert "'+cmd|calc" in body and "'@notes" in body and iso(10) in body


def _unfold(text: str) -> str:
    return text.replace("\r\n ", "")


def test_ics_tracked_vs_all(client):
    a = opp(client, "Tracked", deadlines=[{"date": "2030-03-04", "round": "R1"}])
    opp(client, "Other", deadlines=[{"date": "2030-05-06"}, {"date": None, "is_rolling": True}])
    make(client, "/applications", opportunity_id=a["id"])
    r = client.get("/export/deadlines.ics")
    assert r.headers["content-type"].startswith("text/calendar")
    assert "deadlines.ics" in r.headers["content-disposition"]
    text = r.content.decode()
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    assert text.count("BEGIN:VEVENT") == 1
    assert "DTSTART;VALUE=DATE:20300304" in text and "DTEND;VALUE=DATE:20300305" in text
    assert "DTSTAMP:" in text and "SUMMARY:Deadline: Tracked (R1)" in text
    uid = next(line for line in text.split("\r\n") if line.startswith("UID:"))
    assert uid in client.get("/export/deadlines.ics").content.decode()
    full = client.get("/export/deadlines.ics", params={"scope": "all"}).content.decode()
    assert full.count("BEGIN:VEVENT") == 2
    assert client.get("/export/deadlines.ics", params={"scope": "x"}).status_code == 422


def test_ics_hostile_title_is_escaped_and_folded(client):
    title = "A,B;C\\D\nEND:VEVENT\r\nBEGIN:VEVENT " + "é" * 100
    a = opp(client, title, deadlines=[{"date": "2030-01-02"}], official_url="https://x.test/a")
    make(client, "/applications", opportunity_id=a["id"])
    text = client.get("/export/deadlines.ics").content.decode()
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert "\x00" not in text
    lines = text.split("\r\n")
    assert lines.count("BEGIN:VEVENT") == 1 and lines.count("END:VEVENT") == 1
    assert "SUMMARY:Deadline: A\\,B\\;C\\\\D\\nEND:VEVENT\\nBEGIN:VEVENT" in _unfold(text)
    assert "URL:https://x.test/a\r\n" in text


def test_ics_control_chars_and_hostile_url_dropped():
    assert escape_text("a\x00b\x07c\x7fd") == "abcd"
    ev = DeadlineEvent("u@x", date(2030, 1, 1), "t", url="https://x.test/a b\r\nEND:VCALENDAR")
    text = render_calendar([ev]).decode()
    assert "URL:" not in text and text.count("END:VCALENDAR") == 1


def test_escape_and_fold_helpers():
    assert escape_text("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"
    parts = fold("X:" + "é" * 80)
    assert all(len(p.encode()) <= 75 for p in parts)
    assert parts[1].startswith(" ")
    assert "".join([parts[0]] + [p[1:] for p in parts[1:]]) == "X:" + "é" * 80
