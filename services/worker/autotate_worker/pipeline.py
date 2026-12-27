"""The annotation pipeline for one shot (CLAUDE.md section 6, steps 2 to 9).

Each step reads what earlier steps saved and saves its own result, so a step can be run
again alone. Tracks, annotations and flags go to the database. Candidate regions, which
exist only between localizing and verifying, are kept as JSON under DATA_ROOT.
"""

import json
import logging
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TypeVar

import numpy as np
from PIL import Image
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from autotate_api import models
from autotate_worker.chroma import chroma_candidate, screen_fractions
from autotate_worker.keyframes import load_gray, select_keyframes, select_tracking_frames
from autotate_worker.scope import parse_scope, representative_frames, sync_reference_items
from autotate_worker.segmenter_client import SegmenterClient
from common.config import Settings
from common.marks import draw_marks, save_crop
from common.polygons import mask_to_pieces
from common.rle import Mask, decode
from common.schemas import (
    AnnotationSource,
    AnnotationStatus,
    BBox,
    PolygonPiece,
    ShotType,
)
from common.segmentation import DepthRequest, Example, ImageRequest, VideoRequest
from common.vlm import (
    Candidate,
    FlagRequest,
    ShotTypeRequest,
    VerifyRequest,
    VlmClient,
    render,
    verify_prompt,
)

logger = logging.getLogger("worker")
T = TypeVar("T")


class Region(BaseModel):
    """One candidate: a tracked object on one keyframe."""

    item_id: int
    track_id: int
    frame: int
    bbox: BBox
    score: float
    mask_path: str
    """Relative to DATA_ROOT."""
    depth_order: int | None = None
    behind_another: bool = False


class Regions(BaseModel):
    regions: list[Region]


@dataclass
class Context:
    """What every step needs."""

    session: Session
    shot: models.Shot
    job: models.Job
    settings: Settings
    vlm: VlmClient
    segmenter: SegmenterClient
    step_span: tuple[float, float] = (0.0, 1.0)
    """The part of the job's progress the running step covers."""

    def advance(self, fraction: float) -> None:
        """Take how far the running step is (0 to 1) and save the job's progress.

        Commits, so call it only while the step has nothing half-written.
        """
        start, end = self.step_span
        self.job.progress = start + (end - start) * fraction
        self.session.commit()

    @property
    def log(self) -> dict[str, object]:
        """The fields every pipeline log line carries."""
        return {"shot_id": self.shot.id, "job_id": self.job.id}

    @property
    def shot_dir(self) -> Path:
        """Where the shot's derived files are."""
        return self.settings.data_root / str(self.shot.id)

    def proxy(self, frame: int) -> Path:
        """Take a frame number; return its proxy image."""
        return self.shot_dir / "proxy" / f"{frame}.jpg"

    def frames(self) -> list[int]:
        """Return the frame numbers that have a proxy, ascending."""
        found = sorted(int(p.stem) for p in (self.shot_dir / "proxy").glob("*.jpg"))
        if not found:
            raise RuntimeError("the shot has no proxies; ingest it first")
        return found

    def items(self) -> list[models.ScopeItem]:
        """Return the shot's tasks, most important first."""
        query = select(models.ScopeItem).where(models.ScopeItem.shot_id == self.shot.id)
        ordered = query.order_by(models.ScopeItem.priority, models.ScopeItem.id)
        return list(self.session.scalars(ordered))

    def timed(self, what: str, model: str, call: Callable[[], T]) -> T:
        """Run one model call and log how long it took."""
        start = time.monotonic()
        try:
            return call()
        finally:
            duration = round((time.monotonic() - start) * 1000)
            logger.info(what, extra=self.log | {"model": model, "duration_ms": duration})

    def prompt(self, name: str) -> Path:
        """Take a prompt name; return its template file."""
        return self.settings.prompts_root / f"{name}.md"

    @property
    def regions_file(self) -> Path:
        """Where candidate regions are kept between steps."""
        return self.shot_dir / "pipeline" / "regions.json"

    @property
    def tracking_file(self) -> Path:
        """Where the frames to track through are kept between steps."""
        return self.shot_dir / "pipeline" / "tracking_frames.json"

    def tracking_frames(self) -> list[int]:
        """Return the frames to track through: those the keyframes step chose, else all."""
        frames, keys = set(self.frames()), set(self.shot.keyframes)
        if self.tracking_file.exists():
            chosen = set(json.loads(self.tracking_file.read_text())) & frames
            if keys <= chosen:
                return sorted(chosen)
        return sorted(frames)

    def load_regions(self) -> list[Region]:
        """Return the candidate regions that localizing saved."""
        if not self.regions_file.exists():
            raise RuntimeError("no candidate regions yet; run the localize step first")
        return Regions.model_validate_json(self.regions_file.read_text()).regions

    def save_regions(self, regions: list[Region]) -> None:
        """Replace the saved candidate regions."""
        self.regions_file.parent.mkdir(parents=True, exist_ok=True)
        self.regions_file.write_text(Regions(regions=regions).model_dump_json())

    def mask(self, region: Region) -> Mask:
        """Take a region; return its mask at proxy size."""
        with Image.open(self.settings.data_root / region.mask_path) as image:
            return np.asarray(image.convert("1"), dtype=bool)


