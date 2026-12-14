"""Automatic discovery contract: source classification, HTTP cache validators, run log, trends.

Reused from the existing ``sources`` table (not duplicated): ``university_id`` (FK to
universities) and ``last_checked`` (the last-checked timestamp).
"""

VERSION = 5

CATEGORIES = (
    "official_body",
    "university_page",
    "job_board",
    "funding_api",
    "professor_lab",
    "paper_source",
    "other",
)
ORIGINS = ("builtin", "auto", "manual")


def _in(values) -> str:
    return ", ".join(f"'{v}'" for v in values)


STATEMENTS = [
    f"ALTER TABLE sources ADD COLUMN category TEXT DEFAULT 'other' NOT NULL "
    f"CHECK (category IN ({_in(CATEGORIES)}))",
    f"ALTER TABLE sources ADD COLUMN origin TEXT DEFAULT 'manual' NOT NULL "
    f"CHECK (origin IN ({_in(ORIGINS)}))",
    "ALTER TABLE sources ADD COLUMN confidence REAL CHECK (confidence IS NULL OR "
    "(confidence >= 0 AND confidence <= 1))",
    "ALTER TABLE sources ADD COLUMN etag TEXT",
    "ALTER TABLE sources ADD COLUMN last_modified TEXT",
    # Backfill: seeded defaults are builtin, everything else was added by the user.
    "UPDATE sources SET origin = 'builtin' WHERE is_default = 1",
    "UPDATE sources SET origin = 'manual' WHERE is_default = 0",
    # Backfill category from existing fields (university link first, then default status).
    "UPDATE sources SET category = 'university_page' WHERE university_id IS NOT NULL "
    "OR parser_key IN ('edinburgh_funding', 'cambridge_funding')",
    "UPDATE sources SET category = 'official_body' WHERE is_default = 1 AND category = 'other'",
    "CREATE INDEX ix_sources_category ON sources (category)",
    "CREATE INDEX ix_sources_origin ON sources (origin)",
    """CREATE TABLE discovery_runs (
    id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    target TEXT,
    started_at DATETIME NOT NULL,
    finished_at DATETIME,
    status TEXT NOT NULL,
    found INTEGER DEFAULT 0 NOT NULL,
    added INTEGER DEFAULT 0 NOT NULL,
    error TEXT,
    PRIMARY KEY (id)
)""",
    "CREATE INDEX ix_discovery_runs_kind_started ON discovery_runs (kind, started_at)",
    """CREATE TABLE trend_topics (
    id INTEGER NOT NULL,
    field_id TEXT NOT NULL,
    topic_id TEXT NOT NULL,
    topic_name TEXT NOT NULL,
    year INTEGER NOT NULL,
    works_count INTEGER NOT NULL,
    growth REAL,
    computed_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_trend_topics_field_topic_year UNIQUE (field_id, topic_id, year)
)""",
]

DOWNGRADE_STATEMENTS = [
    "DROP TABLE trend_topics",
    "DROP TABLE discovery_runs",
    "DROP INDEX ix_sources_origin",
    "DROP INDEX ix_sources_category",
    "ALTER TABLE sources DROP COLUMN last_modified",
    "ALTER TABLE sources DROP COLUMN etag",
    "ALTER TABLE sources DROP COLUMN confidence",
    "ALTER TABLE sources DROP COLUMN origin",
    "ALTER TABLE sources DROP COLUMN category",
]


def upgrade(conn) -> None:
    for statement in STATEMENTS:
        conn.execute(statement)


def downgrade(conn) -> None:
    """Manual rollback (the runner is forward-only; used by tests and for recovery)."""
    for statement in DOWNGRADE_STATEMENTS:
        conn.execute(statement)
