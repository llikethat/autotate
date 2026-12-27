"""Exporting approved work: queue the export and download its files (CLAUDE.md section 9)."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_api.deps import QueueDep, SessionDep, SettingsDep
from autotate_api.jobs import latest_job, queue_job, require_idle
from autotate_api.routes.pipeline import SkippedShot
from common import schemas as s
from common.paths import export_dir
from common.schemas import ExportFile

router = APIRouter()
EXPORT_KIND = "export"


class ExportRequest(BaseModel):
    shot_ids: list[int] = Field(min_length=1, max_length=1000)


class ExportRun(BaseModel):
    jobs: list[s.Job]
    skipped: list[SkippedShot]


class ExportState(BaseModel):
    shot_id: int
    approved: int
    """How many of the shot's annotations are approved now. Only these are exported."""
    job: s.Job | None
    """The latest export job."""
    files: list[ExportFile]
    """The files that can be downloaded. Only these names are served."""


def _shot(session: Session, shot_id: int) -> models.Shot:
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    return shot


def _files(settings: SettingsDep, shot_id: int) -> list[ExportFile]:
    folder = export_dir(settings.data_root, shot_id)
    return [name for name in ExportFile if (folder / name.value).is_file()]


def _approved_counts(session: Session) -> dict[int, int]:
    query = (
        select(models.Annotation.shot_id, func.count())
        .where(models.Annotation.status == s.AnnotationStatus.APPROVED)
        .group_by(models.Annotation.shot_id)
    )
    return {shot_id: count for shot_id, count in session.execute(query)}


def _start(session: Session, queue: QueueDep, shot: models.Shot) -> s.Job:
    require_idle(session, shot.id)
    return s.Job.model_validate(queue_job(session, shot, EXPORT_KIND, queue.export))


@router.post("/shots/{shot_id}/export", response_model=s.Job)
def export_shot(shot_id: int, session: SessionDep, queue: QueueDep) -> s.Job:
    """Queue the export of one shot's approved annotations."""
    return _start(session, queue, _shot(session, shot_id))


@router.post("/exports", response_model=ExportRun)
def export_shots(request: ExportRequest, session: SessionDep, queue: QueueDep) -> ExportRun:
    """Queue one export job per chosen shot. A shot that is busy is listed as skipped."""
    shots = [_shot(session, shot_id) for shot_id in dict.fromkeys(request.shot_ids)]
    run = ExportRun(jobs=[], skipped=[])
    for shot in shots:
        try:
            run.jobs.append(_start(session, queue, shot))
        except HTTPException as refusal:
            if refusal.status_code != 409:
                raise
            run.skipped.append(SkippedShot(code=shot.code, reason=str(refusal.detail)))
    return run


@router.get("/exports", response_model=list[ExportState])
def export_states(session: SessionDep, settings: SettingsDep) -> list[ExportState]:
    """Return, for every shot, its approved count, latest export job and export files."""
    query = select(models.Job).where(models.Job.kind == EXPORT_KIND).order_by(models.Job.id)
    jobs = {job.shot_id: s.Job.model_validate(job) for job in session.scalars(query)}
    approved = _approved_counts(session)
    return [
        ExportState(
            shot_id=shot_id,
            approved=approved.get(shot_id, 0),
            job=jobs.get(shot_id),
            files=_files(settings, shot_id),
        )
        for shot_id in session.scalars(select(models.Shot.id).order_by(models.Shot.id))
    ]


@router.get("/shots/{shot_id}/export", response_model=ExportState)
def export_state(shot_id: int, session: SessionDep, settings: SettingsDep) -> ExportState:
    """Return a shot's latest export job and which export files exist."""
    _shot(session, shot_id)
    job = latest_job(session, shot_id, EXPORT_KIND)
    return ExportState(
        shot_id=shot_id,
        approved=_approved_counts(session).get(shot_id, 0),
        job=s.Job.model_validate(job) if job else None,
        files=_files(settings, shot_id),
    )


@router.get("/shots/{shot_id}/export/{name}", response_class=FileResponse)
def export_file(
    shot_id: int, name: ExportFile, session: SessionDep, settings: SettingsDep
) -> FileResponse:
    """Download one export file. The download is named after the shot code."""
    shot = _shot(session, shot_id)
    path = export_dir(settings.data_root, shot_id) / name.value
    if not path.is_file():
        raise HTTPException(404, "not exported yet")
    return FileResponse(
        path, filename=f"{shot.code}_{name.value}", headers={"Cache-Control": "no-cache"}
    )
