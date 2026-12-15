"""Pydantic request/response schemas (separate from the table models)."""

import datetime as dt
import json
import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    computed_field,
    create_model,
    model_validator,
)
from pydantic.fields import FieldInfo

# ---------------------------------------------------------------- primitive types


def _no_nul(v: str | None) -> str | None:
    # None passes through: PATCH schemas wrap every field in Optional.
    if v is not None and "\x00" in v:
        raise ValueError("NUL characters are not allowed")
    return v


def _http_url(v: str | None) -> str | None:
    if v is None:
        return v
    if any(ord(c) < 32 or c.isspace() for c in v):
        raise ValueError("URL must not contain whitespace or control characters")
    parts = urlsplit(v)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ValueError("URL must be http or https")
    return v


def _json_size(v: Any) -> Any:
    if v is None:
        return v
    if len(json.dumps(v, default=str)) > 20_000:
        raise ValueError("JSON value too large (max 20000 characters)")
    if "\\u0000" in json.dumps(v):
        raise ValueError("NUL characters are not allowed")
    return v


def to_utc_naive(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is not None:
        v = v.astimezone(UTC).replace(tzinfo=None)
    return v


def _str(max_length: int, min_length: int = 1) -> Any:
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length),
        AfterValidator(_no_nul),
    ]


Title = _str(500)
Name = _str(300)
Short = _str(200)
Tiny = _str(64)
Text = _str(20_000)
OptText = Annotated[str, StringConstraints(max_length=20_000), AfterValidator(_no_nul)]


def _bounded_text(max_length: int) -> Any:
    """Large free text (draft, reference list, BibTeX): size capped, no NUL, not stripped."""
    return Annotated[
        str, StringConstraints(min_length=1, max_length=max_length), AfterValidator(_no_nul)
    ]


DraftText = _bounded_text(200_000)
ReferenceListText = _bounded_text(100_000)
BibtexText = _bounded_text(500_000)
Url = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2048),
    AfterValidator(_http_url),
]
_EMAIL_CHAR = r"[^@\s\x00-\x1f<>(),;:\\\"?#&%/]+"
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=254,
        pattern=f"^{_EMAIL_CHAR}@{_EMAIL_CHAR}\\.{_EMAIL_CHAR}$",
    ),
]
Json = Annotated[Any, AfterValidator(_json_size)]
JsonObj = Annotated[dict[str, Any], AfterValidator(_json_size)]
JsonList = Annotated[list[Any], Field(max_length=500), AfterValidator(_json_size)]
StrList = Annotated[list[Short], Field(max_length=100)]
UtcDt = Annotated[
    datetime,
    AfterValidator(to_utc_naive),
    PlainSerializer(
        lambda d: d.isoformat() + "Z" if d.tzinfo is None else d.isoformat(), when_used="json"
    ),
]
CountryStr = _str(100)
Currency = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z]{3}$", to_upper=True)
]
Money = Annotated[float, Field(ge=0, le=1e12)]

# ---------------------------------------------------------------- enums


class OpportunityType(StrEnum):
    masters = "masters"
    phd = "phd"
    ra = "ra"
    postdoc = "postdoc"
    internship = "internship"
    exchange = "exchange"
    short_course = "short_course"
    undergrad = "undergrad"
    scholarship = "scholarship"


class FundingType(StrEnum):
    full = "full"
    partial = "partial"
    tuition_only = "tuition_only"
    stipend = "stipend"
    self_funded = "self_funded"
    unknown = "unknown"


class OpportunityStatus(StrEnum):
    active = "active"
    expired = "expired"
    archived = "archived"


class Verification(StrEnum):
    auto = "auto"
    verified = "verified"
    changed = "changed"
    stale = "stale"


class SourceKind(StrEnum):
    rss = "rss"
    api = "api"
    html = "html"
    manual = "manual"


