"""Built-in guides (read-only), served from the content index."""

from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel

from .. import content

router = APIRouter(prefix="/guides", tags=["guides"])


class GuideSummary(BaseModel):
    id: str
    title: str
    stage: str | None
    kind: str
    tags: list[str]


class GuideRead(GuideSummary):
    front_matter: dict[str, Any]
    body: str


@router.get("", response_model=list[GuideSummary])
def list_guides():
    return [
        GuideSummary(id=g.id, title=g.title, stage=g.stage, kind=g.kind, tags=g.tags)
        for g in content.load_guides().values()
    ]


@router.get("/{guide_id}", response_model=GuideRead)
def get_guide(guide_id: Annotated[str, Path(max_length=101, pattern=r"^[A-Za-z0-9_-]+$")]):
    g = content.load_guides().get(guide_id)  # only ids from the index can match
    if g is None:
        raise HTTPException(status_code=404, detail="guide not found")
    return GuideRead(
        id=g.id,
        title=g.title,
        stage=g.stage,
        kind=g.kind,
        tags=g.tags,
        front_matter=g.meta,
        body=g.body,
    )
