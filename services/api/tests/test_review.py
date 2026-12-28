"""Review, approval, flags and reference images, on the mock pipeline's output."""

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_segmenter.main import create_app as create_segmenter
from common.config import Settings
from common.schemas import ShotStatus

from .test_pipeline import SCOPE, InProcessSegmenter, Stack, segmenter, stack  # noqa: F401

SQUARE = [{"outer": [[0.1, 0.1], [0.4, 0.1], [0.4, 0.5], [0.1, 0.5]], "holes": []}]


def annotated(stack: Stack, segmenter: InProcessSegmenter) -> dict[str, int]:  # noqa: F811
    """Import the fixture sequence and run the pipeline on all of it; return shot ids."""
    shots = stack.import_sequence()
    for shot_id in shots.values():
        stack.client.put(f"/scope/shot/{shot_id}", json={"text": SCOPE})
        stack.client.post(f"/shots/{shot_id}/pipeline", json={})
    stack.work(segmenter)
    return shots


def review(stack: Stack, shot_id: int) -> dict[str, list[dict[str, object]]]:  # noqa: F811
    answer: dict[str, list[dict[str, object]]] = stack.client.get(f"/shots/{shot_id}/review").json()
    return answer


def test_edits_persist_and_make_the_annotation_human(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)["SQ010_SH0010"]
    first = review(stack, shot_id)["annotations"][0]
    body = {"polygon": SQUARE, "instruction": "Roto the arm only.", "task_type": "core_matte"}
    edited = stack.client.patch(f"/annotations/{first['id']}", json=body).json()
    assert edited["source"] == "human" and edited["status"] == "proposed"
    assert edited["bbox"] == [0.1, 0.1, 0.4, 0.5] and edited["mask_path"] is None

    saved = review(stack, shot_id)["annotations"][0]
    assert saved["polygon"] == SQUARE and saved["instruction"] == "Roto the arm only."
    assert saved["task_type"] == "core_matte"

    rejected = stack.client.patch(f"/annotations/{first['id']}", json={"status": "rejected"})
    assert rejected.json()["status"] == "rejected" and rejected.json()["source"] == "human"
    assert stack.client.patch("/annotations/999999", json={}).status_code == 404
    assert stack.client.patch(f"/annotations/{first['id']}", json={"label": ""}).status_code == 422


def test_a_drawn_region_is_a_proposed_human_annotation(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)["SQ010_SH0010"]
    body = {
        "frame": 1003,
        "task_type": "paint_wire_rig",
        "label": "wire",
        "instruction": "Paint out the wire.",
        "polygon": SQUARE,
    }
    drawn = stack.client.post(f"/shots/{shot_id}/annotations", json=body).json()
    assert drawn["source"] == "human" and drawn["status"] == "proposed"
    assert drawn["confidence"] == 1.0 and drawn["frame"] == 1003
    outside = stack.client.post(f"/shots/{shot_id}/annotations", json=body | {"frame": 5})
    assert outside.status_code == 422


def test_approving_a_shot_approves_every_proposal(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
    database: Session,
) -> None:
    shot_id = annotated(stack, segmenter)["SQ010_SH0010"]
    annotations = review(stack, shot_id)["annotations"]
    stack.client.patch(f"/annotations/{annotations[0]['id']}", json={"status": "rejected"})
    approved = stack.client.post(f"/shots/{shot_id}/approve").json()
    assert approved == {"approved": len(annotations) - 1}
    statuses = [a["status"] for a in review(stack, shot_id)["annotations"]]
    assert statuses.count("approved") == len(annotations) - 1 and "proposed" not in statuses
    assert database.get_one(models.Shot, shot_id).status == ShotStatus.APPROVED

    # A correction after approval keeps the approval; a new drawing reopens the shot.
    body = {"frame": 1001, "task_type": "roto", "label": "x", "instruction": "y", "polygon": SQUARE}
    stack.client.post(f"/shots/{shot_id}/annotations", json=body)
    database.expire_all()
    assert database.get_one(models.Shot, shot_id).status == ShotStatus.NEEDS_REVIEW


