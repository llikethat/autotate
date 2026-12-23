import numpy as np

from autotate_worker.chroma import chroma_candidate
from autotate_worker.keyframes import Gray, phase_shift, select_keyframes
from common.schemas import CameraMotion, ShotType

HEIGHT, WIDTH = 90, 160
FRAMES = list(range(1001, 1041))


def texture() -> np.ndarray:
    rng = np.random.default_rng(7)
    coarse = rng.random((HEIGHT // 6 + 1, WIDTH * 4 // 6 + 1), dtype=np.float32)
    return np.kron(coarse, np.ones((6, 6), dtype=np.float32))[:HEIGHT, : WIDTH * 4]


def static_shot() -> Gray:
    """A fixed background. A bright square jumps at frame 1020 and nothing else moves."""
    frames = np.repeat(texture()[None, :, :WIDTH], len(FRAMES), axis=0).copy()
    for index in range(len(FRAMES)):
        x = 20 if index < 19 else 100
        frames[index, 30:50, x : x + 20] = 1.0
    return frames


def panning_shot(step: int = 4) -> Gray:
    """The camera pans right by `step` pixels a frame over a wide background."""
    wide = texture()
    return np.stack([wide[:, i * step : i * step + WIDTH] for i in range(len(FRAMES))])


def test_phase_shift_finds_a_known_translation() -> None:
    frame = texture()[:, :WIDTH]
    moved = np.roll(frame, (3, -7), axis=(0, 1))
    assert phase_shift(frame, moved) == (-3, 7)


def test_static_camera_gets_first_middle_last_and_the_motion_peak() -> None:
    result = select_keyframes(static_shot(), FRAMES, 12, 0.02, 0.15)
    assert result.camera_motion == CameraMotion.STATIC
    assert result.keyframes == [1001, 1020, 1021, 1040]


def test_moving_camera_gets_a_keyframe_each_time_the_view_shifts() -> None:
    result = select_keyframes(panning_shot(), FRAMES, 12, 0.02, 0.16)
    assert result.camera_motion == CameraMotion.MOVING
    # 4 pixels a frame over a width of 160: the view shifts by more than 0.16 every 7 frames.
    assert result.keyframes == [1001, 1008, 1015, 1021, 1022, 1029, 1036, 1040]


def test_keyframes_are_capped_but_keep_first_middle_and_last() -> None:
    result = select_keyframes(panning_shot(), FRAMES, 5, 0.02, 0.15)
    assert len(result.keyframes) == 5
    assert {1001, 1021, 1040} <= set(result.keyframes)


def test_small_shake_is_still_a_static_camera() -> None:
    wide = texture()
    offsets = [0, 1, 0, 1, 2, 1, 0, 1] * 5
    shaky = np.stack([wide[:, 20 + o : 20 + o + WIDTH] for o in offsets])
    assert select_keyframes(shaky, FRAMES, 12, 0.02, 0.15).camera_motion == CameraMotion.STATIC


def test_one_frame_shot() -> None:
    result = select_keyframes(static_shot()[:1], [1001], 12, 0.02, 0.15)
    assert result.keyframes == [1001]


def test_chroma_candidate_uses_the_threshold() -> None:
    assert chroma_candidate(0.6, 0.0, 0.25) == ShotType.CHROMA_GREEN
    assert chroma_candidate(0.1, 0.4, 0.25) == ShotType.CHROMA_BLUE
    assert chroma_candidate(0.2, 0.1, 0.25) == ShotType.NON_CHROMA
