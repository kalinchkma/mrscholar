"""GET /library/local-papers: local papers by FTS, year, professor, paging. No network."""

import pytest
from sqlmodel import Session

from mrscholar_backend.models import Paper, Professor, ProfessorPaper


@pytest.fixture
def seeded(api):
    with Session(api.app.state.engine) as s:
        ada = Professor(name="Ada Lovelace")
        bob = Professor(name="Bob 100%_x")
        s.add(ada)
        s.add(bob)
        s.flush()
        papers = [
            Paper(
                title="Quantum widgets",
                year=2022,
                doi="10.1/a",
                oa_url="https://oa.example/a.pdf",
                authors=[{"name": "Ada Lovelace"}],
            ),
            Paper(title="Graph theory basics", year=2020, doi="10.1/b", oa_url="javascript:x"),
            Paper(title="Undated notes", year=None),
        ]
        for p in papers:
            s.add(p)
        s.flush()
        s.add(ProfessorPaper(professor_id=ada.id, paper_id=papers[0].id))
        s.add(ProfessorPaper(professor_id=bob.id, paper_id=papers[1].id))
        s.commit()
    return api


def test_lists_newest_first_with_links(seeded):
    body = seeded.get("/library/local-papers").json()
    assert [i["title"] for i in body["items"]] == [
        "Quantum widgets",
        "Graph theory basics",
        "Undated notes",
    ]
    first = body["items"][0]
    assert first["url"] == "https://oa.example/a.pdf"
    assert first["professors"][0]["name"] == "Ada Lovelace"
    assert first["authors"] == ["Ada Lovelace"]
    assert body["items"][1]["url"] == "https://doi.org/10.1/b"  # unsafe oa_url ignored
    assert body["items"][2]["url"] is None and body["items"][2]["professors"] == []
    assert body["total"] == 3


def test_filters(seeded):
    assert [i["title"] for i in seeded.get("/library/local-papers?q=quantum").json()["items"]] == [
        "Quantum widgets"
    ]
    assert seeded.get("/library/local-papers?q=%22%28%29%20OR%20*").status_code == 200
    assert seeded.get("/library/local-papers?year_from=2021").json()["total"] == 1
    assert seeded.get("/library/local-papers?year_to=2020").json()["total"] == 1
    assert seeded.get("/library/local-papers?professor=lovel").json()["total"] == 1
    assert (
        seeded.get("/library/local-papers?professor=Ad%25").json()["total"] == 0
    )  # LIKE wildcard is escaped
    assert seeded.get("/library/local-papers?professor=100%25_x").json()["total"] == 1
    assert seeded.get("/library/local-papers?professor_id=999").json()["total"] == 0


def test_paging(seeded):
    body = seeded.get("/library/local-papers?limit=2&offset=2").json()
    assert body["total"] == 3 and len(body["items"]) == 1


@pytest.mark.parametrize(
    "qs",
    [
        "q=" + "a" * 201,
        "professor=" + "a" * 101,
        "year_from=1499",
        "year_to=2201",
        "year_from=abc",
        "limit=201",
        "limit=0",
        "offset=-1",
        "professor_id=0",
        "q=a%00b",
    ],
)
def test_rejects_bad_input(seeded, qs):
    assert seeded.get(f"/library/local-papers?{qs}").status_code == 422


def test_requires_token(anon):
    assert anon.get("/library/local-papers").status_code in (401, 403)
