"""AI Advisor: provider settings, connection test, questions, strategy and SOP feedback."""

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator

from ..ai import context as ctx
from ..ai import providers as pv
from ..models import AppSetting
from .deps import SessionDep

router = APIRouter(prefix="/advisor", tags=["advisor"])
log = logging.getLogger("mrscholar.advisor")

KEYS = {"provider": "ai_provider", "model": "ai_model", "base_url": "ai_base_url"}
MAX_QUESTION = 4000
MAX_HISTORY = 20
MAX_HISTORY_ITEM = 4000
MAX_SOP = 20_000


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


class AnswerOut(BaseModel):
    answer: str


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


def _messages(body: AskIn) -> list[dict[str, str]]:
    msgs = [{"role": h.role, "content": h.content} for h in body.history]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return [*msgs, {"role": "user", "content": body.question}]


@router.post("/ask", response_model=AnswerOut)
def ask(body: AskIn, session: SessionDep):
    cfg = _configured(session)
    system = f"{ctx.SYSTEM_BASE}\n\n{ctx.build_context(session)}"
    return AnswerOut(answer=_run(cfg, system, _messages(body), 2000))


@router.post("/strategy", response_model=AnswerOut)
def strategy(session: SessionDep):
    cfg = _configured(session)
    system = f"{ctx.SYSTEM_STRATEGY}\n\n{ctx.build_context(session)}"
    msgs = [{"role": "user", "content": "Write my application strategy."}]
    return AnswerOut(answer=_run(cfg, system, msgs, 3000))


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