class SourceCategory(StrEnum):
    official_body = "official_body"
    university_page = "university_page"
    job_board = "job_board"
    funding_api = "funding_api"
    professor_lab = "professor_lab"
    paper_source = "paper_source"
    other = "other"


class SourceOrigin(StrEnum):
    builtin = "builtin"
    auto = "auto"
    manual = "manual"


class Tier(StrEnum):
    top = "top"
    mid = "mid"
    other = "other"


class AcceptingStatus(StrEnum):
    accepting = "accepting"
    likely = "likely"
    unknown = "unknown"
    not_accepting = "not_accepting"


class SignalKind(StrEnum):
    accepting_students = "accepting_students"
    funded_position = "funded_position"
    recent_grant = "recent_grant"
    lab_news = "lab_news"
    not_accepting = "not_accepting"
    other = "other"


class OutreachStatus(StrEnum):
    draft = "draft"
    sent = "sent"
    replied_positive = "replied_positive"
    replied_negative = "replied_negative"
    no_reply = "no_reply"


class TemplateKind(StrEnum):
    professor_email = "professor_email"
    follow_up = "follow_up"
    fee_waiver = "fee_waiver"
    reference_request = "reference_request"
    other = "other"


class FundingNeed(StrEnum):
    full_only = "full_only"
    partial_ok = "partial_ok"
    self_funded_ok = "self_funded_ok"


class ApplicationStage(StrEnum):
    interested = "interested"
    preparing = "preparing"
    submitted = "submitted"
    interview = "interview"
    accepted = "accepted"
    rejected = "rejected"


# ---------------------------------------------------------------- helpers


class Schema(BaseModel):
    model_config = ConfigDict(
        use_enum_values=True, extra="forbid", from_attributes=True, validate_default=True
    )


class ReadSchema(BaseModel):
    model_config = ConfigDict(use_enum_values=True, from_attributes=True)


class PatchSchema(Schema):
    model_config = ConfigDict(validate_default=False)


def partial(model: type[BaseModel], name: str) -> type[BaseModel]:
    """Update schema: every field of ``model`` becomes optional (for PATCH)."""
    fields: dict[str, Any] = {}
    for fname, info in model.model_fields.items():
        new = FieldInfo.merge_field_infos(info, default=None)
        new.default_factory = None
        fields[fname] = (info.annotation | None, new)
    return create_model(name, __base__=PatchSchema, **fields)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class CountItem(BaseModel):
    key: str
    count: int


# ---------------------------------------------------------------- universities / sources


class UniversityIn(Schema):
    ror_id: Tiny | None = None
    name: Title
    aliases: StrList = []
    country: CountryStr | None = None
    city: Short | None = None
    website: Url | None = None
    tier_overall: Tier | None = None
    tiers: Annotated[dict[Short, Tier], Field(max_length=100)] = {}
    enabled: bool = True


class UniversityRead(UniversityIn, ReadSchema):
    id: int
    created_at: UtcDt


class SourceIn(Schema):
    name: Name | None = None
    url: Url
    kind: SourceKind
    country: CountryStr | None = None
    university_id: int | None = None
    parser_key: Tiny | None = None
    check_interval_minutes: Annotated[int, Field(ge=5, le=525_600)] = 1440
    enabled: bool = True
    category: SourceCategory = SourceCategory.other


class SourceRead(SourceIn, ReadSchema):
    id: int
    origin: SourceOrigin
    confidence: float | None
    etag: str | None
    last_modified: str | None
    last_checked: UtcDt | None
    last_success: UtcDt | None
    fail_count: int
    content_hash: str | None
    is_default: bool
    created_at: UtcDt


# ---------------------------------------------------------------- opportunities


class DeadlineIn(Schema):
    date: dt.date | None = None
    round: Short | None = None
    is_rolling: bool = False
    note: Text | None = None


class DeadlineRead(DeadlineIn, ReadSchema):
    id: int


