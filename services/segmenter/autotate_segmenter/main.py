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
from autotate_segmenter.interfaces import Box, Mask
from autotate_segmenter.rle import encode, mask_bbox
from common.config import Settings, get_settings
from common.logging import configure_logging
from common.schemas import Health
from common.segmentation import (
    DepthRequest,
    DepthResponse,
    Detection,
    FrameDetection,
    ImageRequest,
    ImageResponse,
    Instance,
    PhraseResult,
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


def _proxy_frames(directory: Path, first: int, last: int) -> dict[int, Path]:
    """Map frame number to proxy file. The frame number is the digits that end the file name."""
    frames: dict[int, Path] = {}
    for path in directory.iterdir():
        stem = path.stem
        digits = stem[len(stem.rstrip("0123456789")) :]
        if path.suffix.lower() in IMAGE_SUFFIXES and digits and first <= int(digits) <= last:
            frames[int(digits)] = path
    missing = [n for n in range(first, last + 1) if n not in frames]
    if missing:
        raise HTTPException(404, f"proxy frames missing, first is {missing[0]}")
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

    def detection(mask: Mask, box: Box) -> Detection | None:
        bbox = mask_bbox(mask)
        if bbox is None:
            return None
        return Detection(mask_rle=encode(mask), bbox=bbox, score=box.score)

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
            boxes = models.detector.detect(image, phrase)
            masks = models.segmenter.segment(image, boxes)
            found = [detection(m, b) for m, b in zip(masks, boxes, strict=True)]
            results.append(PhraseResult(phrase=phrase, detections=[d for d in found if d]))
        return ImageResponse(results=results)

    @app.post("/v1/segment/video", response_model=VideoResponse)
    def segment_video(request: VideoRequest) -> VideoResponse:
        """Detect on the first keyframe and propagate through the shot.

        Re-detection on later keyframes (section 6, step 5.4) is added in Phase 3.
        """
        models = backends()
        directory = _inside_data_root(request.proxy_dir, settings)
        frames = _proxy_frames(directory, request.first_frame, request.last_frame)
        start = time.monotonic()
        with video_lock:
            seed_frame = min(request.keyframes)
            boxes = models.detector.detect(frames[seed_frame], request.phrase)
            seeds = models.segmenter.segment(frames[seed_frame], boxes)
            instances = []
            for seed, box in zip(seeds, boxes, strict=True):
                tracked = []
                for frame, mask in models.segmenter.propagate(frames, seed_frame, seed).items():
                    found = detection(mask, box)
                    if found:
                        tracked.append(FrameDetection(frame=frame, **found.model_dump()))
                instances.append(Instance(frames=tracked))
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
