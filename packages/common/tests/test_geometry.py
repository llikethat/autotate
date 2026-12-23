import pytest

from common import geometry


def test_pixel_round_trip() -> None:
    pixel = geometry.to_pixels((0.25, 0.5), 1920, 1080)
    assert pixel == (480.0, 540.0)
    assert geometry.from_pixels(pixel, 1920, 1080) == (0.25, 0.5)


def test_nuke_flips_y() -> None:
    assert geometry.to_nuke((0.0, 0.0), 100, 50) == (0.0, 50.0)
    assert geometry.to_nuke((1.0, 1.0), 100, 50) == (100.0, 0.0)


def test_bbox_round_trip() -> None:
    box = (0.1, 0.2, 0.3, 0.4)
    pixels = geometry.bbox_to_pixels(box, 1000, 500)
    assert geometry.bbox_from_pixels(pixels, 1000, 500) == pytest.approx(box)


def test_rejects_empty_image() -> None:
    with pytest.raises(ValueError):
        geometry.to_pixels((0.5, 0.5), 0, 10)
