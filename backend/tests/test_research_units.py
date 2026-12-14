import time

from mrscholar_backend.models import Paper
from mrscholar_backend.research import citations, similarity
from mrscholar_backend.research.bibtex import parse_bibtex
from mrscholar_backend.research.ids import find_doi, normalize_doi, normalize_work_id
from mrscholar_backend.research.refcheck import parse_references, title_similarity

BIB = r"""
@comment{ignored}
@string{x = "y"}
@article{ada2020,
  author = {Lovelace, Ada and Stone, Bob and others},
  title = {Graph {Neural} Networks for {M\"uller} Molecules},
  journal = "Journal of " # {Graphs},
  year = 2020,
  doi = {https://doi.org/10.1000/ABC.1},
  keywords = {a; b, c},
}
@book(bk, title={A Book}, year={1999})
"""


def test_bibtex_parses_fields_concatenation_and_accents():
    entries, warnings = parse_bibtex(BIB)
    assert warnings == []
    assert [e.key for e in entries] == ["ada2020", "bk"]
    f = entries[0].fields
    assert f["title"] == "Graph Neural Networks for Müller Molecules"
    assert f["journal"] == "Journal of Graphs"
    assert f["year"] == "2020"
    work = citations.entry_to_work(entries[0])
    assert work["doi"] == "10.1000/abc.1"
    assert work["authors"][0]["name"] == "Ada Lovelace"
    assert [a["name"] for a in work["authors"]] == ["Ada Lovelace", "Bob Stone"]
    assert work["topics"] == ["a", "b", "c"]


def test_bibtex_hostile_inputs_are_bounded():
    start = time.monotonic()
    deep = "@article{k, title = " + "{" * 5000 + "x" + "}" * 5000 + "}"
    entries, warnings = parse_bibtex(deep)
    assert entries == [] and warnings
    unclosed = "@article{k, title = {" * 20_000
    entries, warnings = parse_bibtex(unclosed)
    assert entries == []
    junk = "@article{" * 40_000
    assert parse_bibtex(junk)[0] == []
    assert parse_bibtex("@@@ {{{ ===, ,, @article{ , = }")[0] == []
    assert parse_bibtex("@" * 100_000)[0] == []
    many = "".join(f"@misc{{k{i}, title={{t}}}}\n" for i in range(1000))
    entries, warnings = parse_bibtex(many)
    assert len(entries) == 500 and any("stopped" in w for w in warnings)
    assert parse_bibtex("x" * 500_001)[0] == []
    assert time.monotonic() - start < 10


def test_bibtex_malformed_entry_is_skipped_but_next_is_read():
    text = "@article{bad, title = {unclosed\n@article{good, title = {Fine}}"
    entries, _ = parse_bibtex(text)
    assert [e.key for e in entries] in (["good"], [])
    entries, warnings = parse_bibtex("@article{bad title = oops}\n@misc{good, title={Fine}}")
    assert [e.key for e in entries] == ["good"] and warnings


def test_doi_validation_rejects_anything_that_changes_a_query():
    assert normalize_doi("doi:10.1000/ABC-1") == "10.1000/abc-1"
    assert normalize_doi("https://doi.org/10.1000/x.y") == "10.1000/x.y"
    for bad in [
        "10.1000/a,b",
        "10.1000/a|b",
        "10.1000/a&b=c",
        "10.1000/a b",
        "10.1000/a\x00",
        "10.1000/%2F",
        "10.1000/a#frag",
        "x" * 300,
        "10.1/short",
        "../../etc/passwd",
        "",
        None,
    ]:
        assert normalize_doi(bad) is None, bad
    assert find_doi("see doi 10.1000/x.y, p. 3") == "10.1000/x.y"
    assert normalize_work_id("https://openalex.org/W12") == "W12"
    assert normalize_work_id("W12,W13") is None
    assert normalize_work_id("A12") is None


def paper(**kw):
    base = {
        "title": "Graph neural networks",
        "year": 2020,
        "venue": "J Graphs",
        "doi": "10.1000/a",
        "authors": [{"name": "Ada M. Lovelace", "openalex_id": None}, "Bob Stone"],
    }
    return Paper(**{**base, **kw})


def test_formats():
    p = paper()
    assert citations.format_reference(p, "apa") == (
        "Lovelace, A. M., & Stone, B. (2020). Graph neural networks. J Graphs. "
        "https://doi.org/10.1000/a"
    )
    assert citations.format_reference(p, "ieee") == (
        'A. M. Lovelace and B. Stone, "Graph neural networks," J Graphs, 2020, doi: 10.1000/a.'
    )
    assert citations.format_reference(p, "harvard").startswith(
        "Lovelace, A. M. and Stone, B. (2020) 'Graph neural networks', J Graphs."
    )
    assert citations.format_reference(p, "vancouver") == (
        "Lovelace AM, Stone B. Graph neural networks. J Graphs. 2020. doi:10.1000/a"
    )
    anon = paper(authors=[], year=None, venue=None, doi=None)
    assert "n.d." in citations.format_reference(anon, "apa")


def test_ris_cannot_be_injected_through_newlines():
    p = paper(title="Evil\r\nER  - \r\nTY  - JOUR", abstract="x\nPY  - 1900")
    ris = citations.to_ris([p])
    assert ris.count("ER  - ") == 1
    assert "\nPY  - 1900" not in ris


