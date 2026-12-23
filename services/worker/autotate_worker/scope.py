"""Fetch and parse scope (CLAUDE.md section 6, step 3)."""

from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from autotate_api import models, scope_store
from common.config import Settings
from common.departments import ROTO_PAINT, load_departments
from common.schemas import ScopeLevel, ScopeSourceName
from common.scope import external_source
from common.vlm import ScopeParseRequest, make_vlm, render_scope_prompt


def representative_frames(proxy_dir: Path) -> list[Path]:
    """Take a proxy folder; return its first, middle and last frame."""
    frames = sorted(proxy_dir.glob("*.jpg"), key=lambda p: int(p.stem))
    if not frames:
        return []
    return list(dict.fromkeys([frames[0], frames[len(frames) // 2], frames[-1]]))


def _fetch_scope(session: Session, shot: models.Shot, settings: Settings) -> None:
    """Refresh the shot's text from the external scope source, if one is configured."""
    source = external_source(settings.scope_source)
    if source is None:
        return
    sequence = session.get_one(models.Sequence, shot.sequence_id)
    show = session.get_one(models.Show, sequence.show_id)
    text = source.shot_scope(show.code, sequence.code, shot.code)
    scope_store.save_doc(session, ScopeLevel.SHOT, shot.id, ScopeSourceName.MOCK, text or "")


def parse_scope(session: Session, shot: models.Shot, settings: Settings) -> int:
    """Replace the shot's scope items with what the model finds; return how many."""
    departments = load_departments(settings.prompts_root)
    if ROTO_PAINT not in scope_store.enabled_departments(session, departments):
        raise RuntimeError("roto and paint is turned off in Settings")
    _fetch_scope(session, shot, settings)
    typed, _, shot_text = scope_store.level_texts(session, shot)
    texts = typed | {ScopeLevel.SHOT: shot_text}
    items = []
    if any(text.strip() for text in texts.values()):
        images = representative_frames(settings.data_root / str(shot.id) / "proxy")
        request = ScopeParseRequest(texts, shot.shot_type, images)
        prompt = render_scope_prompt(settings.prompts_root / "parse_scope.md", request)
        items = make_vlm(settings.vlm_backend).parse_scope(request, prompt).items
    session.execute(delete(models.ScopeItem).where(models.ScopeItem.shot_id == shot.id))
    session.add_all(models.ScopeItem(shot_id=shot.id, **item.model_dump()) for item in items)
    return len(items)
