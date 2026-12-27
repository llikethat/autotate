"""Export of one shot's approved work: PDF brief, JSON and annotated frames (CLAUDE.md section 9).

Only annotations with status `approved` are read, so nothing else can reach a file.
Frame numbers are always the plate's real frame numbers.
"""

import io
import shutil
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4  # type: ignore[import-untyped]
from reportlab.lib.styles import getSampleStyleSheet  # type: ignore[import-untyped]
from reportlab.lib.units import mm  # type: ignore[import-untyped]
from reportlab.platypus import Image as PdfImage  # type: ignore[import-untyped]
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from autotate_api import models, scope_store
from common import schemas as s
from common.geometry import to_pixels
from common.paths import export_dir
from common.scope import effective_scope
from common.task_colors import task_name, task_rgb

PDF_IMAGE_LONG_EDGE = 1280
PDF_MARGIN = 18 * mm
PDF_IMAGE_MAX_HEIGHT = 105 * mm
OTHER_TITLE = "Other approved regions"
FLAGS_TITLE = "Not in scope — confirm with supervisor"
_COMPLEXITY_ORDER = [s.Complexity.LOW, s.Complexity.MEDIUM, s.Complexity.HIGH]

FrameRange = tuple[int, int]
Progress = Callable[[float], None]


class ExportError(RuntimeError):
    """The shot cannot be exported. The message is shown to the user."""


@dataclass(frozen=True)
class ExportData:
    """Everything the three export files are made from."""

    show_code: str
    sequence_code: str
    shot: s.Shot
    scope_text: str
    """The effective scope: show, sequence and shot text merged."""
    items: list[s.ScopeItem]
    annotations: list[s.Annotation]
    """Approved annotations only, ordered by frame."""
    tracks: list[s.Track]
    """The tracks the approved annotations belong to."""
    flags: list[s.Flag]


@dataclass(frozen=True)
class BriefSection:
    """One section of the brief: one task, or the approved regions that have no task."""

    title: str
    description: str
    keyframe: int
    """The frame shown: that of the most confident approved annotation."""
    shown: list[s.Annotation]
    """The section's annotations on that frame."""
    ranges: list[FrameRange]
    complexity: s.Complexity
    reasons: list[s.ComplexityReason]
    instructions: list[str]


def _approved(session: Session, shot_id: int) -> list[s.Annotation]:
    query = select(models.Annotation).where(
        models.Annotation.shot_id == shot_id,
        models.Annotation.status == s.AnnotationStatus.APPROVED,
    )
    rows = session.scalars(query.order_by(models.Annotation.frame, models.Annotation.id))
    return [s.Annotation.model_validate(row) for row in rows]


def _scope_text(session: Session, shot: models.Shot) -> str:
    typed, _, shot_text = scope_store.level_texts(session, shot)
    return effective_scope(typed | {s.ScopeLevel.SHOT: shot_text})


def load_export_data(session: Session, shot: models.Shot) -> ExportData:
    """Take a shot; return its approved work, or raise ExportError when nothing is approved."""
    annotations = _approved(session, shot.id)
    if not annotations:
        raise ExportError("nothing is approved yet: approve annotations in review, then export")
    track_ids = {a.track_id for a in annotations if a.track_id is not None}
    tracks = select(models.Track).where(models.Track.id.in_(track_ids)).order_by(models.Track.id)
    items = select(models.ScopeItem).where(models.ScopeItem.shot_id == shot.id)
    flags = select(models.Flag).where(models.Flag.shot_id == shot.id)
    sequence = session.get_one(models.Sequence, shot.sequence_id)
    return ExportData(
        show_code=session.get_one(models.Show, sequence.show_id).code,
        sequence_code=sequence.code,
        shot=s.Shot.model_validate(shot),
        scope_text=_scope_text(session, shot),
        items=[
            s.ScopeItem.model_validate(row)
            for row in session.scalars(
                items.order_by(models.ScopeItem.priority, models.ScopeItem.id)
            )
        ],
        annotations=annotations,
        tracks=[s.Track.model_validate(row) for row in session.scalars(tracks)],
        flags=[
            s.Flag.model_validate(row)
            for row in session.scalars(flags.order_by(models.Flag.frame, models.Flag.id))
        ],
    )


def export_document(data: ExportData) -> s.ShotExport:
    """Take a shot's export data; return the JSON export document."""
    return s.ShotExport(shot=data.shot, annotations=data.annotations, tracks=data.tracks)


def merge_ranges(ranges: Iterable[FrameRange]) -> list[FrameRange]:
    """Take frame ranges; return them sorted, with overlapping and touching ranges joined."""
    merged: list[FrameRange] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def frame_ranges(annotations: list[s.Annotation], tracks: list[s.Track]) -> list[FrameRange]:
    """Take annotations and the shot's tracks; return the frame ranges the work covers.

    An annotation on a track covers the track's visible ranges. One without a track covers
    its own frame.
    """
    by_id = {track.id: track for track in tracks}
    ranges: list[FrameRange] = []
    for annotation in annotations:
        track = by_id.get(annotation.track_id) if annotation.track_id is not None else None
        if track is None:
            ranges.append((annotation.frame, annotation.frame))
        else:
            ranges.extend((start, end) for start, end in track.visible_ranges)
    return merge_ranges(ranges)