def classify(ctx: Context) -> None:
    """Step 2: count screen-coloured pixels, then let the VLM confirm the shot type."""
    thumbs = representative_frames(ctx.shot_dir / "thumb")
    green, blue = screen_fractions(thumbs)
    request = ShotTypeRequest(
        candidate=chroma_candidate(green, blue, ctx.settings.chroma_threshold),
        green_fraction=green,
        blue_fraction=blue,
        images=representative_frames(ctx.shot_dir / "proxy"),
    )
    prompt = render(
        ctx.prompt("classify_shot"),
        candidate=request.candidate.value,
        green_fraction=f"{green:.0%}",
        blue_fraction=f"{blue:.0%}",
    )
    model = ctx.settings.vlm_backend
    answer = ctx.timed("shot type", model, lambda: ctx.vlm.classify_shot(request, prompt))
    ctx.shot.shot_type = answer.shot_type


def scope(ctx: Context) -> None:
    """Step 3: parse the scope, unless the shot already has tasks (they may be hand-edited).

    Regions outlined on reference images are added as tasks either way (section 6b).
    """
    if not ctx.items():
        parse_scope(ctx.session, ctx.shot, ctx.settings)
    sync_reference_items(ctx.session, ctx.shot)


def keyframes(ctx: Context) -> None:
    """Step 4: decide whether the camera moves and pick the keyframes."""
    numbers = ctx.frames()
    gray = load_gray([ctx.shot_dir / "thumb" / f"{n}.jpg" for n in numbers])
    result = select_keyframes(
        gray,
        numbers,
        ctx.settings.max_keyframes,
        ctx.settings.camera_static_threshold,
        ctx.settings.keyframe_view_shift,
        ctx.settings.keyframe_new_content,
    )
    ctx.shot.camera_motion = result.camera_motion
    ctx.shot.keyframes = result.keyframes
    tracked = select_tracking_frames(
        gray,
        numbers,
        result.keyframes,
        ctx.settings.tracking_frame_change,
        ctx.settings.tracking_max_gap,
    )
    ctx.tracking_file.parent.mkdir(parents=True, exist_ok=True)
    ctx.tracking_file.write_text(json.dumps(tracked))
    logger.info("tracking %d of %d frames", len(tracked), len(numbers), extra=ctx.log)


