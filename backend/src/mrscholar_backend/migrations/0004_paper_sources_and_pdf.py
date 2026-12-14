"""Paper source ids (Semantic Scholar, CORE) and the stored open-access / imported PDF."""

VERSION = 4

STATEMENTS = [
    "ALTER TABLE papers ADD COLUMN semantic_scholar_id TEXT",
    "ALTER TABLE papers ADD COLUMN core_id TEXT",
    "ALTER TABLE papers ADD COLUMN pdf_path TEXT",
    "ALTER TABLE papers ADD COLUMN pdf_sha256 TEXT",
    "ALTER TABLE papers ADD COLUMN pdf_size INTEGER",
    "ALTER TABLE papers ADD COLUMN pdf_source TEXT",
    "CREATE INDEX ix_papers_semantic_scholar_id ON papers (semantic_scholar_id)",
    "CREATE INDEX ix_papers_core_id ON papers (core_id)",
]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)
