"""Celery tasks that read and write the database around the pure pipeline functions."""

import logging
import time
from dataclasses import asdict
from pathlib import Path

from sqlalchemy.orm import Session

from autotate_api import db, models
from autotate_worker.export import export_shot
from autotate_worker.ingest import IngestRequest, ingest_plate
from autotate_worker.pipeline import Context, run_steps
from autotate_worker.scope import parse_scope
from autotate_worker.segmenter_client import HttpSegmenter, SegmenterClient
from common.config import Settings, get_settings
from common.paths import resolve_under
from common.schemas import JobState, PlateRoot, ShotStatus
from common.vlm import make_vlm

logger = logging.getLogger("worker")
PROGRESS_INTERVAL_SECONDS = 1.0


def plate_location(shot: models.Shot, settings: Settings) -> Path:
    """Take a shot; return the absolute path of its plate or sequence pattern."""
    roots = {PlateRoot.PLATES: settings.plates_root, PlateRoot.UPLOADS: settings.uploads_root}
    return resolve_under(roots[shot.plate_root], shot.plate_path)


class ProgressWriter:
    """Saves job progress, at most once per interval."""

    def __init__(self, session: Session, job: models.Job) -> None:
        self._session, self._job, self._last = session, job, 0.0

    def __call__(self, value: float) -> None:
        if time.monotonic() - self._last >= PROGRESS_INTERVAL_SECONDS:
            self._job.progress = value
            self._session.commit()
            self._last = time.monotonic()


def run_ingest(shot_id: int, job_id: int, settings: Settings | None = None) -> None:
    """Ingest one shot and record the outcome on the shot and its job."""
    settings = settings or get_settings()
    log = {"shot_id": shot_id, "job_id": job_id}
    with db.new_session() as session:
        shot = session.get(models.Shot, shot_id)
        job = session.get(models.Job, job_id)
        if shot is None or job is None:
            logger.error("ingest asked for a shot or job that does not exist", extra=log)
            return
        job.state, job.progress, job.error = JobState.RUNNING, 0.0, None
        shot.status = ShotStatus.INGESTING
        session.commit()
        start = time.monotonic()
        try:
            request = IngestRequest(
                plate=plate_location(shot, settings),
                kind=shot.plate_kind,
                out_dir=settings.data_root / str(shot.id),
                colorspace=shot.colorspace,
                video_start_frame=settings.video_start_frame,
            )
            result = ingest_plate(request, settings.ocio_config, ProgressWriter(session, job))
        except Exception as error:
            job.state, job.error = JobState.FAILED, str(error) or type(error).__name__
            shot.status = ShotStatus.FAILED
            session.commit()
            logger.exception("ingest failed", extra=log)
            raise
        for name, value in asdict(result).items():
            setattr(shot, name, value)
        shot.status = ShotStatus.INGESTED
        job.state, job.progress = JobState.SUCCEEDED, 1.0
        session.commit()
        duration = round((time.monotonic() - start) * 1000)
        logger.info("ingest done", extra=log | {"duration_ms": duration})


def run_parse_scope(shot_id: int, job_id: int, settings: Settings | None = None) -> None:
    """Parse one shot's scope and record the outcome on the job."""
    settings = settings or get_settings()
    log = {"shot_id": shot_id, "job_id": job_id}
    with db.new_session() as session:
        shot = session.get(models.Shot, shot_id)
        job = session.get(models.Job, job_id)
        if shot is None or job is None:
            logger.error("parse asked for a shot or job that does not exist", extra=log)
            return
        job.state, job.progress, job.error = JobState.RUNNING, 0.0, None
        session.commit()
        start = time.monotonic()
        try:
            count = parse_scope(session, shot, settings)
        except Exception as error:
            session.rollback()
            job.state, job.error = JobState.FAILED, str(error) or type(error).__name__
            session.commit()
            logger.exception("scope parsing failed", extra=log)
            raise
        job.state, job.progress = JobState.SUCCEEDED, 1.0
        session.commit()
        duration = round((time.monotonic() - start) * 1000)
        extra = log | {"model": settings.vlm_backend, "duration_ms": duration}
        logger.info("scope parsed into %d tasks", count, extra=extra)


def run_pipeline(
    shot_id: int,
    job_id: int,
    from_step: str = "classify",
    settings: Settings | None = None,
    segmenter: SegmenterClient | None = None,
) -> None:
    """Annotate one shot (section 6, steps 2 to 9) and record the outcome.

    A shot whose scope holds no roto or paint work finishes without annotations and keeps
    its `ingested` status.
    """
    settings = settings or get_settings()
    log = {"shot_id": shot_id, "job_id": job_id}
    with db.new_session() as session:
        shot = session.get(models.Shot, shot_id)
        job = session.get(models.Job, job_id)
        if shot is None or job is None:
            logger.error("pipeline asked for a shot or job that does not exist", extra=log)
            return
        job.state, job.progress, job.error = JobState.RUNNING, 0.0, None
        shot.status = ShotStatus.PROCESSING
        session.commit()
        start = time.monotonic()
        context = Context(
            session=session,
            shot=shot,
            job=job,
            settings=settings,
            vlm=make_vlm(settings),
            segmenter=segmenter or HttpSegmenter(settings.segmenter_base_url),
        )
        try:
            has_tasks = run_steps(context, from_step)
        except Exception as error:
            session.rollback()
            job.state, job.error = JobState.FAILED, str(error) or type(error).__name__
            shot.status = ShotStatus.FAILED
            session.commit()
            logger.exception("pipeline failed", extra=log)
            raise
        shot.status = ShotStatus.NEEDS_REVIEW if has_tasks else ShotStatus.INGESTED
        job.state, job.progress = JobState.SUCCEEDED, 1.0
        session.commit()
        duration = round((time.monotonic() - start) * 1000)
        logger.info("pipeline done", extra=log | {"duration_ms": duration})


def run_export(shot_id: int, job_id: int, settings: Settings | None = None) -> None:
    """Write one shot's brief, JSON and annotated frames, and record the outcome on the job.

    Only approved annotations are exported. A shot with none fails with a readable message.
    """
    settings = settings or get_settings()
    log = {"shot_id": shot_id, "job_id": job_id}
    with db.new_session() as session:
        shot = session.get(models.Shot, shot_id)
        job = session.get(models.Job, job_id)
        if shot is None or job is None:
            logger.error("export asked for a shot or job that does not exist", extra=log)
            return
        job.state, job.progress, job.error = JobState.RUNNING, 0.0, None
        session.commit()
        start = time.monotonic()
        try:
            count = export_shot(session, shot, settings.data_root, ProgressWriter(session, job))
        except Exception as error:
            session.rollback()
            job.state, job.error = JobState.FAILED, str(error) or type(error).__name__
            session.commit()
            logger.exception("export failed", extra=log)
            raise
        job.state, job.progress = JobState.SUCCEEDED, 1.0
        session.commit()
        duration = round((time.monotonic() - start) * 1000)
        logger.info("exported %d annotations", count, extra=log | {"duration_ms": duration})