class OpportunityIn(Schema):
    title: Title
    type: OpportunityType
    university_id: int | None = None
    country: CountryStr | None = None
    description: OptText | None = None
    fields: StrList = []
    degree_levels: StrList = []
    funding_type: FundingType = FundingType.unknown
    amount_text: Short | None = None
    amount_value: Money | None = None
    amount_currency: Currency | None = None
    intake: Short | None = None
    eligibility: JsonObj = {}
    english_tests: JsonObj = {}
    documents: JsonList = []
    app_fee_amount: Money | None = None
    app_fee_currency: Currency | None = None
    fee_waiver: bool = False
    fee_waiver_text: OptText | None = None
    official_url: Url | None = None
    how_to_apply: OptText | None = None
    apply_url: Url | None = None
    duration: Short | None = None
    status: OpportunityStatus = OpportunityStatus.active
    verification: Verification = Verification.auto
    last_checked: UtcDt | None = None
    extracted_evidence: JsonObj = {}


class OpportunityWrite(OpportunityIn):
    """POST body: the opportunity plus its deadlines and linked sources."""

    deadlines: Annotated[list[DeadlineIn], Field(max_length=50)] = []
    source_ids: Annotated[list[int], Field(max_length=100)] = []


class MatchReason(ReadSchema):
    label: str
    ok: bool | None = None  # None: the data needed to decide is missing


class MatchRead(ReadSchema):
    score: Annotated[int, Field(ge=0, le=100)]
    reasons: list[MatchReason] = []


class OpportunityRead(OpportunityIn, ReadSchema):
    id: int
    first_seen: UtcDt
    deadlines: list[DeadlineRead] = []
    source_ids: list[int] = []
    university_name: str | None = None
    university_tier: str | None = None
    # Fit with the active interest profile; null when there is none.
    match: MatchRead | None = None


class OpportunitySourceBrief(ReadSchema):
    id: int
    name: str | None = None
    url: str
    found_url: str | None = None
    last_checked: UtcDt | None = None
    last_success: UtcDt | None = None


class OpportunityUniversityBrief(ReadSchema):
    id: int
    name: str
    country: str | None = None
    city: str | None = None
    website: str | None = None
    tier_overall: str | None = None


class OpportunityDetail(OpportunityRead):
    """GET /opportunities/{id}: the list item plus where it was found and who offers it."""

    sources: list[OpportunitySourceBrief] = []
    university: OpportunityUniversityBrief | None = None


class SimilarOpportunity(OpportunityRead):
    similarity: Annotated[float, Field(ge=0, le=1)]


class ChangeRead(ReadSchema):
    id: int
    opportunity_id: int
    field: str
    old_value: str | None
    new_value: str | None
    at: UtcDt


class WebinarIn(Schema):
    opportunity_id: int | None = None
    university_id: int | None = None
    title: Title
    starts_at: UtcDt
    tz: Short | None = None
    join_url: Url | None = None
    registration_url: Url | None = None
    code: Short | None = None
    recording_url: Url | None = None


class WebinarRead(WebinarIn, ReadSchema):
    id: int


# ---------------------------------------------------------------- professors / papers


class ProfessorIn(Schema):
    name: Name
    position: Short | None = None
    department: Short | None = None
    university_id: int | None = None
    lab_name: Short | None = None
    lab_url: Url | None = None
    email: Email | None = None
    openalex_id: Tiny | None = None
    orcid: Tiny | None = None
    scholar_id: Tiny | None = None
    topics: StrList = []
    h_index: Annotated[int, Field(ge=0, le=10_000)] | None = None
    citations: Annotated[int, Field(ge=0, le=100_000_000)] | None = None
    accepting_status: AcceptingStatus = AcceptingStatus.unknown
    last_refreshed: UtcDt | None = None
    country_code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    homepage_url: Url | None = None


class ProfileLink(BaseModel):
    label: str
    url: str


class WorkRead(BaseModel):
    title: str
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    url: str | None = None


