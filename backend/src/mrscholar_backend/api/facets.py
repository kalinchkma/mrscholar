"""Facets: the distinct values present in the data, with counts, for filter pickers.

Every facet is one bounded, parameterless-text aggregate (the only variable is the bound
``limit``). Counts cover active opportunities / all professors.
"""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, text
from sqlmodel import col, select

from ..models import Opportunity, OpportunitySource, Professor, Source, University
from ..vocab_data import COUNTRIES
from .deps import SessionDep

router = APIRouter(prefix="/facets", tags=["facets"])

_NAME_BY_CODE = {c["code"]: c["name"] for c in COUNTRIES}
Limit = Annotated[int, Query(ge=1, le=200, description="Max values per facet")]


class FacetValue(BaseModel):
    value: str
    count: int
    label: str | None = None


class OpportunityFacets(BaseModel):
    types: list[FacetValue]
    countries: list[FacetValue]
    fields: list[FacetValue]
    funding_types: list[FacetValue]
    degree_levels: list[FacetValue]
    sources: list[FacetValue]  # value = source id as text, label = source name


class ProfessorFacets(BaseModel):
    countries: list[FacetValue]
    universities: list[FacetValue]  # value = university id as text, label = name
    topics: list[FacetValue]
    accepting_statuses: list[FacetValue]
    positions: list[FacetValue]


def _label_country(value: str) -> str | None:
    return _NAME_BY_CODE.get(value.upper()) if len(value) == 2 else None


def _column(session, column, *where, limit: int, label=None) -> list[dict]:
    stmt = (
        select(column, func.count())
        .where(col(column).is_not(None), col(column) != "", *where)
        .group_by(column)
        .order_by(func.count().desc(), column)
        .limit(limit)
    )
    return [
        {"value": str(v), "count": int(n), "label": label(str(v)) if label else None}
        for v, n in session.exec(stmt).all()
    ]


_JSON_SQL = {
    "opp_fields": text(
        "SELECT json_each.value AS v, count(*) AS n FROM opportunities, "
        "json_each(opportunities.fields) WHERE opportunities.status = 'active' "
        "AND json_each.type = 'text' AND json_each.value <> '' "
        "GROUP BY json_each.value ORDER BY n DESC, v LIMIT :limit"
    ),
    "opp_degrees": text(
        "SELECT json_each.value AS v, count(*) AS n FROM opportunities, "
        "json_each(opportunities.degree_levels) WHERE opportunities.status = 'active' "
        "AND json_each.type = 'text' AND json_each.value <> '' "
        "GROUP BY json_each.value ORDER BY n DESC, v LIMIT :limit"
    ),
    "prof_topics": text(
        "SELECT json_each.value AS v, count(*) AS n FROM professors, "
        "json_each(professors.topics) WHERE json_each.type = 'text' AND json_each.value <> '' "
        "GROUP BY json_each.value ORDER BY n DESC, v LIMIT :limit"
    ),
}


def _json_values(session, key: str, limit: int) -> list[dict]:
    return [
        {"value": str(v), "count": int(n), "label": None}
        for v, n in session.execute(_JSON_SQL[key], {"limit": limit}).all()
    ]


@router.get("/opportunities", response_model=OpportunityFacets)
def opportunity_facets(session: SessionDep, limit: Limit = 100):
    active = Opportunity.status == "active"
    src_rows = session.exec(
        select(Source.id, Source.name, Source.url, func.count())
        .join(OpportunitySource, OpportunitySource.source_id == Source.id)
        .join(Opportunity, Opportunity.id == OpportunitySource.opportunity_id)
        .where(active)
        .group_by(Source.id)
        .order_by(func.count().desc(), Source.id)
        .limit(limit)
    ).all()
    return {
        "types": _column(session, Opportunity.type, active, limit=limit),
        "countries": _column(
            session, Opportunity.country, active, limit=limit, label=_label_country
        ),
        "fields": _json_values(session, "opp_fields", limit),
        "funding_types": _column(session, Opportunity.funding_type, active, limit=limit),
        "degree_levels": _json_values(session, "opp_degrees", limit),
        "sources": [
            {"value": str(i), "count": int(n), "label": name or url} for i, name, url, n in src_rows
        ],
    }


@router.get("/professors", response_model=ProfessorFacets)
def professor_facets(session: SessionDep, limit: Limit = 100):
    country_rows = session.exec(
        select(University.country, func.count())
        .join(Professor, Professor.university_id == University.id)
        .where(col(University.country).is_not(None), col(University.country) != "")
        .group_by(University.country)
        .order_by(func.count().desc(), University.country)
        .limit(limit)
    ).all()
    uni_rows = session.exec(
        select(University.id, University.name, func.count())
        .join(Professor, Professor.university_id == University.id)
        .group_by(University.id)
        .order_by(func.count().desc(), University.name)
        .limit(limit)
    ).all()
    return {
        "countries": [
            {"value": c, "count": int(n), "label": _label_country(c)} for c, n in country_rows
        ],
        "universities": [{"value": str(i), "count": int(n), "label": nm} for i, nm, n in uni_rows],
        "topics": _json_values(session, "prof_topics", limit),
        "accepting_statuses": _column(session, Professor.accepting_status, limit=limit),
        "positions": _column(session, Professor.position, limit=limit),
    }
