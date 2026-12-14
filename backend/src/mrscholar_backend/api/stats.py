"""Dashboard statistics."""

from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy import text
from sqlmodel import Session

from .. import schemas as s
from .deps import SessionDep

router = APIRouter(prefix="/stats", tags=["stats"])

# Static statements (no user input). Only active opportunities are counted.
_BY_COUNTRY = (
    "SELECT coalesce(country, 'unknown') AS k, count(*) AS n FROM opportunities "
    "WHERE status = 'active' GROUP BY k ORDER BY n DESC, k"
)
_BY_FUNDING = (
    "SELECT funding_type AS k, count(*) AS n FROM opportunities "
    "WHERE status = 'active' GROUP BY k ORDER BY n DESC, k"
)
_BY_MONTH = (
    "SELECT substr(d.date, 1, 7) AS k, count(DISTINCT o.id) AS n FROM opportunities o "
    "JOIN opportunity_deadlines d ON d.opportunity_id = o.id "
    "WHERE o.status = 'active' AND d.date >= :today GROUP BY k ORDER BY k"
)
_FREE_PAID = (
    "SELECT CASE WHEN app_fee_amount = 0 OR fee_waiver = 1 THEN 'free' "
    "WHEN app_fee_amount > 0 THEN 'paid' ELSE 'unknown' END AS k, count(*) AS n "
    "FROM opportunities WHERE status = 'active' GROUP BY k ORDER BY k"
)
_BY_TIER = (
    "SELECT coalesce(u.tier_overall, 'unknown') AS k, count(*) AS n FROM opportunities o "
    "LEFT JOIN universities u ON u.id = o.university_id "
    "WHERE o.status = 'active' GROUP BY k ORDER BY n DESC, k"
)


def _counts(session: Session, sql: str, **params) -> list[s.CountItem]:
    return [s.CountItem(key=str(k), count=n) for k, n in session.execute(text(sql), params)]


@router.get("/summary", response_model=s.SummaryStats)
def summary(session: SessionDep):
    today = datetime.now(UTC).date().isoformat()
    total = session.execute(
        text("SELECT count(*) FROM opportunities WHERE status = 'active'")
    ).scalar_one()
    return s.SummaryStats(
        total_active=total,
        by_country=_counts(session, _BY_COUNTRY),
        by_funding_type=_counts(session, _BY_FUNDING),
        by_deadline_month=_counts(session, _BY_MONTH, today=today),
        free_vs_paid=_counts(session, _FREE_PAID),
        by_tier=_counts(session, _BY_TIER),
    )
