"""Celery tasks that read and write the database around the pure pipeline functions."""

import logging
import time
from dataclasses import asdict
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from autotate_api import db, models, scope_store
from autotate_worker.ingest import IngestRequest, ingest_plate
from common.config import Settings, get_settings
from common.departments import ROTO_PAINT, load_departments
from common.paths import resolve_under
from common.schemas import JobState, PlateRoot, ScopeLevel, ScopeSourceName, ShotStatus
from common.scope import external_source
from common.vlm import ScopeParseRequest, make_vlm, render_scope_prompt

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


def representative_frames(proxy_dir: Path) -> list[Path]:
    """Take a proxy folder; return its first, middle and last frame."""
    frames = sorted(proxy_dir.glob("*.jpg"), key=lambda p: int(p.stem))
    if not frames:
        return []
    return list(dict.fromkeys([frames[0], frames[len(frames) // 2], frames[-1]]))


def _fetch_scope(session: Session, shot: models.Shot, settings: Settings) -> None:
    """Refresh the shot's text from the external scope source, if one is configured."""
    source = external_source(settings.scope_source)
    if source is None:
        return
    sequence = session.get_one(models.Sequence, shot.sequence_id)
    show = session.get_one(models.Show, sequence.show_id)
    text = source.shot_scope(show.code, sequence.code, shot.code)
    scope_store.save_doc(session, ScopeLevel.SHOT, shot.id, ScopeSourceName.MOCK, text or "")


def _parse(session: Session, shot: models.Shot, settings: Settings) -> int:
    """Replace the shot's scope items with what the model finds; return how many."""
    departments = load_departments(settings.prompts_root)
    if ROTO_PAINT not in scope_store.enabled_departments(session, departments):
        raise RuntimeError("roto and paint is turned off in Settings")
    _fetch_scope(session, shot, settings)
    typed, _, shot_text = scope_store.level_texts(session, shot)
    texts = typed | {ScopeLevel.SHOT: shot_text}
    items = []
    if any(text.strip() for text in texts.values()):
        images = representative_frames(settings.data_root / str(shot.id) / "proxy")
        request = ScopeParseRequest(texts, shot.shot_type, images)
        prompt = render_scope_prompt(settings.prompts_root / "parse_scope.md", request)
        items = make_vlm(settings.vlm_backend).parse_scope(request, prompt).items
    session.execute(delete(models.ScopeItem).where(models.ScopeItem.shot_id == shot.id))
    session.add_all(models.ScopeItem(shot_id=shot.id, **item.model_dump()) for item in items)
    return len(items)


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
            count = _parse(session, shot, settings)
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
