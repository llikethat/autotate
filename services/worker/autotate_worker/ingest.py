"""Ingest: turn one plate into sRGB JPEG proxies and thumbnails (section 6, step 1).

Nothing here touches the database, and source plates are only read.
"""

import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import PyOpenColorIO as ocio  # noqa: N813
from PIL import Image

from autotate_worker import color, media
from common.scan import missing_frames, sequence_frames
from common.schemas import PlateKind

PROXY_LONG_EDGE = 1920
THUMB_LONG_EDGE = 320
JPEG_QUALITY = 92

Progress = Callable[[float], None]


@dataclass(frozen=True)
class IngestResult:
    first_frame: int
    last_frame: int
    width: int
    height: int
    fps: float | None
    colorspace: str
    format_info: str
    missing_frames: list[int]


@dataclass(frozen=True)
class IngestRequest:
    plate: Path
    """A sequence pattern path or a video file."""
    kind: PlateKind
    out_dir: Path
    colorspace: str | None
    video_start_frame: int = 1001


def _save(pixels: color.Pixels, path: Path) -> None:
    data = (np.clip(np.nan_to_num(pixels), 0.0, 1.0) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(data, "RGB").save(path, quality=JPEG_QUALITY)


def _write_frame(
    pixels: color.Pixels, transform: color.Transform | None, frame: int, out_dir: Path
) -> None:
    """Resize, convert to display sRGB and write the proxy and thumbnail of one frame."""
    proxy = np.ascontiguousarray(media.resize(pixels, PROXY_LONG_EDGE), dtype=np.float32)
    if transform:
        transform(proxy)
    _save(proxy, out_dir / "proxy" / f"{frame}.jpg")
    display = np.ascontiguousarray(np.clip(np.nan_to_num(proxy), 0.0, 1.0), dtype=np.float32)
    _save(media.resize(display, THUMB_LONG_EDGE), out_dir / "thumb" / f"{frame}.jpg")


def _ingest_sequence(
    request: IngestRequest, config: ocio.Config, out_dir: Path, progress: Progress
) -> IngestResult:
    frames = sequence_frames(request.plate)
    if not frames:
        raise media.MediaError(f"no frames found for {request.plate.name}")
    numbers = list(frames)
    first = media.read_image(frames[numbers[0]])
    height, width = first.pixels.shape[:2]
    space = color.choose_colorspace(request.colorspace, first.colorspace, request.plate.suffix)
    transform = color.display_transform(config, space)
    for index, (number, path) in enumerate(frames.items()):
        image = first if index == 0 else media.read_image(path)
        if image.pixels.shape[:2] != (height, width):
            raise media.MediaError(f"{path.name} has a different size from the first frame")
        _write_frame(image.pixels, transform, number, out_dir)
        progress((index + 1) / len(frames))
    return IngestResult(
        first_frame=numbers[0],
        last_frame=numbers[-1],
        width=width,
        height=height,
        fps=first.fps,
        colorspace=space,
        format_info=first.description,
        missing_frames=missing_frames(numbers),
    )


def _ingest_video(
    request: IngestRequest, config: ocio.Config, out_dir: Path, progress: Progress
) -> IngestResult:
    info = media.probe_video(request.plate)
    space = color.choose_colorspace(request.colorspace, "", request.plate.suffix)
    transform = color.display_transform(config, space)
    frames: Iterator[color.Pixels] = media.video_frames(request.plate, info)
    number = request.video_start_frame - 1
    for number, pixels in enumerate(frames, start=request.video_start_frame):
        _write_frame(pixels, transform, number, out_dir)
        # The frame count is not reliably known in advance, so approach 1 without reaching it.
        done = number - request.video_start_frame + 1
        progress(done / (done + 100))
    if number < request.video_start_frame:
        raise media.MediaError(f"{request.plate.name} has no frames")
    suffix = request.plate.suffix[1:].upper()
    return IngestResult(
        first_frame=request.video_start_frame,
        last_frame=number,
        width=info.width,
        height=info.height,
        fps=info.fps,
        colorspace=space,
        format_info=f"{suffix}, {info.codec}, {info.pixel_format}",
        missing_frames=[],
    )


def ingest_plate(request: IngestRequest, ocio_config: str, progress: Progress) -> IngestResult:
    """Take a request; write proxy/ and thumb/ under out_dir and return the plate's properties.

    Frames are written to a staging folder first, so a failed or repeated run never leaves a
    mix of old and new proxies.
    """
    config = color.load_config(ocio_config)
    staging = request.out_dir / ".staging"
    shutil.rmtree(staging, ignore_errors=True)
    for name in ("proxy", "thumb"):
        (staging / name).mkdir(parents=True)
    run = _ingest_video if request.kind == PlateKind.VIDEO else _ingest_sequence
    try:
        result = run(request, config, staging, progress)
        for name in ("proxy", "thumb"):
            shutil.rmtree(request.out_dir / name, ignore_errors=True)
            (staging / name).rename(request.out_dir / name)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return result
