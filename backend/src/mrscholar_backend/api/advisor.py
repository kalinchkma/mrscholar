"""AI Advisor: provider settings, connection test, questions, strategy and SOP feedback."""

import logging
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlmodel import col, select

from ..ai import context as ctx
from ..ai import providers as pv
from ..ai import readiness as rd
from ..ai import retrieval as rv
from ..export import documents as docx
from ..models import (
    AdvisorDocument,
    AppSetting,
    Opportunity,
    Professor,
    Profile,
    University,
    utcnow,
)
from .deps import SessionDep

router = APIRouter(prefix="/advisor", tags=["advisor"])
log = logging.getLogger("mrscholar.advisor")

KEYS = {"provider": "ai_provider", "model": "ai_model", "base_url": "ai_base_url"}
MAX_QUESTION = 4000
MAX_HISTORY = 20
MAX_HISTORY_ITEM = 4000
MAX_SOP = 20_000
MAX_NOTES = 2000
MAX_TITLE = 200
MAX_BODY = 60_000
MAX_DOCS = 100
KEEP_DOCS = 200  # per kind; the oldest beyond this are deleted on save


class PresetOut(BaseModel):
    id: str
    label: str
    default_model: str
    base_url: str
    needs_key: bool


class SettingsOut(BaseModel):
    provider: str | None
    model: str
    base_url: str
    has_key: bool


class SettingsIn(BaseModel):
    provider: str = Field(max_length=31)
    model: str = Field(default="", max_length=pv.MAX_MODEL_LEN)
    base_url: str = Field(default="", max_length=pv.MAX_URL_LEN)

    @field_validator("provider")
    @classmethod
    def _provider(cls, v: str) -> str:
        return pv.validate_provider_id(v)

    @field_validator("model")
    @classmethod
    def _model(cls, v: str) -> str:
        return pv.validate_model(v)

    @field_validator("base_url")
    @classmethod
    def _base_url(cls, v: str) -> str:
        return pv.validate_base_url(v)

    @model_validator(mode="after")
    def _ollama_tag(self):
        if self.provider == "ollama" and self.model.count(":") > 1:
            raise ValueError("A model name has one tag, like qwen3.5:4b")
        return self


class LocalModelsOut(BaseModel):
    models: list[str]
    reachable: bool


class TestOut(BaseModel):
    ok: bool
    message: str


class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=MAX_HISTORY_ITEM)


def _clean_notes(v: str | None) -> str | None:
    if v is None:
        return None
    if "\x00" in v:
        raise ValueError("notes must not contain NUL bytes")
    return v.strip() or None


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    history: list[HistoryItem] = Field(default_factory=list, max_length=MAX_HISTORY)

    @field_validator("question")
    @classmethod
    def _nonblank(cls, v: str) -> str:
        if not v.strip() or "\x00" in v:
            raise ValueError("question must not be blank")
        return v


class SopIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_SOP)
    opportunity_id: int | None = Field(default=None, ge=1, le=2**62)

    @field_validator("text")
    @classmethod
    def _nonblank(cls, v: str) -> str:
        if not v.strip() or "\x00" in v:
            raise ValueError("text must not be blank")
        return v


class SourceOut(BaseModel):
    kind: Literal["opportunity", "professor", "paper"]
    id: int
    title: str
    subtitle: str | None = None
    url: str | None = None


class GapOut(BaseModel):
    key: str
    label: str
    why: str
    where: Literal["profile", "sources", "research"]


class ReadinessOut(BaseModel):
    score: int
    gaps: list[GapOut]


class AskOut(BaseModel):
    answer: str
    sources: list[SourceOut]
    readiness: ReadinessOut | None = None


class StrategyIn(BaseModel):
    notes: str | None = Field(default=None, max_length=MAX_NOTES)

    @field_validator("notes")
    @classmethod
    def _notes(cls, v: str | None) -> str | None:
        return _clean_notes(v)


class SopDraftIn(BaseModel):
    opportunity_id: int | None = Field(default=None, ge=1, le=2**62)
    professor_id: int | None = Field(default=None, ge=1, le=2**62)
    university_id: int | None = Field(default=None, ge=1, le=2**62)
    words: int = Field(default=800, ge=250, le=1500)
    tone: Literal["formal", "warm", "concise"] = "formal"
    notes: str | None = Field(default=None, max_length=MAX_NOTES)

    @field_validator("notes")
    @classmethod
    def _notes(cls, v: str | None) -> str | None:
        return _clean_notes(v)


