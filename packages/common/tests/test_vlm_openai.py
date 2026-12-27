import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from common.config import Settings
from common.schemas import ShotType
from common.vlm import FlagRequest, ShotTypeRequest
from common.vlm_openai import MAX_IMAGES, Message, OpenAiVlm, VlmOutputError


class FakeServer:
    """Answers with the given texts in turn and records what it was sent."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.seen: list[tuple[list[Message], str, dict[str, Any]]] = []

    def __call__(self, messages: list[Message], name: str, schema: dict[str, Any]) -> str:
        self.seen.append((json.loads(json.dumps(messages)), name, schema))
        return self.answers.pop(0)


def picture(folder: Path, name: str = "frame.jpg") -> Path:
    path = folder / name
    Image.new("RGB", (4000, 1000), (0, 180, 0)).save(path)
    return path


def test_valid_answer_is_returned_with_schema_and_downscaled_images(tmp_path: Path) -> None:
    server = FakeServer('{"shot_type": "chroma_green"}')
    vlm = OpenAiVlm(Settings(data_root=tmp_path), server)
    request = ShotTypeRequest(
        candidate=ShotType.CHROMA_GREEN,
        green_fraction=0.6,
        blue_fraction=0.0,
        images=[picture(tmp_path)],
    )
    assert vlm.classify_shot(request, "prompt").shot_type == ShotType.CHROMA_GREEN
    messages, name, schema = server.seen[0]
    assert name == "classify_shot" and "shot_type" in schema["properties"]
    text, image = messages[0]["content"]
    assert text == {"type": "text", "text": "prompt"}
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert (vlm.calls, vlm.invalid) == (1, 0)


def test_invalid_answer_is_retried_once_with_the_error(tmp_path: Path) -> None:
    bad = '{"items": [{"phrase": "one two three four five six", "note": "x"}]}'
    good = '{"items": [{"phrase": "light stand", "note": "x"}]}'
    server = FakeServer(bad, good)
    vlm = OpenAiVlm(Settings(data_root=tmp_path), server)
    request = FlagRequest(
        frame=1001, first_keyframe=1001, image=picture(tmp_path), scope_phrases=[]
    )
    assert vlm.flag_unlisted(request, "prompt").items[0].phrase == "light stand"
    retry = server.seen[1][0]
    assert retry[1] == {"role": "assistant", "content": bad}
    assert "1 to 5 words" in retry[2]["content"]
    assert (vlm.calls, vlm.invalid) == (2, 1)


def test_second_invalid_answer_fails_and_saves_the_raw_text(tmp_path: Path) -> None:
    server = FakeServer("not json", "still not json")
    vlm = OpenAiVlm(Settings(data_root=tmp_path), server)
    request = FlagRequest(
        frame=1001, first_keyframe=1001, image=picture(tmp_path), scope_phrases=[]
    )
    with pytest.raises(VlmOutputError, match="raw answer saved"):
        vlm.flag_unlisted(request, "prompt")
    saved = list((tmp_path / "vlm_failures").iterdir())
    assert [path.read_text() for path in saved] == ["still not json"]
    assert (vlm.calls, vlm.invalid) == (2, 2)


def test_more_than_four_images_are_refused(tmp_path: Path) -> None:
    vlm = OpenAiVlm(Settings(data_root=tmp_path), FakeServer())
    images = [picture(tmp_path, f"{n}.jpg") for n in range(MAX_IMAGES + 1)]
    request = ShotTypeRequest(
        candidate=ShotType.UNKNOWN, green_fraction=0, blue_fraction=0, images=images
    )
    with pytest.raises(ValueError, match="at most 4 images"):
        vlm.classify_shot(request, "prompt")
