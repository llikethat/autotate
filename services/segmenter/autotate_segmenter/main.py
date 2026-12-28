"""Segmenter HTTP API (CLAUDE.md section 6)."""

import hashlib
import logging
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from PIL import Image

from autotate_segmenter.backends import Backends, load_backends
from autotate_segmenter.tracking import Detect, detect_masks, phrase_detector, track_phrase
from common.config import Settings, get_settings
from common.logging import configure_logging
from common.polygons import mask_to_pieces, pieces_to_mask
from common.rle import encode, mask_bbox
from common.schemas import Health
from common.segmentation import (
    DepthRequest,
    DepthResponse,
    Detection,
    ImageRequest,
    ImageResponse,
    PhraseResult,
    RefineRequest,
    RefineResponse,
    VideoRequest,
    VideoResponse,
)

logger = logging.getLogger("segmenter")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def _inside_data_root(path: str, settings: Settings) -> Path:
    """Resolve a path passed by reference; reject anything outside DATA_ROOT."""
    resolved = Path(path).resolve()
    if not resolved.is_relative_to(settings.data_root.resolve()):
        raise HTTPException(400, f"path is outside DATA_ROOT: {path}")
    if not resolved.exists():
        raise HTTPException(404, f"path does not exist: {path}")
    return resolved


def _proxy_frames(request: VideoRequest, directory: Path) -> dict[int, Path]:
    """Map frame number to proxy file. The frame number is the digits that end the file name.

    Frames missing from the plate are left out; every keyframe must exist. When the request
    names the frames to track, only those are returned.
    """
    first, last, keyframes = request.first_frame, request.last_frame, request.keyframes
    wanted = None if request.frames is None else set(request.frames)
    frames: dict[int, Path] = {}
    for path in directory.iterdir():
        stem = path.stem
        digits = stem[len(stem.rstrip("0123456789")) :]
        if path.suffix.lower() not in IMAGE_SUFFIXES or not digits:
            continue
        number = int(digits)
        if first <= number <= last and (wanted is None or number in wanted):
            frames[number] = path
    missing = [n for n in keyframes if n not in frames]
    if missing:
        raise HTTPException(404, f"proxy frames missing for keyframes, first is {missing[0]}")
    return frames


def create_app(settings: Settings | None = None) -> FastAPI:
    """Take optional settings; return the segmenter application."""
    settings = settings or get_settings()
    configure_logging()
    loaded: list[Backends] = []
    video_lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        loaded.append(load_backends(settings))
        yield
        loaded.clear()

    app = FastAPI(title="Autotate segmenter", lifespan=lifespan, docs_url=None, redoc_url=None)

    def backends() -> Backends:
        if not loaded:
            raise HTTPException(503, "models are not loaded yet")
        return loaded[0]

    @app.get("/healthz", response_model=Health)
    def healthz() -> Health:
        """Return liveness of the segmenter process."""
        return Health(status="ok", service="segmenter")

    @app.get("/readyz", response_model=Health)
    def readyz() -> Health:
        """Return 200 only after every enabled model has loaded."""
        backends()
        return Health(status="ready", service="segmenter")

    @app.post("/v1/segment/image", response_model=ImageResponse)
    def segment_image(request: ImageRequest) -> ImageResponse:
        """Detect and segment each phrase on one image."""
        models = backends()
        image = _inside_data_root(request.image_path, settings)
        results = []
        for phrase in request.phrases:
            found = [
                Detection(mask_rle=encode(mask), bbox=bbox, score=box.score)
                for mask, box in detect_masks(models, image, phrase_detector(models, phrase))
                if (bbox := mask_bbox(mask)) is not None
            ]
            results.append(PhraseResult(phrase=phrase, detections=found))
        return ImageResponse(results=results)

    @app.post("/v1/segment/refine", response_model=RefineResponse)
    def refine(request: RefineRequest) -> RefineResponse:
        """Add what a rough region points at to a selection, or remove it from the selection."""
        models = backends()
        image = _inside_data_root(request.image_path, settings)
        with Image.open(image) as opened:
            width, height = opened.size
        hint = pieces_to_mask([request.hint], width, height)
        if not hint.any():
            raise HTTPException(422, "the region is too small")
        with video_lock:
            found = models.segmenter.refine(image, hint)
        current = pieces_to_mask(request.polygon, width, height)
        result = current | found if request.mode == "add" else current & ~found
        return RefineResponse(polygon=mask_to_pieces(result))

    @app.post("/v1/segment/video", response_model=VideoResponse)
    def segment_video(request: VideoRequest) -> VideoResponse:
        """Detect on the keyframes and track every object through the shot."""
        models = backends()
        directory = _inside_data_root(request.proxy_dir, settings)
        frames = _proxy_frames(request, directory)
        detect: Detect = phrase_detector(models, request.phrase)
        finder, example = models.example, request.example
        if example is not None and finder is not None:
            shown, box = _inside_data_root(example.image_path, settings), example.bbox
            detect = lambda image: finder.detect(image, shown, box)  # noqa: E731
        start = time.monotonic()
        with video_lock:
            # The loaded frames stay in memory for the shot's next task; loading them is the
            # slowest part. They are freed when another shot arrives.
            instances = track_phrase(models, frames, request.keyframes, detect)
        logger.info(
            "video segmentation done",
            extra={
                "shot_id": request.shot_id,
                "job_id": request.job_id,
                "model": settings.segmenter_backend,
                "duration_ms": round((time.monotonic() - start) * 1000),
            },
        )
        return VideoResponse(instances=instances)

    @app.post("/v1/depth/image", response_model=DepthResponse)
    def depth_image(request: DepthRequest) -> DepthResponse:
        """Save a 16-bit depth map and validity mask under DATA_ROOT; 404 when depth is off."""
        estimator = backends().depth
        if estimator is None:
            raise HTTPException(404, "depth is disabled (DEPTH_BACKEND=none)")
        image = _inside_data_root(request.image_path, settings)
        depth, valid = estimator.estimate(image)
        out_dir = settings.data_root / "depth"
        out_dir.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha256(str(image).encode()).hexdigest()[:16]
        depth_path = out_dir / f"{key}_depth.png"
        mask_path = out_dir / f"{key}_valid.png"
        Image.fromarray(depth).save(depth_path)
        Image.fromarray(valid).save(mask_path)
        return DepthResponse(depth_path=str(depth_path), mask_path=str(mask_path))

    return app


app = create_app()