def test_bibtex_export_escapes_and_keys_are_unique():
    a = paper(title="R&D {50% done}_", doi=None)
    b = paper(title="R&D {50% done}_", doi=None)
    out = citations.to_bibtex([a, b])
    assert "R\\&D 50\\% done\\_" in out
    keys = [ln for ln in out.splitlines() if ln.startswith("@")]
    assert len(set(keys)) == 2
    entries, _ = parse_bibtex(out)
    assert len(entries) == 2


def test_reference_parsing_numbered_and_lines():
    text = (
        '[1] A. Lovelace, "Notes on the engine," J. Eng., 1843. doi:10.1000/abc\n'
        "    continued line\n"
        "[2] Stone, B. (2020). Graph things. Journal.\n"
    )
    refs = parse_references(text)
    assert len(refs) == 2
    assert refs[0].title == "Notes on the engine," or refs[0].title.startswith(
        "Notes on the engine"
    )
    assert refs[0].doi == "10.1000/abc" and refs[0].year == 1843
    assert refs[1].title == "Graph things" and refs[1].year == 2020
    assert len(parse_references("x\n" * 500)) == 50
    assert title_similarity("Graph Neural Networks", "graph neural networks!") == 1.0


def test_similarity_flags_copied_passage_and_ignores_unrelated():
    abstract = (
        "We study graph neural networks that predict molecular properties from atoms and "
        "bonds using message passing over the molecular graph and report strong results"
    )
    docs = [
        similarity.Doc(1, "GNN paper", 2020, abstract),
        similarity.Doc(
            2,
            "Marine biology",
            2011,
            "Coral reefs shelter fish and many small animals in warm seas",
        ),
    ]
    draft = (
        "Intro words here. "
        + abstract.replace("report strong", "show strong")
        + " Then something else entirely follows in this sentence about my own work."
    )
    out = similarity.check_similarity(draft, docs, 0.2)
    assert out["passages"] and out["passages"][0]["paper_id"] == 1
    assert (
        "paraphrase" in out["passages"][0]["suggestion"]
        or "rewrite" in out["passages"][0]["suggestion"]
    )
    assert out["overlap_ratio"] > 0.3
    assert [p["paper_id"] for p in out["papers"]] == [1]
    clean = similarity.check_similarity(
        "Totally original thoughts about tea ceremonies and clocks.", docs
    )
    assert clean["passages"] == [] and clean["papers"] == []
    assert similarity.check_similarity("", docs)["overlap_ratio"] == 0.0


def test_migration_0003_applies_to_existing_v2_database(tmp_path, monkeypatch):
    import sqlite3

    from mrscholar_backend import migrations
    from mrscholar_backend.config import Settings
    from mrscholar_backend.db import create_db_engine

    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    monkeypatch.setattr(migrations, "MIGRATION_MODULES", ["0002_initial_schema"])
    assert migrations.migrate(engine) == 2
    con = sqlite3.connect(s.db_path)
    con.execute("INSERT INTO papers (title, abstract) VALUES ('Old paper', 'kept')")
    con.commit()
    cols = {r[1] for r in con.execute("PRAGMA table_info(papers)")}
    assert "referenced_works" not in cols
    con.close()
    monkeypatch.undo()
    assert migrations.migrate(engine) == migrations.latest_version() >= 3
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    cols = {r[1] for r in con.execute("PRAGMA table_info(papers)")}
    assert {"work_type", "topics", "institutions", "referenced_works"} <= cols
    row = con.execute("SELECT title, abstract, topics, referenced_works FROM papers").fetchone()
    assert row == ("Old paper", "kept", "[]", "[]")
    assert con.execute("SELECT count(*) FROM papers_fts WHERE papers_fts MATCH 'kept'").fetchone()
    con.close()


def test_migration_0004_applies_to_existing_v3_database(tmp_path, monkeypatch):
    import sqlite3

    from mrscholar_backend import migrations
    from mrscholar_backend.config import Settings
    from mrscholar_backend.db import create_db_engine

    s = Settings(data_dir=tmp_path, token="t")
    engine = create_db_engine(s)
    monkeypatch.setattr(
        migrations, "MIGRATION_MODULES", ["0002_initial_schema", "0003_paper_research_fields"]
    )
    assert migrations.migrate(engine) == 3
    con = sqlite3.connect(s.db_path)
    con.execute("INSERT INTO papers (title, abstract) VALUES ('Old paper', 'kept')")
    con.commit()
    cols = {r[1] for r in con.execute("PRAGMA table_info(papers)")}
    assert "pdf_sha256" not in cols
    con.close()
    monkeypatch.undo()
    assert migrations.migrate(engine) == migrations.latest_version() >= 4
    engine.dispose()
    con = sqlite3.connect(s.db_path)
    cols = {r[1] for r in con.execute("PRAGMA table_info(papers)")}
    assert {
        "semantic_scholar_id",
        "core_id",
        "pdf_path",
        "pdf_sha256",
        "pdf_size",
        "pdf_source",
    } <= cols
    row = con.execute("SELECT title, abstract, pdf_sha256, core_id FROM papers").fetchone()
    assert row == ("Old paper", "kept", None, None)
    con.close()
