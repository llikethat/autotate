"""Mask run-length encoding (column-major, first run is background)."""

import numpy as np
from numpy.typing import NDArray

from common.geometry import BBox, bbox_from_pixels
from common.segmentation import MaskRle

Mask = NDArray[np.bool_]
"""Boolean array of shape (height, width)."""


def encode(mask: Mask) -> MaskRle:
    """Take a boolean mask; return its run-length encoding."""
    flat = mask.ravel(order="F")
    changes = np.flatnonzero(flat[1:] != flat[:-1]) + 1
    counts = np.diff(np.concatenate(([0], changes, [flat.size]))).tolist()
    if flat.size and flat[0]:
        counts = [0, *counts]
    return MaskRle(size=(mask.shape[0], mask.shape[1]), counts=counts)


def decode(rle: MaskRle) -> Mask:
    """Take a run-length encoding; return the boolean mask."""
    values = np.arange(len(rle.counts)) % 2 == 1
    return np.repeat(values, rle.counts).reshape(rle.size, order="F")


def mask_bbox(mask: Mask) -> BBox | None:
    """Take a mask; return its normalized bounding box, or None if the mask is empty."""
    rows = np.flatnonzero(mask.any(axis=1))
    cols = np.flatnonzero(mask.any(axis=0))
    if rows.size == 0:
        return None
    height, width = mask.shape
    box = (float(cols[0]), float(rows[0]), float(cols[-1] + 1), float(rows[-1] + 1))
    return bbox_from_pixels(box, width, height)
