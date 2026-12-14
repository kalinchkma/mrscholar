"""CLI: ``python -m mrscholar_backend.collect [--data-dir DIR] [--source KEY|ID] [--offline]``."""

import argparse
import secrets
import sys
import tempfile
from pathlib import Path

from sqlmodel import Session, select

from ..config import Settings
from ..db import create_db_engine, init_db
from ..models import Source
from .engine import RUN_LOCK, SourceOutcome, run_offline, run_online, start_run
from .fetcher import DEFAULT_MIN_INTERVAL, Fetcher
from .registry import ensure_default_sources

# backend/tests/fixtures/collect, next to the source tree (development checkout).
DEFAULT_FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "collect"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m mrscholar_backend.collect",
        description="Collect scholarship and research opportunities from the enabled sources.",
    )
    p.add_argument("--data-dir", type=Path, help="data directory (required unless --offline)")
    p.add_argument("--source", help="only this source: its parser key (e.g. gks) or numeric id")
    p.add_argument("--offline", action="store_true", help="load the saved sample pages, no network")
    p.add_argument("--fixtures-dir", type=Path, default=DEFAULT_FIXTURES)
    p.add_argument("--force", action="store_true", help="re-parse even when a page is unchanged")
    p.add_argument(
        "--min-interval",
        type=float,
        default=DEFAULT_MIN_INTERVAL,
        help="seconds between requests to the same host (minimum 1)",
    )
    return p.parse_args(argv)


def _resolve_source_ids(session: Session, selector: str | None) -> list[int] | None:
    if selector is None:
        return None
    if selector.isdigit():
        row = session.get(Source, int(selector))
    else:
        row = session.exec(select(Source).where(Source.parser_key == selector)).first()
    if row is None or row.id is None:
        raise SystemExit(f"error: no source matches {selector!r}")
    return [row.id]


def _print_outcome(o: SourceOutcome) -> None:
    detail = f"found={o.found} new={o.new} changed={o.changed}"
    if o.error:
        detail = f"error: {o.error}"
    print(f"{o.status:<9} [{o.source_id}] {o.name}  {detail}", flush=True)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if not args.offline and args.data_dir is None:
        print("error: --data-dir is required unless --offline is given", file=sys.stderr)
        return 2
    tmp: tempfile.TemporaryDirectory[str] | None = None
    if args.data_dir is None:
        tmp = tempfile.TemporaryDirectory(prefix="mrscholar-offline-")
        data_dir = Path(tmp.name)
    else:
        data_dir = args.data_dir.expanduser().resolve()
    try:
        engine = create_db_engine(Settings(data_dir=data_dir, token=secrets.token_hex(8)))
        init_db(engine)
        with Session(engine) as session:
            ensure_default_sources(session)
            source_ids = _resolve_source_ids(session, args.source)
        if not RUN_LOCK.acquire(blocking=False):
            print("error: a run is already in progress", file=sys.stderr)
            return 2
        try:
            run_id = start_run(engine)
            if args.offline:
                run = run_offline(
                    engine,
                    run_id,
                    args.fixtures_dir,
                    source_ids=source_ids,
                    force=args.force,
                    on_outcome=_print_outcome,
                )
            else:
                interval = max(args.min_interval, 1.0)
                run = run_online(
                    engine,
                    run_id,
                    fetcher_factory=lambda: Fetcher(min_interval=interval),
                    source_ids=source_ids,
                    force=args.force,
                    on_outcome=_print_outcome,
                )
        finally:
            RUN_LOCK.release()
        print(
            f"run {run.id}: checked={run.sources_checked} new={run.new_count} "
            f"changed={run.changed_count} failed={run.failed_count} (data: {data_dir})"
        )
        engine.dispose()
        return 1 if run.sources_checked and run.failed_count == run.sources_checked else 0
    finally:
        if tmp is not None:
            tmp.cleanup()


if __name__ == "__main__":
    sys.exit(main())