def test_sequence_approval_respects_the_minimum_confidence(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
    database: Session,
) -> None:
    shots = annotated(stack, segmenter)
    sequence_id = database.query(models.Sequence).one().id
    doubtful = shots["SQ010_SH0020"]
    for annotation in database.query(models.Annotation).filter_by(shot_id=doubtful):
        annotation.confidence = 0.2
    database.commit()

    summary = stack.client.get(f"/sequences/{sequence_id}/review").json()
    assert summary[0]["shot_id"] == doubtful and summary[0]["lowest_confidence"] == 0.2
    assert all(row["proposed"] > 0 and row["approved"] == 0 for row in summary)

    total = sum(row["proposed"] for row in summary)
    low = summary[0]["proposed"]
    body = {"min_confidence": 0.5}
    approved = stack.client.post(f"/sequences/{sequence_id}/approve", json=body).json()
    assert approved == {"approved": total - low}
    after = {
        row["shot_id"]: row for row in stack.client.get(f"/sequences/{sequence_id}/review").json()
    }
    assert after[doubtful]["proposed"] == low and after[doubtful]["status"] == "needs_review"
    assert {row["status"] for id_, row in after.items() if id_ != doubtful} == {"approved"}

    assert stack.client.post(f"/sequences/{sequence_id}/approve", json={}).json() == {
        "approved": low
    }
    assert stack.client.post("/sequences/999/approve", json={}).status_code == 404


