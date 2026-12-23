"""Reading plates: images with OpenImageIO, video with FFmpeg and FFprobe."""

import json
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import numpy as np
import OpenImageIO as oiio  # noqa: N813

from autotate_worker.color import Pixels


class MediaError(RuntimeError):
    """A plate file cannot be read."""


@dataclass(frozen=True)
class ImageFrame:
    pixels: Pixels
    """(height, width, 3) float32 of the display window, not yet colour converted."""
    colorspace: str
    fps: float | None
    description: str


def read_image(path: Path) -> ImageFrame:
    """Take an image file; return its display window as RGB with its metadata."""
    buffer = oiio.ImageBuf(str(path))
    spec = buffer.spec()
    if buffer.has_error or spec.width == 0:
        raise MediaError(f"cannot read {path.name}: {buffer.geterror()}")
    # EXR overscan and crops: geometry is relative to the display window.
    window = oiio.ImageBufAlgo.cut(buffer, buffer.roi_full)
    data = window.get_pixels(oiio.FLOAT)
    if data is None or window.has_error:
        raise MediaError(f"cannot read pixels of {path.name}: {window.geterror()}")
    pixels = np.asarray(data, dtype=np.float32)
    if pixels.shape[2] < 3:
        pixels = np.repeat(pixels[:, :, :1], 3, axis=2)
    fps = spec.getattribute("FramesPerSecond")
    if isinstance(fps, tuple):
        fps = fps[0] / fps[1] if fps[1] else None
    return ImageFrame(
        pixels=np.ascontiguousarray(pixels[:, :, :3]),
        colorspace=spec.get_string_attribute("oiio:ColorSpace"),
        fps=float(fps) if fps else None,
        description=f"{path.suffix[1:].upper()}, {spec.format}, {spec.nchannels} channels",
    )


def resize(pixels: Pixels, long_edge: int) -> Pixels:
    """Take RGB pixels; return them with the long edge at most `long_edge`. Never enlarges."""
    height, width = pixels.shape[:2]
    scale = long_edge / max(width, height)
    if scale >= 1:
        return pixels
    size = oiio.ROI(0, max(1, round(width * scale)), 0, max(1, round(height * scale)), 0, 1, 0, 3)
    result = oiio.ImageBufAlgo.resize(oiio.ImageBuf(pixels), roi=size)
    if result.has_error:
        raise MediaError(f"resize failed: {result.geterror()}")
    return np.asarray(result.get_pixels(oiio.FLOAT), dtype=np.float32)


@dataclass(frozen=True)
class VideoInfo:
    width: int
    height: int
    fps: float | None
    codec: str
    pixel_format: str
    color_space: str


def probe_video(path: Path) -> VideoInfo:
    """Take a video file; return the properties of its first video stream."""
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries"]
    command += ["stream=width,height,avg_frame_rate,codec_name,pix_fmt,color_space"]
    command += ["-of", "json", f"file:{path}"]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    streams = json.loads(done.stdout or "{}").get("streams", [])
    if done.returncode != 0 or not streams:
        raise MediaError(f"cannot read video {path.name}: {done.stderr.strip() or 'no stream'}")
    stream = streams[0]
    rate = stream.get("avg_frame_rate", "0/0")
    fps = float(Fraction(rate)) if not rate.endswith("/0") else None
    return VideoInfo(
        width=stream["width"],
        height=stream["height"],
        fps=fps or None,
        codec=stream.get("codec_name", "unknown"),
        pixel_format=stream.get("pix_fmt", "unknown"),
        color_space=stream.get("color_space", ""),
    )


def video_frames(path: Path, info: VideoInfo) -> Iterator[Pixels]:
    """Take a video and its properties; yield every frame as float32 RGB in order."""
    command = ["ffmpeg", "-v", "error", "-nostdin", "-noautorotate", "-i", f"file:{path}"]
    command += ["-map", "0:v:0", "-fps_mode", "passthrough"]
    # Untagged HD video is Rec.709; FFmpeg would otherwise assume Rec.601 (ASSUMPTION).
    if info.color_space in ("", "unknown") and info.height >= 720:
        command += ["-vf", "scale=in_color_matrix=bt709"]
    command += ["-f", "rawvideo", "-pix_fmt", "rgb48le", "pipe:1"]
    frame_bytes = info.width * info.height * 6
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors)
        assert process.stdout is not None
        try:
            while True:
                data = process.stdout.read(frame_bytes)
                if len(data) < frame_bytes:
                    break
                frame = np.frombuffer(data, dtype="<u2").reshape(info.height, info.width, 3)
                yield frame.astype(np.float32) / 65535.0
        finally:
            process.stdout.close()
            if process.poll() is None and data:
                process.kill()
            code = process.wait()
        if code != 0 or data:
            errors.seek(0)
            detail = errors.read().decode(errors="replace").strip()[-500:]
            raise MediaError(f"ffmpeg failed on {path.name}: {detail or 'truncated frame'}")
