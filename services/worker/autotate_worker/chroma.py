"""The pixel check for green and blue screens (CLAUDE.md section 6, step 2)."""

from pathlib import Path

import numpy as np
from PIL import Image

from common.schemas import ShotType

# Pillow stores hue, saturation and value as 0 to 255. Hue 255 is 360 degrees.
GREEN_HUE = (round(75 / 360 * 255), round(165 / 360 * 255))
BLUE_HUE = (round(190 / 360 * 255), round(260 / 360 * 255))
MIN_SATURATION = 100
MIN_VALUE = 50


def screen_fractions(paths: list[Path]) -> tuple[float, float]:
    """Take sRGB images; return the fraction of saturated green and of saturated blue pixels."""
    green = blue = total = 0
    for path in paths:
        with Image.open(path) as image:
            hsv = np.asarray(image.convert("RGB").convert("HSV"))
        hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        vivid = (saturation >= MIN_SATURATION) & (value >= MIN_VALUE)
        green += int(np.count_nonzero(vivid & (hue >= GREEN_HUE[0]) & (hue <= GREEN_HUE[1])))
        blue += int(np.count_nonzero(vivid & (hue >= BLUE_HUE[0]) & (hue <= BLUE_HUE[1])))
        total += hue.size
    if total == 0:
        return 0.0, 0.0
    return green / total, blue / total


def chroma_candidate(green: float, blue: float, threshold: float) -> ShotType:
    """Take the two fractions and CHROMA_THRESHOLD; return what the pixels suggest."""
    if max(green, blue) < threshold:
        return ShotType.NON_CHROMA
    return ShotType.CHROMA_GREEN if green >= blue else ShotType.CHROMA_BLUE
