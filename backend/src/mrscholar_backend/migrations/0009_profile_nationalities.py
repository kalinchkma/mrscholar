"""Profile keeps a list of nationalities (``nationality`` stays as the first entry).

Add a JSON list column, then backfill it from the existing single value when one is set.
"""

VERSION = 9

STATEMENTS = [
    "ALTER TABLE profile ADD COLUMN nationalities JSON DEFAULT '[]' NOT NULL",
    "UPDATE profile SET nationalities = json_array(trim(nationality)) "
    "WHERE nationality IS NOT NULL AND trim(nationality) <> ''",
]

DOWNGRADE_STATEMENTS = ["ALTER TABLE profile DROP COLUMN nationalities"]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)


def downgrade(conn) -> None:
    """Manual rollback (the runner is forward-only; used by tests and for recovery)."""
    for statement in DOWNGRADE_STATEMENTS:
        conn.execute(statement)