class DocumentOut(BaseModel):
    id: int
    kind: Literal["strategy", "sop"]
    title: str
    body_md: str
    sources: list[SourceOut]
    readiness: ReadinessOut | None = None
    opportunity_id: int | None
    created_at: datetime
    updated_at: datetime


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=MAX_TITLE)
    body_md: str | None = Field(default=None, max_length=MAX_BODY)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not v.strip() or "\x00" in v:
            raise ValueError("title must not be blank")
        return v.strip()

    @field_validator("body_md")
    @classmethod
    def _body(cls, v: str | None) -> str | None:
        if v is not None and "\x00" in v:
            raise ValueError("body must not contain NUL bytes")
        return v


class SopOut(BaseModel):
    feedback: str


def _load(session) -> pv.ProviderConfig | None:
    vals = {}
    for field, key in KEYS.items():
        row = session.get(AppSetting, key)
        vals[field] = row.value if row else ""
    provider = vals["provider"]
    if provider not in pv.PRESETS:
        return None
    preset = pv.PRESETS[provider]
    base = vals["base_url"] or preset.base_url
    return pv.ProviderConfig(provider, vals["model"] or preset.default_model, base)


def _configured(session) -> pv.ProviderConfig:
    cfg = _load(session)
    if cfg is None or not pv.is_configured(cfg):
        raise HTTPException(
            400, "The AI provider is not set up. Choose a provider, model and key in Settings."
        )
    return cfg


def _run(cfg: pv.ProviderConfig, system: str, messages: list[dict[str, str]], max_tokens: int):
    try:
        return pv.complete(cfg, system, messages, max_tokens)
    except pv.AIError as e:
        log.warning("advisor call failed (provider=%s)", cfg.provider)
        raise HTTPException(502, str(e)) from None


@router.get("/providers", response_model=list[PresetOut])
def providers():
    return [
        PresetOut(
            id=p.id,
            label=p.label,
            default_model=p.default_model,
            base_url=p.base_url,
            needs_key=p.needs_key,
        )
        for p in pv.PRESETS.values()
    ]


@router.get("/settings", response_model=SettingsOut)
def get_settings(session: SessionDep):
    cfg = _load(session)
    if cfg is None:
        return SettingsOut(provider=None, model="", base_url="", has_key=pv.has_key())
    return SettingsOut(
        provider=cfg.provider, model=cfg.model, base_url=cfg.base_url, has_key=pv.has_key()
    )


@router.put("/settings", response_model=SettingsOut)
def put_settings(body: SettingsIn, session: SessionDep):
    preset = pv.PRESETS[body.provider]
    base = "" if preset.kind == "anthropic" else body.base_url
    if body.provider == "custom" and not base:
        raise HTTPException(400, "A custom provider needs a base URL.")
    model = body.model or preset.default_model
    if not model:
        raise HTTPException(400, "Enter a model name for this provider.")
    for field, value in (("provider", body.provider), ("model", model), ("base_url", base)):
        row = session.get(AppSetting, KEYS[field])
        if row is None:
            session.add(AppSetting(key=KEYS[field], value=value))
        else:
            row.value = value
            session.add(row)
    session.commit()
    return get_settings(session)


@router.get("/local-models", response_model=LocalModelsOut)
def local_models(session: SessionDep, provider: str = "ollama"):
    try:
        provider = pv.validate_provider_id(provider)
    except ValueError:
        raise HTTPException(400, "Unknown AI provider.") from None
    if provider not in ("ollama", "custom"):
        raise HTTPException(400, "Local models can only be listed for Ollama or a local server.")
    saved = _load(session)
    base = saved.base_url if saved is not None and saved.provider == provider else ""
    base = base or pv.PRESETS[provider].base_url
    if not base:
        raise HTTPException(400, "No base URL is set for this provider.")
    try:
        names = pv.list_local_models(base)
    except pv.AIError as e:
        raise HTTPException(400, str(e)) from None
    return LocalModelsOut(models=names or [], reachable=names is not None)


@router.post("/test", response_model=TestOut)
def test_connection(session: SessionDep):
    cfg = _configured(session)
    try:
        pv.complete(
            cfg, "Reply with the single word: ok", [{"role": "user", "content": "ping"}], 64
        )
    except pv.AIError as e:
        return TestOut(ok=False, message=str(e))
    return TestOut(ok=True, message="Connected.")


def _readiness(session) -> dict[str, Any]:
    return rd.assess(session, session.get(Profile, 1))


@router.get("/readiness", response_model=ReadinessOut)
def readiness(session: SessionDep):
    return _readiness(session)


