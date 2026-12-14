import json
import logging

from conftest import TOKEN
from fastapi.testclient import TestClient
from helpers import make
from sqlmodel import Session, select
from test_professors import seeded_prof

from mrscholar_backend import content
from mrscholar_backend.app import create_app
from mrscholar_backend.config import Settings
from mrscholar_backend.models import Template


def builtins(api):
    items = api.get("/templates?page_size=100").json()["items"]
    return [t for t in items if t["built_in"]]


def test_templates_loaded_once_and_user_template_untouched(tmp_path):
    settings = Settings(data_dir=tmp_path / "d", token=TOKEN)
    app = create_app(settings)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as api:
        b = builtins(api)
        assert len(b) == 12
        assert "professor_first_contact_phd" in {t["name"] for t in b}
        mine = make(api, "/templates", kind="other", name="professor_first_contact_phd", body="x")
        assert api.delete(f"/templates/{b[0]['id']}").status_code == 403
    # second startup on the same DB: adds none, changes no user template
    app2 = create_app(settings)
    with TestClient(app2, headers={"Authorization": f"Bearer {TOKEN}"}) as api:
        assert len(builtins(api)) == 12
        assert api.get(f"/templates/{mine['id']}").json()["body"] == "x"
        total = api.get("/templates?page_size=100").json()["total"]
        assert total == 13


def test_content_update_changes_builtin_only(api):
    engine = api.app.state.engine
    with Session(engine) as s:
        row = s.exec(select(Template).where(Template.name == "follow_up")).one()
        row.body = "stale"
        s.add(row)
        s.commit()
        t = [t for t in content.load_templates() if t.id == "follow_up"]
        assert content.sync_builtin_templates(s, t) == 1
        s.refresh(row)
        assert row.body == t[0].body


def test_guides_list_and_get(api):
    items = api.get("/guides").json()
    index = [e for e in json.loads((content.content_dir() / "index.json").read_text())]
    assert {g["id"] for g in items} == {e["id"] for e in index if e["kind"] != "template"}
    assert set(items[0]) == {"id", "title", "stage", "kind", "tags"}
    r = api.get("/guides/stage-a-plan")
    assert r.status_code == 200
    d = r.json()
    assert d["front_matter"]["id"] == "stage-a-plan" and "## Checklist" in d["body"]


def test_guide_negative_ids(api):
    for path in (
        "/guides/../../etc/passwd",
        "/guides/..%2F..%2Fetc%2Fpasswd",
        "/guides/%2e%2e%2f%2e%2e%2fetc%2fpasswd",
        "/guides/stage-a-plan%00",
        "/guides/stage-a-plan%00.md",
        "/guides/nope",
        "/guides/" + "a" * 500,
        "/guides/..",
        "/guides/index",
    ):
        assert api.get(path).status_code in (404, 422), path


def test_guides_need_auth(anon):
    assert anon.get("/guides").status_code == 401
    assert anon.get("/guides/stage-a-plan").status_code == 401
    assert anon.get("/guides", headers={"Authorization": "Bearer forged"}).status_code == 401


def test_malformed_files_skipped_with_log(tmp_path, monkeypatch, caplog):
    root = tmp_path / "c"
    (root / "guides").mkdir(parents=True)
    (root / "templates").mkdir()
    (root / "guides" / "ok.md").write_text('---\nid: "ok"\ntitle: "Ok"\ntags: ["a"]\n---\nbody')
    (root / "guides" / "bad.md").write_text('---\nid: "bad"\ntitle: nope\n---\nbody')
    (root / "guides" / "nofm.md").write_text("no front matter")
    (root / "templates" / "bad.json").write_text("{not json")
    (root / "templates" / "good.json").write_text(
        json.dumps({"id": "good", "kind": "follow_up", "subject": "s", "body": "b"})
    )
    entries = [
        {"id": "ok", "path": "guides/ok.md", "kind": "guide", "title": "Ok", "stage": "A"},
        {"id": "bad", "path": "guides/bad.md", "kind": "guide", "title": "x", "stage": "A"},
        {"id": "nofm", "path": "guides/nofm.md", "kind": "guide", "title": "x", "stage": "A"},
        {"id": "esc", "path": "../../etc/passwd", "kind": "guide", "title": "x", "stage": "A"},
        {"id": "tbad", "path": "templates/bad.json", "kind": "template", "title": "x"},
        {"id": "good", "path": "templates/good.json", "kind": "template", "title": "x"},
    ]
    (root / "index.json").write_text(json.dumps(entries))
    monkeypatch.setenv("MRSCHOLAR_CONTENT_DIR", str(root))
    with caplog.at_level(logging.WARNING):
        app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
        with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as api:
            assert [g["id"] for g in api.get("/guides").json()] == ["ok"]
            assert [t["name"] for t in builtins(api)] == ["good"]
    assert "skipping guide bad" in caplog.text and "skipping template tbad" in caplog.text


