"""Celery application. Pipeline, ingest and export tasks are added in later phases."""

from celery import Celery
from celery.signals import setup_logging

from common.config import get_settings
from common.logging import configure_logging

settings = get_settings()
app = Celery("autotate", broker=settings.redis_url, backend=settings.redis_url)
app.conf.update(task_track_started=True, broker_connection_retry_on_startup=True)


@setup_logging.connect
def _json_logging(**_: object) -> None:
    configure_logging()


@app.task(name="autotate.ping")
def ping() -> str:
    """Return "pong". Used to check that a worker picks up tasks."""
    return "pong"
