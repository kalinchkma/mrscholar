"""Tiny forward-only migration runner.

Version 1 is the bootstrap state (only ``app_meta`` with ``schema_version``). Each module
listed in ``MIGRATION_MODULES`` defines ``VERSION`` and ``upgrade(conn)`` (a raw
``sqlite3.Connection`` inside an open transaction). Modules are applied in order, each in
its own transaction together with the ``schema_version`` bump, so a failure rolls back
cleanly and a restart retries.

The list is explicit (not discovered) so PyInstaller bundles every module.
"""

import importlib
import logging
from types import ModuleType

from sqlalchemy.engine import Engine

log = logging.getLogger("mrscholar.migrations")

# Module names start with a digit, so they are loaded with importlib.
MIGRATION_MODULES = [
    "0002_initial_schema",
    "0003_paper_research_fields",
    "0004_paper_sources_and_pdf",
    "0005_discovery_contract",
    "0006_profile_funding_types",
    "0007_euraxess_disabled_by_default",
    "0008_opportunity_apply_details",
    "0009_profile_nationalities",
    "0010_advisor_documents",
    "0011_professor_enrichment",
]

BASE_VERSION = 1


def load_migrations() -> list[ModuleType]:
    mods = [importlib.import_module(f"{__name__}.{name}") for name in MIGRATION_MODULES]
    versions = [m.VERSION for m in mods]
    if versions != list(range(BASE_VERSION + 1, BASE_VERSION + 1 + len(mods))):
        raise RuntimeError(f"migration versions must be consecutive from 2, got {versions}")
    return mods


def latest_version() -> int:
    return BASE_VERSION + len(MIGRATION_MODULES)


def migrate(engine: Engine) -> int:
    """Bring the database to the latest schema version. Returns the resulting version."""
    mods = load_migrations()
    raw = engine.raw_connection()
    try:
        conn = raw.driver_connection
        old_isolation = conn.isolation_level
        conn.isolation_level = None  # manual BEGIN/COMMIT so DDL is transactional
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS app_meta (key TEXT NOT NULL PRIMARY KEY, "
                    "value TEXT NOT NULL)"
                )
                conn.execute(
                    "INSERT OR IGNORE INTO app_meta (key, value) VALUES ('schema_version', ?)",
                    (str(BASE_VERSION),),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            current = _current_version(conn)
            if current > latest_version():
                raise RuntimeError(
                    f"database schema {current} is newer than this app ({latest_version()})"
                )
            for mod in mods:
                if mod.VERSION <= current:
                    continue
                conn.execute("BEGIN IMMEDIATE")
                try:
                    # Re-check under the write lock (another process may have migrated).
                    if _current_version(conn) >= mod.VERSION:
                        conn.execute("ROLLBACK")
                        continue
                    mod.upgrade(conn)
                    conn.execute(
                        "UPDATE app_meta SET value = ? WHERE key = 'schema_version'",
                        (str(mod.VERSION),),
                    )
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
                log.info("applied migration %s", mod.__name__)
                current = mod.VERSION
            return _current_version(conn)
        finally:
            conn.isolation_level = old_isolation
    finally:
        raw.close()


def _current_version(conn) -> int:
    row = conn.execute("SELECT value FROM app_meta WHERE key = 'schema_version'").fetchone()
    return int(row[0])
