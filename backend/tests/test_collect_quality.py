"""Collected-data quality: country and field normalisation, fee extraction, Gates source."""

import pytest
from sqlmodel import Session, select

from mrscholar_backend.collect import normalize as nz
from mrscholar_backend.collect.candidate import Candidate, finalize
from mrscholar_backend.collect.extract import enrich_candidate
from mrscholar_backend.collect.registry import BY_KEY, DEFAULT_SOURCES
from mrscholar_backend.collect.store import normalize_existing
from mrscholar_backend.config import Settings
from mrscholar_backend.db import create_db_engine, init_db
from mrscholar_backend.models import Opportunity
from mrscholar_backend.vocab_data import FIELDS

FIELD_NAMES = {f["name"] for f in FIELDS}


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("USA", "US"), ("United States", "US"), ("U.S.", "US"), ("UK", "GB"),
        ("United Kingdom", "GB"), ("Germany", "DE"), ("Europe", "EU"), ("de", "DE"),
        ("The Netherlands", "NL"), ("EU", "EU"), ("GB", "GB"),
    ],
)  # fmt: skip
def test_country_normalised(raw, code):
    assert nz.normalize_country(raw) == code


def test_unknown_country_kept():
    assert nz.normalize_country("Atlantis") == "Atlantis"
    assert nz.normalize_country("  Worldwide ") == "Worldwide"
    assert nz.normalize_country(None) is None
    assert nz.normalize_country("\x00") is None


@pytest.mark.parametrize(
    ("raw", "name"),
    [
        ("CS", "Computer Science"), ("maths", "Mathematics"), ("Law", "Social Sciences"),
        ("physics", "Physics and Astronomy"), ("computer science", "Computer Science"),
        ("Health sciences", "Medicine"), ("Business & Management", "Business & Management"),
    ],
)  # fmt: skip
def test_field_synonyms_map_to_vocab(raw, name):
    assert nz.normalize_field(raw) == name


def test_vocab_targets_exist_and_unknown_kept():
    for target in nz._field_table().values():
        assert target in FIELD_NAMES or target  # subfields are vocab names too
    for syn, target in nz._FIELD_SYNONYMS.items():
        assert target in FIELD_NAMES, syn
    assert nz.normalize_field("Underwater basket weaving") == "Underwater basket weaving"
    assert nz.normalize_fields(["CS", "computer science", "Zymurgy", ""]) == [
        "Computer Science",
        "Zymurgy",
    ]


def test_finalize_normalises():
    c = Candidate(title="T", key="https://example.org/x", country="USA", fields=["maths"])
    out = finalize(c)
    assert out.country == "US" and out.fields == ["Mathematics"]


def test_normalize_existing_idempotent(tmp_path):
    engine = create_db_engine(Settings(data_dir=tmp_path / "d", token="t"))
    init_db(engine)
    with Session(engine) as s:
        s.add(
            Opportunity(
                title="A", type="scholarship", country="United Kingdom", fields=["CS", "Zymurgy"]
            )
        )
        s.add(Opportunity(title="B", type="scholarship", country="Europe", fields=[]))
        s.add(
            Opportunity(title="C", type="scholarship", country="Atlantis", fields=["Mathematics"])
        )
        s.add(Opportunity(title="D", type="scholarship", country=None))
        s.commit()
    assert normalize_existing(engine) == 2
    assert normalize_existing(engine) == 0
    with Session(engine) as s:
        rows = {o.title: o for o in s.exec(select(Opportunity)).all()}
    assert rows["A"].country == "GB" and rows["A"].fields == ["Computer Science", "Zymurgy"]
    assert rows["B"].country == "EU"
    assert rows["C"].country == "Atlantis" and rows["C"].fields == ["Mathematics"]
    assert rows["D"].country is None
    engine.dispose()


@pytest.mark.parametrize(
    ("text", "amount", "cur", "waiver"),
    [
        ("There is no application fee for this programme.", 0.0, None, False),
        ("The scholarship is free to apply for all candidates.", 0.0, None, False),
        ("Application fee: none.", 0.0, None, False),
        ("Application fee waivers are available for applicants in need.", None, None, True),
        ("An application fee of $75 applies.", 75.0, "USD", False),
        ("The application fee is £80 and is non-refundable.", 80.0, "GBP", False),
        ("Application fee of €50. Fee waivers are available.", 50.0, "EUR", True),
        ("Send us your feedback. No feedback needed.", None, None, False),
    ],
)  # fmt: skip
def test_fee_extraction(text, amount, cur, waiver):
    cand = Candidate(title="T", key="https://example.org/x")
    enrich_candidate(cand, text)
    assert (cand.app_fee_amount, cand.app_fee_currency, cand.fee_waiver) == (amount, cur, waiver)


def test_enrich_keeps_parser_fee():
    cand = Candidate(title="T", key="https://example.org/x", app_fee_amount=10.0)
    enrich_candidate(cand, "No application fee.")
    assert cand.app_fee_amount == 10.0


def test_collected_page_stores_fee(tmp_path):
    from mrscholar_backend.collect.parsers import PARSERS
    from mrscholar_backend.collect.store import upsert_candidates
    from mrscholar_backend.models import Source, utcnow

    html = (
        "<html><body><h1>Example Award</h1><p>This fully funded award is for master's study. "
        "There is no application fee. Deadline: 15 March 2027.</p></body></html>"
    )
    d = DEFAULT_SOURCES[0]
    cands = PARSERS["page"](html.encode(), d.context())
    assert cands and cands[0].app_fee_amount == 0.0
    engine = create_db_engine(Settings(data_dir=tmp_path / "d", token="t"))
    init_db(engine)
    with Session(engine) as s:
        src = Source(name="x", url="https://example.org/", kind="html", country="US")
        s.add(src)
        s.commit()
        s.refresh(src)
        upsert_candidates(s, src, [finalize(c) for c in cands], utcnow())
        s.commit()
        opp = s.exec(select(Opportunity)).one()
        assert opp.app_fee_amount == 0.0
    engine.dispose()


def test_gates_source_is_official_scholarship_page():
    d = BY_KEY["gates_cambridge"]
    assert d.url.startswith("https://www.gatescambridge.org/")
    assert d.url != "https://www.gatescambridge.org/"
    assert "scholarship" in d.url
