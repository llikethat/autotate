"""Builds the model backends named by configuration."""

from dataclasses import dataclass

from autotate_segmenter import mock
from autotate_segmenter.interfaces import DepthEstimator, Detector, Segmenter
from common.config import Settings


@dataclass(frozen=True)
class Backends:
    detector: Detector
    segmenter: Segmenter
    depth: DepthEstimator | None


def load_backends(settings: Settings) -> Backends:
    """Take settings; return loaded backends, or raise if one cannot be provided."""
    if settings.segmenter_backend != "mock":
        raise RuntimeError("SEGMENTER_BACKEND=real is not built yet (Phase 6); use mock")
    if settings.depth_backend == "moge":
        raise RuntimeError("DEPTH_BACKEND=moge is not built yet (Phase 6); use mock or none")
    depth = mock.MockDepth() if settings.depth_backend == "mock" else None
    return Backends(mock.MockDetector(), mock.MockSegmenter(), depth)
