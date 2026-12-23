"""Running the annotation pipeline and reading what it proposed."""

from enum import StrEnum
from functools import partial

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from autotate_api import models, scope_store
from autotate_api.deps import QueueDep, SessionDep, SettingsDep
from autotate_api.jobs import queue_job, require_idle
from common import schemas as s
from common.departments import ROTO_PAINT, load_departments

router = APIRouter()


class PipelineStep(StrEnum):
    """Where a run starts. A run always continues to the last step."""

    CLASSIFY = "classify"
    SCOPE = "scope"
    KEYFRAMES = "keyframes"
    LOCALIZE = "localize"
    DEPTH = "depth"
    VERIFY = "verify"
    FLAGS = "flags"


class RunRequest(BaseModel):
    from_step: PipelineStep = PipelineStep.CLASSIFY


class SkippedShot(BaseModel):
    code: str
    reason: str


class SequenceRun(BaseModel):
    jobs: list[s.Job]
    skipped: list[SkippedShot]


class Review(BaseModel):
    """What the pipeline proposed for one shot."""

    keyframes: list[int]
    annotations: list[s.Annotation]
    tracks: list[s.Track]
    flags: list[s.Flag]


def _require_roto_paint(session: Session, settings: SettingsDep) -> None:
    known = load_departments(settings.prompts_root)
    if ROTO_PAINT not in scope_store.enabled_departments(session, known):
        raise HTTPException(409, "roto and paint is turned off in Settings")


def _start(session: Session, queue: QueueDep, shot: models.Shot, step: PipelineStep) -> s.Job:
    if shot.first_frame is None:
        raise HTTPException(409, "ingest the shot first")
    require_idle(session, shot.id)
    send = partial(queue.pipeline, from_step=step.value)
    return s.Job.model_validate(queue_job(session, shot, "pipeline", send))


@router.post("/shots/{shot_id}/pipeline", response_model=s.Job)
def run_shot(
    shot_id: int, request: RunRequest, session: SessionDep, settings: SettingsDep, queue: QueueDep
) -> s.Job:
    """Queue the annotation pipeline for one shot."""
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    _require_roto_paint(session, settings)
    return _start(session, queue, shot, request.from_step)


@router.post("/sequences/{sequence_id}/pipeline", response_model=SequenceRun)
def run_sequence(
    sequence_id: int,
    request: RunRequest,
    session: SessionDep,
    settings: SettingsDep,
    queue: QueueDep,
) -> SequenceRun:
    """Queue one job per shot of a sequence, so one failed shot does not stop the others."""
    if session.get(models.Sequence, sequence_id) is None:
        raise HTTPException(404, "no such sequence")
    _require_roto_paint(session, settings)
    query = select(models.Shot).where(models.Shot.sequence_id == sequence_id)
    run = SequenceRun(jobs=[], skipped=[])
    for shot in session.scalars(query.order_by(models.Shot.code)).all():
        try:
            run.jobs.append(_start(session, queue, shot, request.from_step))
        except HTTPException as refusal:
            if refusal.status_code != 409:
                raise
            run.skipped.append(SkippedShot(code=shot.code, reason=str(refusal.detail)))
    return run


@router.get("/shots/{shot_id}/review", response_model=Review)
def review(shot_id: int, session: SessionDep) -> Review:
    """Return a shot's keyframes, annotations, tracks and flags."""
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    annotations = select(models.Annotation).where(models.Annotation.shot_id == shot_id)
    tracks = select(models.Track).where(models.Track.shot_id == shot_id)
    flags = select(models.Flag).where(models.Flag.shot_id == shot_id)
    return Review(
        keyframes=list(shot.keyframes),
        annotations=[
            s.Annotation.model_validate(row)
            for row in session.scalars(
                annotations.order_by(models.Annotation.frame, models.Annotation.id)
            )
        ],
        tracks=[s.Track.model_validate(row) for row in session.scalars(tracks)],
        flags=[
            s.Flag.model_validate(row)
            for row in session.scalars(flags.order_by(models.Flag.frame, models.Flag.id))
        ],
    )
