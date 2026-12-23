"""The full mock pipeline on the fixture sequence, through the API and the worker code."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import BaseModel
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_segmenter.main import create_app as create_segmenter
from autotate_worker.tasks import run_ingest, run_pipeline
from common.config import Settings
from common.schemas import JobState
from common.segmentation import (
    DepthRequest,
    DepthResponse,
    ImageRequest,
    ImageResponse,
    VideoRequest,
    VideoResponse,
)

from .conftest import FakeQueue

PROMPTS = Path(__file__).parents[3] / "prompts"
SCOPE = "Roto the actor. Remove the tracking markers. Lighting: add a rim light."


class InProcessSegmenter:
    """The real segmenter application with mock models, called without a network."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def _post(self, path: str, body: BaseModel) -> bytes:
        response = self._client.post(path, json=body.model_dump(mode="json"))
        assert response.status_code == 200, response.text
        content: bytes = response.content
        return content

    def video(self, request: VideoRequest) -> VideoResponse:
        return VideoResponse.model_validate_json(self._post("/v1/segment/video", request))

    def image(self, request: ImageRequest) -> ImageResponse:
        return ImageResponse.model_validate_json(self._post("/v1/segment/image", request))

    def depth(self, request: DepthRequest) -> DepthResponse:
        return DepthResponse.model_validate_json(self._post("/v1/depth/image", request))


class Stack:
    """The API client plus what a worker would be configured with."""

    def __init__(self, client: TestClient, queue: FakeQueue, tmp_path: Path, depth: str) -> None:
        self.client, self.queue = client, queue
        self.settings = Settings(
            plates_root=tmp_path / "plates",
            uploads_root=tmp_path / "uploads",
            data_root=tmp_path / "data",
            prompts_root=PROMPTS,
            depth_backend=depth,
        )

    def work(self, segmenter: InProcessSegmenter | None = None) -> None:
        """Run every queued job the way the worker would."""
        while self.queue.sent:
            shot_id, job_id = self.queue.sent.pop(0)
            if segmenter is None:
                run_ingest(shot_id, job_id, self.settings)
            else:
                step = self.queue.steps.pop(0)
                run_pipeline(shot_id, job_id, step, self.settings, segmenter)

    def import_sequence(self) -> dict[str, int]:
        """Scan and import the fixture sequence, ingest it, and return shot ids by code."""
        scan = self.client.post("/scan", json={"path": "demo_show/SQ010"}).json()
        shots = [
            {"code": shot["code"], "plate_path": shot["candidates"][0]["path"]}
            for shot in scan["shots"]
            if shot["candidates"]
        ]
        body = {"path": "demo_show/SQ010", "show_code": "demo", "sequence_code": "SQ010"}
        self.client.post("/imports", json=body | {"shots": shots})
        self.work()
        tree = self.client.get("/tree").json()
        return {s["shot"]["code"]: s["shot"]["id"] for s in tree[0]["sequences"][0]["shots"]}


@pytest.fixture(params=["none", "mock"])
def stack(
    request: pytest.FixtureRequest, client: TestClient, queue: FakeQueue, tmp_path: Path
) -> Stack:
    return Stack(client, queue, tmp_path, request.param)


@pytest.fixture
def segmenter(stack: Stack) -> Iterator[InProcessSegmenter]:
    with TestClient(create_segmenter(stack.settings)) as client:
        yield InProcessSegmenter(client)


def test_one_click_annotates_the_whole_sequence(
    stack: Stack, segmenter: InProcessSegmenter, database: Session
) -> None:
    shots = stack.import_sequence()
    sequence_id = database.query(models.Sequence).one().id
    stack.client.put(f"/scope/sequence/{sequence_id}", json={"text": SCOPE})
    run = stack.client.post(f"/sequences/{sequence_id}/pipeline", json={}).json()
    assert len(run["jobs"]) == 3 and run["skipped"] == []
    stack.work(segmenter)

    tree = stack.client.get("/tree").json()[0]["sequences"][0]["shots"]
    assert {s["shot"]["status"] for s in tree} == {"needs_review"}
    assert {s["pipeline_job"]["state"] for s in tree} == {"succeeded"}
    motion = {s["shot"]["code"]: s["shot"]["camera_motion"] for s in tree}
    assert motion["SQ010_SH0010"] == "static" and motion["SQ010_SH0020"] == "moving"
    assert {s["shot"]["shot_type"] for s in tree} == {"chroma_green"}

    depth_on = stack.settings.depth_backend == "mock"
    for shot_id in shots.values():
        review = stack.client.get(f"/shots/{shot_id}/review").json()
        keyframes = review["keyframes"]
        assert {1001, 1016} <= set(keyframes) and len(keyframes) <= 12
        annotations = review["annotations"]
        assert {a["task_type"] for a in annotations} == {"roto", "paint_marker"}
        assert len(annotations) == 2 * len(keyframes)
        for annotation in annotations:
            assert annotation["status"] == "proposed" and annotation["source"] == "model"
            assert annotation["frame"] in keyframes
            assert len(annotation["polygon"][0]["outer"]) >= 3
            assert annotation["instruction"]
            assert (annotation["depth_order"] in (1, 2)) == depth_on
            mask = stack.settings.data_root / annotation["mask_path"]
            assert Image.open(mask).size == (854, 480)
        assert [t["visible_ranges"] for t in review["tracks"]] == [[[1001, 1016]]] * 2
        assert [f["frame"] for f in review["flags"]] == [keyframes[0]]


