"""GET /vocab: static lists the UI offers in pickers (no network, no database)."""

from fastapi import APIRouter
from pydantic import BaseModel

from ..schemas import FundingType, OpportunityType
from ..vocab_data import COUNTRIES, FIELDS

router = APIRouter(tags=["vocab"])


class IdName(BaseModel):
    id: int
    name: str


class FieldOut(IdName):
    subfields: list[IdName]


class CountryOut(BaseModel):
    code: str
    name: str


class VocabOut(BaseModel):
    fields: list[FieldOut]
    countries: list[CountryOut]
    funding_types: list[str]
    opportunity_types: list[str]


@router.get("/vocab", response_model=VocabOut)
def get_vocab() -> dict:
    return {
        "fields": FIELDS,
        "countries": COUNTRIES,
        "funding_types": [t.value for t in FundingType],
        "opportunity_types": [t.value for t in OpportunityType],
    }
