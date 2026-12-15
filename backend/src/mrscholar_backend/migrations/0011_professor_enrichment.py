"""Professor contact routes, links and publications; keywords become searchable.

Adds columns to ``professors`` (country_code, homepage_url, links, works_count, recent_works,
keywords, enriched_at) and rebuilds ``professors_fts`` with a ``keywords`` column. Every step
checks the current state first, so running it again is harmless.
"""

VERSION = 11

COLUMNS = (
    ("country_code", "TEXT"),
    ("homepage_url", "TEXT"),
    ("links", "JSON NOT NULL DEFAULT '[]'"),
    ("works_count", "INTEGER"),
    ("recent_works", "JSON NOT NULL DEFAULT '[]'"),
    ("keywords", "JSON NOT NULL DEFAULT '[]'"),
    ("enriched_at", "DATETIME"),
)

INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_professors_country_code ON professors (country_code)",
    "CREATE INDEX IF NOT EXISTS ix_professors_citations ON professors (citations)",
)

FTS_STATEMENTS = [
    "DROP TRIGGER IF EXISTS professors_fts_ai",
    "DROP TRIGGER IF EXISTS professors_fts_ad",
    "DROP TRIGGER IF EXISTS professors_fts_au",
    "DROP TABLE IF EXISTS professors_fts",
    """CREATE VIRTUAL TABLE professors_fts USING fts5(
    name, position, department, lab_name, topics, keywords,
    tokenize = 'unicode61 remove_diacritics 2'
)""",
    """CREATE TRIGGER professors_fts_ai AFTER INSERT ON professors BEGIN
    INSERT INTO professors_fts(
        rowid, name, position, department, lab_name, topics, keywords
    ) VALUES (
        new.id,
        coalesce(new.name, ''),
        coalesce(new.position, ''),
        coalesce(new.department, ''),
        coalesce(new.lab_name, ''),
        coalesce(new.topics, ''),
        coalesce(new.keywords, '')
    );
END""",
    """CREATE TRIGGER professors_fts_ad AFTER DELETE ON professors BEGIN
    DELETE FROM professors_fts WHERE rowid = old.id;
END""",
    """CREATE TRIGGER professors_fts_au AFTER UPDATE ON professors BEGIN
    DELETE FROM professors_fts WHERE rowid = old.id;
    INSERT INTO professors_fts(
        rowid, name, position, department, lab_name, topics, keywords
    ) VALUES (
        new.id,
        coalesce(new.name, ''),
        coalesce(new.position, ''),
        coalesce(new.department, ''),
        coalesce(new.lab_name, ''),
        coalesce(new.topics, ''),
        coalesce(new.keywords, '')
    );
END""",
    """INSERT INTO professors_fts(rowid, name, position, department, lab_name, topics, keywords)
    SELECT id, coalesce(name, ''), coalesce(position, ''), coalesce(department, ''),
           coalesce(lab_name, ''), coalesce(topics, ''), coalesce(keywords, '')
    FROM professors""",
]


def _columns(conn, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def upgrade(conn) -> None:
    have = _columns(conn, "professors")
    for name, decl in COLUMNS:
        if name not in have:
            conn.execute(f"ALTER TABLE professors ADD COLUMN {name} {decl}")
    for statement in INDEXES:
        conn.execute(statement)
    if "keywords" not in _columns(conn, "professors_fts"):
        for statement in FTS_STATEMENTS:
            conn.execute(statement)


def downgrade(conn) -> None:
    """Manual rollback (the runner is forward-only; used by tests and for recovery)."""
    conn.execute("DROP INDEX IF EXISTS ix_professors_country_code")
    conn.execute("DROP INDEX IF EXISTS ix_professors_citations")
    for name, _ in COLUMNS:
        conn.execute(f"ALTER TABLE professors DROP COLUMN {name}")
