"""Builds the model backends named by configuration."""

from dataclasses import dataclass

from autotate_segmenter import mock
from autotate_segmenter.interfaces import DepthEstimator, Detector, ExampleDetector, Segmenter
from common.config import Settings


@dataclass(frozen=True)
class Backends:
    detector: Detector
    segmenter: Segmenter
    depth: DepthEstimator | None
    example: ExampleDetector | None = None


def _real_models(settings: Settings) -> tuple[Detector, Segmenter]:
    """Load Grounding DINO and SAM 2.1 from their local paths and run one warm-up inference."""
    # Imported here so that the mock stack needs neither PyTorch nor the model code.
    from autotate_segmenter import real

    device = real.require_gpu()
    detector = real.GroundingDinoDetector(settings, device)
    segmenter = real.Sam2Segmenter(settings, device)
    real.warm_up(detector, segmenter, settings.data_root / "warm_up")
    return detector, segmenter


def load_backends(settings: Settings) -> Backends:
    """Take settings; return loaded backends, or raise naming what cannot be provided."""
    if settings.depth_backend == "moge":
        raise RuntimeError(
            "DEPTH_BACKEND=moge is not built: the MoGe-3 weights are not on this system. "
            "Use none or mock"
        )
    if settings.example_backend == "owlv2":
        raise RuntimeError(
            "EXAMPLE_BACKEND=owlv2 is not built: the OWLv2 weights are not on this system. "
            "Use none or mock"
        )
    depth = mock.MockDepth() if settings.depth_backend == "mock" else None
    example = mock.MockExampleDetector() if settings.example_backend == "mock" else None
    if settings.segmenter_backend == "real":
        detector, segmenter = _real_models(settings)
        return Backends(detector, segmenter, depth, example)
    return Backends(mock.MockDetector(), mock.MockSegmenter(), depth, example)
