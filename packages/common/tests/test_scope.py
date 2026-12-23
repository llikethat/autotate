from pathlib import Path

from common.departments import load_departments
from common.schemas import ScopeLevel, ShotType, TaskType
from common.scope import MockScopeSource, effective_scope
from common.vlm import MockVlm, ParsedScope, ScopeParseRequest, render_scope_prompt

PROMPTS = Path(__file__).parents[3] / "prompts"


def parse(texts: dict[ScopeLevel, str]) -> ParsedScope:
    return MockVlm().parse_scope(ScopeParseRequest(texts, ShotType.UNKNOWN), "")


def test_merge_puts_the_most_specific_level_last() -> None:
    merged = effective_scope(
        {ScopeLevel.SHOT: "shot text", ScopeLevel.SHOW: "show text", ScopeLevel.SEQUENCE: "  "}
    )
    assert merged == "[show level]\nshow text\n\n[shot level]\nshot text"


def test_shot_level_replaces_the_same_task_from_show_level() -> None:
    items = parse(
        {ScopeLevel.SHOW: "Roto the actor.", ScopeLevel.SHOT: "Roto the actor with hair detail."}
    ).items
    assert len(items) == 1
    assert items[0].source_level == ScopeLevel.SHOT
    assert items[0].description == "Roto the actor with hair detail"


def test_only_roto_and_paint_work_is_kept() -> None:
    text = MockScopeSource().shot_scope("demo", "SQ010", "SQ010_SH0010")
    assert text and "Lighting" in text
    items = parse({ScopeLevel.SHOT: text}).items
    assert [(i.task_type, i.target_phrase) for i in items] == [
        (TaskType.ROTO, "actor"),
        (TaskType.PAINT_MARKER, "tracking marker"),
    ]


def test_shadow_removal_and_clean_plate_are_paint_work() -> None:
    items = parse({ScopeLevel.SHOT: "Paint out the shadow and deliver a clean plate."}).items
    assert [i.task_type for i in items] == [TaskType.PAINT_SHADOW, TaskType.CLEAN_PLATE]


def test_one_sentence_can_hold_several_tasks() -> None:
    items = parse(
        {ScopeLevel.SHOT: "Remove the shadow of the actor and create a clean plate, roto the car."}
    ).items
    assert {i.task_type for i in items} >= {TaskType.PAINT_SHADOW, TaskType.CLEAN_PLATE}


def test_negated_and_unrelated_sentences_give_nothing() -> None:
    assert parse({ScopeLevel.SHOT: "No roto needed. Add a shadow in lighting."}).items == []


def test_prompt_template_is_filled() -> None:
    request = ScopeParseRequest({ScopeLevel.SHOT: "Roto the car."}, ShotType.NON_CHROMA)
    prompt = render_scope_prompt(PROMPTS / "parse_scope.md", request)
    assert "Roto the car." in prompt and "non_chroma" in prompt and "$" not in prompt


def test_only_roto_and_paint_annotates() -> None:
    departments = load_departments(PROMPTS)
    assert [d.code for d in departments if d.annotates] == ["roto_paint"]
    assert departments[0].code == "roto_paint" and len(departments) == 7
