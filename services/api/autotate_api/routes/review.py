"""Reviewing what the pipeline proposed: edit, approve, reject, and flags (CLAUDE.md section 8)."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_api.deps import RefinerDep, SessionDep, SettingsDep
from common import schemas as s
from common.geometry import bounding_box
from common.segmentation import RefineRequest
from common.segmenter_http import SegmenterError

router = APIRouter()


class AnnotationEdit(BaseModel):
    """What a supervisor changes. Fields left out stay as they are."""

    status: s.AnnotationStatus | None = None
    task_type: s.TaskType | None = None
    label: str | None = Field(default=None, min_length=1, max_length=256)
    instruction: str | None = Field(default=None, min_length=1)
    polygon: list[s.PolygonPiece] | None = Field(default=None, min_length=1)


class Refinement(BaseModel):
    """A rough region to add to an annotation's outline or remove from it."""

    mode: Literal["add", "remove"]
    region: s.PolygonPiece


class KeyframeDeleted(BaseModel):
    keyframes: list[int]
    """The keyframes the shot still has."""
    annotations: int
    flags: int
    """How many annotations and flags on that frame were deleted with it."""


class NewAnnotation(BaseModel):
    """A region a supervisor draws by hand."""

    frame: int
    task_type: s.TaskType
    label: str = Field(min_length=1, max_length=256)
    instruction: str = Field(min_length=1)
    polygon: list[s.PolygonPiece] = Field(min_length=1)
    complexity: s.Complexity = s.Complexity.MEDIUM


class Approved(BaseModel):
    approved: int
    """How many annotations this call approved."""


class SequenceApproval(BaseModel):
    min_confidence: s.Unit | None = None
    """Approve only annotations at or above this confidence. None approves every proposal."""


class ShotReviewSummary(BaseModel):
    shot_id: int
    code: str
    status: s.ShotStatus
    proposed: int
    approved: int
    lowest_confidence: float | None
    """Of the proposed annotations; None when there are none."""


class FlagToTask(BaseModel):
    task_type: s.TaskType
    target_phrase: str = Field(min_length=1, max_length=128)


def pieces_bbox(pieces: list[s.PolygonPiece]) -> s.BBox:
    """Take an outline; return the box around all its pieces."""
    return bounding_box(point for piece in pieces for point in piece.outer)


def _counts(session: Session, shot_id: int) -> tuple[int, int]:
    """Take a shot; return how many of its annotations are proposed and how many approved."""
    query = (
        select(models.Annotation.status, func.count())
        .where(models.Annotation.shot_id == shot_id)
        .group_by(models.Annotation.status)
    )
    counts = {status: count for status, count in session.execute(query)}
    return (
        counts.get(s.AnnotationStatus.PROPOSED, 0),
        counts.get(s.AnnotationStatus.APPROVED, 0),
    )


def refresh_shot_status(session: Session, shot_id: int) -> None:
    """Mark a reviewed shot approved when no proposal is left, and back when one appears."""
    shot = session.get_one(models.Shot, shot_id)
    if shot.status not in (s.ShotStatus.NEEDS_REVIEW, s.ShotStatus.APPROVED):
        return
    proposed, approved = _counts(session, shot_id)
    done = proposed == 0 and approved > 0
    shot.status = s.ShotStatus.APPROVED if done else s.ShotStatus.NEEDS_REVIEW


def _annotation(session: Session, annotation_id: int) -> models.Annotation:
    annotation = session.get(models.Annotation, annotation_id)
    if annotation is None:
        raise HTTPException(404, "no such annotation")
    return annotation


def _shot(session: Session, shot_id: int) -> models.Shot:
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    return shot


@router.patch("/annotations/{annotation_id}", response_model=s.Annotation)
def edit_annotation(annotation_id: int, body: AnnotationEdit, session: SessionDep) -> s.Annotation:
    """Approve, reject or correct one annotation. A correction makes it a human annotation."""
    annotation = _annotation(session, annotation_id)
    changes = body.model_dump(exclude_unset=True, exclude={"status", "polygon"})
    if any(value is None for value in changes.values()) or (
        "polygon" in body.model_fields_set and body.polygon is None
    ):
        raise HTTPException(422, "a field that is sent must have a value")
    for name, value in changes.items():
        setattr(annotation, name, value)
    if body.polygon is not None:
        annotation.polygon = [piece.model_dump(mode="json") for piece in body.polygon]
        annotation.bbox = list(pieces_bbox(body.polygon))
        # The saved mask no longer matches the corrected outline.
        annotation.mask_path = None
    if changes or body.polygon is not None:
        annotation.source = s.AnnotationSource.HUMAN
    if body.status is not None:
        annotation.status = body.status
    session.flush()
    refresh_shot_status(session, annotation.shot_id)
    session.commit()
    return s.Annotation.model_validate(annotation)


