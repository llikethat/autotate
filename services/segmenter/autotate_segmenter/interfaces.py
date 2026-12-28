"""Model interfaces (CLAUDE.md section 6). Each has a mock and a real implementation."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from common.geometry import BBox
from common.rle import Mask


@dataclass(frozen=True)
class Box:
    bbox: BBox
    """Normalized (x_min, y_min, x_max, y_max)."""
    score: float


class Detector(Protocol):
    def detect(self, image_path: Path, phrase: str) -> list[Box]:
        """Take an image and a noun phrase; return the boxes that match it."""
        ...


class ExampleDetector(Protocol):
    def detect(self, image_path: Path, example_path: Path, example_bbox: BBox) -> list[Box]:
        """Take an image and a region of an example image; return boxes that look like it."""
        ...


class Segmenter(Protocol):
    def segment(self, image_path: Path, boxes: list[Box]) -> list[Mask]:
        """Take an image and boxes; return one mask per box."""
        ...

    def propagate(
        self, frame_paths: dict[int, Path], seed_frame: int, seeds: list[Mask]
    ) -> list[dict[int, Mask]]:
        """Take frames by number and the masks of several objects on one frame.

        Returns, per object and in the same order, its mask on every frame. The objects are
        followed in one pass, which costs little more than following one.
        """
        ...

    def refine(self, image_path: Path, hint: Mask) -> Mask:
        """Take an image and a rough region; return the exact region it points at."""
        ...

    def release(self) -> None:
        """Free what tracking a shot loaded."""
        ...


class DepthEstimator(Protocol):
    def estimate(self, image_path: Path) -> tuple[NDArray[np.uint16], Mask]:
        """Take an image; return its relative depth map and validity mask."""
        ...
