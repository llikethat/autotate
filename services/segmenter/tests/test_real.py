"""The real models on a GPU. Run with `make test-gpu`; skipped without a GPU or PyTorch."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from autotate_segmenter.interfaces import Box
from autotate_segmenter.tracking import mask_iou
from common.config import Settings

pytestmark = pytest.mark.gpu
SIZE = (640, 360)
SQUARE = (0.25, 0.25, 0.5, 0.75)


def frame(folder: Path, number: int, shift: int = 0) -> Path:
    """A green frame with one red square, moved right by `shift` pixels."""
    image = Image.new("RGB", SIZE, (30, 170, 60))
    x0, y0, x1, y1 = (SQUARE[0] * 640, SQUARE[1] * 360, SQUARE[2] * 640, SQUARE[3] * 360)
    ImageDraw.Draw(image).rectangle((x0 + shift, y0, x1 + shift, y1), fill=(220, 30, 30))
    path = folder / f"{number}.jpg"
    image.save(path, quality=95)
    return path


@pytest.fixture(scope="module")
def models(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("no GPU is visible")
    from autotate_segmenter import real

    settings = Settings(data_root=tmp_path_factory.mktemp("data"))
    device = real.require_gpu()
    return real.GroundingDinoDetector(settings, device), real.Sam2Segmenter(settings, device)


def test_detector_returns_normalized_boxes(models, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    detector, _ = models
    boxes = detector.detect(frame(tmp_path, 1001), "red square")
    assert boxes, "Grounding DINO found nothing on a frame that shows one red square"
    for box in boxes:
        assert 0 <= box.bbox[0] < box.bbox[2] <= 1 and 0 <= box.bbox[1] < box.bbox[3] <= 1
        assert 0 <= box.score <= 1


def test_box_becomes_a_mask_of_the_square(models, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, segmenter = models
    (mask,) = segmenter.segment(frame(tmp_path, 1001), [Box(SQUARE, 1.0)])
    assert mask.shape == (360, 640) and mask.dtype == np.bool_
    expected = np.zeros((360, 640), dtype=bool)
    expected[90:270, 160:320] = True
    assert mask_iou(mask, expected) > 0.9


def test_mask_follows_the_square_forward_and_backward(models, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, segmenter = models
    frames = {1001 + n: frame(tmp_path, 1001 + n, shift=10 * n) for n in range(6)}
    (seed,) = segmenter.segment(
        frames[1003], [Box((0.25 + 30 / 640, 0.25, 0.5 + 30 / 640, 0.75), 1)]
    )
    try:
        (tracked,) = segmenter.propagate(frames, 1003, [seed])
    finally:
        segmenter.release()
    assert sorted(tracked) == sorted(frames)
    for n in range(6):
        expected = np.zeros((360, 640), dtype=bool)
        expected[90:270, 160 + 10 * n : 320 + 10 * n] = True
        assert mask_iou(tracked[1001 + n], expected) > 0.85


def test_rough_region_snaps_to_the_square(models, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _, segmenter = models
    rough = np.zeros((360, 640), dtype=bool)
    rough[70:290, 140:340] = True  # looser than the square
    found = segmenter.refine(frame(tmp_path, 1001), rough)
    expected = np.zeros((360, 640), dtype=bool)
    expected[90:270, 160:320] = True
    assert mask_iou(found, expected) > 0.9
