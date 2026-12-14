"""Export the public data pack: opportunities (+ sources, deadlines) as gzip JSON plus a manifest.

    uv run python scripts/build_datapack.py --data-dir DIR --out-dir OUT [--version YYYY.MM.DD]

Reads ``DIR/mrscholar.sqlite`` read-only with the stdlib only. Writes to OUT:
  mrscholar-datapack-<version>.json.gz   the data (deterministic gzip, mtime 0)
  mrscholar-datapack-<version>.json.gz.sha256   ``<sha256>  <file name>``
  manifest.json                           version, counts, file name, size and sha256
"""

import argparse
import datetime as dt
import gzip
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
DB_NAME = "mrscholar.sqlite"

# Public columns only: local-only state (check times, fail counts, content hashes) is left out.
JSON_COLUMNS = {
    "fields",
    "degree_levels",
    "eligibility",
    "english_tests",
    "documents",
    "extracted_evidence",
}
BOOL_COLUMNS = {"fee_waiver", "is_rolling", "is_default"}
QUERIES = {
    "opportunities": (
        "SELECT id, title, type, university_id, country, description, fields, degree_levels,"
        " funding_type, amount_text, amount_value, amount_currency, intake, eligibility,"
        " english_tests, documents, app_fee_amount, app_fee_currency, fee_waiver,"
        " fee_waiver_text, official_url, status, verification, first_seen, last_checked,"
        " extracted_evidence FROM opportunities ORDER BY id"
    ),
    "deadlines": (
        "SELECT id, opportunity_id, date, round, is_rolling, note"
        " FROM opportunity_deadlines ORDER BY id"
    ),
    "sources": (
        "SELECT id, name, url, kind, country, parser_key, is_default FROM sources ORDER BY id"
    ),
    "opportunity_sources": (
        "SELECT opportunity_id, source_id, found_url FROM opportunity_sources"
        " ORDER BY opportunity_id, source_id"
    ),
}


def _value(column: str, raw: Any) -> Any:
    if raw is None:
        return None
    if column in JSON_COLUMNS and isinstance(raw, str):
        return json.loads(raw)
    if column in BOOL_COLUMNS:
        return bool(raw)
    return raw


def _rows(conn: sqlite3.Connection, sql: str) -> list[dict]:
    cur = conn.execute(sql)
    names = [d[0] for d in cur.description]
    return [{c: _value(c, v) for c, v in zip(names, row, strict=True)} for row in cur]


def export(data_dir: Path) -> dict[str, list[dict]]:
    db = data_dir / DB_NAME
    if not db.is_file():
        raise FileNotFoundError(f"no database at {db}")
    conn = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True)
    try:
        return {key: _rows(conn, sql) for key, sql in QUERIES.items()}
    finally:
        conn.close()


def build(
    data_dir: Path, out_dir: Path, version: str | None = None, now: dt.datetime | None = None
) -> dict[str, Any]:
    now = now or dt.datetime.now(dt.UTC)
    version = version or now.strftime("%Y.%m.%d")
    tables = export(data_dir)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "version": version,
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        **tables,
    }
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"mrscholar-datapack-{version}.json.gz"
    path = out_dir / name
    with path.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
        gz.write(body.encode("utf-8"))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (out_dir / f"{name}.sha256").write_text(f"{digest}  {name}\n", encoding="utf-8")
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "version": version,
        "generated_at": payload["generated_at"],
        "file": name,
        "sha256": digest,
        "bytes": path.stat().st_size,
        "counts": {k: len(v) for k, v in tables.items()},
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build the public MrScholar data pack.")
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--version", help="pack version, default today's UTC date YYYY.MM.DD")
    args = p.parse_args(argv)
    try:
        manifest = build(args.data_dir.expanduser().resolve(), args.out_dir, args.version)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