@router.post("/shots/{shot_id}/annotations", response_model=s.Annotation)
def add_annotation(shot_id: int, body: NewAnnotation, session: SessionDep) -> s.Annotation:
    """Save a region drawn by hand, as a proposed human annotation."""
    shot = _shot(session, shot_id)
    first, last = shot.first_frame, shot.last_frame
    if first is None or last is None or not first <= body.frame <= last:
        raise HTTPException(422, "the frame is outside the shot")
    annotation = models.Annotation(
        shot_id=shot_id,
        frame=body.frame,
        task_type=body.task_type,
        bbox=list(pieces_bbox(body.polygon)),
        polygon=[piece.model_dump(mode="json") for piece in body.polygon],
        label=body.label,
        instruction=body.instruction,
        complexity=body.complexity,
        complexity_reasons=[],
        confidence=1.0,
        source=s.AnnotationSource.HUMAN,
    )
    session.add(annotation)
    session.flush()
    refresh_shot_status(session, shot_id)
    session.commit()
    return s.Annotation.model_validate(annotation)


def _approve(session: Session, shot_ids: list[int], min_confidence: float | None) -> int:
    """Approve the proposed annotations of the given shots; return how many."""
    wanted = [
        models.Annotation.shot_id.in_(shot_ids),
        models.Annotation.status == s.AnnotationStatus.PROPOSED,
    ]
    if min_confidence is not None:
        wanted.append(models.Annotation.confidence >= min_confidence)
    count = session.scalar(select(func.count()).select_from(models.Annotation).where(*wanted))
    session.execute(
        update(models.Annotation).where(*wanted).values(status=s.AnnotationStatus.APPROVED)
    )
    session.flush()
    for shot_id in shot_ids:
        refresh_shot_status(session, shot_id)
    session.commit()
    return count or 0


@router.post("/shots/{shot_id}/approve", response_model=Approved)
def approve_shot(shot_id: int, session: SessionDep) -> Approved:
    """Approve every proposed annotation of one shot."""
    _shot(session, shot_id)
    return Approved(approved=_approve(session, [shot_id], None))


def _sequence_shots(session: Session, sequence_id: int) -> list[models.Shot]:
    if session.get(models.Sequence, sequence_id) is None:
        raise HTTPException(404, "no such sequence")
    query = select(models.Shot).where(models.Shot.sequence_id == sequence_id)
    return list(session.scalars(query.order_by(models.Shot.code)))


@router.post("/sequences/{sequence_id}/approve", response_model=Approved)
def approve_sequence(sequence_id: int, body: SequenceApproval, session: SessionDep) -> Approved:
    """Approve the proposed annotations of a whole sequence, optionally above a confidence."""
    shots = _sequence_shots(session, sequence_id)
    return Approved(approved=_approve(session, [shot.id for shot in shots], body.min_confidence))


@router.get("/sequences/{sequence_id}/review", response_model=list[ShotReviewSummary])
def sequence_review(sequence_id: int, session: SessionDep) -> list[ShotReviewSummary]:
    """List a sequence's shots, the least certain first, so only doubtful shots need opening."""
    summaries = []
    for shot in _sequence_shots(session, sequence_id):
        lowest = session.scalar(
            select(func.min(models.Annotation.confidence)).where(
                models.Annotation.shot_id == shot.id,
                models.Annotation.status == s.AnnotationStatus.PROPOSED,
            )
        )
        proposed, approved = _counts(session, shot.id)
        summaries.append(
            ShotReviewSummary(
                shot_id=shot.id,
                code=shot.code,
                status=shot.status,
                proposed=proposed,
                approved=approved,
                lowest_confidence=lowest,
            )
        )
    return sorted(
        summaries, key=lambda x: (x.lowest_confidence is None, x.lowest_confidence or 0.0, x.code)
    )


def _flag(session: Session, flag_id: int) -> models.Flag:
    flag = session.get(models.Flag, flag_id)
    if flag is None:
        raise HTTPException(404, "no such flag")
    return flag