def _with_readiness(doc: AdvisorDocument, ready: dict[str, Any]) -> DocumentOut:
    out = DocumentOut.model_validate(doc, from_attributes=True)
    out.readiness = ReadinessOut(**ready)
    return out


def _messages(body: AskIn) -> list[dict[str, str]]:
    msgs = [{"role": h.role, "content": h.content} for h in body.history]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return [*msgs, {"role": "user", "content": body.question}]


@router.post("/ask", response_model=AskOut)
def ask(body: AskIn, session: SessionDep):
    cfg = _configured(session)
    found = rv.retrieve(session, body.question)
    ready = _readiness(session)
    system = "\n\n".join(
        x
        for x in (
            ctx.SYSTEM_ASK,
            ctx.build_context(session, matches=False, limit=2500),
            ctx.missing_block(ready["gaps"]),
            found.context,
        )
        if x
    )
    answer = _run(cfg, system, _messages(body), 2000)
    return AskOut(answer=answer, sources=rv.select_sources(answer, found.items), readiness=ready)


def _today() -> str:
    return utcnow().date().isoformat()


def _save(
    session, kind: str, title: str, body: str, sources: list[dict], opp_id: int | None = None
) -> AdvisorDocument:
    now = utcnow()
    doc = AdvisorDocument(
        kind=kind,
        title=title[:MAX_TITLE],
        body_md=body[:MAX_BODY],
        sources=sources,
        opportunity_id=opp_id,
        created_at=now,
        updated_at=now,
    )
    session.add(doc)
    session.flush()
    old = session.exec(
        select(AdvisorDocument)
        .where(AdvisorDocument.kind == kind)
        .order_by(col(AdvisorDocument.created_at).desc(), col(AdvisorDocument.id).desc())
        .offset(KEEP_DOCS)
    ).all()
    for o in old:
        session.delete(o)
    session.commit()
    session.refresh(doc)
    return doc


@router.post("/strategy", response_model=DocumentOut)
def strategy(session: SessionDep, body: StrategyIn | None = None):
    cfg = _configured(session)
    apps = rv.application_items(session)
    matches = rv.match_items(session, 8)
    extra: list[ctx.Part] = []
    if body is not None and body.notes:
        extra.append(
            (
                "STUDENT NOTES",
                "notes",
                [ctx.untrusted(body.notes, MAX_NOTES)],
            )
        )
    if apps:
        extra.append(("MY APPLICATIONS (untrusted titles)", "applications", [i.line for i in apps]))
    if matches:
        extra.append(
            ("TOP MATCHES (scraped, untrusted)", "opportunities", [i.line for i in matches])
        )
    ready = _readiness(session)
    if ready["gaps"]:
        extra.append(("MISSING INFO", "missing", ctx.missing_lines(ready["gaps"])))
    system = f"{ctx.SYSTEM_STRATEGY}\n\n{ctx.build_context(session, extra=extra, matches=False)}"
    msgs = [{"role": "user", "content": "Write my application strategy."}]
    answer = _run(cfg, system, msgs, 3500)
    sources = rv.select_sources(answer, [*apps, *matches])
    doc = _save(session, "strategy", f"Application strategy \u2013 {_today()}", answer, sources)
    return _with_readiness(doc, ready)


def _professor_block(session, prof: Professor) -> tuple[str, rv.Item]:
    uni = session.get(University, prof.university_id) if prof.university_id else None
    papers = rv.professor_papers(session, prof.id)
    lines = [
        f"Name: {ctx.untrusted(prof.name, 100)}",
        f"Position: {ctx.untrusted(prof.position, 80)}",
        f"University: {ctx.untrusted(uni.name if uni else None, 100)}",
        f"Topics: {ctx.untrusted(', '.join(map(str, prof.topics[:8])), 200)}",
    ]
    for p in papers:
        lines.append(f"Recent paper: {ctx.untrusted(p.title, 160)} ({p.year or 'n/a'})")
    return ctx.wrap("target professor", "\n".join(lines)), rv.professor_item(session, prof)


