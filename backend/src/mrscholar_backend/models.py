"""SQLModel table definitions. The authoritative DDL lives in migrations/."""

import datetime as dt
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Naive UTC timestamp (all datetimes in the database are UTC)."""
    return datetime.now(UTC).replace(tzinfo=None)


def jcol(default: str = "[]") -> Any:
    return Column(JSON, nullable=False, server_default=text(f"'{default}'"))


def jlist() -> Any:
    return Field(default_factory=list, sa_column=jcol("[]"))


def jdict() -> Any:
    return Field(default_factory=dict, sa_column=jcol("{}"))


def fk(table: str, ondelete: str | None = "SET NULL", *, nullable: bool = True) -> Any:
    return Field(
        default=None,
        sa_column=Column(
            Integer, ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable, index=True
        ),
    )


def flag(default: bool) -> Any:
    return Field(
        default=default,
        sa_column=Column(Boolean, nullable=False, server_default=text("1" if default else "0")),
    )


def dtcol(*, index: bool = False) -> Any:
    return Field(default=None, sa_column=Column(DateTime, nullable=True, index=index))


def created() -> Any:
    return Field(default_factory=utcnow, sa_column=Column(DateTime, nullable=False))


def txt(*, nullable: bool = True) -> Any:
    return Field(default=None, sa_column=Column(Text, nullable=nullable))


class University(SQLModel, table=True):
    __tablename__ = "universities"

    id: int | None = Field(default=None, primary_key=True)
    ror_id: str | None = Field(default=None, sa_column=Column(Text, unique=True))
    name: str = Field(sa_column=Column(Text, nullable=False, index=True))
    aliases: list[str] = jlist()
    country: str | None = Field(default=None, sa_column=Column(Text, index=True))
    city: str | None = txt()
    website: str | None = txt()
    tier_overall: str | None = Field(default=None, sa_column=Column(Text, index=True))
    tiers: dict[str, str] = jdict()
    enabled: bool = flag(True)
    created_at: datetime = created()


class Source(SQLModel, table=True):
    __tablename__ = "sources"

    id: int | None = Field(default=None, primary_key=True)
    name: str | None = txt()
    url: str = Field(sa_column=Column(Text, nullable=False, unique=True))
    kind: str = Field(sa_column=Column(Text, nullable=False))
    country: str | None = Field(default=None, sa_column=Column(Text, index=True))
    university_id: int | None = fk("universities")
    parser_key: str | None = txt()
    check_interval_minutes: int = Field(
        default=1440, sa_column=Column(Integer, nullable=False, server_default=text("1440"))
    )
    enabled: bool = flag(True)
    last_checked: datetime | None = dtcol()
    last_success: datetime | None = dtcol()
    fail_count: int = Field(
        default=0, sa_column=Column(Integer, nullable=False, server_default=text("0"))
    )
    content_hash: str | None = txt()
    is_default: bool = flag(False)
    category: str = Field(
        default="other",
        sa_column=Column(Text, nullable=False, index=True, server_default=text("'other'")),
    )
    origin: str | None = Field(
        default=None,
        sa_column=Column(
            Text,
            nullable=False,
            index=True,
            server_default=text("'manual'"),
            # Seeded defaults are builtin; anything else inserted without an origin is manual.
            default=lambda ctx: (
                "builtin" if ctx.get_current_parameters().get("is_default") else "manual"
            ),
        ),
    )
    confidence: float | None = Field(default=None, sa_column=Column(Float))
    etag: str | None = txt()
    last_modified: str | None = txt()
    created_at: datetime = created()


class DiscoveryRun(SQLModel, table=True):
    __tablename__ = "discovery_runs"
    __table_args__ = (Index("ix_discovery_runs_kind_started", "kind", "started_at"),)

    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(sa_column=Column(Text, nullable=False))
    target: str | None = txt()
    started_at: datetime = Field(default_factory=utcnow, sa_column=Column(DateTime, nullable=False))
    finished_at: datetime | None = dtcol()
    status: str = Field(sa_column=Column(Text, nullable=False))
    found: int = Field(
        default=0, sa_column=Column(Integer, nullable=False, server_default=text("0"))
    )
    added: int = Field(
        default=0, sa_column=Column(Integer, nullable=False, server_default=text("0"))
    )
    error: str | None = txt()


class TrendTopic(SQLModel, table=True):
    __tablename__ = "trend_topics"
    __table_args__ = (
        UniqueConstraint("field_id", "topic_id", "year", name="uq_trend_topics_field_topic_year"),
    )

    id: int | None = Field(default=None, primary_key=True)
    field_id: str = Field(sa_column=Column(Text, nullable=False))
    topic_id: str = Field(sa_column=Column(Text, nullable=False))
    topic_name: str = Field(sa_column=Column(Text, nullable=False))
    year: int = Field(sa_column=Column(Integer, nullable=False))
    works_count: int = Field(sa_column=Column(Integer, nullable=False))
    growth: float | None = Field(default=None, sa_column=Column(Float))
    computed_at: datetime = created()


class Opportunity(SQLModel, table=True):
    __tablename__ = "opportunities"
    __table_args__ = (Index("ix_opportunities_country_type_status", "country", "type", "status"),)

    id: int | None = Field(default=None, primary_key=True)
    title: str = Field(sa_column=Column(Text, nullable=False))
    type: str = Field(sa_column=Column(Text, nullable=False, index=True))
    university_id: int | None = fk("universities")
    country: str | None = Field(default=None, sa_column=Column(Text, index=True))
    description: str | None = txt()
    fields: list[str] = jlist()
    degree_levels: list[str] = jlist()
    funding_type: str = Field(
        default="unknown",
        sa_column=Column(Text, nullable=False, index=True, server_default=text("'unknown'")),
    )
    amount_text: str | None = txt()
    amount_value: float | None = Field(default=None, sa_column=Column(Float))
    amount_currency: str | None = txt()
    intake: str | None = txt()
    eligibility: dict[str, Any] = jdict()
    english_tests: dict[str, Any] = jdict()
    documents: list[Any] = jlist()
    app_fee_amount: float | None = Field(default=None, sa_column=Column(Float))
    app_fee_currency: str | None = txt()
    fee_waiver: bool = flag(False)
    fee_waiver_text: str | None = txt()
    official_url: str | None = txt()
    how_to_apply: str | None = txt()
    apply_url: str | None = txt()
    duration: str | None = txt()
    status: str = Field(
        default="active",
        sa_column=Column(Text, nullable=False, index=True, server_default=text("'active'")),
    )
    verification: str = Field(
        default="auto",
        sa_column=Column(Text, nullable=False, index=True, server_default=text("'auto'")),
    )
    first_seen: datetime = Field(
        default_factory=utcnow, sa_column=Column(DateTime, nullable=False, index=True)
    )
    last_checked: datetime | None = dtcol()
    extracted_evidence: dict[str, Any] = jdict()


class OpportunityDeadline(SQLModel, table=True):
    __tablename__ = "opportunity_deadlines"

    id: int | None = Field(default=None, primary_key=True)
    opportunity_id: int = fk("opportunities", "CASCADE", nullable=False)
    date: dt.date | None = Field(default=None, sa_column=Column(Date, index=True))
    round: str | None = txt()
    is_rolling: bool = flag(False)
    note: str | None = txt()


class OpportunitySource(SQLModel, table=True):
    __tablename__ = "opportunity_sources"

    opportunity_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True
        )
    )
    source_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("sources.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        )
    )
    found_url: str | None = txt()


class ChangeLog(SQLModel, table=True):
    __tablename__ = "change_log"

    id: int | None = Field(default=None, primary_key=True)
    opportunity_id: int = fk("opportunities", "CASCADE", nullable=False)
    field: str = Field(sa_column=Column(Text, nullable=False))
    old_value: str | None = txt()
    new_value: str | None = txt()
    at: datetime = created()


class Webinar(SQLModel, table=True):
    __tablename__ = "webinars"

    id: int | None = Field(default=None, primary_key=True)
    opportunity_id: int | None = fk("opportunities")
    university_id: int | None = fk("universities")
    title: str = Field(sa_column=Column(Text, nullable=False))
    starts_at: datetime = Field(sa_column=Column(DateTime, nullable=False, index=True))
    tz: str | None = txt()
    join_url: str | None = txt()
    registration_url: str | None = txt()
    code: str | None = txt()
    recording_url: str | None = txt()


class Professor(SQLModel, table=True):
    __tablename__ = "professors"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(sa_column=Column(Text, nullable=False, index=True))
    position: str | None = txt()
    department: str | None = txt()
    university_id: int | None = fk("universities")
    lab_name: str | None = txt()
    lab_url: str | None = txt()
    email: str | None = txt()
    openalex_id: str | None = Field(default=None, sa_column=Column(Text, unique=True))
    orcid: str | None = Field(default=None, sa_column=Column(Text, unique=True))
    scholar_id: str | None = txt()
    topics: list[str] = jlist()
    h_index: int | None = Field(default=None, sa_column=Column(Integer))
    citations: int | None = Field(default=None, sa_column=Column(Integer))
    accepting_status: str = Field(
        default="unknown",
        sa_column=Column(Text, nullable=False, index=True, server_default=text("'unknown'")),
    )
    last_refreshed: datetime | None = dtcol()
    country_code: str | None = txt()
    homepage_url: str | None = txt()
    links: list[dict[str, str]] = jlist()  # [{label, url}], http(s) only
    works_count: int | None = Field(default=None, sa_column=Column(Integer))
    recent_works: list[dict[str, Any]] = jlist()  # [{title, year, venue, doi, url}], newest first
    keywords: list[str] = jlist()
    enriched_at: datetime | None = dtcol()


class ProfessorSignal(SQLModel, table=True):
    __tablename__ = "professor_signals"

    id: int | None = Field(default=None, primary_key=True)
    professor_id: int = fk("professors", "CASCADE", nullable=False)
    kind: str = Field(sa_column=Column(Text, nullable=False))
    text: str = Field(sa_column=Column(Text, nullable=False))
    source_url: str | None = txt()
    observed_at: datetime = created()


class Paper(SQLModel, table=True):
    __tablename__ = "papers"

    id: int | None = Field(default=None, primary_key=True)
    doi: str | None = Field(default=None, sa_column=Column(Text, unique=True))
    openalex_id: str | None = Field(default=None, sa_column=Column(Text, unique=True))
    arxiv_id: str | None = Field(default=None, sa_column=Column(Text, unique=True))
    title: str = Field(sa_column=Column(Text, nullable=False))
    abstract: str | None = txt()
    year: int | None = Field(default=None, sa_column=Column(Integer, index=True))
    venue: str | None = txt()
    authors: list[Any] = jlist()
    citations: int | None = Field(default=None, sa_column=Column(Integer))
    oa_url: str | None = txt()
    work_type: str | None = txt()
    topics: list[str] = jlist()
    institutions: list[str] = jlist()
    referenced_works: list[str] = jlist()
    semantic_scholar_id: str | None = txt()
    core_id: str | None = txt()
    pdf_path: str | None = txt()  # relative to the data dir: papers/<sha256>.pdf
    pdf_sha256: str | None = txt()
    pdf_size: int | None = Field(default=None, sa_column=Column(Integer))
    pdf_source: str | None = txt()  # "download" | "import"


class PaperCollection(SQLModel, table=True):
    __tablename__ = "paper_collections"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(sa_column=Column(Text, nullable=False))
    description: str | None = txt()
    created_at: datetime = created()


class CollectionPaper(SQLModel, table=True):
    __tablename__ = "collection_papers"

    collection_id: int = Field(
        sa_column=Column(
            Integer, ForeignKey("paper_collections.id", ondelete="CASCADE"), primary_key=True
        )
    )
    paper_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("papers.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        )
    )
    notes: str | None = txt()
    tags: list[str] = jlist()
    added_at: datetime = created()


class ProfessorPaper(SQLModel, table=True):
    __tablename__ = "professor_papers"

    professor_id: int = Field(
        sa_column=Column(Integer, ForeignKey("professors.id", ondelete="CASCADE"), primary_key=True)
    )
    paper_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("papers.id", ondelete="CASCADE"),
            primary_key=True,
            index=True,
        )
    )


class Template(SQLModel, table=True):
    __tablename__ = "templates"

    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(sa_column=Column(Text, nullable=False, index=True))
    name: str = Field(sa_column=Column(Text, nullable=False))
    subject: str | None = txt()
    body: str = Field(sa_column=Column(Text, nullable=False))
    built_in: bool = flag(False)


class OutreachEmail(SQLModel, table=True):
    __tablename__ = "outreach_emails"

    id: int | None = Field(default=None, primary_key=True)
    professor_id: int = fk("professors", "CASCADE", nullable=False)
    template_id: int | None = fk("templates")
    subject: str = Field(sa_column=Column(Text, nullable=False))
    body: str = Field(sa_column=Column(Text, nullable=False))
    status: str = Field(
        default="draft",
        sa_column=Column(Text, nullable=False, index=True, server_default=text("'draft'")),
    )
    sent_at: datetime | None = dtcol()
    follow_up_at: datetime | None = dtcol(index=True)
    notes: str | None = txt()


class Profile(SQLModel, table=True):
    __tablename__ = "profile"
    __table_args__ = (CheckConstraint("id = 1", name="ck_profile_single_row"),)

    id: int = Field(default=1, primary_key=True)
    degree: str | None = txt()
    cgpa: float | None = Field(default=None, sa_column=Column(Float))
    cgpa_scale: float | None = Field(default=None, sa_column=Column(Float))
    tests: dict[str, Any] = jdict()
    nationality: str | None = txt()
    nationalities: list[str] = jlist()
    experience_years: float | None = Field(default=None, sa_column=Column(Float))
    experience_notes: str | None = txt()
    start_year: int | None = Field(default=None, sa_column=Column(Integer))
    updated_at: datetime = created()


class InterestProfile(SQLModel, table=True):
    __tablename__ = "interest_profiles"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(sa_column=Column(Text, nullable=False))
    opportunity_types: list[str] = jlist()
    fields: list[str] = jlist()
    topics: list[str] = jlist()
    funding_need: str = Field(
        default="partial_ok",
        sa_column=Column(Text, nullable=False, server_default=text("'partial_ok'")),
    )
    funding_types: list[str] = jlist()
    free_only: bool = flag(False)
    countries: list[str] = jlist()
    tiers: list[str] = jlist()
    active: bool = flag(True)


class Application(SQLModel, table=True):
    __tablename__ = "applications"

    id: int | None = Field(default=None, primary_key=True)
    opportunity_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("opportunities.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        )
    )
    stage: str = Field(
        default="interested",
        sa_column=Column(Text, nullable=False, index=True, server_default=text("'interested'")),
    )
    notes: str | None = txt()
    steps: list[Any] = jlist()
    documents: list[Any] = jlist()
    created_at: datetime = created()
    updated_at: datetime = created()


class SavedSearch(SQLModel, table=True):
    __tablename__ = "saved_searches"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(sa_column=Column(Text, nullable=False))
    query: dict[str, Any] = jdict()
    notify: bool = flag(False)
    created_at: datetime = created()


class RunLog(SQLModel, table=True):
    __tablename__ = "run_log"

    id: int | None = Field(default=None, primary_key=True)
    started: datetime = Field(sa_column=Column(DateTime, nullable=False, index=True))
    finished: datetime | None = dtcol()
    sources_checked: int = Field(
        default=0, sa_column=Column(Integer, nullable=False, server_default=text("0"))
    )
    new_count: int = Field(
        default=0, sa_column=Column(Integer, nullable=False, server_default=text("0"))
    )
    changed_count: int = Field(
        default=0, sa_column=Column(Integer, nullable=False, server_default=text("0"))
    )
    failed_count: int = Field(
        default=0, sa_column=Column(Integer, nullable=False, server_default=text("0"))
    )
    details: dict[str, Any] = jdict()


class AppSetting(SQLModel, table=True):
    __tablename__ = "settings"

    key: str = Field(sa_column=Column(Text, primary_key=True))
    value: str = Field(sa_column=Column(Text, nullable=False))


class AdvisorDocument(SQLModel, table=True):
    __tablename__ = "advisor_documents"
    __table_args__ = (Index("ix_advisor_documents_kind_created", "kind", "created_at"),)

    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(sa_column=Column(Text, nullable=False))
    title: str = Field(sa_column=Column(Text, nullable=False))
    body_md: str = Field(sa_column=Column(Text, nullable=False))
    sources: list[Any] = jlist()
    opportunity_id: int | None = fk("opportunities")
    created_at: datetime = created()
    updated_at: datetime = created()
