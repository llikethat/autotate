"""Numbered outlines drawn on an image: what the VLM is shown (set of marks)."""

from pathlib import Path

from PIL import Image, ImageDraw

from common.geometry import bbox_to_pixels, to_pixels
from common.schemas import BBox, PolygonPiece

VLM_IMAGE_LONG_EDGE = 1280
MARK_COLOUR = (255, 230, 0)


def draw_marks(image_path: Path, outlines: dict[int, list[PolygonPiece]], out: Path) -> None:
    """Take an image and numbered outlines; save the image the VLM is shown."""
    with Image.open(image_path) as image:
        canvas = image.convert("RGB")
    canvas.thumbnail((VLM_IMAGE_LONG_EDGE, VLM_IMAGE_LONG_EDGE))
    width, height = canvas.size
    draw = ImageDraw.Draw(canvas)
    for number, pieces in outlines.items():
        for piece in pieces:
            for ring in (piece.outer, *piece.holes):
                points = [to_pixels(point, width, height) for point in ring]
                draw.line([*points, points[0]], fill=MARK_COLOUR, width=3)
        x, y = to_pixels(pieces[0].outer[0], width, height)
        draw.rectangle((x, y, x + 22, y + 16), fill=(0, 0, 0))
        draw.text((x + 4, y + 2), str(number), fill=MARK_COLOUR)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=90)


def save_crop(image_path: Path, bbox: BBox, out: Path) -> None:
    """Take an image and a normalized box; save that part of the image."""
    with Image.open(image_path) as image:
        crop = image.convert("RGB").crop(bbox_to_pixels(bbox, image.width, image.height))
    crop.thumbnail((VLM_IMAGE_LONG_EDGE, VLM_IMAGE_LONG_EDGE))
    out.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out, quality=90)