def test_running_again_replaces_proposals_but_keeps_approved_and_edited_tasks(
    stack: Stack, segmenter: InProcessSegmenter, database: Session
) -> None:
    shot_id = stack.import_sequence()["SQ010_SH0010"]
    stack.client.put(f"/scope/shot/{shot_id}", json={"text": SCOPE})
    assert stack.client.post(f"/shots/{shot_id}/pipeline", json={}).status_code == 200
    stack.work(segmenter)
    first = stack.client.get(f"/shots/{shot_id}/review").json()["annotations"]
    approved = database.get_one(models.Annotation, first[0]["id"])
    approved.status = "approved"  # type: ignore[assignment]
    database.commit()
    item = stack.client.get(f"/shots/{shot_id}/scope").json()["items"][0]
    stack.client.delete(f"/scope-items/{item['id']}")

    body = {"from_step": "localize"}
    assert stack.client.post(f"/shots/{shot_id}/pipeline", json=body).status_code == 200
    stack.work(segmenter)
    again = stack.client.get(f"/shots/{shot_id}/review").json()["annotations"]
    assert [a["id"] for a in again if a["status"] == "approved"] == [first[0]["id"]]
    proposed = [a for a in again if a["status"] == "proposed"]
    assert {a["task_type"] for a in proposed} == {"paint_marker"}
    assert len(proposed) == len(first) // 2


def test_shot_without_roto_or_paint_work_finishes_with_nothing(
    stack: Stack, segmenter: InProcessSegmenter
) -> None:
    shot_id = stack.import_sequence()["SQ010_SH0010"]
    stack.client.put(f"/scope/shot/{shot_id}", json={"text": "Animation: polish the walk."})
    stack.client.post(f"/shots/{shot_id}/pipeline", json={})
    stack.work(segmenter)
    detail = stack.client.get(f"/shots/{shot_id}").json()
    assert detail["shot"]["status"] == "ingested"
    assert detail["pipeline_job"]["state"] == JobState.SUCCEEDED
    assert stack.client.get(f"/shots/{shot_id}/scope").json()["note"] == (
        "no roto and paint work found"
    )
    assert stack.client.get(f"/shots/{shot_id}/review").json()["annotations"] == []


def test_failed_step_is_reported_on_the_job(stack: Stack, segmenter: InProcessSegmenter) -> None:
    shot_id = stack.import_sequence()["SQ010_SH0010"]
    stack.client.put(f"/scope/shot/{shot_id}", json={"text": SCOPE})
    stack.client.post(f"/shots/{shot_id}/pipeline", json={"from_step": "verify"})
    with pytest.raises(RuntimeError):
        stack.work(segmenter)
    detail = stack.client.get(f"/shots/{shot_id}").json()
    assert detail["shot"]["status"] == "failed"
    assert "step 'verify' failed: no candidate regions yet" in detail["pipeline_job"]["error"]
    # A failed run does not block the next one.
    assert stack.client.post(f"/shots/{shot_id}/pipeline", json={}).status_code == 200


def test_pipeline_needs_an_ingested_shot_and_roto_paint_enabled(
    stack: Stack, client: TestClient, database: Session
) -> None:
    scan = client.post("/scan", json={"path": "demo_show/SQ010"}).json()["shots"][0]
    shot = {"code": scan["code"], "plate_path": scan["candidates"][0]["path"]}
    body = {"path": "demo_show/SQ010", "show_code": "demo", "sequence_code": "SQ010"}
    shot_id = client.post("/imports", json=body | {"shots": [shot]}).json()["created"][0]
    assert client.post(f"/shots/{shot_id}/pipeline", json={}).status_code == 409
    sequence_id = database.query(models.Sequence).one().id
    run = client.post(f"/sequences/{sequence_id}/pipeline", json={}).json()
    assert run["jobs"] == [] and run["skipped"][0]["reason"] == "ingest the shot first"
    client.put("/settings/departments", json={"enabled": []})
    assert client.post(f"/sequences/{sequence_id}/pipeline", json={}).status_code == 409
