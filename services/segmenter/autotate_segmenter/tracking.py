"""Detect on keyframes, propagate, re-detect and merge (CLAUDE.md section 6, step 5)."""

from collections.abc import Callable
from pathlib import Path

from autotate_segmenter.backends import Backends
from autotate_segmenter.interfaces import Box
from common.rle import Mask, encode, mask_bbox
from common.segmentation import FrameDetection, Instance

NMS_IOU = 0.5
SAME_OBJECT_IOU = 0.5
MAX_BOX_AREA = 0.9
MIN_VISIBLE_FRACTION = 0.0001
"""An object is visible on a frame when its mask covers more than 0.01% of it."""


def _box_iou(a: Box, b: Box) -> float:
    ax0, ay0, ax1, ay1 = a.bbox
    bx0, by0, bx1, by1 = b.bbox
    overlap = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
    union = (ax1 - ax0) * (ay1 - ay0) + (bx1 - bx0) * (by1 - by0) - overlap
    return overlap / union if union > 0 else 0.0


def filter_boxes(boxes: list[Box]) -> list[Box]:
    """Take detector boxes; drop near-full-frame boxes and apply non-maximum suppression."""
    kept: list[Box] = []
    for box in sorted(boxes, key=lambda b: b.score, reverse=True):
        x0, y0, x1, y1 = box.bbox
        if (x1 - x0) * (y1 - y0) > MAX_BOX_AREA:
            continue
        if all(_box_iou(box, other) < NMS_IOU for other in kept):
            kept.append(box)
    return kept


def mask_iou(a: Mask, b: Mask) -> float:
    """Take two masks of one frame; return their intersection over union."""
    union = int((a | b).sum())
    return int((a & b).sum()) / union if union else 0.0


def is_visible(mask: Mask) -> bool:
    """Take a mask; return whether it is large enough to count as visible."""
    return int(mask.sum()) > MIN_VISIBLE_FRACTION * mask.size


Detect = Callable[[Path], list[Box]]
"""Takes an image; returns the boxes of what is looked for."""


def phrase_detector(models: Backends, phrase: str) -> Detect:
    """Take a phrase; return a detector that looks for it."""
    return lambda image: models.detector.detect(image, phrase)


def detect_masks(models: Backends, image: Path, detect: Detect) -> list[tuple[Mask, Box]]:
    """Take an image and a detector; return a mask for every box the detector keeps."""
    boxes = filter_boxes(detect(image))
    masks = models.segmenter.segment(image, boxes)
    return [(m, b) for m, b in zip(masks, boxes, strict=True) if is_visible(m)]


def track_phrase(
    models: Backends, frames: dict[int, Path], keyframes: list[int], detect: Detect
) -> list[Instance]:
    """Take proxy frames by number, keyframes and a detector; return every object, tracked.

    An object detected on a later keyframe that overlaps no tracked object there is new: it
    entered the shot, so it is propagated from that keyframe.
    """
    keys = sorted(set(keyframes))
    instances: list[Instance] = []
    key_masks: list[dict[int, Mask]] = []
    for key in keys:
        new: list[tuple[Mask, Box]] = []
        for seed, box in detect_masks(models, frames[key], detect):
            known = [masks[key] for masks in key_masks if key in masks] + [s for s, _ in new]
            if not any(mask_iou(seed, mask) >= SAME_OBJECT_IOU for mask in known):
                new.append((seed, box))
        # Everything new on this keyframe is followed through the shot in one pass.
        tracked = models.segmenter.propagate(frames, key, [seed for seed, _ in new])
        for (_, box), masks_by_frame in zip(new, tracked, strict=True):
            visible: list[FrameDetection] = []
            at_keys: dict[int, Mask] = {}
            for frame, mask in masks_by_frame.items():
                bbox = mask_bbox(mask) if is_visible(mask) else None
                if bbox is None:
                    continue
                visible.append(
                    FrameDetection(frame=frame, mask_rle=encode(mask), bbox=bbox, score=box.score)
                )
                if frame in keys:
                    at_keys[frame] = mask
            if visible:
                instances.append(Instance(frames=visible))
                key_masks.append(at_keys)
    return instances
