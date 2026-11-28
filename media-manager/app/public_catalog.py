import json
import re
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from .config import PROFILES

router = APIRouter(prefix="/api/v1/catalog")
PUBLIC_ID = r"^[0-9a-f]{32}$"


class Quality(BaseModel):
    profile: str | None
    width: int | None
    height: int | None
    target_bitrate_kbps: int | None
    average_bandwidth_bps: int | None
    bandwidth_bps: int | None
    segment_count: int | None


class PublicMedia(BaseModel):
    id: str
    title: str
    stream_type: Literal["fixed", "adaptive"]
    duration_seconds: float | None
    segment_seconds: int | None
    manifest_path: str
    qualities: list[Quality]


class CatalogPage(BaseModel):
    items: list[PublicMedia]
    next_after: str | None


def public_representation(row):
    root = f'/videos/{row["id"]}/{row["version"]}'
    if row["stream_type"] == "adaptive":
        return PublicMedia(
            id=row["id"], title=row["title"][:120], stream_type="adaptive",
            duration_seconds=row["duration"], segment_seconds=row["segment_seconds"],
            manifest_path=f"{root}/master.m3u8",
            qualities=[Quality.model_validate(quality) for quality in json.loads(row["variants_json"])],
        )
    profile = PROFILES.get(row["profile"])
    return PublicMedia(
        id=row["id"],
        title=row["title"][:120],
        stream_type="fixed",
        duration_seconds=row["duration"],
        segment_seconds=row["segment_seconds"],
        manifest_path=f"{root}/index.m3u8",
        qualities=[Quality(
            profile=row["profile"] if profile else None,
            width=row["width"],
            height=row["height"],
            target_bitrate_kbps=profile[2] // 1000 if profile else None,
            average_bandwidth_bps=row["bitrate"],
            bandwidth_bps=None,
            segment_count=row["segments"],
        )],
    )


@router.get("", response_model=CatalogPage)
def list_published(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    after: Annotated[str | None, Query(pattern=PUBLIC_ID)] = None,
):
    rows = request.app.state.catalog.public_page(after or "", limit)
    items = [public_representation(row) for row in rows[:limit]]
    return CatalogPage(items=items, next_after=items[-1].id if len(rows) > limit else None)


@router.get("/{media_id}", response_model=PublicMedia)
def get_published(request: Request, media_id: str):
    if re.fullmatch(PUBLIC_ID, media_id):
        row = request.app.state.catalog.public_item(media_id)
        if row is not None:
            return public_representation(row)
    raise HTTPException(404, "Vídeo publicado não encontrado.")
