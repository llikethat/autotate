"""Real models: Grounding DINO for boxes, SAM 2.1 for masks and tracking (CLAUDE.md section 6).

Everything is loaded from local paths. Nothing here may reach a model hub. This module is
imported only when SEGMENTER_BACKEND=real, so the mock stack needs no PyTorch.
"""

import hashlib
import logging
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch
from PIL import Image
from transformers import GroundingDinoForObjectDetection, GroundingDinoProcessor

from autotate_segmenter.interfaces import Box
from common.config import Settings
from common.geometry import bbox_from_pixels, bbox_to_pixels
from common.rle import Mask

logger = logging.getLogger("segmenter")
PROPAGATION_FOLDER = "sam2_frames"


def require_path(path: str, name: str) -> Path:
    """Take a configured path and its variable name; return it, or stop naming what is missing."""
    if not path:
        raise RuntimeError(f"{name} is not set; it is needed when SEGMENTER_BACKEND=real")
    found = Path(path)
    if not found.exists():
        raise RuntimeError(f"{name} points at a path that does not exist: {path}")
    return found


def require_gpu() -> torch.device:
    """Return the GPU, or stop: the real models are too slow to be useful on a CPU."""
    if not torch.cuda.is_available():
        raise RuntimeError("SEGMENTER_BACKEND=real needs a GPU, and none is visible")
    return torch.device("cuda")


def _load_rgb(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGB")


class GroundingDinoDetector:
    """Text phrase to boxes on one image."""

    def __init__(self, settings: Settings, device: torch.device) -> None:
        folder = require_path(settings.gdino_model_path, "GDINO_MODEL_PATH")
        self._processor = GroundingDinoProcessor.from_pretrained(folder, local_files_only=True)
        model = GroundingDinoForObjectDetection.from_pretrained(folder, local_files_only=True)
        self._model = model.to(device).eval()
        self._device = device
        self._box_threshold = settings.gdino_box_threshold
        self._text_threshold = settings.gdino_text_threshold

    @torch.inference_mode()
    def detect(self, image_path: Path, phrase: str) -> list[Box]:
        """Take an image and a noun phrase; return the boxes that match it."""
        image = _load_rgb(image_path)
        # Grounding DINO expects lower-case text with each phrase ending in " .".
        text = phrase.lower().strip().rstrip(".").strip() + " ."
        inputs = self._processor(images=image, text=text, return_tensors="pt").to(self._device)
        outputs = self._model(**inputs)
        found = self._processor.post_process_grounded_object_detection(
            outputs,
            inputs.input_ids,
            threshold=self._box_threshold,
            text_threshold=self._text_threshold,
            target_sizes=[(image.height, image.width)],
        )[0]
        boxes = []
        for box, score in zip(found["boxes"].tolist(), found["scores"].tolist(), strict=True):
            x0, y0, x1, y1 = bbox_from_pixels((box[0], box[1], box[2], box[3]), *image.size)
            clipped = (max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1))
            if clipped[2] > clipped[0] and clipped[3] > clipped[1]:
                boxes.append(Box(clipped, min(1.0, max(0.0, float(score)))))
        return boxes


