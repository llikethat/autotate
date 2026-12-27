"""SQLAlchemy models for the data model in CLAUDE.md section 5."""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from common import schemas as s


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def _enum(cls: type[StrEnum]) -> Enum:
    """Store a StrEnum as its value in a VARCHAR, so adding a value needs no ALTER TYPE."""
    return Enum(
        cls,
        native_enum=False,
        length=32,
        values_callable=lambda members: [m.value for m in members],
    )


def _fk(target: str, *, ondelete: str = "CASCADE") -> ForeignKey:
    return ForeignKey(target, ondelete=ondelete)


class Show(Base):
    __tablename__ = "show"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(128), unique=True)


class Sequence(Base):
    __tablename__ = "sequence"
    __table_args__ = (UniqueConstraint("show_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    show_id: Mapped[int] = mapped_column(_fk("show.id"), index=True)
    code: Mapped[str] = mapped_column(String(128))


class ScopeDoc(Base):
    """`owner_id` points at a show, sequence or shot according to `level`, so it has no FK."""

    __tablename__ = "scope_doc"

    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[s.ScopeLevel] = mapped_column(_enum(s.ScopeLevel))
    owner_id: Mapped[int] = mapped_column(index=True)
    department: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[s.ScopeSourceName] = mapped_column(
        _enum(s.ScopeSourceName), default=s.ScopeSourceName.TYPED, server_default="typed"
    )
    external_ref: Mapped[str | None] = mapped_column(String(256))
    raw_text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AppSetting(Base):
    """What the settings menu edits."""

    __tablename__ = "app_setting"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class Shot(Base):
    __tablename__ = "shot"
    __table_args__ = (
        UniqueConstraint("sequence_id", "code"),
        CheckConstraint("last_frame >= first_frame", name="frame_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sequence_id: Mapped[int] = mapped_column(_fk("sequence.id"), index=True)
    code: Mapped[str] = mapped_column(String(128))
    plate_root: Mapped[s.PlateRoot] = mapped_column(_enum(s.PlateRoot), default=s.PlateRoot.PLATES)
    plate_path: Mapped[str] = mapped_column(Text)
    plate_kind: Mapped[s.PlateKind] = mapped_column(_enum(s.PlateKind))
    first_frame: Mapped[int | None]
    last_frame: Mapped[int | None]
    width: Mapped[int | None]
    height: Mapped[int | None]
    fps: Mapped[float | None]
    missing_frames: Mapped[list[Any]] = mapped_column(JSON, default=list)
    format_info: Mapped[str | None] = mapped_column(String(256))
    colorspace: Mapped[str | None] = mapped_column(String(128))
    shot_type: Mapped[s.ShotType] = mapped_column(_enum(s.ShotType), default=s.ShotType.UNKNOWN)
    camera_motion: Mapped[s.CameraMotion] = mapped_column(
        _enum(s.CameraMotion), default=s.CameraMotion.UNKNOWN, server_default="unknown"
    )
    keyframes: Mapped[list[Any]] = mapped_column(JSON, default=list, server_default="[]")
    tracker_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[s.ShotStatus] = mapped_column(_enum(s.ShotStatus), default=s.ShotStatus.NEW)


class ScopeItem(Base):
    __tablename__ = "scope_item"

    id: Mapped[int] = mapped_column(primary_key=True)
    shot_id: Mapped[int] = mapped_column(_fk("shot.id"), index=True)
    task_type: Mapped[s.TaskType] = mapped_column(_enum(s.TaskType))
    target_phrase: Mapped[str] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text)
    priority: Mapped[int]
    source_level: Mapped[s.ScopeLevel] = mapped_column(_enum(s.ScopeLevel))
    reference_region_id: Mapped[int | None] = mapped_column(_fk("reference_region.id"), index=True)


class Reference(Base):
    """`owner_id` points at a sequence or a shot according to `level`, so it has no FK."""

    __tablename__ = "reference"

    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[s.ReferenceLevel] = mapped_column(_enum(s.ReferenceLevel))
    owner_id: Mapped[int] = mapped_column(index=True)
    image_path: Mapped[str] = mapped_column(Text)
    width: Mapped[int]
    height: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ReferenceRegion(Base):
    __tablename__ = "reference_region"

    id: Mapped[int] = mapped_column(primary_key=True)
    reference_id: Mapped[int] = mapped_column(_fk("reference.id"), index=True)
    task_type: Mapped[s.TaskType] = mapped_column(_enum(s.TaskType))
    polygon: Mapped[list[Any]] = mapped_column(JSON)
    bbox: Mapped[list[Any]] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text)
    target_phrase: Mapped[str] = mapped_column(String(128))


class Track(Base):
    __tablename__ = "track"

    id: Mapped[int] = mapped_column(primary_key=True)
    shot_id: Mapped[int] = mapped_column(_fk("shot.id"), index=True)
    scope_item_id: Mapped[int] = mapped_column(_fk("scope_item.id"), index=True)
    first_frame: Mapped[int]
    last_frame: Mapped[int]
    visible_ranges: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Annotation(Base):
    __tablename__ = "annotation"
    __table_args__ = (CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    shot_id: Mapped[int] = mapped_column(_fk("shot.id"), index=True)
    scope_item_id: Mapped[int | None] = mapped_column(
        _fk("scope_item.id", ondelete="SET NULL"), index=True
    )
    frame: Mapped[int] = mapped_column(index=True)
    task_type: Mapped[s.TaskType] = mapped_column(_enum(s.TaskType))
    bbox: Mapped[list[Any]] = mapped_column(JSON)
    polygon: Mapped[list[Any]] = mapped_column(JSON)
    mask_path: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(256))
    instruction: Mapped[str] = mapped_column(Text)
    complexity: Mapped[s.Complexity] = mapped_column(_enum(s.Complexity))
    complexity_reasons: Mapped[list[Any]] = mapped_column(JSON, default=list)
    confidence: Mapped[float]
    source: Mapped[s.AnnotationSource] = mapped_column(
        _enum(s.AnnotationSource), default=s.AnnotationSource.MODEL
    )
    status: Mapped[s.AnnotationStatus] = mapped_column(
        _enum(s.AnnotationStatus), default=s.AnnotationStatus.PROPOSED
    )
    track_id: Mapped[int | None] = mapped_column(_fk("track.id", ondelete="SET NULL"), index=True)
    depth_order: Mapped[int | None]


class Flag(Base):
    __tablename__ = "flag"

    id: Mapped[int] = mapped_column(primary_key=True)
    shot_id: Mapped[int] = mapped_column(_fk("shot.id"), index=True)
    frame: Mapped[int]
    bbox: Mapped[list[Any]] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text)


class Job(Base):
    __tablename__ = "job"

    id: Mapped[int] = mapped_column(primary_key=True)
    shot_id: Mapped[int] = mapped_column(_fk("shot.id"), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    state: Mapped[s.JobState] = mapped_column(_enum(s.JobState), default=s.JobState.QUEUED)
    progress: Mapped[float] = mapped_column(default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
