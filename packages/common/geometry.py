"""Coordinate conversion (CLAUDE.md section 5).

Stored geometry is normalized 0.0-1.0, origin top-left, x right, y down, relative to the
full plate resolution. Convert only at the edges, and only with these functions.
"""

from collections.abc import Iterable

Point = tuple[float, float]
BBox = tuple[float, float, float, float]
"""(x_min, y_min, x_max, y_max)."""


def bounding_box(points: Iterable[Point]) -> BBox:
    """Take points; return the smallest box that holds them all."""
    xs, ys = zip(*points, strict=True)
    return (min(xs), min(ys), max(xs), max(ys))


def _check_size(width: int, height: int) -> None:
    if width <= 0 or height <= 0:
        raise ValueError(f"image size must be positive, got {width}x{height}")


def to_pixels(point: Point, width: int, height: int) -> Point:
    """Take a normalized point and an image size; return top-left-origin pixel coordinates."""
    _check_size(width, height)
    return (point[0] * width, point[1] * height)


def from_pixels(point: Point, width: int, height: int) -> Point:
    """Take a top-left-origin pixel point and an image size; return a normalized point."""
    _check_size(width, height)
    return (point[0] / width, point[1] / height)


def to_nuke(point: Point, width: int, height: int) -> Point:
    """Take a normalized point and an image size; return Nuke pixels (origin bottom-left)."""
    x, y = to_pixels(point, width, height)
    return (x, height - y)


def bbox_to_pixels(bbox: BBox, width: int, height: int) -> BBox:
    """Take a normalized box and an image size; return the box in pixels."""
    x0, y0 = to_pixels((bbox[0], bbox[1]), width, height)
    x1, y1 = to_pixels((bbox[2], bbox[3]), width, height)
    return (x0, y0, x1, y1)


def bbox_from_pixels(bbox: BBox, width: int, height: int) -> BBox:
    """Take a pixel box and an image size; return the normalized box."""
    x0, y0 = from_pixels((bbox[0], bbox[1]), width, height)
    x1, y1 = from_pixels((bbox[2], bbox[3]), width, height)
    return (x0, y0, x1, y1)
