"""EURAXESS answers 403 to automated clients, so its built-in source starts disabled.

Existing installs: the row is switched off only while it never worked (``last_success`` is
empty). A user who re-enabled it and got results keeps it enabled. New builtin sources are added
at startup by ``ensure_builtin_sources``, not here.
"""

VERSION = 7

STATEMENTS = [
    "UPDATE sources SET enabled = 0 "
    "WHERE parser_key = 'feed_euraxess' AND origin = 'builtin' AND last_success IS NULL",
]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)


def downgrade(conn) -> None:
    """Nothing to undo: the previous enabled flag is not recorded."""
