"""Scope inheritance (CLAUDE.md section 5) and scope sources (section 6a)."""

import json
from pathlib import Path
from typing import Protocol

from common.schemas import ScopeLevel

FIXTURES = Path(__file__).parent / "fixtures"
LEVELS = (ScopeLevel.SHOW, ScopeLevel.SEQUENCE, ScopeLevel.SHOT)
"""From least to most specific."""


def effective_scope(texts: dict[ScopeLevel, str]) -> str:
    """Take the text of each level; return the merged scope, most specific last.

    Later sections override earlier ones where they conflict.
    """
    sections = [
        f"[{level.value} level]\n{texts[level].strip()}"
        for level in LEVELS
        if texts.get(level, "").strip()
    ]
    return "\n\n".join(sections)


class ScopeSource(Protocol):
    def shot_scope(self, show: str, sequence: str, shot: str) -> str | None:
        """Take the codes of a shot; return its scope text, or None if the source has none."""
        ...


class MockScopeSource:
    """Returns fixture text by shot code."""

    def __init__(self, path: Path = FIXTURES / "mock_scope_source.json") -> None:
        self._texts: dict[str, str] = json.loads(path.read_text())

    def shot_scope(self, show: str, sequence: str, shot: str) -> str | None:
        """Take the codes of a shot; return the fixture text for the shot code."""
        return self._texts.get(shot)


def external_source(name: str) -> ScopeSource | None:
    """Take SCOPE_SOURCE; return the source to fetch from, or None when text is only typed."""
    if name == "typed":
        return None
    if name == "mock":
        return MockScopeSource()
    raise ValueError(f"unknown SCOPE_SOURCE: {name}")
