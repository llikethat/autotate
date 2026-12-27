import re
from pathlib import Path

from common.schemas import TaskType
from common.task_colors import TASK_COLORS, task_rgb

WEB_COLORS = Path(__file__).parents[3] / "services" / "web" / "src" / "taskColors.ts"


def test_python_and_web_use_the_same_colour_per_task_type() -> None:
    source = WEB_COLORS.read_text()
    table = source[source.index("TASK_COLORS") :].split("};")[0]
    web = dict(re.findall(r"(\w+): '(#[0-9a-fA-F]{6})'", table))
    assert web == {task.value: colour for task, colour in TASK_COLORS.items()}
    assert set(TASK_COLORS) == set(TaskType)


def test_colour_as_rgb() -> None:
    assert task_rgb(TaskType.ROTO) == (0x60, 0xA5, 0xFA)
