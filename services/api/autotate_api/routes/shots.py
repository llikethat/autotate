"""Importing shots, browsing them and serving their proxy frames."""

from datetime import UTC, datetime, timedelta
from enum import StrEnum

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_api.deps import QueueDep, SessionDep, SettingsDep, root_path, safe_path
from autotate_api.queue import JobQueue
from common import schemas as s
from common.scan import PlateCandidate, scan_directory

router = APIRouter()
# A running job that has not reported for this long is taken to have died with its worker.
STALE_AFTER = timedelta(minutes=10)
CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"


class ImportShot(BaseModel):
    code: str = Field(pattern=CODE_PATTERN)
    plate_path: str


class ImportRequest(BaseModel):
    root: s.PlateRoot = s.PlateRoot.PLATES
    path: str = ""
    """The scanned sequence folder."""
    show_code: str = Field(pattern=CODE_PATTERN)
    sequence_code: str = Field(pattern=CODE_PATTERN)
    colorspace: str | None = Field(default=None, max_length=128)
    """None lets ingest decide per plate."""
    shots: list[ImportShot] = Field(min_length=1)


class ImportResult(BaseModel):
    created: list[int]
    skipped: list[str]
    """Shot codes that already exist in the sequence."""


class ShotSummary(BaseModel):
    shot: s.Shot
    job: s.Job | None


class SequenceNode(BaseModel):
    id: int
    code: str
    shots: list[ShotSummary]


class ShowNode(BaseModel):
    id: int
    code: str
    sequences: list[SequenceNode]


class ShotDetail(ShotSummary):
    frames: list[int]
    """Frame numbers that have a proxy, in order."""


class IngestAgain(BaseModel):
    colorspace: str | None = Field(default=None, max_length=128)


class ImageSize(StrEnum):
    PROXY = "proxy"
    THUMB = "thumb"


def _show(session: Session, code: str) -> models.Show:
    show = session.scalar(select(models.Show).where(models.Show.code == code))
    if show is None:
        show = models.Show(code=code)
        session.add(show)
        session.flush()
    return show


def _sequence(session: Session, show_id: int, code: str) -> models.Sequence:
    query = select(models.Sequence).where(
        models.Sequence.show_id == show_id, models.Sequence.code == code
    )
    sequence = session.scalar(query)
    if sequence is None:
        sequence = models.Sequence(show_id=show_id, code=code)
        session.add(sequence)
        session.flush()
    return sequence


def _queue_ingest(session: Session, queue: JobQueue, shot: models.Shot) -> None:
    """Create an ingest job, commit, and hand it to the worker."""
    job = models.Job(shot_id=shot.id, kind="ingest")
    session.add(job)
    session.commit()
    try:
        queue.ingest(shot.id, job.id)
    except Exception as error:
        job.state, job.error = s.JobState.FAILED, f"could not queue the job: {error}"
        shot.status = s.ShotStatus.FAILED
        session.commit()
        raise HTTPException(503, "the job queue is not reachable") from error


def _checked_plates(settings: SettingsDep, request: ImportRequest) -> list[PlateCandidate]:
    """Scan again and accept only plates the scan itself found for that shot."""
    base = root_path(settings, request.root)
    directory = safe_path(base, request.path)
    if not directory.is_dir():
        raise HTTPException(404, f"no such folder: {request.path}")
    found = {shot.code: shot.candidates for shot in scan_directory(directory, base)}
    plates = []
    for wanted in request.shots:
        match = [c for c in found.get(wanted.code, []) if c.path == wanted.plate_path]
        if not match:
            raise HTTPException(422, f"{wanted.code}: plate not found in the scanned folder")
        plates.append(match[0])
    return plates


@router.post("/imports", response_model=ImportResult)
def import_shots(
    request: ImportRequest, session: SessionDep, settings: SettingsDep, queue: QueueDep
) -> ImportResult:
    """Create the confirmed shots of a sequence and queue their ingest."""
    plates = _checked_plates(settings, request)
    sequence = _sequence(session, _show(session, request.show_code).id, request.sequence_code)
    existing = set(
        session.scalars(select(models.Shot.code).where(models.Shot.sequence_id == sequence.id))
    )
    result = ImportResult(created=[], skipped=[])
    for wanted, plate in zip(request.shots, plates, strict=True):
        if wanted.code in existing:
            result.skipped.append(wanted.code)
            continue
        existing.add(wanted.code)
        shot = models.Shot(
            sequence_id=sequence.id,
            code=wanted.code,
            plate_root=request.root,
            plate_path=plate.path,
            plate_kind=plate.kind,
            colorspace=request.colorspace or None,
        )
        session.add(shot)
        session.flush()
        result.created.append(shot.id)
        _queue_ingest(session, queue, shot)
    session.commit()
    return result


