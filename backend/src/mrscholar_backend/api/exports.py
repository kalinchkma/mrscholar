"""Data export: opportunities / applications as CSV and deadlines as an .ics calendar."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import exists, text
from sqlmodel import Session, col, select

from ..export.csv_export import render_csv
from ..export.ics import DeadlineEvent, render_calendar
from ..models import Application, Opportunity, OpportunityDeadline
from .deps import SessionDep
from .opportunities import FiltersDep, build_query, build_reads

router = APIRouter(prefix="/export", tags=["export"])

MAX_ROWS = 50_000
_CHUNK = 500

OPPORTUNITY_COLUMNS = (
    "id",
    "title",
    "type",
    "university",
    "country",
    "fields",
    "degree_levels",
    "funding_type",
    "amount_text",
    "amount_value",
    "amount_currency",
    "intake",
    "app_fee_amount",
    "app_fee_currency",
    "fee_waiver",
    "deadlines",
    "official_url",
    "status",
    "verification",
    "first_seen",
)
APPLICATION_COLUMNS = (
    "id",
    "opportunity_id",
    "opportunity_title",
    "stage",
    "notes",
    "next_deadline",
    "created_at",
    "updated_at",
)


def _csv_response(body: bytes, filename: str) -> Response:
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def _deadline_text(deadlines: list[dict[str, Any]]) -> str:
    parts = []
    for d in deadlines:
        label = d["date"].isoformat() if d["date"] else ("rolling" if d["is_rolling"] else "")
        if d["round"] and label:
            label = f"{label} ({d['round']})"
        if label:
            parts.append(label)
    return "; ".join(parts)


@router.get("/opportunities.csv")
def export_opportunities_csv(
    session: SessionDep,
    f: FiltersDep,
    degree: Annotated[str | None, Query(max_length=100)] = None,
    saved_only: bool = False,
) -> Response:
    """Same filters as GET /opportunities, plus ``degree`` and ``saved_only`` (tracked)."""
    stmt = build_query(f)
    if degree:
        stmt = stmt.where(
            text(
                "EXISTS (SELECT 1 FROM json_each(opportunities.degree_levels) "
                "WHERE json_each.value = :degree_filter)"
            ).bindparams(degree_filter=degree)
        )
    if saved_only:
        stmt = stmt.where(exists().where(Application.opportunity_id == Opportunity.id))
    opps = list(session.exec(stmt.limit(MAX_ROWS)).all())
    rows = []
    for i in range(0, len(opps), _CHUNK):
        for r in build_reads(session, opps[i : i + _CHUNK]):
            rows.append(
                [
                    r["id"],
                    r["title"],
                    r["type"],
                    r["university_name"],
                    r["country"],
                    "; ".join(r["fields"]),
                    "; ".join(r["degree_levels"]),
                    r["funding_type"],
                    r["amount_text"],
                    r["amount_value"],
                    r["amount_currency"],
                    r["intake"],
                    r["app_fee_amount"],
                    r["app_fee_currency"],
                    r["fee_waiver"],
                    _deadline_text(r["deadlines"]),
                    r["official_url"],
                    r["status"],
                    r["verification"],
                    r["first_seen"],
                ]
            )
    return _csv_response(render_csv(OPPORTUNITY_COLUMNS, rows), "opportunities.csv")


@router.get("/applications.csv")
def export_applications_csv(session: SessionDep) -> Response:
    today = datetime.now(UTC).date()
    stmt = (
        select(Application, Opportunity.title)
        .join(Opportunity, col(Opportunity.id) == col(Application.opportunity_id))
        .order_by(col(Application.id))
        .limit(MAX_ROWS)
    )
    pairs = session.exec(stmt).all()
    nxt = _next_deadlines(session, [a.opportunity_id for a, _ in pairs], today)
    rows = [
        [
            a.id,
            a.opportunity_id,
            title,
            a.stage,
            a.notes,
            nxt.get(a.opportunity_id),
            a.created_at,
            a.updated_at,
        ]
        for a, title in pairs
    ]
    return _csv_response(render_csv(APPLICATION_COLUMNS, rows), "applications.csv")


def _next_deadlines(session: Session, opp_ids: list[int], today: Any) -> dict[int, Any]:
    out: dict[int, Any] = {}
    for i in range(0, len(opp_ids), _CHUNK):
        chunk = opp_ids[i : i + _CHUNK]
        for d in session.exec(
            select(OpportunityDeadline)
            .where(
                col(OpportunityDeadline.opportunity_id).in_(chunk),
                col(OpportunityDeadline.date) >= today,
            )
            .order_by(col(OpportunityDeadline.date))
        ):
            out.setdefault(d.opportunity_id, d.date)
    return out


@router.get("/deadlines.ics")
def export_deadlines_ics(
    session: SessionDep,
    scope: Literal["tracked", "saved", "all"] = "tracked",
) -> Response:
    """Deadlines as all-day events. ``tracked`` and ``saved`` both mean opportunities that
    have an application (the app has no separate saved flag); ``all`` is every opportunity."""
    stmt = (
        select(OpportunityDeadline, Opportunity)
        .join(Opportunity, col(Opportunity.id) == col(OpportunityDeadline.opportunity_id))
        .where(col(OpportunityDeadline.date).is_not(None))
        .order_by(col(OpportunityDeadline.date), col(OpportunityDeadline.id))
        .limit(MAX_ROWS)
    )
    if scope != "all":
        stmt = stmt.where(exists().where(Application.opportunity_id == Opportunity.id))
    events = []
    for d, o in session.exec(stmt):
        if d.date is None:
            continue
        summary = f"Deadline: {o.title}" + (f" ({d.round})" if d.round else "")
        events.append(
            DeadlineEvent(
                uid=f"deadline-{d.id}@mrscholar.local",
                day=d.date,
                summary=summary,
                description=d.note or "",
                url=o.official_url,
            )
        )
    return Response(
        content=render_calendar(events),
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="deadlines.ics"',
            "Cache-Control": "no-store",
        },
    )
