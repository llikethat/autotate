"""Department definitions, one JSON file each under PROMPTS_ROOT/departments."""

from pathlib import Path

from common.schemas import Department

ROTO_PAINT = "roto_paint"


def load_departments(prompts_root: Path) -> list[Department]:
    """Take the prompts folder; return its departments, roto and paint first."""
    files = sorted((prompts_root / "departments").glob("*.json"))
    if not files:
        raise FileNotFoundError(f"no department definitions under {prompts_root}/departments")
    found = [Department.model_validate_json(path.read_text()) for path in files]
    return sorted(found, key=lambda d: (not d.annotates, d.name))