class ContactRoute(BaseModel):
    kind: str  # email | homepage | lab | orcid | openalex
    label: str
    url: str


class ProfessorRead(ProfessorIn, ReadSchema):
    id: int
    links: list[ProfileLink] = []
    works_count: int | None = None
    recent_works: list[WorkRead] = []
    keywords: list[str] = []
    enriched_at: UtcDt | None = None

    @computed_field
    @property
    def contact(self) -> list[ContactRoute]:
        """How to reach the professor, best route first (public email, homepage, lab page, ORCID
        and OpenAlex profiles). Built from stored data only; nothing is guessed."""
        from .professors.enrich import contact_routes

        return [ContactRoute(**r) for r in contact_routes(self)]

    @computed_field
    @property
    def has_contact(self) -> bool:
        return bool(self.email or self.homepage_url or self.lab_url)


class SignalIn(Schema):
    kind: SignalKind
    text: Text
    source_url: Url | None = None
    observed_at: UtcDt | None = None


class SignalRead(ReadSchema):
    id: int
    professor_id: int
    kind: str
    text: str
    source_url: str | None
    observed_at: UtcDt


class PaperIn(Schema):
    doi: Short | None = None
    openalex_id: Tiny | None = None
    arxiv_id: Tiny | None = None
    title: Title
    abstract: OptText | None = None
    year: Annotated[int, Field(ge=1500, le=2200)] | None = None
    venue: Short | None = None
    authors: JsonList = []
    citations: Annotated[int, Field(ge=0, le=100_000_000)] | None = None
    oa_url: Url | None = None
    work_type: Tiny | None = None
    topics: StrList = []


class PaperRead(PaperIn, ReadSchema):
    id: int


class CollectionIn(Schema):
    name: Name
    description: OptText | None = None


class CollectionRead(CollectionIn, ReadSchema):
    id: int
    created_at: UtcDt


class CollectionPaperIn(Schema):
    notes: OptText | None = None
    tags: StrList = []


class CollectionPaperRead(CollectionPaperIn, ReadSchema):
    paper_id: int
    collection_id: int
    added_at: UtcDt
    paper: PaperRead | None = None


# ---------------------------------------------------------------- outreach


class TemplateIn(Schema):
    kind: TemplateKind
    name: Name
    subject: Title | None = None
    body: Text


class TemplateRead(TemplateIn, ReadSchema):
    id: int
    built_in: bool


class OutreachIn(Schema):
    professor_id: int
    template_id: int | None = None
    subject: Title
    body: Text
    status: OutreachStatus = OutreachStatus.draft
    sent_at: UtcDt | None = None
    follow_up_at: UtcDt | None = None
    notes: OptText | None = None


class OutreachRead(OutreachIn, ReadSchema):
    id: int


# ---------------------------------------------------------------- user data


_NationalityStr = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, strict=True),
    AfterValidator(_no_nul),
]


def _dedupe(v: list[Any]) -> list[Any]:
    return list(dict.fromkeys(v))


class ProfileIn(Schema):
    degree: Short | None = None
    cgpa: Annotated[float, Field(ge=0, le=1000)] | None = None
    cgpa_scale: Annotated[float, Field(gt=0, le=1000)] | None = None
    tests: JsonObj = {}
    nationality: Short | None = None
    # Source of truth; ``nationality`` mirrors the first entry for old clients.
    nationalities: Annotated[
        list[_NationalityStr], Field(max_length=10), AfterValidator(_dedupe)
    ] = []
    experience_years: Annotated[float, Field(ge=0, le=80)] | None = None
    experience_notes: OptText | None = None
    start_year: Annotated[int, Field(ge=1900, le=2200)] | None = None

    @model_validator(mode="after")
    def _sync_nationality(self) -> "ProfileIn":
        if "nationalities" in self.model_fields_set:
            self.nationality = self.nationalities[0] if self.nationalities else None
        elif self.nationality:
            self.nationalities = [self.nationality]
        return self


