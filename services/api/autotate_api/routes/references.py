"""Reference images and the regions outlined on them (CLAUDE.md section 6b)."""

import io
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_api.deps import SessionDep, SettingsDep
from autotate_api.routes.review import pieces_bbox
from common import schemas as s
from common.config import Settings
from common.marks import draw_marks
from common.vlm import DescribeRequest, RegionToName, describe_prompt, make_vlm

router = APIRouter()
MAX_IMAGE_BYTES = 16 * 1024 * 1024
PROXY_LONG_EDGE = 1920
FOLDER = "references"


class ReferenceDetail(BaseModel):
    reference: s.Reference
    regions: list[s.ReferenceRegion]


class FromFrame(BaseModel):
    level: s.ReferenceLevel
    shot_id: int
    frame: int


class NewRegion(s.ReferenceRegionFields):
    target_phrase: str | None = Field(default=None, max_length=128)
    """Left out, the VLM writes it from the outlined region."""


class RegionEdit(s.ReferenceRegionFields):
    target_phrase: str = Field(min_length=1, max_length=128)


def _owner(session: Session, level: s.ReferenceLevel, shot_id: int) -> int:
    """Take a level and the shot the user is on; return the sequence or shot that owns."""
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    return shot.sequence_id if level == s.ReferenceLevel.SEQUENCE else shot.id


def _create(
    session: Session, settings: Settings, level: s.ReferenceLevel, owner_id: int, image: Image.Image
) -> s.Reference:
    """Save an image as a proxy-sized sRGB JPEG under DATA_ROOT and record it."""
    picture = image.convert("RGB")
    picture.thumbnail((PROXY_LONG_EDGE, PROXY_LONG_EDGE))
    reference = models.Reference(
        level=level, owner_id=owner_id, image_path="", width=picture.width, height=picture.height
    )
    session.add(reference)
    session.flush()
    reference.image_path = f"{FOLDER}/{reference.id}.jpg"
    target = settings.data_root / reference.image_path
    target.parent.mkdir(parents=True, exist_ok=True)
    picture.save(target, quality=92)
    session.commit()
    return s.Reference.model_validate(reference)


@router.put("/references/upload", response_model=s.Reference)
async def upload_reference(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    level: s.ReferenceLevel,
    shot_id: int,
) -> s.Reference:
    """Save an uploaded picture (the raw request body) as a reference for a shot or its sequence.

    ASSUMPTION: the picture is already display-referred (JPEG, PNG or TIFF), so no colour
    conversion is applied.
    """
    owner_id = _owner(session, level, shot_id)
    body = bytearray()
    async for piece in request.stream():
        body.extend(piece)
        if len(body) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "the picture is larger than 16 MiB")

    def save() -> s.Reference:
        try:
            with Image.open(io.BytesIO(bytes(body))) as image:
                return _create(session, settings, level, owner_id, image)
        except (UnidentifiedImageError, OSError) as error:
            raise HTTPException(422, "not a picture this server can read") from error

    return await run_in_threadpool(save)


@router.post("/references/from-frame", response_model=s.Reference)
def reference_from_frame(
    body: FromFrame, session: SessionDep, settings: SettingsDep
) -> s.Reference:
    """Use one frame of an ingested shot as a reference for the shot or its sequence."""
    owner_id = _owner(session, body.level, body.shot_id)
    proxy = settings.data_root / str(body.shot_id) / "proxy" / f"{body.frame}.jpg"
    if not proxy.is_file():
        raise HTTPException(404, "no such frame")
    with Image.open(proxy) as image:
        return _create(session, settings, body.level, owner_id, image)


def _regions(session: Session, reference_id: int) -> list[models.ReferenceRegion]:
    query = select(models.ReferenceRegion).where(
        models.ReferenceRegion.reference_id == reference_id
    )
    return list(session.scalars(query.order_by(models.ReferenceRegion.id)))


@router.get("/shots/{shot_id}/references", response_model=list[ReferenceDetail])
def shot_references(shot_id: int, session: SessionDep) -> list[ReferenceDetail]:
    """Return the references that apply to a shot: its own and those of its sequence."""
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    applies = (
        (models.Reference.level == s.ReferenceLevel.SEQUENCE)
        & (models.Reference.owner_id == shot.sequence_id)
    ) | ((models.Reference.level == s.ReferenceLevel.SHOT) & (models.Reference.owner_id == shot.id))
    found = session.scalars(select(models.Reference).where(applies).order_by(models.Reference.id))
    return [
        ReferenceDetail(
            reference=s.Reference.model_validate(reference),
            regions=[s.ReferenceRegion.model_validate(r) for r in _regions(session, reference.id)],
        )
        for reference in found
    ]


def _reference(session: Session, reference_id: int) -> models.Reference:
    reference = session.get(models.Reference, reference_id)
    if reference is None:
        raise HTTPException(404, "no such reference")
    return reference


