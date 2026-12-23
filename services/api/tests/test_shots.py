import shutil
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_api.main import create_app
from autotate_api.queue import get_queue
from common.config import Settings, get_settings
from common.schemas import JobState

FIXTURES = Path(__file__).parents[3] / "tests" / "fixtures" / "plates"
PNG_PLATE = "demo_show/SQ010/SQ010_SH0010/plate/SH0010.%04d.png"


@dataclass
class FakeQueue:
    sent: list[tuple[int, int]] = field(default_factory=list)

    def ingest(self, shot_id: int, job_id: int) -> None:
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


def test_browse_and_scan(client: TestClient) -> None:
    listing = client.get("/browse", params={"path": "demo_show"}).json()
    assert listing["directories"] == ["SQ010"]
    shots = client.post("/scan", json={"path": "demo_show/SQ010"}).json()["shots"]
    assert [s["code"] for s in shots] == [f"SQ010_SH00{n}0" for n in (1, 2, 3, 4)]
    assert shots[3]["skipped_reason"]
    assert client.get("/browse", params={"path": "../.."}).status_code == 400


def test_import_creates_shots_once_and_queues_ingest(client: TestClient, queue: FakeQueue) -> None:
    first = client.post("/imports", json=import_body("SQ010_SH0010")).json()
    assert len(first["created"]) == 1 and len(queue.sent) == 1
    again = client.post("/imports", json=import_body("SQ010_SH0010")).json()
    assert again == {"created": [], "skipped": ["SQ010_SH0010"]}
    shot = client.get("/tree").json()[0]["sequences"][0]["shots"][0]
    assert shot["shot"]["status"] == "new" and shot["job"]["state"] == "queued"
    busy = client.post(f"/shots/{first['created'][0]}/ingest", json={})
    assert busy.status_code == 409


def test_a_job_that_stopped_reporting_can_be_replaced(
    client: TestClient, queue: FakeQueue, database: Session
) -> None:
    shot_id = client.post("/imports", json=import_body("SQ010_SH0010")).json()["created"][0]
    job = database.get_one(models.Job, queue.sent[0][1])
    job.state = JobState.RUNNING
    database.commit()
    assert client.post(f"/shots/{shot_id}/ingest", json={}).status_code == 409
    job.updated_at = datetime.now(UTC) - timedelta(hours=1)
    database.commit()
    assert client.post(f"/shots/{shot_id}/ingest", json={}).status_code == 200
    database.refresh(job)
    assert job.state == JobState.FAILED


def test_import_rejects_a_plate_the_scan_did_not_find(client: TestClient) -> None:
    body = import_body("SQ010_SH0020")
    assert client.post("/imports", json=body).status_code == 422


def test_upload_resumes_and_never_overwrites(client: TestClient) -> None:
    path = "my_seq/SH1/plate.1001.exr"
    params = {"path": path, "total": 6}
    assert client.put("/uploads/chunk", params=params | {"offset": 0}, content=b"abc").is_success
    assert client.get("/uploads/status", params={"path": path}).json() == {
        "received": 3,
        "complete": False,
    }
    wrong = client.put("/uploads/chunk", params=params | {"offset": 0}, content=b"abc")
    assert wrong.status_code == 409
    done = client.put("/uploads/chunk", params=params | {"offset": 3}, content=b"def")
    assert done.json() == {"received": 6, "complete": True}
    other = client.put("/uploads/chunk", params=params | {"total": 9, "offset": 0}, content=b"x")
    assert other.status_code == 409
    scanned = client.post("/scan", json={"root": "uploads", "path": "my_seq"}).json()
    assert scanned["shots"][0]["candidates"][0]["first_frame"] == 1001


@pytest.mark.parametrize(
    ("path", "status"),
    [("../x/a.exr", 400), ("a.exr", 400), ("d/.a.exr", 400), ("d/script.sh", 415)],
)
def test_upload_paths_are_restricted(client: TestClient, path: str, status: int) -> None:
    response = client.put(
        "/uploads/chunk", params={"path": path, "offset": 0, "total": 1}, content=b"a"
    )
    assert response.status_code == status