def visible_ranges(visible: list[int], all_frames: list[int]) -> list[list[int]]:
    """Take the frames an object is visible on and all tracked frames; return [start, end] runs.

    A frame that is missing from the plate, or was not tracked, does not end a run.
    """
    position = {frame: index for index, frame in enumerate(all_frames)}
    ranges: list[list[int]] = []
    for frame in sorted(visible):
        if ranges and position[frame] == position[ranges[-1][1]] + 1:
            ranges[-1][1] = frame
        else:
            ranges.append([frame, frame])
    return ranges


def _clear_results(ctx: Context) -> None:
    """Remove what an earlier run proposed. Human and approved annotations are kept."""
    shot_id = ctx.shot.id
    replaced = (
        models.Annotation.shot_id == shot_id,
        models.Annotation.source == AnnotationSource.MODEL,
        models.Annotation.status != AnnotationStatus.APPROVED,
    )
    ctx.session.execute(delete(models.Annotation).where(*replaced))
    # The annotations that stay lose their track, because every track is rebuilt.
    kept = update(models.Annotation).where(models.Annotation.shot_id == shot_id)
    ctx.session.execute(kept.values(track_id=None))
    ctx.session.execute(delete(models.Track).where(models.Track.shot_id == shot_id))
    for folder in ("masks", "marks"):
        shutil.rmtree(ctx.shot_dir / folder, ignore_errors=True)


def _example(ctx: Context, item: models.ScopeItem) -> Example | None:
    """Take a task; return the reference region it came from, as an example to look for."""
    if item.reference_region_id is None:
        return None
    region = ctx.session.get_one(models.ReferenceRegion, item.reference_region_id)
    reference = ctx.session.get_one(models.Reference, region.reference_id)
    image = ctx.settings.data_root / reference.image_path
    bbox: BBox = (region.bbox[0], region.bbox[1], region.bbox[2], region.bbox[3])
    return Example(image_path=str(image), bbox=bbox)


def localize(ctx: Context) -> None:
    """Step 5: have the segmenter find and track each task's target; save tracks and masks."""
    numbers, keys = ctx.frames(), list(ctx.shot.keyframes)
    if not keys:
        raise RuntimeError("no keyframes yet; run the keyframes step first")
    tracked = ctx.tracking_frames()
    # The segmenter is asked first, and once per distinct target: two tasks on the same thing
    # (a roto and a core matte of one person) share one answer.
    items, answers = ctx.items(), {}
    for done, item in enumerate(items, 1):
        example = _example(ctx, item)
        target = (item.target_phrase.lower(), example.model_dump_json() if example else "")
        if target in answers:
            continue
        request = VideoRequest(
            proxy_dir=str(ctx.shot_dir / "proxy"),
            first_frame=numbers[0],
            last_frame=numbers[-1],
            keyframes=keys,
            frames=tracked,
            phrase=item.target_phrase.lower(),
            example=example,
            shot_id=ctx.shot.id,
            job_id=ctx.job.id,
        )
        model = ctx.settings.segmenter_backend
        what = f"localize '{item.target_phrase}'"
        answers[target] = ctx.timed(what, model, partial(ctx.segmenter.video, request))
        ctx.advance(0.9 * done / len(items))
    _clear_results(ctx)
    regions: list[Region] = []
    for item in items:
        example = _example(ctx, item)
        target = (item.target_phrase.lower(), example.model_dump_json() if example else "")
        for instance in answers[target].instances:
            seen = [f.frame for f in instance.frames]
            track = models.Track(
                shot_id=ctx.shot.id,
                scope_item_id=item.id,
                first_frame=min(seen),
                last_frame=max(seen),
                visible_ranges=visible_ranges(seen, tracked),
            )
            ctx.session.add(track)
            ctx.session.flush()
            folder = ctx.shot_dir / "masks" / str(track.id)
            folder.mkdir(parents=True, exist_ok=True)
            for found in instance.frames:
                path = folder / f"{found.frame}.png"
                Image.fromarray(decode(found.mask_rle)).save(path)
                if found.frame in keys:
                    regions.append(
                        Region(
                            item_id=item.id,
                            track_id=track.id,
                            frame=found.frame,
                            bbox=found.bbox,
                            score=found.score,
                            mask_path=str(path.relative_to(ctx.settings.data_root)),
                        )
                    )
    ctx.save_regions(regions)


