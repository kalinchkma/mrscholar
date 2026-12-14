"""Research assistant fields on papers: type, topics, institutions, referenced works."""

VERSION = 3

STATEMENTS = [
    "ALTER TABLE papers ADD COLUMN work_type TEXT",
    "ALTER TABLE papers ADD COLUMN topics JSON DEFAULT '[]' NOT NULL",
    "ALTER TABLE papers ADD COLUMN institutions JSON DEFAULT '[]' NOT NULL",
    "ALTER TABLE papers ADD COLUMN referenced_works JSON DEFAULT '[]' NOT NULL",
]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)
