from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from sqlalchemy.orm import Session

from autotate_api import db, models
from autotate_worker.color import choose_colorspace, display_transform, load_config
from autotate_worker.ingest import IngestRequest, ingest_plate
from autotate_worker.tasks import run_ingest
from common.config import Settings
from common.scan import scan_directory
from common.schemas import JobState, PlateKind, ShotStatus

PLATES = Path(__file__).parents[3] / "tests" / "fixtures" / "plates"
SEQUENCE = PLATES / "demo_show" / "SQ010"


def best_plate(code: str) -> tuple[Path, PlateKind]:
    shots = {s.code: s for s in scan_directory(SEQUENCE, PLATES)}
    plate = shots[code].candidates[0]
    return PLATES / plate.path, plate.kind


def green_of(path: Path) -> int:
    with Image.open(path) as image:
        return int(np.array(image)[20, 20, 1])


@pytest.mark.parametrize(
    ("code", "colorspace"),
    [("SQ010_SH0010", "srgb_rec709_scene"), ("SQ010_SH0020", "ACEScg"), ("SQ010_SH0030", "sRGB")],
)
def test_fixture_shots_ingest_with_real_frame_numbers(
    tmp_path: Path, code: str, colorspace: str
) -> None:
    plate, kind = best_plate(code)
    result = ingest_plate(IngestRequest(plate, kind, tmp_path, None), "", lambda _: None)
    assert (result.first_frame, result.last_frame) == (1001, 1016)
    assert (result.width, result.height, result.fps in (24.0, None)) == (854, 480, True)
    assert result.colorspace in (colorspace, "lin_ap1_scene")
    for folder, size in (("proxy", (854, 480)), ("thumb", (320, 180))):
        files = sorted(p.name for p in (tmp_path / folder).iterdir())
        assert files == [f"{n}.jpg" for n in range(1001, 1017)]
        with Image.open(tmp_path / folder / "1001.jpg") as image:
            assert image.size == size
    assert not (tmp_path / ".staging").exists()


def test_scene_linear_is_converted_and_srgb_is_not(tmp_path: Path) -> None:
    config = load_config("")
    assert display_transform(config, "sRGB") is None
    grey = np.full((2, 2, 3), 0.18, dtype=np.float32)
    transform = display_transform(config, "ACEScg")
    assert transform is not None
    transform(grey)
    assert 0.3 < grey[0, 0, 0] < 0.4  # ACES 1.0 SDR view of 18% grey
    assert choose_colorspace(None, "", ".exr") == "ACEScg"
    assert choose_colorspace("ARRI LogC4", "lin_ap1_scene", ".exr") == "ARRI LogC4"
    with pytest.raises(ValueError, match="not in the OCIO config"):
        display_transform(config, "no such space")


def add_shot(session: Session, plate_path: str) -> tuple[int, int]:
    show = models.Show(code="demo")
    session.add(show)
    session.flush()
    sequence = models.Sequence(show_id=show.id, code="SQ")
    session.add(sequence)
    session.flush()
    shot = models.Shot(
        sequence_id=sequence.id, code="SH", plate_path=plate_path, plate_kind=PlateKind.SEQUENCE
    )
    session.add(shot)
    session.flush()
    job = models.Job(shot_id=shot.id, kind="ingest")
    session.add(job)
    session.commit()
    return shot.id, job.id


def test_task_records_success_and_failure(tmp_path: Path, database: Session) -> None:
    settings = Settings(plates_root=PLATES, data_root=tmp_path)
    shot_id, job_id = add_shot(database, "demo_show/SQ010/SQ010_SH0010/plate/SH0010.%04d.png")
    run_ingest(shot_id, job_id, settings)
    with db.new_session() as session:
        shot = session.get_one(models.Shot, shot_id)
        assert (shot.status, shot.first_frame, shot.width) == (ShotStatus.INGESTED, 1001, 854)
        assert session.get_one(models.Job, job_id).state == JobState.SUCCEEDED
        shot.plate_path = "demo_show/SQ010/SQ010_SH0010/plate/gone.%04d.png"
        session.commit()
    with pytest.raises(Exception, match="no frames"):
        run_ingest(shot_id, job_id, settings)
    with db.new_session() as session:
        job = session.get_one(models.Job, job_id)
        assert job.state == JobState.FAILED and job.error and "no frames" in job.error
        assert session.get_one(models.Shot, shot_id).status == ShotStatus.FAILED