@router.post("/flags/{flag_id}/convert", response_model=s.Annotation)
def convert_flag(flag_id: int, body: FlagToTask, session: SessionDep) -> s.Annotation:
    """Turn a flag into a task of the shot, with a proposed annotation where the flag was."""
    flag = _flag(session, flag_id)
    try:
        fields = s.ScopeItemFields(
            task_type=body.task_type,
            target_phrase=body.target_phrase,
            description=flag.note,
            priority=1,
        )
    except ValueError as error:
        raise HTTPException(422, "the phrase must be 1 to 5 words") from error
    last = session.scalar(
        select(func.max(models.ScopeItem.priority)).where(models.ScopeItem.shot_id == flag.shot_id)
    )
    item = models.ScopeItem(
        shot_id=flag.shot_id,
        source_level=s.ScopeLevel.SHOT,
        **fields.model_dump() | {"priority": (last or 0) + 1},
    )
    session.add(item)
    session.flush()
    x0, y0, x1, y1 = flag.bbox
    box = s.PolygonPiece(outer=[(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    annotation = models.Annotation(
        shot_id=flag.shot_id,
        scope_item_id=item.id,
        frame=flag.frame,
        task_type=body.task_type,
        bbox=list(flag.bbox),
        polygon=[box.model_dump(mode="json")],
        label=body.target_phrase,
        instruction=flag.note,
        complexity=s.Complexity.MEDIUM,
        complexity_reasons=[],
        confidence=1.0,
        source=s.AnnotationSource.HUMAN,
    )
    session.add(annotation)
    session.delete(flag)
    session.flush()
    refresh_shot_status(session, annotation.shot_id)
    session.commit()
    return s.Annotation.model_validate(annotation)


@router.delete("/flags/{flag_id}", response_model=s.Flag)
def dismiss_flag(flag_id: int, session: SessionDep) -> s.Flag:
    """Dismiss a flag and return what it was."""
    flag = _flag(session, flag_id)
    removed = s.Flag.model_validate(flag)
    session.delete(flag)
    session.commit()
    return removed


@router.post("/annotations/{annotation_id}/refine", response_model=s.Annotation)
def refine_annotation(
    annotation_id: int,
    body: Refinement,
    session: SessionDep,
    settings: SettingsDep,
    refiner: RefinerDep,
) -> s.Annotation:
    """Solve again with a rough region: add what it points at to the outline, or remove it.

    The segmenter finds the exact edge. The result replaces the outline and makes the
    annotation a human one. Its status does not change.
    """
    annotation = _annotation(session, annotation_id)
    proxy = settings.data_root / str(annotation.shot_id) / "proxy" / f"{annotation.frame}.jpg"
    request = RefineRequest(
        image_path=str(proxy),
        polygon=[s.PolygonPiece.model_validate(piece) for piece in annotation.polygon],
        hint=body.region,
        mode=body.mode,
    )
    try:
        solved = refiner(request).polygon
    except SegmenterError as error:
        raise HTTPException(502, str(error)) from error
    if not solved:
        raise HTTPException(422, "nothing would be left of the region; reject it instead")
    annotation.polygon = [piece.model_dump(mode="json") for piece in solved]
    annotation.bbox = list(pieces_bbox(solved))
    annotation.mask_path = None
    annotation.source = s.AnnotationSource.HUMAN
    session.commit()
    return s.Annotation.model_validate(annotation)


@router.delete("/shots/{shot_id}/keyframes/{frame}", response_model=KeyframeDeleted)
def delete_keyframe(shot_id: int, frame: int, session: SessionDep) -> KeyframeDeleted:
    """Remove one keyframe of a shot, with every annotation and flag on that frame.

    The last keyframe cannot be removed: a shot needs one to be annotated.
    """
    shot = _shot(session, shot_id)
    if frame not in shot.keyframes:
        raise HTTPException(404, "that frame is not a keyframe of this shot")
    if len(shot.keyframes) == 1:
        raise HTTPException(409, "a shot needs at least one keyframe")
    shot.keyframes = [key for key in shot.keyframes if key != frame]
    counts = []
    for table in (models.Annotation, models.Flag):
        on_frame = (table.shot_id == shot_id, table.frame == frame)
        counts.append(session.scalar(select(func.count()).select_from(table).where(*on_frame)) or 0)
        session.execute(delete(table).where(*on_frame))
    session.flush()
    refresh_shot_status(session, shot_id)
    session.commit()
    return KeyframeDeleted(keyframes=list(shot.keyframes), annotations=counts[0], flags=counts[1])
