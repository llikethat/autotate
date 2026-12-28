"""Request and response schemas of the segmenter HTTP API (CLAUDE.md section 6).

A mask is uncompressed run-length encoding in COCO order: column-major, and the first run
counts background pixels.
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from common.schemas import BBox, PolygonPiece, Unit


class MaskRle(BaseModel):
    size: tuple[int, int]
    """(height, width) in pixels."""
    counts: list[int]


class Detection(BaseModel):
    mask_rle: MaskRle
    bbox: BBox
    score: Unit


class ImageRequest(BaseModel):
    image_path: str
    phrases: list[str] = Field(min_length=1)


class PhraseResult(BaseModel):
    phrase: str
    detections: list[Detection]


class ImageResponse(BaseModel):
    results: list[PhraseResult]


class Example(BaseModel):
    """A region of a reference image that shows what to find (CLAUDE.md section 6b)."""

    image_path: str
    bbox: BBox


class VideoRequest(BaseModel):
    proxy_dir: str
    first_frame: int
    last_frame: int
    keyframes: list[int] = Field(min_length=1)
    frames: list[int] | None = None
    """The frames to track through. None means every frame of the range."""
    phrase: str = Field(min_length=1)
    example: Example | None = None
    """Used instead of the phrase for detection when EXAMPLE_BACKEND is not none."""
    shot_id: int | None = None
    job_id: int | None = None

    @model_validator(mode="after")
    def _frames_in_range(self) -> "VideoRequest":
        if self.last_frame < self.first_frame:
            raise ValueError("last_frame must not be before first_frame")
        if any(not self.first_frame <= k <= self.last_frame for k in self.keyframes):
            raise ValueError("every keyframe must be inside the frame range")
        if self.frames is not None and not set(self.keyframes) <= set(self.frames):
            raise ValueError("every keyframe must be one of the frames to track")
        return self


class FrameDetection(Detection):
    frame: int


class Instance(BaseModel):
    frames: list[FrameDetection]


class VideoResponse(BaseModel):
    instances: list[Instance]


class DepthRequest(BaseModel):
    image_path: str


class DepthResponse(BaseModel):
    depth_path: str
    mask_path: str


class RefineRequest(BaseModel):
    """A selection on one image and a rough region to add to it or remove from it."""

    image_path: str
    polygon: list[PolygonPiece]
    """The selection as it is now."""
    hint: PolygonPiece
    """A rough outline of what to add or remove. The model finds its exact edge."""
    mode: Literal["add", "remove"]


class RefineResponse(BaseModel):
    polygon: list[PolygonPiece]
    """The new selection. Empty when nothing is left."""
