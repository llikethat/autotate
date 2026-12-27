from autotate_worker.app import app
from autotate_worker.export import format_ranges, frame_ranges, merge_ranges
from common.schemas import Annotation, Track

SQUARE = [{"outer": [(0.1, 0.1), (0.4, 0.1), (0.4, 0.5)], "holes": []}]


def _annotation(frame: int, track_id: int | None) -> Annotation:
    return Annotation.model_validate(
        {
            "id": frame,
            "shot_id": 1,
            "frame": frame,
            "task_type": "roto",
            "bbox": (0.1, 0.1, 0.4, 0.5),
            "polygon": SQUARE,
            "label": "actor",
            "instruction": "Roto the actor.",
            "complexity": "low",
            "confidence": 0.9,
            "status": "approved",
            "track_id": track_id,
        }
    )


def test_export_task_is_registered() -> None:
    assert "autotate.export" in app.tasks


def test_touching_and_overlapping_ranges_are_joined() -> None:
    assert merge_ranges([(1020, 1030), (1001, 1010), (1011, 1015), (1028, 1040)]) == [
        (1001, 1015),
        (1020, 1040),
    ]
    assert format_ranges([(1001, 1015), (1052, 1052)]) == "1001-1015, 1052"


def test_frame_ranges_come_from_the_track_or_else_the_annotation() -> None:
    track = Track(
        id=7,
        shot_id=1,
        scope_item_id=1,
        first_frame=1001,
        last_frame=1040,
        visible_ranges=[(1001, 1010), (1030, 1040)],
    )
    annotations = [_annotation(1005, 7), _annotation(1032, 7), _annotation(1020, None)]
    assert frame_ranges(annotations, [track]) == [(1001, 1010), (1020, 1020), (1030, 1040)]
