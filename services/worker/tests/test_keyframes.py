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


def entering_shot() -> Gray:
    """A fixed background. A bright block comes in from the left edge at frame 1020."""
    frames = np.repeat(texture()[None, :, :WIDTH], len(FRAMES), axis=0).copy()
    frames[19:, 10:80, 0:30] = 1.0
    return frames


def subject_shot() -> Gray:
    """A fixed textured lower half; a block sways in front of a flat screen above it."""
    frames = np.full((len(FRAMES), HEIGHT, WIDTH), 0.4, dtype=np.float32)
    frames[:, 45:, :] = texture()[45:, :WIDTH]
    block = texture()[:34, 200:230]
    for index in range(len(FRAMES)):
        x = 60 + round(12 * np.sin(index / 3))
        frames[index, 5:39, x : x + 30] = block
    return frames


def test_static_camera_with_nothing_new_gets_one_keyframe() -> None:
    result = select_keyframes(static_shot(), FRAMES, 12, 0.02, 0.15, 0.05)
    assert result.camera_motion == CameraMotion.STATIC
    assert result.keyframes == [1001]


def test_static_camera_gets_a_keyframe_when_something_enters() -> None:
    result = select_keyframes(entering_shot(), FRAMES, 12, 0.02, 0.15, 0.05)
    assert result.camera_motion == CameraMotion.STATIC
    assert result.keyframes == [1001, 1020]


def test_a_large_moving_subject_is_not_a_camera_move() -> None:
    result = select_keyframes(subject_shot(), FRAMES, 12, 0.02, 0.15, 0.05)
    assert result.camera_motion == CameraMotion.STATIC
    assert result.keyframes == [1001]


def test_moving_camera_gets_a_keyframe_each_time_the_view_shifts() -> None:
    result = select_keyframes(panning_shot(), FRAMES, 12, 0.02, 0.16, 0.05)
    assert result.camera_motion == CameraMotion.MOVING
    # 4 pixels a frame over a width of 160: the view shifts by more than 0.16 every 7 frames.
    assert result.keyframes == [1001, 1008, 1015, 1022, 1029, 1036]


def test_keyframes_are_capped_and_keep_the_first() -> None:
    result = select_keyframes(panning_shot(), FRAMES, 3, 0.02, 0.15, 0.05)
    assert len(result.keyframes) == 3 and result.keyframes[0] == 1001


def test_small_shake_is_still_a_static_camera() -> None:
    wide = texture()
    offsets = [0, 1, 0, 1, 2, 1, 0, 1] * 5
    shaky = np.stack([wide[:, 20 + o : 20 + o + WIDTH] for o in offsets])
    result = select_keyframes(shaky, FRAMES, 12, 0.02, 0.15, 0.05)
    assert result.camera_motion == CameraMotion.STATIC


def test_one_frame_shot() -> None:
    result = select_keyframes(static_shot()[:1], [1001], 12, 0.02, 0.15, 0.05)
    assert result.keyframes == [1001]


def test_chroma_candidate_uses_the_threshold() -> None:
    assert chroma_candidate(0.6, 0.0, 0.25) == ShotType.CHROMA_GREEN
    assert chroma_candidate(0.1, 0.4, 0.25) == ShotType.CHROMA_BLUE
    assert chroma_candidate(0.2, 0.1, 0.25) == ShotType.NON_CHROMA


def test_tracking_frames_follow_change_and_keep_keyframes() -> None:
    from autotate_worker.keyframes import select_tracking_frames

    # Nothing moves until the square jumps at frame 1020: only the gap and the jump add frames.
    still = select_tracking_frames(static_shot(), FRAMES, [1001, 1007], 0.02, 12)
    assert still == [1001, 1007, 1019, 1020, 1032, 1040]
    # A pan changes every frame, so every frame is tracked.
    assert select_tracking_frames(panning_shot(), FRAMES, [1001], 0.02, 12) == FRAMES
    # A gap of 1 tracks every frame whatever the picture does.
    assert select_tracking_frames(static_shot(), FRAMES, [1001], 0.5, 1) == FRAMES
