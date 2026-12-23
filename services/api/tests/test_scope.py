from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_worker.tasks import run_parse_scope
from common.config import Settings
from common.schemas import JobState

from .conftest import FakeQueue, import_body

PROMPTS = Path(__file__).parents[3] / "prompts"


def make_shot(client: TestClient, database: Session) -> int:
    shot_id: int = client.post("/imports", json=import_body("SQ010_SH0010")).json()["created"][0]
    shot = database.get_one(models.Shot, shot_id)
    shot.first_frame = 1001
    for job in database.query(models.Job):
        job.state = JobState.SUCCEEDED
    database.commit()
    return shot_id


def parse(client: TestClient, queue: FakeQueue, shot_id: int, source: str = "typed") -> None:
    assert client.post(f"/shots/{shot_id}/scope/parse").status_code == 200
    settings = Settings(prompts_root=PROMPTS, scope_source=source)
    run_parse_scope(*queue.sent[-1], settings)


def test_typed_scope_at_three_levels_becomes_tasks(
    client: TestClient, database: Session, queue: FakeQueue
) -> None:
    shot_id = make_shot(client, database)
    levels = client.get(f"/shots/{shot_id}/scope").json()["levels"]
    texts = {
        "show": "Remove the tracking markers.",
        "sequence": "Lighting: warmer key light.",
        "shot": "Roto the actor.",
    }
    for level in levels:
        url = f"/scope/{level['level']}/{level['owner_id']}"
        assert client.put(url, json={"text": texts[level["level"]]}).status_code == 200
    parse(client, queue, shot_id)
    scope = client.get(f"/shots/{shot_id}/scope").json()
    assert [(i["task_type"], i["source_level"]) for i in scope["items"]] == [
        ("paint_marker", "show"),
        ("roto", "shot"),
    ]
    assert "Lighting" in scope["effective"] and scope["note"] is None


def test_no_scope_and_no_roto_work_are_reported(
    client: TestClient, database: Session, queue: FakeQueue
) -> None:
    shot_id = make_shot(client, database)
    parse(client, queue, shot_id)
    assert client.get(f"/shots/{shot_id}/scope").json()["note"] == "no scope found"
    client.put(f"/scope/shot/{shot_id}", json={"text": "Animation only."})
    parse(client, queue, shot_id)
    assert client.get(f"/shots/{shot_id}/scope").json()["note"] == "no roto and paint work found"


def test_mock_source_text_is_shown_and_parsed(
    client: TestClient, database: Session, queue: FakeQueue
) -> None:
    shot_id = make_shot(client, database)
    parse(client, queue, shot_id, "mock")
    scope = client.get(f"/shots/{shot_id}/scope").json()
    assert "Lighting" in scope["fetched"]
    assert [i["task_type"] for i in scope["items"]] == ["roto", "paint_marker"]


def test_tasks_can_be_added_changed_and_deleted(client: TestClient, database: Session) -> None:
    shot_id = make_shot(client, database)
    body = {"task_type": "roto", "target_phrase": "car", "description": "", "priority": 1}
    item = client.post(f"/shots/{shot_id}/scope-items", json=body).json()
    changed = client.put(f"/scope-items/{item['id']}", json=body | {"task_type": "clean_plate"})
    assert changed.json()["task_type"] == "clean_plate"
    too_long = body | {"target_phrase": "one two three four five six"}
    assert client.put(f"/scope-items/{item['id']}", json=too_long).status_code == 422
    assert client.delete(f"/scope-items/{item['id']}").status_code == 200
    assert client.get(f"/shots/{shot_id}/scope").json()["items"] == []


def test_parsing_does_not_change_what_the_viewer_shows(
    client: TestClient, database: Session, queue: FakeQueue
) -> None:
    shot_id = make_shot(client, database)
    parse(client, queue, shot_id)
    assert client.get(f"/shots/{shot_id}").json()["job"]["kind"] == "ingest"


def test_departments_can_be_selected(client: TestClient, database: Session) -> None:
    listed = client.get("/departments").json()
    assert [d["code"] for d in listed if d["enabled"]] == ["roto_paint"]
    assert client.put("/settings/departments", json={"enabled": ["nope"]}).status_code == 422
    saved = client.put("/settings/departments", json={"enabled": ["lighting"]}).json()
    assert [d["code"] for d in saved if d["enabled"]] == ["lighting"]
    shot_id = make_shot(client, database)
    assert client.post(f"/shots/{shot_id}/scope/parse").status_code == 409
