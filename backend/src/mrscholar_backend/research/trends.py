"""Research trends from OpenAlex: works per primary topic and year inside a field.

One request per (field, year): ``/works?filter=primary_topic.field.id:<id>,publication_year:<y>
&group_by=primary_topic.id`` answers ``{"group_by": [{"key", "key_display_name", "count"}]}``.
Growth of a topic in year ``y`` is ``(count[y] - count[y-1]) / max(count[y-1], 1)`` and is only
stored when year ``y-1`` was fetched too. Every run has a hard request budget.
"""

import re
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.engine import Engine
from sqlmodel import Session, col, select

from ..models import DiscoveryRun, TrendTopic
from ..professors.openalex import OpenAlexClient, OpenAlexError, short_id

FIELD_ID = re.compile(r"[0-9]{1,5}")
MAX_FIELDS = 10
MAX_YEARS = 6
DEFAULT_BUDGET_KEYLESS = 60
DEFAULT_BUDGET_KEYED = 300
MAX_GROUPS = 200
_TOPIC_ID = re.compile(r"T\d{1,9}")


class BudgetExceeded(Exception):
    """The per-run OpenAlex request budget is used up."""


class BudgetedClient(OpenAlexClient):
    """OpenAlex client that counts real requests (retries included, cache hits not) and refuses
    to go past ``max_requests``. ``max_requests=None`` picks the default for keyless / keyed."""

    def __init__(self, *, max_requests: int | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self.has_key = self._api_key is not None
        if max_requests is None:
            max_requests = DEFAULT_BUDGET_KEYED if self.has_key else DEFAULT_BUDGET_KEYLESS
        self.max_requests = max(0, int(max_requests))
        self.requests_made = 0
        self._topic_memo: dict[str, list[str]] = {}

    def _wait_turn(self) -> None:
        if self.requests_made >= self.max_requests:
            raise BudgetExceeded
        self.requests_made += 1
        super()._wait_turn()

    def topic_ids(self, query: str, limit: int = 3) -> list[str]:
        key = f"{limit}:{query}"
        if key not in self._topic_memo:
            self._topic_memo[key] = super().topic_ids(query, limit)
        return self._topic_memo[key]


def make_client(
    *,
    max_requests: int | None,
    mailto: str | None = None,
    cache_dir: Any = None,
    transport: httpx.BaseTransport | None = None,
    min_interval: float = 0.1,
    sleep: Callable[[float], None] = time.sleep,
) -> BudgetedClient:
    return BudgetedClient(
        max_requests=max_requests,
        transport=transport,
        mailto=mailto,
        cache_dir=cache_dir,
        min_interval=min_interval,
        sleep=sleep,
    )


def parse_groups(data: dict[str, Any]) -> list[tuple[str, str, int]]:
    """(topic short id, name, works count) from a group_by answer; malformed rows are skipped."""
    groups = data.get("group_by")
    if not isinstance(groups, list):
        raise OpenAlexError("OpenAlex returned an unexpected document")
    out: list[tuple[str, str, int]] = []
    for g in groups[:MAX_GROUPS]:
        if not isinstance(g, dict):
            continue
        tid = short_id(g.get("key"))
        name = g.get("key_display_name")
        count = g.get("count")
        if (
            not tid
            or not _TOPIC_ID.fullmatch(tid)
            or not isinstance(name, str)
            or isinstance(count, bool)
            or not isinstance(count, int)
            or count < 0
        ):
            continue
        name = " ".join(name.replace("\x00", " ").split())[:200]
        if name:
            out.append((tid, name, count))
    return out


def resolve_field_ids(client: OpenAlexClient, names: Sequence[str]) -> list[str]:
    """Map field names (``"Computer Science"``) to OpenAlex field ids via /fields, 1 call each."""
    ids: list[str] = []
    for name in names:
        data = client.get("fields", {"search": name, "per_page": "1", "select": "id"})
        res = data.get("results")
        if isinstance(res, list) and res and isinstance(res[0], dict):
            fid = short_id_numeric(res[0].get("id"))
            if fid and fid not in ids:
                ids.append(fid)
    return ids


def vocab_field_ids(names: Sequence[str]) -> tuple[list[str], list[str]]:
    """Match free-text field names against the bundled OpenAlex field list without a request.

    A name matches when it equals a field name or contains one ("Computer Science and
    Engineering" -> Computer Science), ignoring case. Returns (ids, names left unmatched).
    """
    from ..vocab_data import FIELDS

    known = [(str(f["name"]).lower(), str(f["id"])) for f in FIELDS]
    ids: list[str] = []
    rest: list[str] = []
    for name in names:
        low = name.strip().lower()
        hit = next((i for n, i in known if n == low), None) or next(
            (i for n, i in known if n in low), None
        )
        if hit is None:
            rest.append(name)
        elif hit not in ids:
            ids.append(hit)
    return ids, rest


def resolve_profile_fields(client: OpenAlexClient, names: Sequence[str]) -> list[str]:
    """Field ids for profile field names: the bundled list first, OpenAlex /fields for the rest."""
    ids, rest = vocab_field_ids(names)
    if rest:
        ids += [i for i in resolve_field_ids(client, rest) if i not in ids]
    return ids[:MAX_FIELDS]


def last_full_year(now: datetime | None = None) -> int:
    """The newest calendar year with complete counts (the current year is still filling up)."""
    return (now or datetime.now(UTC)).year - 1


def short_id_numeric(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    tail = value.rstrip("/").rsplit("/", 1)[-1]
    return tail if FIELD_ID.fullmatch(tail) else None


def _store(
    session: Session,
    field_id: str,
    counts: dict[int, list[tuple[str, str, int]]],
    now: datetime,
) -> int:
    """Upsert rows of one field for every fetched year. Returns the number of new rows."""
    added = 0
    previous: dict[int, dict[str, int]] = {
        y: {tid: c for tid, _n, c in rows} for y, rows in counts.items()
    }
    for year, rows in sorted(counts.items()):
        before = previous.get(year - 1)
        for tid, name, count in rows:
            growth = (
                None
                if before is None
                else (count - before.get(tid, 0)) / max(before.get(tid, 0), 1)
            )
            row = session.exec(
                select(TrendTopic).where(
                    TrendTopic.field_id == field_id,
                    TrendTopic.topic_id == tid,
                    TrendTopic.year == year,
                )
            ).first()
            if row is None:
                row = TrendTopic(
                    field_id=field_id, topic_id=tid, topic_name=name, year=year, works_count=count
                )
                added += 1
            row.topic_name = name
            row.works_count = count
            row.growth = growth
            row.computed_at = now
            session.add(row)
    return added


def _compute_sync(
    engine: Engine,
    client: BudgetedClient,
    field_ids: Sequence[str],
    years: Sequence[int],
    now: datetime,
) -> DiscoveryRun:
    run = DiscoveryRun(kind="trends", target=",".join(field_ids)[:200], status="running")
    with Session(engine) as session:
        session.add(run)
        session.commit()
        session.refresh(run)
        status, error = "ok", None
        found = added = 0
        try:
            for fid in field_ids:
                counts: dict[int, list[tuple[str, str, int]]] = {}
                for y in sorted(set(years)):
                    data = client.get(
                        "works",
                        {
                            "filter": f"primary_topic.field.id:{fid},publication_year:{y}",
                            "group_by": "primary_topic.id",
                        },
                    )
                    counts[y] = parse_groups(data)
                    found += len(counts[y])
                added += _store(session, fid, counts, now)
                session.commit()
        except BudgetExceeded:
            session.rollback()
            status, error = "partial", "request budget used up"
        except OpenAlexError as exc:
            session.rollback()
            status, error = "error", str(exc)[:200]
        except Exception:
            session.rollback()
            status, error = "error", "unexpected error"
        run = session.get(DiscoveryRun, run.id) or run
        run.status, run.error = status, error
        run.found, run.added = found, added
        run.finished_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(run)
        session.commit()
        session.refresh(run)
        session.expunge(run)
        return run


async def compute_trends(
    engine: Engine,
    field_ids: Sequence[str],
    years: Sequence[int],
    *,
    client: BudgetedClient,
    now: datetime | None = None,
) -> DiscoveryRun:
    """Fetch and store topic counts for each field and year; records DiscoveryRun(kind="trends").

    ``client`` carries the request budget. The blocking work runs in a worker thread.
    """
    fields = [f for f in dict.fromkeys(field_ids) if FIELD_ID.fullmatch(f)][:MAX_FIELDS]
    ys = sorted({y for y in years if isinstance(y, int) and 1900 <= y <= 2200})[-MAX_YEARS:]
    if not fields or not ys:
        raise ValueError("need at least one valid field id and year")
    when = (now or datetime.now(UTC)).replace(tzinfo=None)
    return await run_in_threadpool(_compute_sync, engine, client, fields, ys, when)


def top_growing(
    session: Session, field_id: str | list[str] | None, limit: int, offset: int = 0
) -> list[TrendTopic]:
    """Cached topics ordered by growth, using the newest year with growth in each field."""
    latest = {
        f: y
        for f, y in session.exec(
            select(TrendTopic.field_id, _max_year())
            .where(col(TrendTopic.growth).is_not(None))
            .group_by(TrendTopic.field_id)
        ).all()
    }
    if field_id is not None:
        wanted = {field_id} if isinstance(field_id, str) else set(field_id)
        latest = {k: v for k, v in latest.items() if k in wanted}
    rows: list[TrendTopic] = []
    for f, y in latest.items():
        rows += session.exec(
            select(TrendTopic)
            .where(TrendTopic.field_id == f, TrendTopic.year == y)
            .where(col(TrendTopic.growth).is_not(None))
            .order_by(col(TrendTopic.growth).desc(), col(TrendTopic.works_count).desc())
            .limit(offset + limit)
        ).all()
    rows.sort(key=lambda r: (-(r.growth or 0.0), -r.works_count, r.topic_id))
    return rows[offset : offset + limit]


def _max_year() -> Any:
    from sqlalchemy import func

    return func.max(TrendTopic.year)
