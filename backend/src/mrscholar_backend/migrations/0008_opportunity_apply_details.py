"""Opportunity detail columns filled at collect time: how to apply, apply link, duration.

Additive and nullable: existing rows stay valid and are filled by later collect runs.
"""

VERSION = 8

COLUMNS = ("how_to_apply", "apply_url", "duration")

STATEMENTS = [f"ALTER TABLE opportunities ADD COLUMN {name} TEXT" for name in COLUMNS]

DOWNGRADE_STATEMENTS = [f"ALTER TABLE opportunities DROP COLUMN {name}" for name in COLUMNS]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)


def downgrade(conn) -> None:
    """Manual rollback (the runner is forward-only; used by tests and for recovery)."""
    for statement in DOWNGRADE_STATEMENTS:
        conn.execute(statement)
