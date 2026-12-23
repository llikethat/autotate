"""The vision-language model behind one interface. The real client arrives in Phase 6."""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from string import Template
from typing import Any, Protocol, Self

from pydantic import BaseModel, Field, model_validator

from common.schemas import (
    BBox,
    Complexity,
    ComplexityReason,
    ScopeItemFields,
    ScopeLevel,
    ShotType,
    TaskType,
)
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


class ShotTypeRequest(BaseModel):
    candidate: ShotType
    """What the pixel count suggests."""
    green_fraction: float
    blue_fraction: float
    images: list[Path] = []


class ShotTypeAnswer(BaseModel):
    shot_type: ShotType


class Candidate(BaseModel):
    number: int
    """The number drawn on the image."""
    bbox: BBox
    area: float
    """Fraction of the frame the region covers."""
    behind_another: bool = False
    """Depth says another candidate overlaps this one and is nearer."""


class VerifyRequest(BaseModel):
    task_type: TaskType
    target_phrase: str
    description: str
    shot_type: ShotType
    frame: int
    image: Path
    candidates: list[Candidate]


class VerifyAnswer(BaseModel):
    matches: list[int]
    complexity: Complexity
    complexity_reasons: list[ComplexityReason] = []
    instruction: str = Field(min_length=1)


class FlagRequest(BaseModel):
    frame: int
    first_keyframe: int
    image: Path
    scope_phrases: list[str]


class FlagItem(BaseModel):
    phrase: str
    note: str

    @model_validator(mode="after")
    def _phrase_length(self) -> Self:
        if not 1 <= len(self.phrase.split()) <= 5:
            raise ValueError("phrase must be 1 to 5 words")
        return self


class FlagAnswer(BaseModel):
    items: list[FlagItem]


def render(template_path: Path, **values: object) -> str:
    """Take a prompt template and its values; return the filled prompt."""
    return Template(template_path.read_text()).substitute({k: str(v) for k, v in values.items()})


def touches_edge(bbox: BBox, margin: float = 0.005) -> bool:
    """Take a normalized box; return whether it reaches the edge of the frame."""
    return min(bbox[0], bbox[1]) <= margin or max(bbox[2], bbox[3]) >= 1 - margin


def verify_prompt(template_path: Path, request: VerifyRequest) -> str:
    """Take the verify template and a request; return the filled prompt."""
    lines = [
        f"{c.number}: covers {c.area:.2%} of the frame"
        + (", touches the frame edge" if touches_edge(c.bbox) else "")
        + (", behind another candidate" if c.behind_another else "")
        for c in request.candidates
    ]
    return render(
        template_path,
        **request.model_dump(include={"target_phrase", "description", "frame"}),
        task_type=request.task_type.value,
        shot_type=request.shot_type.value,
        candidates="\n".join(lines),
        reasons=", ".join(r.value for r in ComplexityReason),
    )


class VlmClient(Protocol):
    def parse_scope(self, request: ScopeParseRequest, prompt: str) -> ParsedScope:
        """Take a request and its rendered prompt; return the roto and paint tasks."""
        ...

    def classify_shot(self, request: ShotTypeRequest, prompt: str) -> ShotTypeAnswer:
        """Take the pixel evidence and frames; return the shot type."""
        ...

    def verify(self, request: VerifyRequest, prompt: str) -> VerifyAnswer:
        """Take numbered candidates of one task on one frame; return which match."""
        ...

    def flag_unlisted(self, request: FlagRequest, prompt: str) -> FlagAnswer:
        """Take one frame and what the scope covers; return what else needs cleanup."""
        ...


SMALL_TARGET_AREA = 0.005

# A new sentence, or "and" followed by another instruction.
_SENTENCES = re.compile(
    r"[.;\n]+|\band\b(?=\s+(?:deliver|create|paint|remove|roto|isolate|erase|clean))",
    re.IGNORECASE,
)


def _has(sentence: str, words: list[str]) -> bool:
    return any(re.search(rf"\b{re.escape(word)}\b", sentence) for word in words)


class MockVlm:
    """Keyword matching and fixed answers from fixture files. No real understanding."""

    def __init__(self, fixtures: Path = FIXTURES) -> None:
        self._rules: dict[str, Any] = json.loads((fixtures / "mock_vlm_scope.json").read_text())
        self._fixed: dict[str, Any] = json.loads((fixtures / "mock_vlm_pipeline.json").read_text())

    def classify_shot(self, request: ShotTypeRequest, prompt: str) -> ShotTypeAnswer:
        """Take the pixel evidence; agree with it, or say non-chroma when it is undecided."""
        known = request.candidate != ShotType.UNKNOWN
        return ShotTypeAnswer(shot_type=request.candidate if known else ShotType.NON_CHROMA)

    def verify(self, request: VerifyRequest, prompt: str) -> VerifyAnswer:
        """Take candidates; accept all of them and grade complexity from the measured facts."""
        candidates = request.candidates
        checks = {
            ComplexityReason.SMALL_TARGET: any(c.area < SMALL_TARGET_AREA for c in candidates),
            ComplexityReason.OCCLUSION: any(c.behind_another for c in candidates),
            ComplexityReason.SCREEN_EDGE_CROSSING: any(touches_edge(c.bbox) for c in candidates),
        }
        reasons = [reason for reason, found in checks.items() if found]
        grade = (Complexity.LOW, Complexity.MEDIUM, Complexity.HIGH)[min(len(reasons), 2)]
        template: str = self._fixed["instructions"][request.task_type.value]
        return VerifyAnswer(
            matches=[c.number for c in candidates],
            complexity=grade,
            complexity_reasons=reasons,
            instruction=template.format(phrase=request.target_phrase),
        )

    def flag_unlisted(self, request: FlagRequest, prompt: str) -> FlagAnswer:
        """Take one frame; return the fixture items on the first keyframe only."""
        if request.frame != request.first_keyframe:
            return FlagAnswer(items=[])
        covered = {phrase.lower() for phrase in request.scope_phrases}
        items = [FlagItem(**f) for f in self._fixed["flags"] if f["phrase"] not in covered]
        return FlagAnswer(items=items)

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
