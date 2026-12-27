"""Camera motion and keyframe selection (CLAUDE.md section 6, step 4). NumPy only.

The camera's shift is the shift most tiles of the frame agree on, so a large moving subject
in front of a fixed background does not count as a camera move.

Works on small greyscale frames. Shifts are in pixels of those frames; thresholds are
fractions of the frame width.
"""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from common.schemas import CameraMotion

Gray = NDArray[np.float32]
"""Shape (frames, height, width), values 0 to 1."""
ANALYSIS_WIDTH = 160
TILES = 4
"""The frame is cut into this many tiles each way to tell the camera from moving objects."""
MIN_TEXTURE = 0.02
"""A tile whose values spread less than this is flat (a clean screen) and says nothing."""
EDGE_BAND = 0.08
"""Width of the band along the frame edges that is watched for things entering."""
PIXEL_CHANGE = 0.1
"""A pixel that differs by more than this from the last keyframe has changed."""


@dataclass(frozen=True)
class KeyframeResult:
    camera_motion: CameraMotion
    keyframes: list[int]
    """Real frame numbers, ascending."""


def load_gray(paths: list[Path]) -> Gray:
    """Take image files of one size; return them small and greyscale."""
    frames = []
    for path in paths:
        with Image.open(path) as image:
            image.draft("L", (ANALYSIS_WIDTH, ANALYSIS_WIDTH))
            height = max(1, round(image.height * ANALYSIS_WIDTH / image.width))
            small = image.convert("L").resize((ANALYSIS_WIDTH, height), Image.Resampling.BILINEAR)
            frames.append(np.asarray(small, dtype=np.float32) / 255)
    return np.stack(frames)


def _window(shape: tuple[int, int]) -> NDArray[np.float64]:
    return np.outer(np.hanning(shape[0]), np.hanning(shape[1]))


def phase_shift(a: NDArray[np.float32], b: NDArray[np.float32]) -> tuple[int, int]:
    """Take two frames; return (dy, dx) such that `b` rolled by it lines up with `a`."""
    window = _window((a.shape[0], a.shape[1]))
    cross = np.fft.rfft2(a * window) * np.conj(np.fft.rfft2(b * window))
    cross /= np.maximum(np.abs(cross), 1e-9)
    response = np.fft.irfft2(cross, s=a.shape)
    peak_y, peak_x = np.unravel_index(int(np.argmax(response)), response.shape)
    height, width = a.shape
    dy = int(peak_y) - height if peak_y > height // 2 else int(peak_y)
    dx = int(peak_x) - width if peak_x > width // 2 else int(peak_x)
    return dy, dx


def camera_shift(a: NDArray[np.float32], b: NDArray[np.float32]) -> tuple[int, int]:
    """Take two frames; return the (dy, dx) shift that over half the textured tiles share.

    Objects that move on their own disagree with each other, while everything fixed in the
    scene moves together. Falls back to the whole frame when no tile has texture.
    """
    height, width = a.shape
    votes: Counter[tuple[int, int]] = Counter()
    for row in range(TILES):
        for column in range(TILES):
            rows = slice(row * height // TILES, (row + 1) * height // TILES)
            columns = slice(column * width // TILES, (column + 1) * width // TILES)
            if float(a[rows, columns].std()) > MIN_TEXTURE:
                votes[phase_shift(a[rows, columns], b[rows, columns])] += 1
    if not votes:
        return phase_shift(a, b)
    # A camera move shifts everything fixed in the scene, so it needs more than half the
    # tiles behind it. Anything less is objects moving.
    shift, agreeing = votes.most_common(1)[0]
    return shift if 2 * agreeing > votes.total() else (0, 0)


def edge_change(a: NDArray[np.float32], b: NDArray[np.float32]) -> float:
    """Take two frames; return the fraction of the edge band's pixels that changed."""
    height, width = a.shape
    band = np.ones((height, width), dtype=bool)
    y, x = max(1, round(height * EDGE_BAND)), max(1, round(width * EDGE_BAND))
    band[y : height - y, x : width - x] = False
    return float((np.abs(a - b)[band] > PIXEL_CHANGE).mean())


def select_tracking_frames(
    gray: Gray, frame_numbers: list[int], keyframes: list[int], change: float, max_gap: int
) -> list[int]:
    """Take small grey frames, their numbers and the keyframes; return the frames to track.

    This is the analysis that runs before the models: objects are followed only through
    frames where the picture has changed. A frame is kept when more than `change` of its
    pixels differ from the last kept frame, or when `max_gap` frames have passed. The first
    frame, the last frame and every keyframe are always kept.
    """
    forced = set(keyframes) | {frame_numbers[0], frame_numbers[-1]}
    kept = [0]
    for i in range(1, len(frame_numbers)):
        changed = float((np.abs(gray[i] - gray[kept[-1]]) > PIXEL_CHANGE).mean())
        if frame_numbers[i] in forced or i - kept[-1] >= max_gap or changed > change:
            kept.append(i)
    return [frame_numbers[i] for i in kept]


def _spread(indexes: list[int], count: int) -> list[int]:
    """Take sorted indexes; return at most `count` of them, evenly spread."""
    if len(indexes) <= count:
        return indexes
    picks = np.linspace(0, len(indexes) - 1, count).round().astype(int)
    return [indexes[i] for i in dict.fromkeys(picks.tolist())]


def select_keyframes(
    gray: Gray,
    frame_numbers: list[int],
    max_keyframes: int,
    static_threshold: float,
    view_shift: float,
    new_content: float,
) -> KeyframeResult:
    """Take small grey frames with their frame numbers; return camera motion and keyframes.

    The first frame is always a keyframe, and for a static camera with nothing new it is the
    only one. A static camera gets another keyframe when more than `new_content` of the edge
    band has changed since the last keyframe: something entered or left the frame. A moving
    camera gets one each time the view has shifted by `view_shift` since the last keyframe.
    """
    count, width = len(frame_numbers), gray.shape[2]
    if count == 0:
        raise ValueError("no frames to select keyframes from")
    shifts = [camera_shift(gray[i - 1], gray[i]) for i in range(1, count)]
    path = np.cumsum(np.array([(0, 0), *shifts], dtype=np.float64), axis=0) / width
    moving = bool(np.hypot(path[:, 0], path[:, 1]).max() > static_threshold)

    later: list[int] = []
    last = 0
    for i in range(1, count):
        if moving:
            new = float(np.hypot(*(path[i] - path[last]))) > view_shift
        else:
            new = edge_change(gray[last], gray[i]) > new_content
        if new:
            later.append(i)
            last = i
    chosen = [0, *_spread(later, max(0, max_keyframes - 1))]
    motion = CameraMotion.MOVING if moving else CameraMotion.STATIC
    return KeyframeResult(motion, sorted(frame_numbers[i] for i in chosen))
