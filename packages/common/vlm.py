"""The vision-language model behind one interface. The real client arrives in Phase 6."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from string import Template
from typing import Any, Protocol

from pydantic import BaseModel

from common.schemas import ScopeItemFields, ScopeLevel, ShotType, TaskType
from common.scope import FIXTURES, LEVELS


class ParsedScopeItem(ScopeItemFields):
    source_level: ScopeLevel


class ParsedScope(BaseModel):
    items: list[ParsedScopeItem]


@dataclass(frozen=True)
class ScopeParseRequest:
    texts: dict[ScopeLevel, str]
    shot_type: ShotType
    images: list[Path] = field(default_factory=list)


def render_scope_prompt(template_path: Path, request: ScopeParseRequest) -> str:
    """Take the prompt template and a request; return the filled prompt."""
    values = {f"{level.value}_text": request.texts.get(level, "").strip() for level in LEVELS}
    return Template(template_path.read_text()).substitute(
        {name: text or "(none)" for name, text in values.items()},
        shot_type=request.shot_type.value,
        task_types=", ".join(t.value for t in TaskType),
    )


class VlmClient(Protocol):
    def parse_scope(self, request: ScopeParseRequest, prompt: str) -> ParsedScope:
        """Take a request and its rendered prompt; return the roto and paint tasks."""
        ...


# A new sentence, or "and" followed by another instruction.
_SENTENCES = re.compile(
    r"[.;\n]+|\band\b(?=\s+(?:deliver|create|paint|remove|roto|isolate|erase|clean))",
    re.IGNORECASE,
)


def _has(sentence: str, words: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(word)}\b", sentence) for word in words)


class MockVlm:
    """Keyword matching from a fixture file. Deterministic, and no real understanding."""

    def __init__(self, path: Path = FIXTURES / "mock_vlm_scope.json") -> None:
        self._rules: dict[str, Any] = json.loads(path.read_text())

    def _tasks(self, sentence: str) -> list[tuple[TaskType, str]]:
        """Take one lower-case sentence; return the task type and target of each rule it meets."""
        if sentence.startswith(tuple(self._rules["negations"])):
            return []
        tasks: list[tuple[TaskType, str]] = []
        for rule in self._rules["rules"]:
            if not _has(sentence, rule["keywords"]):
                continue
            if rule.get("needs_paint_verb") and not _has(sentence, self._rules["paint_verbs"]):
                continue
            # A general rule applies only when no more precise task was found.
            if rule.get("fallback") and any(t != TaskType.CLEAN_PLATE for t, _ in tasks):
                continue
            named = [o for o in self._rules["objects"] if _has(sentence, [o, f"{o}s"])]
            phrase = rule["phrase"] if rule.get("fixed_phrase") or not named else named[0]
            tasks.append((TaskType(rule["task_type"]), phrase))
        return tasks

    def parse_scope(self, request: ScopeParseRequest, prompt: str) -> ParsedScope:
        """Take a request; return the tasks of each sentence that matches a roto or paint rule."""
        found: dict[tuple[TaskType, str], tuple[str, ScopeLevel]] = {}
        for level in LEVELS:
            for sentence in _SENTENCES.split(request.texts.get(level, "")):
                clean = sentence.strip(" -*,\t")
                for task in self._tasks(clean.lower()):
                    # A more specific level replaces the same task from a broader one.
                    found[task] = (clean, level)
        items = [
            ParsedScopeItem(
                task_type=task_type,
                target_phrase=phrase,
                description=sentence,
                priority=number,
                source_level=level,
            )
            for number, ((task_type, phrase), (sentence, level)) in enumerate(found.items(), 1)
        ]
        return ParsedScope(items=items)


def make_vlm(backend: str) -> VlmClient:
    """Take VLM_BACKEND; return the client."""
    if backend == "mock":
        return MockVlm()
    raise RuntimeError("VLM_BACKEND=vllm is not built yet (Phase 6); use mock")