class ProfileRead(ProfileIn, ReadSchema):
    updated_at: UtcDt


_FUNDED = ["full", "partial", "tuition_only", "stipend"]
NEED_TO_FUNDING_TYPES: dict[str, list[str]] = {
    "full_only": ["full"],
    "partial_ok": _FUNDED,
    "self_funded_ok": [*_FUNDED, "self_funded"],
}


def funding_need_for(types: list[str]) -> str:
    """The coarse legacy ``funding_need`` that matches a list of accepted funding types."""
    if "self_funded" in types:
        return "self_funded_ok"
    if set(types) <= {"full"}:
        return "full_only"
    return "partial_ok"


class InterestProfileIn(Schema):
    name: Name
    opportunity_types: Annotated[list[OpportunityType], Field(max_length=20)] = []
    fields: StrList = []
    topics: StrList = []
    funding_need: FundingNeed = FundingNeed.partial_ok
    # Source of truth for the accepted funding; ``funding_need`` is kept in step for old clients.
    funding_types: Annotated[list[FundingType], Field(max_length=20), AfterValidator(_dedupe)] = []
    free_only: bool = False
    countries: StrList = []
    tiers: Annotated[list[Tier], Field(max_length=5)] = []
    active: bool = True

    @model_validator(mode="after")
    def _sync_funding(self) -> "InterestProfileIn":
        given = self.model_fields_set
        if "funding_types" in given and "funding_need" not in given:
            if self.funding_types:
                self.funding_need = funding_need_for(list(self.funding_types))
        elif "funding_types" not in given:
            self.funding_types = list(NEED_TO_FUNDING_TYPES[str(self.funding_need)])
        return self


class InterestProfileRead(InterestProfileIn, ReadSchema):
    id: int


_DATE_RE = r"^\d{4}-\d{2}-\d{2}$"


class StepIn(Schema):
    title: Title
    due: Annotated[str, StringConstraints(pattern=_DATE_RE)] | None = None
    done: bool = False


class ChecklistItem(Schema):
    name: Title
    done: bool = False
    note: Short | None = None


class ApplicationIn(Schema):
    opportunity_id: int
    stage: ApplicationStage = ApplicationStage.interested
    notes: OptText | None = None
    steps: Annotated[list[StepIn], Field(max_length=200)] = []
    documents: Annotated[list[ChecklistItem], Field(max_length=200)] = []


class ApplicationRead(ApplicationIn, ReadSchema):
    id: int
    created_at: UtcDt
    updated_at: UtcDt


class SavedSearchIn(Schema):
    name: Name
    query: JsonObj = {}
    notify: bool = False


class SavedSearchRead(SavedSearchIn, ReadSchema):
    id: int
    created_at: UtcDt


_SECRET_WORDS = re.compile(
    r"secret|token|password|passwd|api[_.-]?key|credential|private|bearer", re.IGNORECASE
)


def validate_setting_key(v: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", v):
        raise ValueError("key must match [A-Za-z0-9_.-]{1,100}")
    if _SECRET_WORDS.search(v):
        raise ValueError("secrets must not be stored in settings (use the OS keychain)")
    return v


SettingKey = Annotated[str, AfterValidator(validate_setting_key)]


class SettingIn(Schema):
    value: Annotated[str, StringConstraints(max_length=20_000), AfterValidator(_no_nul)]


class SettingRead(SettingIn, ReadSchema):
    key: str


class RunLogRead(ReadSchema):
    id: int
    started: UtcDt
    finished: UtcDt | None
    sources_checked: int
    new_count: int
    changed_count: int
    failed_count: int
    details: dict[str, Any]


class SummaryStats(BaseModel):
    total_active: int
    by_country: list[CountItem]
    by_funding_type: list[CountItem]
    by_deadline_month: list[CountItem]
    free_vs_paid: list[CountItem]
    by_tier: list[CountItem]