def _overlap(a: BBox, b: BBox) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def depth(ctx: Context) -> None:
    """Step 6: order the regions of each keyframe nearest first. Does nothing when depth is off.

    Depth values are compared only within one frame. A larger value is farther away.
    """
    regions = ctx.load_regions()
    for region in regions:
        region.depth_order, region.behind_another = None, False
    if ctx.settings.depth_backend != "none":
        for frame in sorted({r.frame for r in regions}):
            request = DepthRequest(image_path=str(ctx.proxy(frame)))
            model = ctx.settings.depth_backend
            saved = ctx.timed("depth", model, partial(ctx.segmenter.depth, request))
            with Image.open(saved.depth_path) as image:
                depth_map = np.asarray(image)
            with Image.open(saved.mask_path) as image:
                valid = np.asarray(image.convert("1"), dtype=bool)
            measured: list[tuple[float, Region]] = []
            for region in (r for r in regions if r.frame == frame):
                inside = ctx.mask(region) & valid
                if inside.any():
                    measured.append((float(np.median(depth_map[inside])), region))
            measured.sort(key=lambda pair: pair[0])
            for order, (distance, region) in enumerate(measured, 1):
                region.depth_order = order
                region.behind_another = any(
                    other < distance and _overlap(region.bbox, nearer.bbox)
                    for other, nearer in measured[: order - 1]
                )
    ctx.save_regions(regions)


def _track_labels(items: list[models.ScopeItem], regions: list[Region]) -> dict[int, str]:
    """Name each track after its task; number them when a task has several."""
    labels: dict[int, str] = {}
    for item in items:
        tracks = sorted({r.track_id for r in regions if r.item_id == item.id})
        for number, track_id in enumerate(tracks, 1):
            several = len(tracks) > 1
            labels[track_id] = f"{item.target_phrase} {number}" if several else item.target_phrase
    return labels


def verify(ctx: Context) -> None:
    """Step 7: show the VLM numbered regions per task and keyframe; keep what it confirms."""
    regions, items = ctx.load_regions(), ctx.items()
    labels = _track_labels(items, regions)
    replaced = (
        models.Annotation.shot_id == ctx.shot.id,
        models.Annotation.track_id.in_(labels),
        models.Annotation.source == AnnotationSource.MODEL,
        models.Annotation.status != AnnotationStatus.APPROVED,
    )
    ctx.session.execute(delete(models.Annotation).where(*replaced))
    for item in items:
        example, crop = _example(ctx, item), None
        if example:
            crop = ctx.shot_dir / "marks" / f"reference_{item.id}.jpg"
            save_crop(Path(example.image_path), example.bbox, crop)
        for frame in sorted({r.frame for r in regions if r.item_id == item.id}):
            numbered: dict[int, Region] = {}
            outlines: dict[int, list[PolygonPiece]] = {}
            candidates: list[Candidate] = []
            for region in (r for r in regions if r.item_id == item.id and r.frame == frame):
                mask = ctx.mask(region)
                pieces = mask_to_pieces(mask)
                if not pieces:
                    continue
                number = len(numbered) + 1
                numbered[number], outlines[number] = region, pieces
                candidates.append(
                    Candidate(
                        number=number,
                        bbox=region.bbox,
                        area=float(mask.mean()),
                        behind_another=region.behind_another,
                    )
                )
            if not candidates:
                continue
            image = ctx.shot_dir / "marks" / f"{item.id}_{frame}.jpg"
            draw_marks(ctx.proxy(frame), outlines, image)
            request = VerifyRequest(
                task_type=item.task_type,
                target_phrase=item.target_phrase,
                description=item.description,
                shot_type=ctx.shot.shot_type or ShotType.UNKNOWN,
                frame=frame,
                image=image,
                candidates=candidates,
                reference_image=crop,
            )
            prompt = verify_prompt(ctx.prompt("verify"), request)
            model = ctx.settings.vlm_backend
            what = f"verify '{item.target_phrase}' on frame {frame}"
            answer = ctx.timed(what, model, partial(ctx.vlm.verify, request, prompt))
            unknown = sorted(set(answer.matches) - set(numbered))
            if unknown:
                raise ValueError(f"the VLM chose regions that were not offered: {unknown}")
            for number in sorted(set(answer.matches)):
                region = numbered[number]
                ctx.session.add(
                    models.Annotation(
                        shot_id=ctx.shot.id,
                        scope_item_id=item.id,
                        frame=frame,
                        task_type=item.task_type,
                        bbox=list(region.bbox),
                        polygon=[piece.model_dump(mode="json") for piece in outlines[number]],
                        mask_path=region.mask_path,
                        label=labels[region.track_id],
                        instruction=answer.instruction,
                        complexity=answer.complexity,
                        complexity_reasons=[r.value for r in answer.complexity_reasons],
                        confidence=region.score,
                        track_id=region.track_id,
                        depth_order=region.depth_order,
                    )
                )


