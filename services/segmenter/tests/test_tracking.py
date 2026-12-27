from pathlib import Path

import numpy as np

from autotate_segmenter.backends import Backends
from autotate_segmenter.interfaces import Box
from autotate_segmenter.tracking import filter_boxes, phrase_detector, track_phrase
from common.rle import Mask

FRAMES = {n: Path(f"{n}.jpg") for n in range(1001, 1011)}
SIZE = (40, 80)


def box_mask(box: Box) -> Mask:
    mask = np.zeros(SIZE, dtype=bool)
    x0, y0, x1, y1 = box.bbox
    mask[round(y0 * 40) : round(y1 * 40), round(x0 * 80) : round(x1 * 80)] = True
    return mask


class FakeDetector:
    """Sees one object from the start and a second one from frame 1006."""

    def detect(self, image_path: Path, phrase: str) -> list[Box]:
        boxes = [Box((0.1, 0.1, 0.3, 0.5), 0.9), Box((0.11, 0.1, 0.3, 0.5), 0.6)]
        if int(image_path.stem) >= 1006:
            boxes.append(Box((0.6, 0.5, 0.9, 0.9), 0.8))
        return [*boxes, Box((0.0, 0.0, 1.0, 1.0), 0.99)]


class FakeSegmenter:
    def segment(self, image_path: Path, boxes: list[Box]) -> list[Mask]:
        return [box_mask(box) for box in boxes]

    def propagate(
        self, frame_paths: dict[int, Path], seed_frame: int, seeds: list[Mask]
    ) -> list[dict[int, Mask]]:
        """The second object does not exist before frame 1006."""
        empty = np.zeros(SIZE, dtype=bool)
        return [
            {n: empty if seed[30, 60] and n < 1006 else seed for n in frame_paths} for seed in seeds
        ]


def test_full_frame_and_duplicate_boxes_are_dropped() -> None:
    kept = filter_boxes(FakeDetector().detect(Path("1001.jpg"), "x"))
    assert [box.score for box in kept] == [0.9]


def test_object_entering_later_becomes_a_second_track() -> None:
    models = Backends(FakeDetector(), FakeSegmenter(), None)
    first, second = track_phrase(
        models, FRAMES, [1001, 1005, 1010], phrase_detector(models, "thing")
    )
    assert [f.frame for f in first.frames] == list(range(1001, 1011))
    assert [f.frame for f in second.frames] == list(range(1006, 1011))
    assert second.frames[0].score == 0.8