def format_ranges(ranges: list[FrameRange]) -> str:
    """Take frame ranges; return them as text, e.g. "1001-1040, 1052"."""
    return ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges)


def _section(
    title: str, description: str, annotations: list[s.Annotation], tracks: list[s.Track]
) -> BriefSection:
    best = max(annotations, key=lambda a: (a.confidence, -a.frame, -a.id))
    reasons = {reason for a in annotations for reason in a.complexity_reasons}
    return BriefSection(
        title=title,
        description=description,
        keyframe=best.frame,
        shown=[a for a in annotations if a.frame == best.frame],
        ranges=frame_ranges(annotations, tracks),
        complexity=max((a.complexity for a in annotations), key=_COMPLEXITY_ORDER.index),
        reasons=[reason for reason in s.ComplexityReason if reason in reasons],
        instructions=list(dict.fromkeys([best.instruction, *(a.instruction for a in annotations)])),
    )


def brief_sections(data: ExportData) -> list[BriefSection]:
    """Take a shot's export data; return one section per task that has approved annotations.

    Approved annotations without a task come last, in one section of their own.
    """
    by_item: dict[int | None, list[s.Annotation]] = {}
    for annotation in data.annotations:
        by_item.setdefault(annotation.scope_item_id, []).append(annotation)
    sections = []
    for item in data.items:
        if item.id in by_item:
            title = f"{task_name(item.task_type).capitalize()}: {item.target_phrase}"
            found = by_item.pop(item.id)
            sections.append(_section(title, item.description, found, data.tracks))
    others = [annotation for group in by_item.values() for annotation in group]
    if others:
        sections.append(_section(OTHER_TITLE, "", others, data.tracks))
    return sections


def _draw_label(
    draw: ImageDraw.ImageDraw, annotation: s.Annotation, size: tuple[int, int], font: Any
) -> None:
    """Write the label in a black box at the top-left of the region, kept inside the image."""
    width, height = size
    x, y = to_pixels((annotation.bbox[0], annotation.bbox[1]), width, height)
    left, top, right, bottom = draw.textbbox((0, 0), annotation.label, font=font)
    pad = 3
    box_width, box_height = right - left + 2 * pad, bottom - top + 2 * pad
    x = min(max(0.0, x), max(0.0, width - box_width))
    y = min(max(0.0, y - box_height), max(0.0, height - box_height))
    draw.rectangle((x, y, x + box_width, y + box_height), fill=(0, 0, 0))
    colour = task_rgb(annotation.task_type)
    draw.text((x + pad - left, y + pad - top), annotation.label, fill=colour, font=font)


def burn_overlays(proxy: Path, annotations: list[s.Annotation]) -> Image.Image:
    """Take a proxy frame and annotations; return the frame with outlines and labels drawn.

    The image keeps the proxy's size. Each outline is drawn in its task type's colour.
    """
    if not proxy.is_file():
        raise ExportError(f"the proxy of frame {proxy.stem} is missing; ingest the shot again")
    with Image.open(proxy) as image:
        canvas = image.convert("RGB")
    width, height = canvas.size
    draw = ImageDraw.Draw(canvas)
    line_width = max(2, round(max(width, height) / 480))
    for annotation in annotations:
        for piece in annotation.polygon:
            for ring in (piece.outer, *piece.holes):
                points = [to_pixels(point, width, height) for point in ring]
                colour = task_rgb(annotation.task_type)
                draw.line([*points, points[0]], fill=colour, width=line_width, joint="curve")
    # Pillow's built-in font; nothing is read from outside the package.
    font = ImageFont.load_default(size=max(12, round(height / 40)))
    for annotation in annotations:
        _draw_label(draw, annotation, (width, height), font)
    return canvas


def write_json(data: ExportData, out: Path) -> None:
    """Take a shot's export data; write the JSON export to `out`."""
    out.write_text(export_document(data).model_dump_json(indent=2))


def write_frames_zip(data: ExportData, proxies: Path, out: Path, progress: Progress) -> None:
    """Write a zip of PNGs, one per frame that has an approved annotation, overlays burned in.

    Takes the folder of proxy JPEGs. Files are named `{shot_code}.{frame}.png`.
    """
    by_frame: dict[int, list[s.Annotation]] = {}
    for annotation in data.annotations:
        by_frame.setdefault(annotation.frame, []).append(annotation)
    # PNG data is already compressed, so the zip only stores it.
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        for index, frame in enumerate(sorted(by_frame)):
            buffer = io.BytesIO()
            burn_overlays(proxies / f"{frame}.jpg", by_frame[frame]).save(buffer, format="PNG")
            archive.writestr(f"{data.shot.code}.{frame}.png", buffer.getvalue())
            progress((index + 1) / len(by_frame))


