"""The worker's only way to the models: the segmenter HTTP API (CLAUDE.md section 6)."""

from typing import Protocol

from pydantic import BaseModel

from common.segmentation import (
    DepthRequest,
    DepthResponse,
    ImageRequest,
    ImageResponse,
    VideoRequest,
    VideoResponse,
)
from common.segmenter_http import Response, SegmenterError, post_json

__all__ = ["HttpSegmenter", "SegmenterClient", "SegmenterError"]
TIMEOUT_SECONDS = 1800
"""Tracking a long shot on a GPU takes minutes."""


class SegmenterClient(Protocol):
    def video(self, request: VideoRequest) -> VideoResponse:
        """Take a phrase and a proxy folder; return every matching object, tracked."""
        ...

    def image(self, request: ImageRequest) -> ImageResponse:
        """Take phrases and one image; return the matching regions."""
        ...

    def depth(self, request: DepthRequest) -> DepthResponse:
        """Take one image; return where its depth map was saved."""
        ...


class HttpSegmenter:
    """Calls the segmenter service at SEGMENTER_BASE_URL."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url

    def _post(self, path: str, body: BaseModel, answer: type[Response]) -> Response:
        return post_json(self._base_url, path, body, answer, TIMEOUT_SECONDS)

    def video(self, request: VideoRequest) -> VideoResponse:
        """Take a phrase and a proxy folder; return every matching object, tracked."""
        return self._post("/v1/segment/video", request, VideoResponse)

    def image(self, request: ImageRequest) -> ImageResponse:
        """Take phrases and one image; return the matching regions."""
        return self._post("/v1/segment/image", request, ImageResponse)

    def depth(self, request: DepthRequest) -> DepthResponse:
        """Take one image; return where its depth map was saved."""
        return self._post("/v1/depth/image", request, DepthResponse)
