"""Model interfaces (CLAUDE.md section 6). Real implementations arrive in Phase 6."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from common.geometry import BBox

Mask = NDArray[np.bool_]
"""Boolean array of shape (height, width)."""


@dataclass(frozen=True)
class Box:
    bbox: BBox
    """Normalized (x_min, y_min, x_max, y_max)."""
    score: float


class Detector(Protocol):
    def detect(self, image_path: Path, phrase: str) -> list[Box]:
        """Take an image and a noun phrase; return the boxes that match it."""
        ...


class Segmenter(Protocol):
    def segment(self, image_path: Path, boxes: list[Box]) -> list[Mask]:
        """Take an image and boxes; return one mask per box."""
        ...

    def propagate(
        self, frame_paths: dict[int, Path], seed_frame: int, seed: Mask
    ) -> dict[int, Mask]:
        """Take frames by number and a mask on one frame; return the mask on every frame."""
        ...


class DepthEstimator(Protocol):
    def estimate(self, image_path: Path) -> tuple[NDArray[np.uint16], Mask]:
        """Take an image; return its relative depth map and validity mask."""
        ...