class Sam2Segmenter:
    """Box to mask on one image, and a mask followed through a shot.

    One set of weights serves both: the video predictor is also given to the image predictor.
    """

    def __init__(self, settings: Settings, device: torch.device) -> None:
        checkpoint = require_path(settings.sam2_checkpoint_path, "SAM2_CHECKPOINT_PATH")
        repo = require_path(settings.sam2_repo_path, "SAM2_REPO_PATH")
        if not (repo / "sam2" / "build_sam.py").is_file():
            raise RuntimeError(f"SAM2_REPO_PATH does not hold the sam2 source code: {repo}")
        if not settings.sam2_config:
            raise RuntimeError("SAM2_CONFIG is not set; it is needed when SEGMENTER_BACKEND=real")
        if not (repo / "sam2" / settings.sam2_config).is_file():
            raise RuntimeError(
                f"SAM2_CONFIG is not in the sam2 source code: {settings.sam2_config}"
            )
        # The model code is imported from the local repository, never from a package index.
        if str(repo) not in sys.path:
            sys.path.insert(0, str(repo))
        from sam2.build_sam import build_sam2_video_predictor
        from sam2.sam2_image_predictor import SAM2ImagePredictor

        self._video: Any = build_sam2_video_predictor(
            settings.sam2_config, str(checkpoint), device=str(device)
        )
        self._image: Any = SAM2ImagePredictor(self._video)
        self._device = device
        self._work = settings.data_root / PROPAGATION_FOLDER
        self._state: Any = None
        self._state_key = ""
        self._order: list[int] = []

    def _autocast(self) -> torch.autocast:
        return torch.autocast(self._device.type, dtype=torch.bfloat16)

    def segment(self, image_path: Path, boxes: list[Box]) -> list[Mask]:
        """Take an image and boxes; return one mask per box."""
        if not boxes:
            return []
        image = _load_rgb(image_path)
        pixels = np.array(
            [bbox_to_pixels(box.bbox, *image.size) for box in boxes], dtype=np.float32
        )
        with torch.inference_mode(), self._autocast():
            self._image.set_image(np.array(image))
            masks, _, _ = self._image.predict(box=pixels, multimask_output=False)
        # One box gives (1, H, W); several give (N, 1, H, W).
        return [np.asarray(mask).reshape(image.height, image.width) > 0 for mask in masks]

    def refine(self, image_path: Path, hint: Mask) -> Mask:
        """Take an image and a rough region; return the object or surface it points at.

        SAM 2.1 is prompted with the region's box and one point well inside the region. If it
        finds nothing, the rough region itself is returned.
        """
        rows, columns = np.nonzero(hint)
        if rows.size == 0:
            return hint
        box = np.array([columns.min(), rows.min(), columns.max() + 1, rows.max() + 1], np.float32)
        # The region's pixel nearest its centre of mass is inside it even when it is concave.
        nearest = int(np.argmin((rows - rows.mean()) ** 2 + (columns - columns.mean()) ** 2))
        point = np.array([[columns[nearest], rows[nearest]]], dtype=np.float32)
        image = _load_rgb(image_path)
        with torch.inference_mode(), self._autocast():
            self._image.set_image(np.array(image))
            masks, _, _ = self._image.predict(
                point_coords=point,
                point_labels=np.array([1], dtype=np.int32),
                box=box,
                multimask_output=False,
            )
        found: Mask = np.asarray(masks).reshape(image.height, image.width) > 0
        return found if found.any() else hint

    def _open(self, frame_paths: dict[int, Path]) -> None:
        """Load the frames into the video predictor, unless they are already loaded.

        SAM 2 reads a folder of JPEG files named by integers and numbers them by position, so
        the frames are linked into a folder of their own and mapped back by position.
        """
        order = sorted(frame_paths)
        # The files' times are part of the key: a shot ingested again must be loaded again.
        names = (f"{frame_paths[n]} {frame_paths[n].stat().st_mtime_ns}" for n in order)
        key = hashlib.sha256("\n".join(names).encode()).hexdigest()
        if self._state is not None and key == self._state_key:
            self._video.reset_state(self._state)
            return
        self.release()
        folder = self._work / key[:16]
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        for index, number in enumerate(order):
            (folder / f"{index:06d}.jpg").symlink_to(frame_paths[number].resolve())
        with torch.inference_mode(), self._autocast():
            # Frames stay on the CPU and move to the GPU as they are used, so a long shot
            # does not exhaust GPU memory.
            self._state = self._video.init_state(
                video_path=str(folder), offload_video_to_cpu=True, offload_state_to_cpu=True
            )
        self._state_key, self._order = key, order

    def propagate(
        self, frame_paths: dict[int, Path], seed_frame: int, seeds: list[Mask]
    ) -> list[dict[int, Mask]]:
        """Take frames by number and several objects' masks on one frame.

        Returns each object's mask on every frame, in the order given. All objects are
        followed in one forward and one backward pass.
        """
        if not seeds:
            return []
        self._open(frame_paths)
        start = self._order.index(seed_frame)
        found: list[dict[int, Mask]] = [{} for _ in seeds]
        with torch.inference_mode(), self._autocast():
            for number, seed in enumerate(seeds):
                self._video.add_new_mask(self._state, frame_idx=start, obj_id=number, mask=seed)
            for reverse in (False, True):
                if reverse and start == 0:
                    break
                steps = self._video.propagate_in_video(
                    self._state, start_frame_idx=start, reverse=reverse
                )
                for index, object_ids, logits in steps:
                    masks = (logits[:, 0] > 0).cpu().numpy()
                    for position, number in enumerate(object_ids):
                        found[int(number)][self._order[index]] = masks[position]
        return found

    def release(self) -> None:
        """Free the loaded frames and tracking state, and remove the link folder."""
        if self._state is not None:
            self._state = None
            self._state_key, self._order = "", []
            torch.cuda.empty_cache()
        shutil.rmtree(self._work, ignore_errors=True)


def warm_up(detector: GroundingDinoDetector, segmenter: Sam2Segmenter, folder: Path) -> None:
    """Run one inference through both models, so the first request is not the slow one."""
    folder.mkdir(parents=True, exist_ok=True)
    picture = folder / "warm_up.jpg"
    Image.new("RGB", (640, 360), (40, 160, 60)).save(picture)
    try:
        detector.detect(picture, "object")
        segmenter.segment(picture, [Box((0.25, 0.25, 0.75, 0.75), 1.0)])
    finally:
        picture.unlink(missing_ok=True)
    logger.info("models loaded and warmed up")
