"""Celery application: one task per kind of job."""

from celery import Celery
from celery.signals import setup_logging

from autotate_worker.tasks import run_export, run_ingest, run_parse_scope, run_pipeline
from common.config import get_settings
from common.logging import configure_logging

settings = get_settings()
app = Celery("autotate", broker=settings.redis_url, backend=settings.redis_url)
app.conf.update(
    task_track_started=True,
    broker_connection_retry_on_startup=True,
    worker_prefetch_multiplier=1,
)


@setup_logging.connect
def _json_logging(**_: object) -> None:
    configure_logging()


@app.task(name="autotate.ping")
def ping() -> str:
    """Return "pong". Used to check that a worker picks up tasks."""
    return "pong"


@app.task(name="autotate.ingest")
def ingest(shot_id: int, job_id: int) -> None:
    """Build the proxies of one shot (section 6, step 1)."""
    run_ingest(shot_id, job_id)


@app.task(name="autotate.parse_scope")
def parse_scope(shot_id: int, job_id: int) -> None:
    """Turn the shot's scope text into roto and paint tasks (section 6, step 3)."""
    run_parse_scope(shot_id, job_id)


@app.task(name="autotate.pipeline")
def pipeline(shot_id: int, job_id: int, from_step: str = "classify") -> None:
    """Annotate one shot, from the given step to the end (section 6, steps 2 to 9)."""
    run_pipeline(shot_id, job_id, from_step)


@app.task(name="autotate.export")
def export(shot_id: int, job_id: int) -> None:
    """Write the PDF brief, JSON and annotated frames of one shot (section 9)."""
    run_export(shot_id, job_id)
