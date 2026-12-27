"""The real VLM client: an OpenAI-compatible server such as vLLM (CLAUDE.md, VLM call rules).

Every call asks for JSON constrained by the schema of its Pydantic answer model, at
temperature 0, validates the answer, and retries once with the validation error.
"""

import base64
import io
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from PIL import Image
from pydantic import BaseModel, ValidationError

from common.config import Settings
from common.vlm import (
    DescribeRequest,
    FlagAnswer,
    FlagRequest,
    ParsedScope,
    RegionPhrases,
    ScopeParseRequest,
    ShotTypeAnswer,
    ShotTypeRequest,
    VerifyAnswer,
    VerifyRequest,
)

logger = logging.getLogger("vlm")
Answer = TypeVar("Answer", bound=BaseModel)
Message = dict[str, Any]
Complete = Callable[[list[Message], str, dict[str, Any]], str]
"""Takes messages, a schema name and a JSON schema; returns the model's text."""

MAX_IMAGES = 4
IMAGE_LONG_EDGE = 1280
MAX_ANSWER_TOKENS = 2048
TIMEOUT_SECONDS = 300.0
FAILURES_FOLDER = "vlm_failures"


class VlmOutputError(RuntimeError):
    """The model's answer did not fit the schema, even after one retry."""


def image_part(path: Path) -> Message:
    """Take an image file; return it as a message part, downscaled and base64 encoded."""
    with Image.open(path) as image:
        picture = image.convert("RGB")
    picture.thumbnail((IMAGE_LONG_EDGE, IMAGE_LONG_EDGE))
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=90)
    data = base64.b64encode(buffer.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{data}"}}


def openai_complete(settings: Settings) -> Complete:
    """Take the settings; return a function that calls the server at VLM_BASE_URL."""
    from openai import OpenAI

    if not settings.vlm_model:
        raise RuntimeError("VLM_MODEL is not set; it is needed when VLM_BACKEND=vllm")
    # vLLM asks for no key, but the client refuses to start without one.
    client = OpenAI(base_url=settings.vlm_base_url, api_key="none", timeout=TIMEOUT_SECONDS)

    def complete(messages: list[Message], name: str, schema: dict[str, Any]) -> str:
        response = client.chat.completions.create(  # type: ignore[call-overload]
            model=settings.vlm_model,
            messages=messages,
            temperature=0,
            max_tokens=MAX_ANSWER_TOKENS,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": name, "schema": schema},
            },
        )
        return str(response.choices[0].message.content or "")

    return complete


class OpenAiVlm:
    """The VLM behind the `VlmClient` interface. Counts answers that fail validation."""

    def __init__(self, settings: Settings, complete: Complete | None = None) -> None:
        self._complete = complete or openai_complete(settings)
        self._failures = settings.data_root / FAILURES_FOLDER
        self.calls = 0
        self.invalid = 0

    def _save_raw(self, name: str, raw: str) -> Path:
        self._failures.mkdir(parents=True, exist_ok=True)
        path = self._failures / f"{time.strftime('%Y%m%dT%H%M%S')}_{name}_{self.calls}.txt"
        path.write_text(raw)
        return path

    def _invalid(self, name: str, error: ValidationError) -> None:
        self.invalid += 1
        logger.warning(
            "VLM answer failed validation",
            extra={
                "call": name,
                "errors": error.error_count(),
                "vlm_calls": self.calls,
                "vlm_invalid": self.invalid,
                "vlm_invalid_rate": round(self.invalid / self.calls, 4),
            },
        )

    def _ask(self, name: str, prompt: str, images: list[Path], answer: type[Answer]) -> Answer:
        """Send one prompt with its images; return the validated answer."""
        if len(images) > MAX_IMAGES:
            raise ValueError(f"at most {MAX_IMAGES} images per VLM call, got {len(images)}")
        content: list[Message] = [{"type": "text", "text": prompt}]
        content += [image_part(path) for path in images]
        messages: list[Message] = [{"role": "user", "content": content}]
        schema = answer.model_json_schema()
        self.calls += 1
        raw = self._complete(messages, name, schema)
        try:
            return answer.model_validate_json(raw)
        except ValidationError as error:
            self._invalid(name, error)
            again = (
                "That answer was not valid:\n"
                f"{error}\n"
                "Answer again with JSON that fits the schema exactly."
            )
            messages += [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": again},
            ]
        self.calls += 1
        raw = self._complete(messages, name, schema)
        try:
            return answer.model_validate_json(raw)
        except ValidationError as error:
            self._invalid(name, error)
            saved = self._save_raw(name, raw)
            raise VlmOutputError(
                f"the model's answer for '{name}' was not valid twice; raw answer saved to {saved}"
            ) from error

    def parse_scope(self, request: ScopeParseRequest, prompt: str) -> ParsedScope:
        """Take a request and its rendered prompt; return the roto and paint tasks."""
        return self._ask("parse_scope", prompt, request.images, ParsedScope)

    def classify_shot(self, request: ShotTypeRequest, prompt: str) -> ShotTypeAnswer:
        """Take the pixel evidence and frames; return the shot type."""
        return self._ask("classify_shot", prompt, request.images, ShotTypeAnswer)

    def verify(self, request: VerifyRequest, prompt: str) -> VerifyAnswer:
        """Take numbered candidates of one task on one frame; return which match."""
        images = [request.image] + ([request.reference_image] if request.reference_image else [])
        return self._ask("verify", prompt, images, VerifyAnswer)

    def flag_unlisted(self, request: FlagRequest, prompt: str) -> FlagAnswer:
        """Take one frame and what the scope covers; return what else needs cleanup."""
        return self._ask("flag_unlisted", prompt, [request.image], FlagAnswer)

    def describe_regions(self, request: DescribeRequest, prompt: str) -> RegionPhrases:
        """Take a reference image with numbered regions; return a short phrase for each."""
        return self._ask("describe_reference", prompt, [request.image], RegionPhrases)
