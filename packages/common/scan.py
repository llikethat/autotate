"""Directory scan and frame-range detection (CLAUDE.md section 6, step 0)."""

import os
import re
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel

from common.schemas import PlateKind

IMAGE_SUFFIXES = (".exr", ".dpx", ".png", ".jpg", ".jpeg", ".tif", ".tiff")
VIDEO_SUFFIXES = (".mov", ".mp4")
MAX_DEPTH = 4

_FRAME_NAME = re.compile(r"^(?P<prefix>.*?)(?P<frame>\d+)(?P<suffix>\.[A-Za-z0-9]+)$")


class PlateCandidate(BaseModel):
    kind: PlateKind
    path: str
    """Relative to the scanned root. A sequence is written with a %d or %0Nd frame field."""
    format: str
    first_frame: int | None = None
    last_frame: int | None = None
    frame_count: int | None = None
    missing_frames: list[int] = []


class ShotScan(BaseModel):
    code: str
    candidates: list[PlateCandidate]
    skipped_reason: str | None = None


def _files(directory: Path, depth: int = 0) -> Iterator[Path]:
    """Yield visible files below a directory, at most MAX_DEPTH levels down."""
    for entry in sorted(os.scandir(directory), key=lambda e: e.name):
        if entry.name.startswith("."):
            continue
        if entry.is_file():
            yield Path(entry.path)
        elif entry.is_dir() and depth < MAX_DEPTH:
            yield from _files(Path(entry.path), depth + 1)


def _pattern(prefix: str, digits: list[str], suffix: str) -> str:
    """Build the printf-style file name of a sequence."""
    widths = {len(d) for d in digits}
    padded = any(d.startswith("0") and len(d) > 1 for d in digits)
    field = f"%0{min(widths)}d" if len(widths) == 1 or padded else "%d"
    return prefix.replace("%", "%%") + field + suffix.replace("%", "%%")


def _pattern_regex(name: str) -> re.Pattern[str]:
    """Turn a sequence file name with a %d field into a matching regular expression."""
    match = re.search(r"(?<!%)(?:%%)*(%(?:0(\d+))?d)", name)
    if not match:
        raise ValueError(f"not a sequence pattern: {name}")
    head = name[: match.start(1)].replace("%%", "%")
    tail = name[match.end(1) :].replace("%%", "%")
    digits = rf"(\d{{{match.group(2)},}})" if match.group(2) else r"(\d+)"
    return re.compile(re.escape(head) + digits + re.escape(tail))


def sequence_frames(pattern_path: Path) -> dict[int, Path]:
    """Take a sequence pattern path; return the existing files by frame number."""
    regex = _pattern_regex(pattern_path.name)
    frames: dict[int, Path] = {}
    for entry in os.scandir(pattern_path.parent):
        match = regex.fullmatch(entry.name)
        if match and entry.is_file():
            frames[int(match.group(1))] = Path(entry.path)
    return dict(sorted(frames.items()))


def missing_frames(frames: list[int]) -> list[int]:
    """Take sorted frame numbers; return the numbers absent from their range."""
    if not frames:
        return []
    present = set(frames)
    return [n for n in range(frames[0], frames[-1] + 1) if n not in present]


def _rank(candidate: PlateCandidate) -> tuple[int, int, str]:
    """EXR first, then other image sequences, then video; longer sequences first."""
    formats = {"exr": 0}
    order = 2 if candidate.kind == PlateKind.VIDEO else formats.get(candidate.format, 1)
    return (order, -(candidate.frame_count or 0), candidate.path)


def find_plates(shot_dir: Path, root: Path) -> list[PlateCandidate]:
    """Take a shot folder and the root; return its candidate plates, best first."""
    sequences: dict[tuple[Path, str, str], list[str]] = defaultdict(list)
    candidates: list[PlateCandidate] = []
    for path in _files(shot_dir):
        suffix = path.suffix.lower()
        if suffix in VIDEO_SUFFIXES:
            candidates.append(
                PlateCandidate(
                    kind=PlateKind.VIDEO,
                    path=path.relative_to(root).as_posix(),
                    format=suffix[1:],
                )
            )
        elif suffix in IMAGE_SUFFIXES:
            match = _FRAME_NAME.match(path.name)
            if match:
                key = (path.parent, match["prefix"], match["suffix"])
                sequences[key].append(match["frame"])
    for (directory, prefix, suffix), digits in sequences.items():
        numbers = sorted({int(d) for d in digits})
        name = _pattern(prefix, digits, suffix)
        candidates.append(
            PlateCandidate(
                kind=PlateKind.SEQUENCE,
                path=(directory.relative_to(root) / name).as_posix(),
                format=suffix[1:].lower().replace("jpeg", "jpg").replace("tiff", "tif"),
                first_frame=numbers[0],
                last_frame=numbers[-1],
                frame_count=len(numbers),
                missing_frames=missing_frames(numbers),
            )
        )
    return sorted(candidates, key=_rank)


def subdirectories(directory: Path) -> list[str]:
    """Take a directory; return the names of its visible subdirectories."""
    return sorted(e.name for e in os.scandir(directory) if e.is_dir() and e.name[0] != ".")


def scan_directory(directory: Path, root: Path) -> list[ShotScan]:
    """Take a sequence folder and the root; return one entry per subfolder (shot)."""
    shots = []
    for code in subdirectories(directory):
        candidates = find_plates(directory / code, root)
        reason = None if candidates else "no numbered image sequence or video file found"
        shots.append(ShotScan(code=code, candidates=candidates, skipped_reason=reason))
    return shots
