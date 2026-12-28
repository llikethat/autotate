"""Deterministic mock models: rectangles, ellipses and a vertical depth gradient."""

import hashlib
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from autotate_segmenter.interfaces import Box
from common.geometry import BBox, bbox_to_pixels
from common.rle import Mask


def _image_size(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


class MockDetector:
    """One box per phrase, placed by a hash of the phrase."""

    def detect(self, image_path: Path, phrase: str) -> list[Box]:
        """Take an image and a phrase; return one box that depends only on the phrase."""
        _image_size(image_path)
        digest = hashlib.sha256(phrase.strip().lower().encode()).digest()
        width = 0.15 + digest[0] / 255 * 0.25
        height = 0.15 + digest[1] / 255 * 0.25
        x0 = digest[2] / 255 * (1 - width)
        y0 = digest[3] / 255 * (1 - height)
        score = 0.5 + digest[4] / 255 * 0.45
        return [Box((x0, y0, x0 + width, y0 + height), score)]


class MockExampleDetector:
    """The same box on every image: the example's own box, moved by a hash of it."""

    def detect(self, image_path: Path, example_path: Path, example_bbox: BBox) -> list[Box]:
        """Take an image and an example region; return one box that depends only on the region."""
        _image_size(image_path)
        x0, y0, x1, y1 = example_bbox
        width, height = max(x1 - x0, 0.05), max(y1 - y0, 0.05)
        digest = hashlib.sha256(repr([round(v, 4) for v in example_bbox]).encode()).digest()
        left = digest[0] / 255 * (1 - width)
        top = digest[1] / 255 * (1 - height)
        return [Box((left, top, left + width, top + height), 0.5 + digest[2] / 255 * 0.45)]


class MockSegmenter:
    """Turns each box into an ellipse or a rectangle; propagation repeats the mask."""

    def segment(self, image_path: Path, boxes: list[Box]) -> list[Mask]:
        """Take an image and boxes; return an ellipse for tall boxes, else a rectangle."""
        width, height = _image_size(image_path)
        rows, cols = np.ogrid[:height, :width]
        masks: list[Mask] = []
        for box in boxes:
            x0, y0, x1, y1 = bbox_to_pixels(box.bbox, width, height)
            if y1 - y0 > x1 - x0:
                dx = (cols + 0.5 - (x0 + x1) / 2) / ((x1 - x0) / 2)
                dy = (rows + 0.5 - (y0 + y1) / 2) / ((y1 - y0) / 2)
                masks.append(dx**2 + dy**2 <= 1)
            else:
                mask = np.zeros((height, width), dtype=bool)
                mask[round(y0) : round(y1), round(x0) : round(x1)] = True
                masks.append(mask)
        return masks

    def propagate(
        self, frame_paths: dict[int, Path], seed_frame: int, seeds: list[Mask]
    ) -> list[dict[int, Mask]]:
        """Take frames and seed masks; return each mask unchanged on every frame."""
        return [{frame: seed for frame in sorted(frame_paths)} for seed in seeds]

    def refine(self, image_path: Path, hint: Mask) -> Mask:
        """Take an image and a rough region; return the region unchanged."""
        return hint

    def release(self) -> None:
        """Nothing is loaded, so there is nothing to free."""


class MockDepth:
    """Vertical gradient: the bottom of the frame is nearest."""

    def estimate(self, image_path: Path) -> tuple[NDArray[np.uint16], Mask]:
        """Take an image; return a gradient depth map and an all-valid mask."""
        width, height = _image_size(image_path)
        column = np.linspace(65535, 0, height).astype(np.uint16)
        depth = np.repeat(column[:, None], width, axis=1)
        return depth, np.ones((height, width), dtype=bool)
