"""Outreach, templates and the user's own data (profile, interests, applications, ...)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path
from sqlmodel import col, select

from .. import schemas as s
from ..collect.discovery.settings import validate_discovery_setting
from ..models import (
    Application,
    AppSetting,
    InterestProfile,
    OutreachEmail,
    Profile,
    RunLog,
    SavedSearch,
    Template,
    utcnow,
)
from .deps import Crud, PageDep, SessionDep, get_or_404, make_page, paginate

outreach = APIRouter(prefix="/outreach-emails", tags=["outreach"])
Crud(
    outreach,
    model=OutreachEmail,
    write=s.OutreachIn,
    patch=s.partial(s.OutreachIn, "OutreachPatch"),
    read=s.OutreachRead,
    path="",
    what="outreach email",
).register()


@outreach.get("", response_model=s.Page[s.OutreachRead])
def list_outreach(
    session: SessionDep,
    page: PageDep,
    professor_id: int | None = None,
    status: s.OutreachStatus | None = None,
    follow_up_before: datetime | None = None,
):
    stmt = select(OutreachEmail)
    if professor_id is not None:
        stmt = stmt.where(OutreachEmail.professor_id == professor_id)
    if status:
        stmt = stmt.where(OutreachEmail.status == status.value)
    if follow_up_before:
        stmt = stmt.where(OutreachEmail.follow_up_at <= s.to_utc_naive(follow_up_before))
    rows, total = paginate(session, stmt.order_by(col(OutreachEmail.id).desc()), page)
    return make_page(rows, total, page)


def _protect_built_in(obj: Template) -> None:
    if obj.built_in:
        raise HTTPException(status_code=403, detail="built-in templates are read-only")


templates = APIRouter(prefix="/templates", tags=["templates"])
Crud(
    templates,
    model=Template,
    write=s.TemplateIn,
    patch=s.partial(s.TemplateIn, "TemplatePatch"),
    read=s.TemplateRead,
    path="",
    what="template",
).register(protect=_protect_built_in)


@templates.get("", response_model=s.Page[s.TemplateRead])
def list_templates(session: SessionDep, page: PageDep, kind: s.TemplateKind | None = None):
    stmt = select(Template)
    if kind:
        stmt = stmt.where(Template.kind == kind.value)
    rows, total = paginate(session, stmt.order_by(col(Template.built_in).desc(), Template.id), page)
    return make_page(rows, total, page)


profile = APIRouter(prefix="/profile", tags=["profile"])


def _profile_row(session: SessionDep) -> Profile:
    row = session.get(Profile, 1)
    if row is None:  # the migration inserts it; recreate if someone deleted it
        row = Profile(id=1)
        session.add(row)
        session.flush()
    return row


@profile.get("", response_model=s.ProfileRead)
def get_profile(session: SessionDep):
    row = _profile_row(session)
    session.commit()
    return row


@profile.put("", response_model=s.ProfileRead)
def put_profile(body: s.ProfileIn, session: SessionDep):
    row = _profile_row(session)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


interest_profiles = APIRouter(prefix="/interest-profiles", tags=["interest-profiles"])


def _sync_funding_patch(patch: dict) -> dict:
    """Keep funding_need and funding_types in step when a PATCH sets only one of them."""
    out = dict(patch)
    if "funding_types" in out and "funding_need" not in out:
        if isinstance(out["funding_types"], list) and out["funding_types"]:
            out["funding_need"] = s.funding_need_for([str(v) for v in out["funding_types"]])
    elif "funding_need" in out and "funding_types" not in out:
        types = s.NEED_TO_FUNDING_TYPES.get(str(out["funding_need"]))
        if types is not None:
            out["funding_types"] = list(types)
    return out


Crud(
    interest_profiles,
    model=InterestProfile,
    write=s.InterestProfileIn,
    patch=s.partial(s.InterestProfileIn, "InterestProfilePatch"),
    read=s.InterestProfileRead,
    path="",
    what="interest profile",
).register(normalize_patch=_sync_funding_patch)


@interest_profiles.get("", response_model=s.Page[s.InterestProfileRead])
def list_interest_profiles(session: SessionDep, page: PageDep, active: bool | None = None):
    stmt = select(InterestProfile)
    if active is not None:
        stmt = stmt.where(InterestProfile.active == active)
    rows, total = paginate(session, stmt.order_by(InterestProfile.id), page)
    return make_page(rows, total, page)


def _touch(_session, obj: Application) -> None:
    obj.updated_at = utcnow()


applications = APIRouter(prefix="/applications", tags=["applications"])
Crud(
    applications,
    model=Application,
    write=s.ApplicationIn,
    patch=s.partial(s.ApplicationIn, "ApplicationPatch"),
    read=s.ApplicationRead,
    path="",
    what="application",
).register(before_save=_touch)


@applications.get("", response_model=s.Page[s.ApplicationRead])
def list_applications(
    session: SessionDep,
    page: PageDep,
    stage: s.ApplicationStage | None = None,
    opportunity_id: int | None = None,
):
    stmt = select(Application)
    if stage:
        stmt = stmt.where(Application.stage == stage.value)
    if opportunity_id is not None:
        stmt = stmt.where(Application.opportunity_id == opportunity_id)
    rows, total = paginate(session, stmt.order_by(col(Application.updated_at).desc()), page)
    return make_page(rows, total, page)


saved_searches = APIRouter(prefix="/saved-searches", tags=["saved-searches"])
Crud(
    saved_searches,
    model=SavedSearch,
    write=s.SavedSearchIn,
    patch=s.partial(s.SavedSearchIn, "SavedSearchPatch"),
    read=s.SavedSearchRead,
    path="",
    what="saved search",
).register()


@saved_searches.get("", response_model=s.Page[s.SavedSearchRead])
def list_saved_searches(session: SessionDep, page: PageDep):
    rows, total = paginate(session, select(SavedSearch).order_by(SavedSearch.id), page)
    return make_page(rows, total, page)


settings = APIRouter(prefix="/settings", tags=["settings"])
KeyPath = Annotated[str, Path(max_length=100, pattern=r"^[A-Za-z0-9_.-]+$")]


@settings.get("", response_model=s.Page[s.SettingRead])
def list_settings(session: SessionDep, page: PageDep):
    rows, total = paginate(session, select(AppSetting).order_by(AppSetting.key), page)
    return make_page(rows, total, page)


@settings.get("/{key}", response_model=s.SettingRead)
def get_setting(key: KeyPath, session: SessionDep):
    return get_or_404(session, AppSetting, key, "setting")


@settings.put("/{key}", response_model=s.SettingRead)
def put_setting(key: KeyPath, body: s.SettingIn, session: SessionDep):
    try:
        s.validate_setting_key(key)
        validate_discovery_setting(key, body.value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    row = session.get(AppSetting, key) or AppSetting(key=key, value=body.value)
    row.value = body.value
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


@settings.delete("/{key}", status_code=204)
def delete_setting(key: KeyPath, session: SessionDep) -> None:
    row = get_or_404(session, AppSetting, key, "setting")
    session.delete(row)
    session.commit()


run_log = APIRouter(prefix="/run-log", tags=["run-log"])


@run_log.get("", response_model=s.Page[s.RunLogRead])
def list_run_log(session: SessionDep, page: PageDep):
    rows, total = paginate(
        session, select(RunLog).order_by(col(RunLog.started).desc(), col(RunLog.id).desc()), page
    )
    return make_page(rows, total, page)


@run_log.get("/{item_id}", response_model=s.RunLogRead)
def get_run(item_id: int, session: SessionDep):
    return get_or_404(session, RunLog, item_id, "run")
