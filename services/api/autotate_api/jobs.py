"""Creating jobs and handing them to the worker."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from autotate_api import models
from common import schemas as s

# A running job that has not reported for this long is taken to have died with its worker.
STALE_AFTER = timedelta(minutes=10)


def _is_stale(job: models.Job) -> bool:
    updated = job.updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return job.state == s.JobState.RUNNING and datetime.now(UTC) - updated > STALE_AFTER


def require_idle(session: Session, shot_id: int) -> None:
    """Answer 409 if the shot has a job in progress; fail jobs whose worker stopped."""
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


def queue_job(
    session: Session,
    shot: models.Shot,
    kind: str,
    send: Callable[[int, int], None],
    on_failure: s.ShotStatus | None = None,
) -> models.Job:
    """Create a job, commit, and send it. `on_failure` is the shot status if sending fails."""
    job = models.Job(shot_id=shot.id, kind=kind)
    session.add(job)
    session.commit()
    try:
        send(shot.id, job.id)
    except Exception as error:
        job.state, job.error = s.JobState.FAILED, f"could not queue the job: {error}"
        if on_failure:
            shot.status = on_failure
        session.commit()
        raise HTTPException(503, "the job queue is not reachable") from error
    return job


def latest_job(session: Session, shot_id: int, *kinds: str) -> models.Job | None:
    """Return the newest job of the given kinds for a shot."""
    query = select(models.Job).where(models.Job.shot_id == shot_id, models.Job.kind.in_(kinds))
    return session.scalars(query.order_by(models.Job.id.desc())).first()