def test_missing_content_dir_does_not_crash(tmp_path, monkeypatch):
    monkeypatch.setenv("MRSCHOLAR_CONTENT_DIR", str(tmp_path / "nowhere"))
    monkeypatch.setattr(content, "__file__", str(tmp_path / "x" / "y" / "z" / "w.py"))
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as api:
        assert api.get("/guides").json() == []


def test_draft_from_builtin_template(api):
    p = seeded_prof(api)
    r = api.post(
        f"/professors/{p['id']}/draft-email",
        json={"template_key": "professor_first_contact_phd", "values": {"your_name": "Sam"}},
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert "Sam" in d["body"] and "{professor_name}" not in d["body"]
    assert "Dr. Rätsch" in d["body"]


# ------------------------------------------------------------------ university seed


def test_seed_loaded_idempotent_and_user_data_kept(tmp_path, monkeypatch):
    monkeypatch.delenv("MRSCHOLAR_SEED_DIR")
    settings = Settings(data_dir=tmp_path / "d", token=TOKEN)
    hdr = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(create_app(settings), headers=hdr) as api:
        total = api.get("/universities?page_size=100").json()["total"]
        assert total >= 1000
        eth = api.get("/universities?q=Vienna&page_size=100").json()["items"]
        assert eth and all(len(u["country"]) == 2 for u in eth)
        assert api.get("/universities?country=AT&tier=top&page_size=100").json()["total"] >= 1
        mine = make(api, "/universities", name="My Uni")
        uid = api.get("/universities?q=University of Vienna").json()["items"][0]["id"]
        api.patch(f"/universities/{uid}", json={"enabled": False})
    engine = create_app(settings).state.engine
    assert content.load_university_seed(engine) == 0  # hash unchanged -> skipped
    with TestClient(create_app(settings), headers=hdr) as api:
        assert api.get("/universities?page_size=100").json()["total"] == total + 1
        assert api.get(f"/universities/{uid}").json()["enabled"] is False
        assert api.get(f"/universities/{mine['id']}").status_code == 200


def test_seed_malformed_and_http_website(tmp_path):
    root = tmp_path / "seed"
    root.mkdir()
    good = {
        "ror_id": "https://ror.org/abc",
        "name": "A",
        "country_code": "DE",
        "website": "http://a.de",
    }
    recs = [
        good,
        "junk",
        {"ror_id": "https://ror.org/x" + "y" * 100, "name": "long id"},
        {"ror_id": "https://ror.org/nul", "name": "bad\x00name"},
        {"ror_id": "https://ror.org/big", "name": "n" * 501},
        {"ror_id": "not-ror", "name": "B"},
        {
            "ror_id": "https://ror.org/ok2",
            "name": "C",
            "tier_overall": "weird",
            "tiers_by_field": [],
        },
    ]
    (root / "universities.json").write_text(json.dumps(recs))
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    assert content.load_university_seed(app.state.engine, root) >= 2
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as api:
        a = api.get("/universities?q=A&country=DE").json()["items"]
        assert a[0]["website"] is None and a[0]["country"] == "DE"
        assert api.get("/universities?q=junk").json()["total"] == 0
        c = [
            u
            for u in api.get("/universities?page_size=100&q=C").json()["items"]
            if u["name"] == "C"
        ]
        assert c[0]["tier_overall"] is None


def test_seed_bad_file_does_not_crash(tmp_path):
    root = tmp_path / "seed"
    root.mkdir()
    (root / "universities.json").write_text("{not json")
    app = create_app(Settings(data_dir=tmp_path / "d", token=TOKEN))
    assert content.load_university_seed(app.state.engine, root) == 0
