import shutil
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from autotate_api.main import create_app
from autotate_api.queue import get_queue
from common.config import Settings, get_settings

FIXTURES = Path(__file__).parents[3] / "tests" / "fixtures" / "plates"
PNG_PLATE = "demo_show/SQ010/SQ010_SH0010/plate/SH0010.%04d.png"


@dataclass
class FakeQueue:
    sent: list[tuple[int, int]] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)

    def ingest(self, shot_id: int, job_id: int) -> None:
        self.sent.append((shot_id, job_id))

    def parse_scope(self, shot_id: int, job_id: int) -> None:
        self.sent.append((shot_id, job_id))

    def pipeline(self, shot_id: int, job_id: int, from_step: str) -> None:
        self.sent.append((shot_id, job_id))
        self.steps.append(from_step)

    def export(self, shot_id: int, job_id: int) -> None:
        self.sent.append((shot_id, job_id))


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def client(tmp_path: Path, database: Session, queue: FakeQueue) -> Iterator[TestClient]:
    shutil.copytree(FIXTURES, tmp_path / "plates")
    settings = Settings(
        plates_root=tmp_path / "plates",
        uploads_root=tmp_path / "uploads",
        data_root=tmp_path / "data",
        prompts_root=Path(__file__).parents[3] / "prompts",
    )
    settings.uploads_root.mkdir()
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_queue] = lambda: queue
    with TestClient(app) as test_client:
        yield test_client


def import_body(*codes: str) -> dict[str, object]:
    return {
        "path": "demo_show/SQ010",
        "show_code": "demo_show",
        "sequence_code": "SQ010",
        "shots": [{"code": code, "plate_path": PNG_PLATE} for code in codes],
    }