@router.get("/references/{reference_id}/image.jpg", response_class=FileResponse)
def reference_image(reference_id: int, session: SessionDep, settings: SettingsDep) -> FileResponse:
    """Serve a reference image."""
    path = settings.data_root / _reference(session, reference_id).image_path
    if not path.is_file():
        raise HTTPException(404, "the reference image is missing")
    return FileResponse(path, headers={"Cache-Control": "no-cache"})


def _remove_regions(session: Session, region_ids: list[int]) -> None:
    """Delete regions and the tasks made from them."""
    made = models.ScopeItem.reference_region_id.in_(region_ids)
    session.execute(delete(models.ScopeItem).where(made))
    session.execute(delete(models.ReferenceRegion).where(models.ReferenceRegion.id.in_(region_ids)))


@router.delete("/references/{reference_id}", response_model=s.Reference)
def delete_reference(reference_id: int, session: SessionDep, settings: SettingsDep) -> s.Reference:
    """Delete a reference, its regions and the tasks made from them."""
    reference = _reference(session, reference_id)
    removed = s.Reference.model_validate(reference)
    _remove_regions(session, [region.id for region in _regions(session, reference_id)])
    session.delete(reference)
    session.commit()
    (settings.data_root / removed.image_path).unlink(missing_ok=True)
    return removed


def _name_region(
    session: Session,
    settings: Settings,
    reference: models.Reference,
    region: models.ReferenceRegion,
) -> str:
    """Ask the VLM what one outlined region shows; return its 1 to 5 word phrase.

    One call per reference: every region is drawn, numbered, on the image the VLM sees.
    """
    regions = _regions(session, reference.id)
    numbers = {r.id: number for number, r in enumerate(regions, 1)}
    outlines = {
        numbers[r.id]: [s.PolygonPiece.model_validate(piece) for piece in r.polygon]
        for r in regions
    }
    request_regions = [
        RegionToName(number=numbers[r.id], task_type=r.task_type, note=r.note) for r in regions
    ]
    with tempfile.TemporaryDirectory() as folder:
        marked = Path(folder) / "marked.jpg"
        draw_marks(settings.data_root / reference.image_path, outlines, marked)
        request = DescribeRequest(image=marked, regions=request_regions)
        prompt = describe_prompt(settings.prompts_root / "describe_reference.md", request)
        try:
            answer = make_vlm(settings).describe_regions(request, prompt)
        except Exception as error:
            raise HTTPException(502, f"the model could not name the region: {error}") from error
    phrases = {named.number: named.phrase for named in answer.regions}
    if numbers[region.id] not in phrases:
        raise HTTPException(502, "the model did not name the region; type a phrase instead")
    return phrases[numbers[region.id]]


def _checked_phrase(phrase: str) -> str:
    if not 1 <= len(phrase.split()) <= 5:
        raise HTTPException(422, "the phrase must be 1 to 5 words")
    return phrase.strip()


@router.post("/references/{reference_id}/regions", response_model=s.ReferenceRegion)
def add_region(
    reference_id: int, body: NewRegion, session: SessionDep, settings: SettingsDep
) -> s.ReferenceRegion:
    """Save an outlined region. Without a phrase, the VLM names what the outline shows."""
    reference = _reference(session, reference_id)
    region = models.ReferenceRegion(
        reference_id=reference_id,
        task_type=body.task_type,
        polygon=[piece.model_dump(mode="json") for piece in body.polygon],
        bbox=list(pieces_bbox(body.polygon)),
        note=body.note,
        target_phrase=_checked_phrase(body.target_phrase) if body.target_phrase else "",
    )
    session.add(region)
    session.flush()
    if not region.target_phrase:
        region.target_phrase = _name_region(session, settings, reference, region)
    session.commit()
    return s.ReferenceRegion.model_validate(region)


def _region(session: Session, region_id: int) -> models.ReferenceRegion:
    region = session.get(models.ReferenceRegion, region_id)
    if region is None:
        raise HTTPException(404, "no such region")
    return region


@router.put("/reference-regions/{region_id}", response_model=s.ReferenceRegion)
def edit_region(region_id: int, body: RegionEdit, session: SessionDep) -> s.ReferenceRegion:
    """Change a region's outline, task type, note or phrase."""
    region = _region(session, region_id)
    region.task_type = body.task_type
    region.polygon = [piece.model_dump(mode="json") for piece in body.polygon]
    region.bbox = list(pieces_bbox(body.polygon))
    region.note = body.note
    region.target_phrase = _checked_phrase(body.target_phrase)
    session.commit()
    return s.ReferenceRegion.model_validate(region)


@router.delete("/reference-regions/{region_id}", response_model=s.ReferenceRegion)
def delete_region(region_id: int, session: SessionDep) -> s.ReferenceRegion:
    """Delete a region and the tasks made from it; return what it was."""
    region = _region(session, region_id)
    removed = s.ReferenceRegion.model_validate(region)
    _remove_regions(session, [region_id])
    session.commit()
    return removed
