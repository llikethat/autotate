"""Calling the segmenter HTTP API (CLAUDE.md section 6). Used by the worker and the API."""

import contextlib
import json
import urllib.error
import urllib.request
from typing import TypeVar

from pydantic import BaseModel

Response = TypeVar("Response", bound=BaseModel)


class SegmenterError(RuntimeError):
    """The segmenter refused a request or could not be reached."""


def post_json(
    base_url: str, path: str, body: BaseModel, answer: type[Response], timeout: float
) -> Response:
    """Take the segmenter's address, a path and a request; return the validated answer."""
    base_url = base_url.rstrip("/")
    request = urllib.request.Request(  # noqa: S310 - the address comes from configuration
        base_url + path,
        body.model_dump_json().encode(),
        {"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return answer.model_validate_json(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors="replace")
        with contextlib.suppress(ValueError, KeyError, TypeError):
            detail = str(json.loads(detail)["detail"])
        raise SegmenterError(f"segmenter answered {error.code}: {detail}") from error
    except OSError as error:
        raise SegmenterError(f"segmenter not reachable at {base_url}: {error}") from error