def _text(text: str) -> str:
    """Take plain text; return it as ReportLab paragraph markup with its line breaks kept."""
    return escape(text).replace("\n", "<br/>")


def _header_lines(data: ExportData) -> list[tuple[str, str]]:
    shot = data.shot
    frames, size = "not ingested", "unknown"
    if shot.first_frame is not None and shot.last_frame is not None:
        count = shot.last_frame - shot.first_frame + 1 - len(shot.missing_frames)
        frames = f"{shot.first_frame}-{shot.last_frame} ({count} frames)"
    if shot.width and shot.height:
        size = f"{shot.width} x {shot.height}"
    return [
        ("Show", data.show_code),
        ("Sequence", data.sequence_code),
        ("Shot", shot.code),
        ("Frame range", frames),
        ("Resolution", size),
        ("Shot type", shot.shot_type.value.replace("_", " ")),
    ]


def _pdf_image(image: Image.Image, max_width: float) -> Any:
    """Take a rendered frame; return it as a PDF picture that fits the page width."""
    preview = image.copy()
    preview.thumbnail((PDF_IMAGE_LONG_EDGE, PDF_IMAGE_LONG_EDGE))
    buffer = io.BytesIO()
    preview.save(buffer, format="JPEG", quality=88)
    buffer.seek(0)
    scale = min(max_width / preview.width, PDF_IMAGE_MAX_HEIGHT / preview.height)
    return PdfImage(buffer, width=preview.width * scale, height=preview.height * scale)


def _section_story(section: BriefSection, proxies: Path, styles: Any, width: float) -> list[Any]:
    normal = styles["Normal"]
    complexity = section.complexity.value
    if section.reasons:
        complexity += f" ({', '.join(r.value.replace('_', ' ') for r in section.reasons)})"
    story: list[Any] = [Paragraph(_text(section.title), styles["Heading2"])]
    if section.description:
        story.append(Paragraph(_text(section.description), normal))
    story += [
        Spacer(1, 2 * mm),
        _pdf_image(burn_overlays(proxies / f"{section.keyframe}.jpg", section.shown), width),
        Paragraph(f"Frame shown: {section.keyframe}", styles["Italic"]),
        Spacer(1, 2 * mm),
        Paragraph(f"<b>Frames:</b> {format_ranges(section.ranges)}", normal),
        Paragraph(f"<b>Complexity:</b> {_text(complexity)}", normal),
    ]
    story += [
        Paragraph(f"<b>Instruction:</b> {_text(text)}", normal) for text in section.instructions
    ]
    return story


def _flags_story(flags: list[s.Flag], styles: Any) -> list[Any]:
    story: list[Any] = [Paragraph(FLAGS_TITLE, styles["Heading2"])]
    if not flags:
        return [*story, Paragraph("Nothing was flagged.", styles["Normal"])]
    return story + [
        Paragraph(f"<b>Frame {flag.frame}:</b> {_text(flag.note)}", styles["Normal"])
        for flag in flags
    ]


def render_brief(data: ExportData, proxies: Path, out: Path) -> None:
    """Write the PDF brief of one shot to `out`. Takes the folder of proxy JPEGs.

    Uses only the fonts built into PDF readers (Helvetica), so nothing is fetched or embedded.
    """
    styles = getSampleStyleSheet()
    document = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        leftMargin=PDF_MARGIN,
        rightMargin=PDF_MARGIN,
        topMargin=PDF_MARGIN,
        bottomMargin=PDF_MARGIN,
        title=f"{data.shot.code} roto and paint brief",
    )
    story: list[Any] = [
        Paragraph(f"Roto and paint brief: {_text(data.shot.code)}", styles["Title"])
    ]
    story += [
        Paragraph(f"<b>{name}:</b> {_text(value)}", styles["Normal"])
        for name, value in _header_lines(data)
    ]
    story.append(Paragraph("Scope of work", styles["Heading2"]))
    story.append(Paragraph(_text(data.scope_text or "No scope text."), styles["Normal"]))
    for section in brief_sections(data):
        story.append(KeepTogether(_section_story(section, proxies, styles, document.width)))
    story += _flags_story(data.flags, styles)
    document.build(story)


def export_shot(session: Session, shot: models.Shot, data_root: Path, progress: Progress) -> int:
    """Write a shot's three export files under `DATA_ROOT/{shot_id}/export/`.

    Takes the shot and a callback for progress (0 to 1). Returns how many annotations were
    exported. An earlier export of the shot is removed first, so the files never mix two
    states of approval. Raises ExportError when nothing is approved.
    """
    out, proxies = export_dir(data_root, shot.id), data_root / str(shot.id) / "proxy"
    shutil.rmtree(out, ignore_errors=True)
    data = load_export_data(session, shot)
    out.mkdir(parents=True)
    write_json(data, out / s.ExportFile.ANNOTATIONS)
    write_frames_zip(data, proxies, out / s.ExportFile.FRAMES, lambda done: progress(0.7 * done))
    render_brief(data, proxies, out / s.ExportFile.BRIEF)
    return len(data.annotations)