def _latest_jobs(session: Session) -> dict[int, s.Job]:
    jobs = session.scalars(select(models.Job).order_by(models.Job.id))
    return {job.shot_id: s.Job.model_validate(job) for job in jobs}


@router.get("/tree", response_model=list[ShowNode])
def tree(session: SessionDep) -> list[ShowNode]:
    """Return every show with its sequences, shots and latest job."""
    jobs = _latest_jobs(session)
    shots: dict[int, list[ShotSummary]] = {}
    for shot in session.scalars(select(models.Shot).order_by(models.Shot.code)):
        summary = ShotSummary(shot=s.Shot.model_validate(shot), job=jobs.get(shot.id))
        shots.setdefault(shot.sequence_id, []).append(summary)
    sequences: dict[int, list[SequenceNode]] = {}
    for seq in session.scalars(select(models.Sequence).order_by(models.Sequence.code)):
        node = SequenceNode(id=seq.id, code=seq.code, shots=shots.get(seq.id, []))
        sequences.setdefault(seq.show_id, []).append(node)
    return [
        ShowNode(id=show.id, code=show.code, sequences=sequences.get(show.id, []))
        for show in session.scalars(select(models.Show).order_by(models.Show.code))
    ]


def _shot(session: Session, shot_id: int) -> models.Shot:
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    return shot


@router.get("/shots/{shot_id}", response_model=ShotDetail)
def shot_detail(shot_id: int, session: SessionDep, settings: SettingsDep) -> ShotDetail:
    """Return a shot, its latest job and the frames that can be viewed."""
    shot = _shot(session, shot_id)
    job = session.scalar(
        select(models.Job).where(models.Job.shot_id == shot_id).order_by(models.Job.id.desc())
    )
    proxies = settings.data_root / str(shot_id) / ImageSize.PROXY
    frames = sorted(int(p.stem) for p in proxies.glob("*.jpg")) if proxies.is_dir() else []
    return ShotDetail(
        shot=s.Shot.model_validate(shot),
        job=s.Job.model_validate(job) if job else None,
        frames=frames,
    )


def _is_stale(job: models.Job) -> bool:
    updated = job.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return job.state == s.JobState.RUNNING and datetime.now(UTC) - updated > STALE_AFTER


@router.post("/shots/{shot_id}/ingest", response_model=ShotSummary)
def ingest_again(
    shot_id: int, request: IngestAgain, session: SessionDep, queue: QueueDep
) -> ShotSummary:
    """Run ingest again, optionally with another colour space."""
    shot = _shot(session, shot_id)
    active = session.scalars(
        select(models.Job).where(
            models.Job.shot_id == shot_id,
            models.Job.state.in_([s.JobState.QUEUED, s.JobState.RUNNING]),
        )
    ).all()
    if any(not _is_stale(job) for job in active):
        raise HTTPException(409, "this shot already has a job in progress")
    for job in active:
        job.state, job.error = s.JobState.FAILED, "the worker stopped while running this job"
    shot.colorspace = request.colorspace or None
    shot.status = s.ShotStatus.NEW
    _queue_ingest(session, queue, shot)
    latest = session.scalars(
        select(models.Job).where(models.Job.shot_id == shot_id).order_by(models.Job.id.desc())
    ).first()
    return ShotSummary(
        shot=s.Shot.model_validate(shot), job=s.Job.model_validate(latest) if latest else None
    )


@router.get("/shots/{shot_id}/frames/{frame}/{size}.jpg", response_class=FileResponse)
def frame_image(shot_id: int, frame: int, size: ImageSize, settings: SettingsDep) -> FileResponse:
    """Serve one proxy or thumbnail."""
    path = settings.data_root / str(shot_id) / size / f"{frame}.jpg"
    if not path.is_file():
        raise HTTPException(404, "no such frame")
    return FileResponse(path, headers={"Cache-Control": "no-cache"})
