"""GET /vocab: static lists the UI offers in pickers (no network, no database)."""

from fastapi import APIRouter
from pydantic import BaseModel

from .. import schemas as s
from ..vocab_data import COUNTRIES, DEGREE_LEVELS, ENGLISH_TESTS, FIELDS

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


class OptionsOut(BaseModel):
    """Every enumerated value a picker can offer (all lists of strings)."""

    opportunity_types: list[str]
    funding_types: list[str]
    degree_levels: list[str]
    english_tests: list[str]
    opportunity_statuses: list[str]
    verifications: list[str]
    tiers: list[str]
    accepting_statuses: list[str]
    application_stages: list[str]
    funding_needs: list[str]
    outreach_statuses: list[str]
    template_kinds: list[str]
    source_kinds: list[str]
    source_categories: list[str]


def _values(enum: type) -> list[str]:
    return [m.value for m in enum]


@router.get("/vocab", response_model=VocabOut)
def get_vocab() -> dict:
    return {
        "fields": FIELDS,
        "countries": COUNTRIES,
        "funding_types": _values(s.FundingType),
        "opportunity_types": _values(s.OpportunityType),
    }


@router.get("/vocab/options", response_model=OptionsOut)
def get_options() -> dict:
    return {
        "opportunity_types": _values(s.OpportunityType),
        "funding_types": _values(s.FundingType),
        "degree_levels": DEGREE_LEVELS,
        "english_tests": ENGLISH_TESTS,
        "opportunity_statuses": _values(s.OpportunityStatus),
        "verifications": _values(s.Verification),
        "tiers": _values(s.Tier),
        "accepting_statuses": _values(s.AcceptingStatus),
        "application_stages": _values(s.ApplicationStage),
        "funding_needs": _values(s.FundingNeed),
        "outreach_statuses": _values(s.OutreachStatus),
        "template_kinds": _values(s.TemplateKind),
        "source_kinds": _values(s.SourceKind),
        "source_categories": _values(s.SourceCategory),
    }
