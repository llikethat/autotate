"""Write the small test sequences. Run with `make fixtures`; the output is committed.

demo_show/SQ010 holds four shot folders:
  SH0010  PNG sequence, static camera, one moving object
  SH0020  EXR sequence in ACEScg, panning camera
  SH0030  MOV (H.264)
  SH0040  no plate, so the scan must skip it
"""

import shutil
import subprocess
from pathlib import Path

import numpy as np
import OpenImageIO as oiio  # noqa: N813
from numpy.typing import NDArray

WIDTH, HEIGHT = 854, 480
FRAMES = range(1001, 1017)
SEQUENCE = Path(__file__).parent / "plates" / "demo_show" / "SQ010"


def _scene(pan: int, box_x: int) -> NDArray[np.float32]:
    """A green screen with four markers and one box, in linear values."""
    image = np.full((HEIGHT, WIDTH, 3), (0.05, 0.45, 0.08), dtype=np.float32)
    for x, y in ((120, 90), (700, 90), (120, 380), (700, 380)):
        left = (x - pan) % WIDTH
        image[y - 3 : y + 3, max(0, left - 14) : left + 14] = 0.8
        image[y - 14 : y + 14, max(0, left - 3) : left + 3] = 0.8
    left = box_x - pan
    image[150:400, max(0, left) : max(0, left + 150)] = (0.55, 0.12, 0.08)
    return image


def _write(path: Path, pixels: NDArray[np.float32], data_type: object, **tags: object) -> None:
    spec = oiio.ImageSpec(WIDTH, HEIGHT, 3, data_type)
    for name, value in tags.items():
        spec.attribute(name, value)
    if path.suffix == ".exr":
        spec.attribute("compression", "zip")
        spec.attribute("FramesPerSecond", 24.0)
    output = oiio.ImageOutput.create(str(path))
    if not (output and output.open(str(path), spec) and output.write_image(pixels)):
        raise RuntimeError(f"could not write {path}")
    output.close()


def main() -> None:
    """Recreate every fixture shot."""
    shutil.rmtree(SEQUENCE, ignore_errors=True)
    png, exr, mov, empty = (SEQUENCE / f"SQ010_SH00{n}0" for n in (1, 2, 3, 4))
    for folder in (png / "plate", exr / "plate", mov, empty):
        folder.mkdir(parents=True)
    for index, frame in enumerate(FRAMES):
        still = np.clip(_scene(0, 200 + index * 20), 0, 1) ** (1 / 2.2)
        _write(png / "plate" / f"SH0010.{frame}.png", still, oiio.UINT8)
        panned = _scene(index * 16, 420)
        _write(exr / "plate" / f"SH0020.{frame}.exr", panned, oiio.HALF, colorspace="ACEScg")
    command = ["ffmpeg", "-v", "error", "-y", "-framerate", "24", "-start_number", "1001"]
    command += ["-i", str(png / "plate" / "SH0010.%04d.png"), "-c:v", "libx264", "-crf", "20"]
    command += ["-pix_fmt", "yuv420p", "-vf", "scale=854:480", str(mov / "SH0030.mov")]
    subprocess.run(command, check=True)
    (empty / "notes.txt").write_text("No plate yet.\n")


if __name__ == "__main__":
    main()
