"""Pydantic schemas for the data model (CLAUDE.md section 5). Single source of truth."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Unit = Annotated[float, Field(ge=0.0, le=1.0)]
Point = tuple[Unit, Unit]
BBox = tuple[Unit, Unit, Unit, Unit]
"""(x_min, y_min, x_max, y_max), normalized."""


class ScopeLevel(StrEnum):
    SHOW = "show"
    SEQUENCE = "sequence"
    SHOT = "shot"


class ShotType(StrEnum):
    CHROMA_GREEN = "chroma_green"
    CHROMA_BLUE = "chroma_blue"
    NON_CHROMA = "non_chroma"
    UNKNOWN = "unknown"


class CameraMotion(StrEnum):
    STATIC = "static"
    MOVING = "moving"
    UNKNOWN = "unknown"


class ShotStatus(StrEnum):
    NEW = "new"
    INGESTING = "ingesting"
    INGESTED = "ingested"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"
    FAILED = "failed"


class TaskType(StrEnum):
    ROTO = "roto"
    GARBAGE_MATTE = "garbage_matte"
    CORE_MATTE = "core_matte"
    PAINT_MARKER = "paint_marker"
    PAINT_WIRE_RIG = "paint_wire_rig"
    PAINT_OBJECT = "paint_object"
    PAINT_SHADOW = "paint_shadow"
    CLEAN_PLATE = "clean_plate"
    PAINT_CLEANUP = "paint_cleanup"
    OTHER = "other"


class Complexity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ComplexityReason(StrEnum):
    MOTION_BLUR = "motion_blur"
    FINE_HAIR = "fine_hair"
    TRANSPARENCY = "transparency"
    OCCLUSION = "occlusion"
    FAST_MOTION = "fast_motion"
    SOFT_FOCUS = "soft_focus"
    SMALL_TARGET = "small_target"
    SCREEN_EDGE_CROSSING = "screen_edge_crossing"


class AnnotationSource(StrEnum):
    MODEL = "model"
    HUMAN = "human"


class AnnotationStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class PlateKind(StrEnum):
    SEQUENCE = "sequence"
    VIDEO = "video"


class PlateRoot(StrEnum):
    PLATES = "plates"
    """The studio share, PLATES_ROOT. Read-only."""
    UPLOADS = "uploads"
    """Files uploaded through the web UI, UPLOADS_ROOT."""


class ScopeSourceName(StrEnum):
    TYPED = "typed"
    STUDIO_API = "studio_api"
    """The studio's in-house API. Not built here; added later in the studio environment."""
    MOCK = "mock"


class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Show(Schema):
    id: int
    code: str


class Sequence(Schema):
    id: int
    show_id: int
    code: str


class ScopeDoc(Schema):
    id: int
    level: ScopeLevel
    owner_id: int
    department: str | None = None
    source: ScopeSourceName = ScopeSourceName.TYPED
    external_ref: str | None = None
    raw_text: str
    created_at: datetime


class Department(BaseModel):
    code: str
    name: str
    annotates: bool = False


class AppSetting(Schema):
    key: str
    value: Any


class Shot(Schema):
    """Frame range, size and colour space are unknown until the shot has been ingested."""

    id: int
    sequence_id: int
    code: str
    plate_root: PlateRoot = PlateRoot.PLATES
    plate_path: str
    plate_kind: PlateKind
    first_frame: int | None = None
    last_frame: int | None = None
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    fps: float | None = Field(default=None, gt=0)
    missing_frames: list[int] = Field(default_factory=list)
    format_info: str | None = None
    colorspace: str | None = None
    shot_type: ShotType = ShotType.UNKNOWN
    camera_motion: CameraMotion = CameraMotion.UNKNOWN
    keyframes: list[int] = Field(default_factory=list)
    """Real frame numbers where detection runs. Empty until keyframes are selected."""
    tracker_id: str | None = None
    status: ShotStatus = ShotStatus.NEW

    @model_validator(mode="after")
    def _frame_order(self) -> "Shot":
        first, last = self.first_frame, self.last_frame
        if first is not None and last is not None and last < first:
            raise ValueError("last_frame must not be before first_frame")
        return self


class ScopeItemFields(Schema):
    """What a supervisor or the model states about one task."""

    task_type: TaskType
    target_phrase: str
    description: str
    priority: int = Field(ge=1)

    @model_validator(mode="after")
    def _phrase_length(self) -> Self:
        if not 1 <= len(self.target_phrase.split()) <= 5:
            raise ValueError("target_phrase must be 1 to 5 words")
        return self


class ScopeItem(ScopeItemFields):
    id: int
    shot_id: int
    source_level: ScopeLevel
    reference_region_id: int | None = None
    """Set when the task comes from a region outlined on a reference image."""


class Track(Schema):
    id: int
    shot_id: int
    scope_item_id: int
    first_frame: int
    last_frame: int
    visible_ranges: list[tuple[int, int]]


class PolygonPiece(BaseModel):
    """One connected piece of an outline: its outer ring and the holes cut out of it."""

    outer: list[Point] = Field(min_length=3)
    holes: list[list[Point]] = Field(default_factory=list)


class Annotation(Schema):
    id: int
    shot_id: int
    scope_item_id: int | None = None
    frame: int
    task_type: TaskType
    bbox: BBox
    polygon: list[PolygonPiece]
    """Every piece of the outline. An object split in two has two pieces."""
    mask_path: str | None = None
    label: str
    instruction: str
    complexity: Complexity
    complexity_reasons: list[ComplexityReason] = Field(default_factory=list)
    confidence: Unit
    source: AnnotationSource = AnnotationSource.MODEL
    status: AnnotationStatus = AnnotationStatus.PROPOSED
    track_id: int | None = None
    depth_order: int | None = Field(default=None, ge=1)


class Flag(Schema):
    id: int
    shot_id: int
    frame: int
    bbox: BBox
    note: str


class ExportFile(StrEnum):
    """The files of one shot's export, under `DATA_ROOT/{shot_id}/export/`."""

    BRIEF = "brief.pdf"
    ANNOTATIONS = "annotations.json"
    FRAMES = "frames.zip"


class ShotExport(BaseModel):
    """The JSON export of one shot (CLAUDE.md section 9): approved work only."""

    shot: Shot
    annotations: list[Annotation]
    """Only annotations with status `approved`."""
    tracks: list[Track]
    """The tracks those annotations belong to."""


class ReferenceLevel(StrEnum):
    SEQUENCE = "sequence"
    SHOT = "shot"


class Reference(Schema):
    """An example image a user supplies for a sequence or a shot (CLAUDE.md section 6b)."""

    id: int
    level: ReferenceLevel
    owner_id: int
    image_path: str
    """A proxy-sized sRGB JPEG, relative to DATA_ROOT."""
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    created_at: datetime


class ReferenceRegionFields(Schema):
    """What a user states about one item outlined on a reference image."""

    task_type: TaskType
    polygon: list[PolygonPiece] = Field(min_length=1)
    note: str
    """What the artist must do."""


class ReferenceRegion(ReferenceRegionFields):
    id: int
    reference_id: int
    bbox: BBox
    target_phrase: str
    """1 to 5 words. Written by the VLM from the outlined region; a user can edit it."""


class Job(Schema):
    id: int
    shot_id: int
    kind: str
    state: JobState = JobState.QUEUED
    progress: Unit = 0.0
    error: str | None = None
    created_at: datetime
    updated_at: datetime


class Health(BaseModel):
    status: str
    service: str