def flags(ctx: Context) -> None:
    """Step 8: ask the VLM what else needs cleanup on each keyframe; box it with the segmenter."""
    ctx.session.execute(delete(models.Flag).where(models.Flag.shot_id == ctx.shot.id))
    keys = list(ctx.shot.keyframes)
    covered = [item.target_phrase for item in ctx.items()]
    for frame in keys:
        request = FlagRequest(
            frame=frame, first_keyframe=keys[0], image=ctx.proxy(frame), scope_phrases=covered
        )
        prompt = render(
            ctx.prompt("flag_unlisted"),
            frame=frame,
            scope_phrases="\n".join(f"- {phrase}" for phrase in covered) or "- nothing",
        )
        model = ctx.settings.vlm_backend
        what = f"flag unlisted items on frame {frame}"
        answer = ctx.timed(what, model, partial(ctx.vlm.flag_unlisted, request, prompt))
        if not answer.items:
            continue
        look = ImageRequest(
            image_path=str(ctx.proxy(frame)), phrases=[i.phrase.lower() for i in answer.items]
        )
        boxer = ctx.settings.segmenter_backend
        found = ctx.timed("box flags", boxer, partial(ctx.segmenter.image, look))
        for item, result in zip(answer.items, found.results, strict=True):
            if not result.detections:
                logger.info("flag '%s' was not found in the image", item.phrase, extra=ctx.log)
                continue
            best = max(result.detections, key=lambda d: d.score)
            flag = models.Flag(
                shot_id=ctx.shot.id, frame=frame, bbox=list(best.bbox), note=item.note
            )
            ctx.session.add(flag)


STEPS: dict[str, Callable[[Context], None]] = {
    "classify": classify,
    "scope": scope,
    "keyframes": keyframes,
    "localize": localize,
    "depth": depth,
    "verify": verify,
    "flags": flags,
}
"""In running order. The names are also the values `from_step` accepts."""


def run_steps(ctx: Context, from_step: str = "classify") -> bool:
    """Run the pipeline from one step to the end; return False if the shot has no tasks.

    Commits after every step and saves the job's progress.
    """
    names = list(STEPS)
    if from_step not in names:
        raise ValueError(f"unknown pipeline step: {from_step}")
    todo = names[names.index(from_step) :]
    for done, name in enumerate(todo, 1):
        ctx.step_span = ((done - 1) / len(todo), done / len(todo))
        try:
            STEPS[name](ctx)
        except Exception as error:
            raise RuntimeError(f"step '{name}' failed: {error}") from error
        ctx.job.progress = done / len(todo)
        ctx.session.commit()
        if name in ("scope", "localize") and not ctx.items():
            return False
    return True
