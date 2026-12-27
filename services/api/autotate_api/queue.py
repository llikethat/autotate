"""Sends jobs to the worker by task name, so the API never imports worker code."""

from functools import lru_cache
from typing import Protocol

from celery import Celery

from common.config import get_settings


class JobQueue(Protocol):
    def ingest(self, shot_id: int, job_id: int) -> None:
        """Queue the ingest of one shot."""
        ...

    def parse_scope(self, shot_id: int, job_id: int) -> None:
        """Queue scope parsing of one shot."""
        ...

    def pipeline(self, shot_id: int, job_id: int, from_step: str) -> None:
        """Queue the annotation pipeline of one shot, starting at one step."""
        ...

    def export(self, shot_id: int, job_id: int) -> None:
        """Queue the export of one shot."""
        ...


class CeleryQueue:
    def __init__(self, url: str) -> None:
        self._app = Celery("autotate", broker=url)

    def ingest(self, shot_id: int, job_id: int) -> None:
        """Queue the ingest of one shot."""
        self._app.send_task("autotate.ingest", args=[shot_id, job_id])

    def parse_scope(self, shot_id: int, job_id: int) -> None:
        """Queue scope parsing of one shot."""
        self._app.send_task("autotate.parse_scope", args=[shot_id, job_id])

    def pipeline(self, shot_id: int, job_id: int, from_step: str) -> None:
        """Queue the annotation pipeline of one shot, starting at one step."""
        self._app.send_task("autotate.pipeline", args=[shot_id, job_id, from_step])

    def export(self, shot_id: int, job_id: int) -> None:
        """Queue the export of one shot."""
        self._app.send_task("autotate.export", args=[shot_id, job_id])


@lru_cache
def get_queue() -> JobQueue:
    """Return the process-wide job queue."""
    return CeleryQueue(get_settings().redis_url)
