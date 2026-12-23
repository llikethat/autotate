from typing import Any

import pytest
from pydantic import ValidationError

from common.config import Settings
from common.schemas import Annotation, ScopeItem, Shot

SHOT: dict[str, Any] = {
    "id": 1,
    "sequence_id": 1,
    "code": "SQ010_SH0040",
    "plate_path": "show/sq/sh/plate.%04d.exr",
    "plate_kind": "sequence",
    "first_frame": 1001,
    "last_frame": 1096,
    "width": 1920,
    "height": 1080,
    "colorspace": "ACEScg",
}


def test_shot_rejects_reversed_range() -> None:
    with pytest.raises(ValidationError):
        Shot.model_validate(SHOT | {"last_frame": 1000})


def test_target_phrase_is_at_most_five_words() -> None:
    with pytest.raises(ValidationError):
        ScopeItem(
            id=1,
            shot_id=1,
            task_type="roto",
            target_phrase="one two three four five six",
            description="",
            priority=1,
            source_level="shot",
        )


def test_annotation_defaults_to_proposed_and_rejects_pixel_coordinates() -> None:
    data: dict[str, Any] = {
        "id": 1,
        "shot_id": 1,
        "frame": 1001,
        "task_type": "roto",
        "bbox": (0, 0, 1, 1),
        "polygon": [
            {"outer": [(0, 0), (1, 0), (1, 1)], "holes": [[(0.5, 0.2), (0.8, 0.2), (0.8, 0.6)]]}
        ],
        "label": "actor",
        "instruction": "Roto the actor.",
        "complexity": "low",
        "confidence": 0.5,
    }
    assert Annotation.model_validate(data).status == "proposed"
    with pytest.raises(ValidationError):
        Annotation.model_validate(data | {"bbox": (0, 0, 640, 480)})
    with pytest.raises(ValidationError):
        Annotation.model_validate(data | {"polygon": [{"outer": [(0, 0), (1, 1)]}]})


@pytest.mark.parametrize("backend", ["none", "mock"])
def test_depth_backend_values(backend: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEPTH_BACKEND", backend)
    assert Settings().depth_backend == backend
