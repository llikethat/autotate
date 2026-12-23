"""Conversion of plate pixels to display sRGB with OpenColorIO."""

from collections.abc import Callable

import numpy as np
import PyOpenColorIO as ocio  # noqa: N813
from numpy.typing import NDArray

# Used when OCIO_CONFIG is empty. ASSUMPTION: the ACES 1.3 studio config built into OCIO.
BUILTIN_CONFIG = "studio-config-v2.2.0_aces-v1.3_ocio-v2.4"
# Colour spaces that are already display encoded, so pixels are copied unchanged.
DISPLAY_REFERRED = {
    "srgb",
    "rec709",
    "camera rec.709",
    "srgb_rec709_scene",
    "srgb encoded rec.709 (srgb)",
}
DEFAULT_SCENE_SPACE = "ACEScg"
DEFAULT_DISPLAY_SPACE = "sRGB"
SRGB_DISPLAY = "sRGB - Display"

Pixels = NDArray[np.float32]
Transform = Callable[[Pixels], None]
"""Converts an (height, width, 3) array to display sRGB in place."""


def load_config(path: str) -> ocio.Config:
    """Take the OCIO_CONFIG value; return that config, or the built-in one when empty."""
    if path:
        return ocio.Config.CreateFromFile(path)
    return ocio.Config.CreateFromBuiltinConfig(BUILTIN_CONFIG)


def choose_colorspace(requested: str | None, embedded: str, suffix: str) -> str:
    """Take the user's choice, the file's own tag and its suffix; return the colour space.

    Order: the user's choice, then the file's tag, then ACEScg for EXR and sRGB otherwise
    (ASSUMPTION).
    """
    if requested:
        return requested
    if embedded:
        return embedded
    return DEFAULT_SCENE_SPACE if suffix.lower() == ".exr" else DEFAULT_DISPLAY_SPACE


def display_transform(config: ocio.Config, colorspace: str) -> Transform | None:
    """Take a config and a source colour space; return the transform, or None if not needed."""
    if colorspace.lower() in DISPLAY_REFERRED:
        return None
    source = config.getColorSpace(colorspace)
    if source is None:
        raise ValueError(f"colour space {colorspace!r} is not in the OCIO config")
    displays = list(config.getDisplays())
    display = SRGB_DISPLAY if SRGB_DISPLAY in displays else config.getDefaultDisplay()
    transform = ocio.DisplayViewTransform(
        src=source.getName(), display=display, view=config.getDefaultView(display)
    )
    processor = config.getProcessor(transform).getDefaultCPUProcessor()

    def apply(pixels: Pixels) -> None:
        processor.applyRGB(pixels)

    return apply