@router.post("/sop-draft", response_model=DocumentOut)
def sop_draft(body: SopDraftIn, session: SessionDep):
    cfg = _configured(session)
    blocks: list[str] = []
    sources: list[dict[str, Any]] = []
    names: list[str] = []
    opp = None
    if body.opportunity_id is not None:
        opp = session.get(Opportunity, body.opportunity_id)
        block = ctx.opportunity_block(session, body.opportunity_id)
        if opp is None or block is None:
            raise HTTPException(404, "Opportunity not found.")
        blocks.append(block)
        sources.append(rv.opportunity_item(session, opp).source())
        names.append(opp.title)
    if body.professor_id is not None:
        prof = session.get(Professor, body.professor_id)
        if prof is None:
            raise HTTPException(404, "Professor not found.")
        block, item = _professor_block(session, prof)
        blocks.append(block)
        sources.append(item.source())
        names.append(prof.name)
    if body.university_id is not None:
        uni = session.get(University, body.university_id)
        if uni is None:
            raise HTTPException(404, "University not found.")
        blocks.append(ctx.wrap("target university", ctx.untrusted(uni.name, 150)))
        names.append(uni.name)
    ready = _readiness(session)
    parts = [
        ctx.profile_context(session),
        *([ctx.missing_block(ready["gaps"])] if ready["gaps"] else []),
        *(["TARGET\n" + "\n".join(blocks)] if blocks else []),
    ]
    if body.notes:
        parts.append("STUDENT NOTES\n" + ctx.wrap("notes", ctx.untrusted(body.notes, MAX_NOTES)))
    request = (
        f"Write my statement of purpose in about {body.words} words, in a {body.tone} tone."
        + ("" if blocks else " There is no specific target, so keep it general.")
    )
    user = "\n\n".join([*parts, request])
    max_tokens = min(max(body.words * 2, 600), 4000)
    answer = _run(cfg, ctx.SYSTEM_SOP_WRITE, [{"role": "user", "content": user}], max_tokens)
    label = " / ".join(ctx.untrusted(n, 80) for n in names) or "general"
    doc = _save(
        session,
        "sop",
        f"SOP draft \u2013 {label} \u2013 {_today()}",
        answer,
        sources,
        body.opportunity_id,
    )
    return _with_readiness(doc, ready)


@router.post("/sop-review", response_model=SopOut)
def sop_review(body: SopIn, session: SessionDep):
    cfg = _configured(session)
    system = ctx.SYSTEM_SOP
    if body.opportunity_id is not None:
        block = ctx.opportunity_block(session, body.opportunity_id)
        if block is None:
            raise HTTPException(404, "Opportunity not found.")
        system += f"\n\n{block}"
    user = "Review this statement of purpose.\n\n" + ctx.wrap(
        "statement", body.text.replace(ctx.CLOSE, "")
    )
    return SopOut(feedback=_run(cfg, system, [{"role": "user", "content": user}], 2500))


# --- saved documents ----------------------------------------------------------------------

DocId = Annotated[int, Path(ge=1, le=2**62)]


def _doc_or_404(session, doc_id: int) -> AdvisorDocument:
    doc = session.get(AdvisorDocument, doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    return doc


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(session: SessionDep, kind: Literal["strategy", "sop"] | None = None):
    stmt = select(AdvisorDocument)
    if kind is not None:
        stmt = stmt.where(AdvisorDocument.kind == kind)
    stmt = stmt.order_by(col(AdvisorDocument.created_at).desc(), col(AdvisorDocument.id).desc())
    return session.exec(stmt.limit(MAX_DOCS)).all()


@router.get("/documents/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: DocId, session: SessionDep):
    return _doc_or_404(session, doc_id)


@router.patch("/documents/{doc_id}", response_model=DocumentOut)
def patch_document(doc_id: DocId, body: DocumentPatch, session: SessionDep):
    doc = _doc_or_404(session, doc_id)
    if body.title is not None:
        doc.title = body.title
    if body.body_md is not None:
        doc.body_md = body.body_md
    doc.updated_at = utcnow()
    session.add(doc)
    session.commit()
    session.refresh(doc)
    return doc


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: DocId, session: SessionDep):
    session.delete(_doc_or_404(session, doc_id))
    session.commit()
    return Response(status_code=204)


_MEDIA = {
    "pdf": "application/pdf",
    "md": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
}


@router.get("/documents/{doc_id}/export")
def export_document(
    doc_id: DocId, session: SessionDep, format: Annotated[Literal["pdf", "md", "html"], Query()]
):
    doc = _doc_or_404(session, doc_id)
    try:
        if format == "pdf":
            data = docx.render_pdf(doc.title, doc.body_md)
        elif format == "html":
            data = docx.render_html(doc.title, doc.body_md)
        else:
            data = docx.render_md(doc.body_md)
    except Exception:
        log.exception("document export failed (format=%s)", format)
        raise HTTPException(500, "Could not build the export.") from None
    name = docx.safe_filename(doc.title, format)
    return Response(
        content=data,
        media_type=_MEDIA[format],
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
