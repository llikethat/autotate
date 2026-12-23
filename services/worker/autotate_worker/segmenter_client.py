"""The worker's only way to the models: the segmenter HTTP API (CLAUDE.md section 6)."""

import contextlib
import json
import urllib.error
import urllib.request
from typing import Protocol, TypeVar

from pydantic import BaseModel

from common.segmentation import (
    DepthRequest,
    DepthResponse,
    ImageRequest,
    ImageResponse,
    VideoRequest,
    VideoResponse,
)

Response = TypeVar("Response", bound=BaseModel)
TIMEOUT_SECONDS = 1800
"""Tracking a long shot on a GPU takes minutes."""


class SegmenterError(RuntimeError):
    """The segmenter refused a request or could not be reached."""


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
        self._base_url = base_url.rstrip("/")

    def _post(self, path: str, body: BaseModel, answer: type[Response]) -> Response:
        request = urllib.request.Request(  # noqa: S310 - the address comes from configuration
            self._base_url + path,
            body.model_dump_json().encode(),
            {"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
                return answer.model_validate_json(response.read())
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")
            with contextlib.suppress(ValueError, KeyError, TypeError):
                detail = str(json.loads(detail)["detail"])
            raise SegmenterError(f"segmenter answered {error.code}: {detail}") from error
        except OSError as error:
            raise SegmenterError(f"segmenter not reachable at {self._base_url}: {error}") from error

    def video(self, request: VideoRequest) -> VideoResponse:
        """Take a phrase and a proxy folder; return every matching object, tracked."""
        return self._post("/v1/segment/video", request, VideoResponse)

    def image(self, request: ImageRequest) -> ImageResponse:
        """Take phrases and one image; return the matching regions."""
        return self._post("/v1/segment/image", request, ImageResponse)

    def depth(self, request: DepthRequest) -> DepthResponse:
        """Take one image; return where its depth map was saved."""
        return self._post("/v1/depth/image", request, DepthResponse)
