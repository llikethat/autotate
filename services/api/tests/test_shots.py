from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from autotate_api import models
from common.schemas import JobState

from .conftest import FakeQueue, import_body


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
