"""Saved advisor documents (application strategies and statement-of-purpose drafts)."""

VERSION = 10

STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS advisor_documents (
        id INTEGER NOT NULL PRIMARY KEY,
        kind TEXT NOT NULL,
        title TEXT NOT NULL,
        body_md TEXT NOT NULL,
        sources JSON NOT NULL DEFAULT '[]',
        opportunity_id INTEGER REFERENCES opportunities (id) ON DELETE SET NULL,
        created_at DATETIME NOT NULL,
        updated_at DATETIME NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS ix_advisor_documents_kind_created "
    "ON advisor_documents (kind, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_advisor_documents_opportunity_id "
    "ON advisor_documents (opportunity_id)",
]

DOWNGRADE_STATEMENTS = ["DROP TABLE IF EXISTS advisor_documents"]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)


def downgrade(conn) -> None:
    """Manual rollback (the runner is forward-only; used by tests and for recovery)."""
    for statement in DOWNGRADE_STATEMENTS:
        conn.execute(statement)
