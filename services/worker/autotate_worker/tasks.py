"""Celery tasks that read and write the database around the pure pipeline functions."""

import logging
import time
from dataclasses import asdict
from pathlib import Path

from sqlalchemy.orm import Session

from autotate_api import db, models
from autotate_worker.ingest import IngestRequest, ingest_plate
from common.config import Settings, get_settings
from common.paths import resolve_under
from common.schemas import JobState, PlateRoot, ShotStatus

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
