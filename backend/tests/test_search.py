import pytest
from helpers import ids, make, opp

from mrscholar_backend.fts import to_match


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("robotics", '"robotics"*'),
        ("machine learning", '"machine"* "learning"*'),
        ('he said "hi"', '"he"* "said"* "hi"*'),
        ("NEAR(a b)", '"NEAR"* "a"* "b"*'),
        ("a AND b OR c NOT d", '"a"* "AND"* "b"* "OR"* "c"* "NOT"* "d"*'),
        ("col:value", '"col"* "value"*'),
        ("(((", None),
        ("***", None),
        ('"', None),
        ("", None),
        ("   ", None),
        ("\x00", None),
        ("naïve café", '"naïve"* "café"*'),
        ("ab-cd", '"ab"* "cd"*'),
    ],
)
def test_to_match(raw, expected):
    assert to_match(raw) == expected


def test_to_match_caps_tokens_and_length():
    out = to_match(" ".join(["w"] * 100))
    assert out.count('"w"*') == 12
    assert to_match("x" * 500) == '"' + "x" * 64 + '"*'


NASTY = [
    '"',
    '""',
    '"unbalanced',
    "(",
    "((a)",
    "a)",
    "*",
    "***",
    "NEAR",
    "NEAR(",
    "NEAR(a b, 5)",
    "a NEAR b",
    "AND",
    "OR",
    "NOT",
    "a OR",
    "title:robotics",
    "{title}: x",
    "^robotics",
    "-robotics",
    "robotics*",
    "'; DROP TABLE opportunities; --",
    "x\x00y",
    "\\",
    "%",
    "_",
    "a" * 200,
]


@pytest.mark.parametrize("path", ["/opportunities", "/professors", "/papers"])
@pytest.mark.parametrize("q", NASTY)
def test_fts_injection_safe(api, path, q):
    opp(api, "Robotics PhD")
    make(api, "/professors", name="Prof Robotics")
    make(api, "/papers", title="Robotics paper")
    r = api.get(path, params={"q": q})
    assert r.status_code == 200, (q, r.text)
    assert "total" in r.json()
    # tables intact
    assert api.get("/opportunities").json()["total"] == 1
    assert api.get("/professors").json()["total"] == 1


def test_opportunity_fts_behaviour(api):
    a = opp(api, "Robotics PhD in Tokyo", description="swarm intelligence", fields=["Robotics"])
    b = opp(api, "Data Science Masters", country="Estonia")
    c = opp(api, "Résumé workshop", type="short_course")

    def q(text):
        return set(ids(api.get("/opportunities", params={"q": text}).json()))

    assert q("robotics") == {a["id"]}
    assert q("ROBOT") == {a["id"]}  # prefix, case-insensitive
    assert q("swarm") == {a["id"]}  # description indexed
    assert q("tokyo robotics") == {a["id"]}  # AND semantics
    assert q("tokyo masters") == set()
    assert q("estonia") == {b["id"]}  # country indexed
    assert q("resume") == {c["id"]}  # diacritics folded
    assert q("NEAR") == set()  # treated as a word, not an operator
    assert q("!!!") == set()  # nothing searchable -> no results, not an error
    assert q("robotics OR masters") == set()  # OR is a plain word
    # combines with structured filters
    r = api.get("/opportunities", params={"q": "robotics", "type": "phd"}).json()
    assert r["total"] == 0
    # index follows updates and deletes
    api.patch(f"/opportunities/{a['id']}", json={"title": "Quantum PhD"})
    assert q("robotics") == {a["id"]}  # still via the fields column
    assert q("quantum") == {a["id"]}
    api.delete(f"/opportunities/{a['id']}")
    assert q("quantum") == set()


def test_q_length_is_limited(api):
    assert api.get("/opportunities", params={"q": "x" * 201}).status_code == 422


def test_professor_and_paper_search(api):
    p = make(api, "/professors", name="Ada Lovelace", department="Mathematics", topics=["engines"])
    make(api, "/professors", name="Bob")
    a = make(
        api, "/papers", title="Analytical engines", abstract="notes on computation", authors=["Ada"]
    )
    make(api, "/papers", title="Unrelated")
    assert ids(api.get("/professors", params={"q": "lovelace"}).json()) == [p["id"]]
    assert ids(api.get("/professors", params={"q": "mathem"}).json()) == [p["id"]]
    assert ids(api.get("/professors", params={"q": "engines"}).json()) == [p["id"]]
    assert ids(api.get("/papers", params={"q": "computation"}).json()) == [a["id"]]
    assert ids(api.get("/papers", params={"q": "ada"}).json()) == [a["id"]]
    api.patch(f"/papers/{a['id']}", json={"abstract": "other"})
    assert api.get("/papers", params={"q": "computation"}).json()["total"] == 0
    api.delete(f"/papers/{a['id']}")
    assert api.get("/papers", params={"q": "analytical"}).json()["total"] == 0
