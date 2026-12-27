"""The colour each task type is drawn in on exported frames and briefs.

The web app has the same table in `services/web/src/taskColors.ts`. A unit test checks that
the two agree, so change both together.
"""

from common.schemas import TaskType

TASK_COLORS: dict[TaskType, str] = {
    TaskType.ROTO: "#60a5fa",
    TaskType.GARBAGE_MATTE: "#a78bfa",
    TaskType.CORE_MATTE: "#f472b6",
    TaskType.PAINT_MARKER: "#facc15",
    TaskType.PAINT_WIRE_RIG: "#fb923c",
    TaskType.PAINT_OBJECT: "#f87171",
    TaskType.PAINT_SHADOW: "#2dd4bf",
    TaskType.CLEAN_PLATE: "#4ade80",
    TaskType.PAINT_CLEANUP: "#e879f9",
    TaskType.OTHER: "#d4d4d8",
}


def task_rgb(task_type: TaskType) -> tuple[int, int, int]:
    """Take a task type; return its colour as (red, green, blue), each 0 to 255."""
    value = TASK_COLORS[task_type].lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def task_name(task_type: TaskType) -> str:
    """Take a task type; return its name as a user reads it, e.g. "paint marker"."""
    return task_type.value.replace("_", " ")