def test_a_flag_becomes_a_task_or_is_dismissed(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shots = annotated(stack, segmenter)
    first, second = shots["SQ010_SH0010"], shots["SQ010_SH0020"]
    flag = review(stack, first)["flags"][0]
    body = {"task_type": "paint_object", "target_phrase": "light stand"}
    made = stack.client.post(f"/flags/{flag['id']}/convert", json=body).json()
    assert made["source"] == "human" and made["bbox"] == flag["bbox"]
    assert made["frame"] == flag["frame"] and made["instruction"] == flag["note"]
    assert review(stack, first)["flags"] == []
    items = stack.client.get(f"/shots/{first}/scope").json()["items"]
    assert items[-1]["target_phrase"] == "light stand" and items[-1]["id"] == made["scope_item_id"]

    other = review(stack, second)["flags"][0]
    long_phrase = {"task_type": "paint_object", "target_phrase": "one two three four five six"}
    assert stack.client.post(f"/flags/{other['id']}/convert", json=long_phrase).status_code == 422
    assert stack.client.delete(f"/flags/{other['id']}").json()["id"] == other["id"]
    assert review(stack, second)["flags"] == []
    assert stack.client.delete(f"/flags/{other['id']}").status_code == 404


def _picture() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (4000, 2000), (20, 200, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.parametrize("example", ["none", "mock"])
def test_reference_region_outlined_once_annotates_every_shot(
    stack: Stack,  # noqa: F811
    tmp_path: Path,
    example: str,
) -> None:
    shots = stack.import_sequence()
    one = shots["SQ010_SH0010"]
    upload = stack.client.put(
        "/references/upload", params={"level": "sequence", "shot_id": one}, content=_picture()
    )
    assert upload.status_code == 200, upload.text
    reference = upload.json()
    assert (reference["width"], reference["height"]) == (1920, 960)
    assert stack.client.get(f"/references/{reference['id']}/image.jpg").status_code == 200

    body = {"task_type": "paint_marker", "polygon": SQUARE, "note": "Paint out every marker."}
    region = stack.client.post(f"/references/{reference['id']}/regions", json=body).json()
    assert region["target_phrase"] == "marker" and region["bbox"] == [0.1, 0.1, 0.4, 0.5]
    edit = body | {"target_phrase": "tracking marker"}
    region = stack.client.put(f"/reference-regions/{region['id']}", json=edit).json()
    assert region["target_phrase"] == "tracking marker"
    listed = stack.client.get(f"/shots/{shots['SQ010_SH0020']}/references").json()
    assert [r["id"] for r in listed[0]["regions"]] == [region["id"]]

    stack.settings = Settings(**stack.settings.model_dump() | {"example_backend": example})
    for shot_id in shots.values():
        assert stack.client.post(f"/shots/{shot_id}/pipeline", json={}).status_code == 200
    with TestClient(create_segmenter(stack.settings)) as inner:
        stack.work(InProcessSegmenter(inner))
    for shot_id in shots.values():
        items = stack.client.get(f"/shots/{shot_id}/scope").json()["items"]
        assert [i["reference_region_id"] for i in items] == [region["id"]]
        assert items[0]["source_level"] == "sequence"
        found = review(stack, shot_id)
        assert len(found["annotations"]) == len(found["keyframes"])
        assert {a["status"] for a in found["annotations"]} == {"proposed"}
        assert {a["label"] for a in found["annotations"]} == {"tracking marker"}

    stack.client.delete(f"/reference-regions/{region['id']}")
    assert stack.client.get(f"/shots/{one}/scope").json()["items"] == []
    assert stack.client.delete(f"/references/{reference['id']}").status_code == 200
    assert stack.client.get(f"/shots/{one}/references").json() == []


def test_reference_from_a_frame_belongs_to_one_shot(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shots = stack.import_sequence()
    one, two = shots["SQ010_SH0010"], shots["SQ010_SH0020"]
    body = {"level": "shot", "shot_id": one, "frame": 1001}
    reference = stack.client.post("/references/from-frame", json=body).json()
    assert (reference["width"], reference["height"]) == (854, 480)
    assert len(stack.client.get(f"/shots/{one}/references").json()) == 1
    assert stack.client.get(f"/shots/{two}/references").json() == []
    missing = stack.client.post("/references/from-frame", json=body | {"frame": 1})
    assert missing.status_code == 404
    bad = stack.client.put(
        "/references/upload", params={"level": "shot", "shot_id": one}, content=b"not a picture"
    )
    assert bad.status_code == 422


def test_a_rough_region_is_added_to_and_removed_from_an_outline(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    from autotate_api.deps import get_refiner
    from common.polygons import pieces_to_mask
    from common.schemas import PolygonPiece
    from common.segmentation import RefineResponse

    shot_id = next(iter(annotated(stack, segmenter).values()))
    before = stack.client.get(f"/shots/{shot_id}/review").json()["annotations"][0]

    def area(annotation: dict[str, object]) -> int:
        pieces = [PolygonPiece.model_validate(p) for p in annotation["polygon"]]  # type: ignore[attr-defined]
        return int(pieces_to_mask(pieces, 200, 200).sum())

    def refine(request):  # type: ignore[no-untyped-def]
        return RefineResponse.model_validate_json(segmenter._post("/v1/segment/refine", request))

    app = stack.client.app
    app.dependency_overrides[get_refiner] = lambda: refine  # type: ignore[attr-defined]
    try:
        corner = {"outer": [[0.0, 0.0], [0.08, 0.0], [0.08, 0.08], [0.0, 0.08]], "holes": []}
        url = f"/annotations/{before['id']}/refine"
        added = stack.client.post(url, json={"mode": "add", "region": corner})
        assert added.status_code == 200, added.text
        assert area(added.json()) > area(before)
        assert added.json()["source"] == "human" and added.json()["status"] == before["status"]
        removed = stack.client.post(url, json={"mode": "remove", "region": corner})
        assert abs(area(removed.json()) - area(before)) <= 0.05 * area(before)
        # Removing everything is refused: the reviewer should reject the annotation instead.
        whole = {"outer": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], "holes": []}
        assert stack.client.post(url, json={"mode": "remove", "region": whole}).status_code == 422
        saved = stack.client.get(f"/shots/{shot_id}/review").json()["annotations"]
        assert (
            next(a for a in saved if a["id"] == before["id"])["polygon"]
            == removed.json()["polygon"]
        )
    finally:
        app.dependency_overrides.pop(get_refiner, None)  # type: ignore[attr-defined]


def test_a_keyframe_is_deleted_with_what_is_on_it(
    stack: Stack,  # noqa: F811
    segmenter: InProcessSegmenter,  # noqa: F811
) -> None:
    shot_id = annotated(stack, segmenter)["SQ010_SH0020"]
    before = stack.client.get(f"/shots/{shot_id}/review").json()
    assert len(before["keyframes"]) >= 2
    frame = before["keyframes"][-1]
    on_frame = [a for a in before["annotations"] if a["frame"] == frame]
    deleted = stack.client.delete(f"/shots/{shot_id}/keyframes/{frame}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["annotations"] == len(on_frame) > 0
    after = stack.client.get(f"/shots/{shot_id}/review").json()
    assert after["keyframes"] == before["keyframes"][:-1]
    assert all(a["frame"] != frame for a in after["annotations"])
    assert all(f["frame"] != frame for f in after["flags"])
    assert stack.client.delete(f"/shots/{shot_id}/keyframes/{frame}").status_code == 404
    for key in after["keyframes"][1:]:
        assert stack.client.delete(f"/shots/{shot_id}/keyframes/{key}").status_code == 200
    last = after["keyframes"][0]
    assert stack.client.delete(f"/shots/{shot_id}/keyframes/{last}").status_code == 409
