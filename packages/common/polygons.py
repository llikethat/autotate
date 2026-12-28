"""Outlines from masks: every piece and every hole, simplified with Douglas-Peucker.

Coordinates inside this module are pixel corners, x right and y down. Outer rings have a
positive signed area and holes a negative one. Results are normalized (CLAUDE.md section 5).
"""

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageDraw

from common.rle import Mask
from common.schemas import PolygonPiece

Corner = tuple[int, int]
Ring = NDArray[np.float64]
"""Shape (n, 2), not closed: the last point joins the first."""

# Travelling along an edge, the mask is on the right. At a corner where two pieces touch
# diagonally, turning right first keeps them as separate rings.
_TURNS = ("right", "straight", "left")


def _edges(mask: Mask) -> dict[Corner, list[Corner]]:
    """Take a mask; return its boundary edges as start corner -> end corners."""
    padded = np.pad(mask, 1)
    inside = padded[1:-1, 1:-1]
    sides = (
        (inside & ~padded[:-2, 1:-1], (0, 0), (1, 0)),  # top, travelling right
        (inside & ~padded[1:-1, 2:], (1, 0), (1, 1)),  # right, travelling down
        (inside & ~padded[2:, 1:-1], (1, 1), (0, 1)),  # bottom, travelling left
        (inside & ~padded[1:-1, :-2], (0, 1), (0, 0)),  # left, travelling up
    )
    edges: dict[Corner, list[Corner]] = {}
    for boundary, (sx, sy), (ex, ey) in sides:
        rows, cols = np.nonzero(boundary)
        for row, col in zip(rows.tolist(), cols.tolist(), strict=True):
            edges.setdefault((col + sx, row + sy), []).append((col + ex, row + ey))
    return edges


def _next_corner(previous: Corner, here: Corner, choices: list[Corner]) -> Corner:
    """Take the edge just walked and the edges leaving `here`; return the right-most one."""
    dx, dy = here[0] - previous[0], here[1] - previous[1]
    wanted = {"right": (-dy, dx), "straight": (dx, dy), "left": (dy, -dx)}
    for turn in _TURNS:
        target = (here[0] + wanted[turn][0], here[1] + wanted[turn][1])
        if target in choices:
            return target
    raise ValueError("mask boundary is not closed")


def _rings(mask: Mask) -> list[Ring]:
    """Take a mask; return every closed boundary ring, pixel exact."""
    edges = _edges(mask)
    rings: list[Ring] = []
    while edges:
        start = next(iter(edges))
        ring = [start]
        previous, here = start, edges[start].pop()
        while here != start:
            ring.append(here)
            following = _next_corner(previous, here, edges[here])
            edges[here].remove(following)
            previous, here = here, following
        for corner in ring:
            if corner in edges and not edges[corner]:
                del edges[corner]
        rings.append(np.array(ring, dtype=np.float64))
    return rings


def signed_area(ring: Ring) -> float:
    """Take a ring; return its area, positive for an outer ring and negative for a hole."""
    x, y = ring[:, 0], ring[:, 1]
    return float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y) / 2)


def _contains(ring: Ring, point: tuple[float, float]) -> bool:
    """Take a ring and a point not on it; return whether the point is inside (ray casting)."""
    x, y = ring[:, 0], ring[:, 1]
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    crosses = (y > point[1]) != (y2 > point[1])
    with np.errstate(divide="ignore", invalid="ignore"):
        at = x + (point[1] - y) * (x2 - x) / (y2 - y)
    return bool(np.count_nonzero(crosses & (at > point[0])) % 2)


def _point_in_hole(hole: Ring) -> tuple[float, float]:
    """Take a hole ring; return the centre of a background pixel inside it."""
    (x0, y0), (x1, y1) = hole[0], hole[1]
    dx, dy = x1 - x0, y1 - y0
    # The mask is on the right of the edge, so the hole is on its left.
    return ((x0 + x1) / 2 + dy / 2, (y0 + y1) / 2 - dx / 2)


def _keep(points: Ring, tolerance: float) -> NDArray[np.bool_]:
    """Douglas-Peucker on an open line; return which points to keep."""
    keep = np.zeros(len(points), dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        a, b = points[first], points[last]
        between = points[first + 1 : last]
        length = float(np.hypot(*(b - a)))
        if length == 0:
            distance = np.hypot(between[:, 0] - a[0], between[:, 1] - a[1])
        else:
            cross = (b[0] - a[0]) * (between[:, 1] - a[1]) - (b[1] - a[1]) * (between[:, 0] - a[0])
            distance = np.abs(cross) / length
        worst = int(np.argmax(distance))
        if distance[worst] > tolerance:
            middle = first + 1 + worst
            keep[middle] = True
            stack += [(first, middle), (middle, last)]
    return keep


def simplify_ring(ring: Ring, tolerance: float) -> Ring:
    """Take a closed ring and a tolerance in pixels; return it with fewer points."""
    if len(ring) < 4:
        return ring
    far = int(np.argmax(np.hypot(ring[:, 0] - ring[0, 0], ring[:, 1] - ring[0, 1])))
    closed = np.vstack([ring, ring[:1]])
    keep = _keep(closed[: far + 1], tolerance)
    keep_back = _keep(closed[far:], tolerance)
    return np.vstack([closed[: far + 1][keep], closed[far:][keep_back][1:-1]])


def mask_to_pieces(mask: Mask, tolerance: float = 1.5, min_area: float = 4.0) -> list[PolygonPiece]:
    """Take a mask, a tolerance and a smallest area, both in pixels; return its outline.

    Each piece is one outer ring with the holes inside it. Rings smaller than `min_area`
    and rings that simplify to fewer than three points are dropped.
    """
    height, width = mask.shape
    scale = np.array([width, height], dtype=np.float64)
    rings = [(ring, signed_area(ring)) for ring in _rings(mask)]
    outers = sorted(((r, a) for r, a in rings if a >= min_area), key=lambda pair: pair[1])
    holes: list[list[Ring]] = [[] for _ in outers]
    for ring, area in rings:
        if area > -min_area:
            continue
        point = _point_in_hole(ring)
        # Outer rings are sorted by area, so the first that contains the hole is its own.
        owner = next((i for i, (outer, _) in enumerate(outers) if _contains(outer, point)), None)
        if owner is not None:
            holes[owner].append(ring)

    def normalized(ring: Ring) -> list[tuple[float, float]] | None:
        simple = simplify_ring(ring, tolerance)
        if len(simple) < 3:
            return None
        return [(float(x), float(y)) for x, y in np.clip(simple / scale, 0.0, 1.0)]

    pieces: list[PolygonPiece] = []
    for (outer, _), inner in zip(outers, holes, strict=True):
        outline = normalized(outer)
        if outline is not None:
            kept = [hole for hole in map(normalized, inner) if hole is not None]
            pieces.append(PolygonPiece(outer=outline, holes=kept))
    return pieces


def pieces_to_mask(pieces: list[PolygonPiece], width: int, height: int) -> Mask:
    """Take a normalized outline and a size in pixels; return the mask it encloses."""
    image = Image.new("1", (width, height), 0)
    pen = ImageDraw.Draw(image)
    for piece in pieces:
        pen.polygon([(x * width, y * height) for x, y in piece.outer], fill=1)
        for hole in piece.holes:
            pen.polygon([(x * width, y * height) for x, y in hole], fill=0)
    return np.asarray(image, dtype=bool)
