"""Target universities: the user's choice, or an automatic suggestion when none is stored."""

import json
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlmodel import col, select

from ..collect.discovery.targets import (
    AUTO_COUNT,
    MAX_TARGETS,
    TARGETS_SETTING,
    auto_suggestion,
    effective_target_ids,
)
from ..models import AppSetting, University
from . import multi as mu
from .deps import SessionDep

router = APIRouter(prefix="/targets", tags=["targets"])


class UniversityBrief(BaseModel):
    id: int
    name: str
    country: str | None
    city: str | None
    tier: str | None


class TargetsOut(BaseModel):
    ids: list[int]
    universities: list[UniversityBrief]
    auto: bool


class TargetsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # StrictInt: "5", 5.0 and true are rejected instead of coerced.
    ids: Annotated[list[StrictInt], Field(max_length=MAX_TARGETS)]


def _out(session, ids: list[int], auto: bool) -> dict:
    rows = session.exec(select(University).where(col(University.id).in_(ids))).all()
    by_id = {u.id: u for u in rows}
    return {
        "ids": [i for i in ids if i in by_id],
        "universities": [
            {
                "id": u.id,
                "name": u.name,
                "country": u.country,
                "city": u.city,
                "tier": u.tier_overall,
            }
            for i in ids
            if (u := by_id.get(i)) is not None
        ],
        "auto": auto,
    }


@router.get("/universities/preview", response_model=TargetsOut)
def preview_targets(
    session: SessionDep,
    countries: mu.CountryCodes = None,
    fields: mu.IntIds = None,
    subfields: mu.IntIds = None,
    limit: Annotated[int, Query(ge=1, le=MAX_TARGETS)] = AUTO_COUNT,
):
    """What the automatic selection would pick for these inputs. Nothing is saved.
    Without ``countries`` the active interest profiles' countries are used, as in the real
    automation. ``fields`` / ``subfields`` (vocab ids) rank universities with active
    opportunities in those fields first."""
    names = mu.field_names(fields, subfields)
    ids = auto_suggestion(session, limit, countries, names or None)
    return _out(session, ids, True)


@router.get("/universities", response_model=TargetsOut)
def get_targets(session: SessionDep):
    ids, auto = effective_target_ids(session)
    return _out(session, ids, auto)


@router.put("/universities", response_model=TargetsOut)
def put_targets(body: TargetsIn, session: SessionDep):
    """Store the targets. Duplicates are dropped; unknown ids are a 422. An empty list clears
    the choice, which turns the automatic suggestion back on."""
    ids = list(dict.fromkeys(body.ids))
    if ids:
        have = set(session.exec(select(University.id).where(col(University.id).in_(ids))))
        unknown = [i for i in ids if i not in have]
        if unknown:
            raise HTTPException(status_code=422, detail=f"unknown university ids: {unknown[:5]}")
    row = session.get(AppSetting, TARGETS_SETTING)
    if not ids:
        if row is not None:
            session.delete(row)
            session.commit()
    else:
        value = json.dumps(ids)
        if row is None:
            row = AppSetting(key=TARGETS_SETTING, value=value)
        row.value = value
        session.add(row)
        session.commit()
    eff, auto = effective_target_ids(session)
    return _out(session, eff, auto)
