from pathlib import Path

import pytest

from common.paths import UnsafePathError, resolve_under
from common.scan import scan_directory, sequence_frames


def touch(root: Path, *names: str) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def test_each_subfolder_is_a_shot_and_exr_is_preferred(tmp_path: Path) -> None:
    touch(
        tmp_path,
        "seq/SH1/proxy/a.1001.jpg",
        "seq/SH1/proxy/a.1002.jpg",
        "seq/SH1/plate/a.1001.exr",
        "seq/SH1/plate/a.1003.exr",
        "seq/SH1/ref.mov",
        "seq/SH2/notes.txt",
        "seq/.hidden/a.1001.exr",
    )
    first, second = scan_directory(tmp_path / "seq", tmp_path)
    assert first.code == "SH1"
    assert [c.format for c in first.candidates] == ["exr", "jpg", "mov"]
    best = first.candidates[0]
    assert best.path == "seq/SH1/plate/a.%04d.exr"
    assert (best.first_frame, best.last_frame, best.missing_frames) == (1001, 1003, [1002])
    assert second.candidates == [] and second.skipped_reason


@pytest.mark.parametrize(
    ("names", "pattern"),
    [
        (["f.0998.png", "f.1000.png"], "f.%04d.png"),
        (["f_8.png", "f_9.png", "f_10.png"], "f_%d.png"),
        (["f.008.png", "f.010.png"], "f.%03d.png"),
        (["50%_a.1.png", "50%_a.2.png"], "50%%_a.%01d.png"),
    ],
)
def test_frame_range_detection_round_trips(tmp_path: Path, names: list[str], pattern: str) -> None:
    touch(tmp_path, *[f"seq/SH/{n}" for n in names])
    candidate = scan_directory(tmp_path / "seq", tmp_path)[0].candidates[0]
    assert candidate.path == f"seq/SH/{pattern}"
    assert [p.name for p in sequence_frames(tmp_path / candidate.path).values()] == names


@pytest.mark.parametrize("bad", ["../x", "/etc", "a/../../x", "a\\b"])
def test_paths_may_not_leave_the_root(tmp_path: Path, bad: str) -> None:
    with pytest.raises(UnsafePathError):
        resolve_under(tmp_path, bad)
