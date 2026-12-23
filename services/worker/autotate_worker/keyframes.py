"""Camera motion and keyframe selection (CLAUDE.md section 6, step 4). NumPy only.

Works on small greyscale frames. Shifts are in pixels of those frames; thresholds are
fractions of the frame width.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from common.schemas import CameraMotion

Gray = NDArray[np.float32]
"""Shape (frames, height, width), values 0 to 1."""
ANALYSIS_WIDTH = 160
PEAK_SIGMAS = 1.0
MIN_PEAK = 0.002
"""A difference peak below this mean pixel change is noise, not motion."""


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


def _difference(a: NDArray[np.float32], b: NDArray[np.float32], shift: tuple[int, int]) -> float:
    """Mean absolute difference of two frames where they overlap after aligning `b`."""
    dy, dx = shift
    aligned = np.roll(b, shift, axis=(0, 1))
    height, width = a.shape
    rows = slice(max(dy, 0), height + min(dy, 0))
    cols = slice(max(dx, 0), width + min(dx, 0))
    if a[rows, cols].size == 0:
        return 1.0
    return float(np.mean(np.abs(a[rows, cols] - aligned[rows, cols])))


def _peaks(values: NDArray[np.float64]) -> list[tuple[float, int]]:
    """Take one value per frame; return (value, index) of its clear local maxima."""
    if len(values) < 3:
        return []
    floor = max(MIN_PEAK, float(values.mean() + PEAK_SIGMAS * values.std()))
    return [
        (float(values[i]), i)
        for i in range(1, len(values) - 1)
        if values[i] > floor and values[i] >= values[i - 1] and values[i] > values[i + 1]
    ]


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
) -> KeyframeResult:
    """Take small grey frames with their frame numbers; return camera motion and keyframes.

    Always keeps the first, middle and last frame. A moving camera then gets a keyframe each
    time the view has shifted by `view_shift`. Remaining places go to the strongest peaks of
    frame-to-frame change, which show objects moving.
    """
    count, width = len(frame_numbers), gray.shape[2]
    if count == 0:
        raise ValueError("no frames to select keyframes from")
    shifts = [phase_shift(gray[i - 1], gray[i]) for i in range(1, count)]
    path = np.cumsum(np.array([(0, 0), *shifts], dtype=np.float64), axis=0) / width
    moving = bool(np.hypot(path[:, 0], path[:, 1]).max() > static_threshold)

    by_view: list[int] = []
    if moving:
        last = 0
        for i in range(1, count):
            if float(np.hypot(*(path[i] - path[last]))) > view_shift:
                by_view.append(i)
                last = i
    still = (0, 0)
    change = np.array(
        [0.0]
        + [
            _difference(gray[i - 1], gray[i], shifts[i - 1] if moving else still)
            for i in range(1, count)
        ]
    )
    chosen = list(dict.fromkeys([0, count // 2, count - 1]))
    room = max(0, max_keyframes - len(chosen))
    chosen += _spread([i for i in by_view if i not in chosen], room)
    for _, index in sorted(_peaks(change), reverse=True):
        if len(chosen) >= max_keyframes:
            break
        if index not in chosen:
            chosen.append(index)
    motion = CameraMotion.MOVING if moving else CameraMotion.STATIC
    return KeyframeResult(motion, sorted(frame_numbers[i] for i in chosen))
