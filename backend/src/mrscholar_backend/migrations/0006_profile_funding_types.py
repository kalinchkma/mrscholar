"""Interest profiles accept a list of funding types (replaces the single funding_need).

``funding_need`` stays in the table (old clients keep reading it). Existing rows are
backfilled from it: full_only -> [full]; partial_ok -> [full, partial, tuition_only, stipend];
self_funded_ok -> those plus self_funded.
"""

VERSION = 6

STATEMENTS = [
    "ALTER TABLE interest_profiles ADD COLUMN funding_types JSON DEFAULT '[]' NOT NULL",
    "UPDATE interest_profiles SET funding_types = CASE funding_need "
    "WHEN 'full_only' THEN '[\"full\"]' "
    'WHEN \'self_funded_ok\' THEN \'["full","partial","tuition_only","stipend",'
    '"self_funded"]\' '
    'ELSE \'["full","partial","tuition_only","stipend"]\' END',
]

DOWNGRADE_STATEMENTS = [
    "ALTER TABLE interest_profiles DROP COLUMN funding_types",
]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)


def downgrade(conn) -> None:
    """Manual rollback (the runner is forward-only; used by tests and for recovery)."""
    for statement in DOWNGRADE_STATEMENTS:
        conn.execute(statement)
