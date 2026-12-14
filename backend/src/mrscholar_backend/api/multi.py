"""Shared pieces for repeatable (multi-value) query parameters.

Every list is capped at ``MAX_ITEMS`` and validated at the boundary (422 otherwise). Within one
parameter values are OR-ed; different parameters are AND-ed by the endpoints.
"""

import json
from typing import Annotated, Any

from fastapi import HTTPException, Query
from pydantic import AfterValidator, Field, StringConstraints
from sqlalchemy import text

from .. import schemas as s
from ..vocab_data import COUNTRIES, FIELDS

MAX_ITEMS = 50

_BY_CODE = {c["code"]: c["name"] for c in COUNTRIES}
_FIELD_BY_ID = {f["id"]: f for f in FIELDS}
_SUB_BY_ID = {sf["id"]: sf for f in FIELDS for sf in f["subfields"]}

CountryCode = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z]{2}$")]
PosId = Annotated[int, Field(ge=1, le=2_147_483_647)]
Label = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(s._no_nul),
]
CountryText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(s._no_nul),
]
OpenAlexFieldId = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,5}$")]

CAP = Query(max_length=MAX_ITEMS)

CountryCodes = Annotated[list[CountryCode] | None, CAP]
IntIds = Annotated[list[PosId] | None, CAP]
Labels = Annotated[list[Label] | None, CAP]


def country_values(codes: list[str] | None) -> list[str]:
    """Stored spellings to match for ISO codes: the upper-case code and the English name
    (the data holds either)."""
    out: list[str] = []
    for c in codes or []:
        code = c.upper()
        for v in (code, _BY_CODE.get(code)):
            if v and v not in out:
                out.append(v)
    return out


def country_values_loose(values: list[str] | None) -> list[str]:
    """Like ``country_values`` but also accepts country names (kept as given)."""
    out: list[str] = []
    for raw in values or []:
        v = raw.strip()
        if len(v) == 2 and v.upper() in _BY_CODE:
            out += [x for x in country_values([v]) if x not in out]
        elif v and v not in out:
            out.append(v)
    return out


def field_names(field_ids: list[int] | None, subfield_ids: list[int] | None) -> list[str]:
    """Lower-cased names (and id strings) the given vocab ids stand for. A field also stands
    for its subfields. Raises (HTTP 422) for an id the vocabulary does not know."""
    names: list[str] = []

    def add(*vals: Any) -> None:
        for v in vals:
            v = str(v).lower()
            if v not in names:
                names.append(v)

    for fid in field_ids or []:
        f = _FIELD_BY_ID.get(fid)
        if f is None:
            raise HTTPException(status_code=422, detail=f"unknown field id {fid}")
        add(f["name"], fid, *(sf["name"] for sf in f["subfields"]))
    for sid in subfield_ids or []:
        sf = _SUB_BY_ID.get(sid)
        if sf is None:
            raise HTTPException(status_code=422, detail=f"unknown subfield id {sid}")
        add(sf["name"], sid)
    return names


# Static statements: values only ever travel as the bound JSON parameter.
_ANY_SQL = {
    "opportunities.fields": text(
        "EXISTS (SELECT 1 FROM json_each(opportunities.fields) WHERE lower(json_each.value) IN "
        "(SELECT value FROM json_each(:vals_fields)))"
    ),
    "opportunities.degree_levels": text(
        "EXISTS (SELECT 1 FROM json_each(opportunities.degree_levels) "
        "WHERE lower(json_each.value) IN (SELECT value FROM json_each(:vals_degrees)))"
    ),
    "professors.topics": text(
        "EXISTS (SELECT 1 FROM json_each(professors.topics) WHERE lower(json_each.value) IN "
        "(SELECT value FROM json_each(:vals_topics)))"
    ),
}
_ANY_PARAM = {
    "opportunities.fields": "vals_fields",
    "opportunities.degree_levels": "vals_degrees",
    "professors.topics": "vals_topics",
}


def json_array_any(column: str, values: list[str]) -> Any:
    """``EXISTS`` clause: some element of the JSON array column (one of the keys above)
    equals, case-insensitively, one of ``values``."""
    return _ANY_SQL[column].bindparams(
        **{_ANY_PARAM[column]: json.dumps([v.lower() for v in values])}
    )
