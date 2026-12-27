"""Fetch and parse scope (CLAUDE.md section 6, step 3)."""

from pathlib import Path

from sqlalchemy import delete, select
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
        items = make_vlm(settings).parse_scope(request, prompt).items
    session.execute(delete(models.ScopeItem).where(models.ScopeItem.shot_id == shot.id))
    session.add_all(models.ScopeItem(shot_id=shot.id, **item.model_dump()) for item in items)
    session.flush()
    return len(items) + sync_reference_items(session, shot)


def sync_reference_items(session: Session, shot: models.Shot) -> int:
    """Make one task of every reference region that applies to the shot; return how many.

    A region of a sequence-level reference applies to every shot of the sequence. A task
    that already exists for a region is brought up to date with it (section 6b).
    """
    applies = (
        (models.Reference.level == "sequence") & (models.Reference.owner_id == shot.sequence_id)
    ) | ((models.Reference.level == "shot") & (models.Reference.owner_id == shot.id))
    query = (
        select(models.ReferenceRegion, models.Reference)
        .join(models.Reference, models.ReferenceRegion.reference_id == models.Reference.id)
        .where(applies)
        .order_by(models.ReferenceRegion.id)
    )
    existing = session.scalars(select(models.ScopeItem).where(models.ScopeItem.shot_id == shot.id))
    items = list(existing)
    by_region = {i.reference_region_id: i for i in items if i.reference_region_id is not None}
    priority = max((item.priority for item in items), default=0)
    count = 0
    for region, reference in session.execute(query):
        count += 1
        item = by_region.get(region.id)
        if item is None:
            priority += 1
            item = models.ScopeItem(
                shot_id=shot.id, priority=priority, reference_region_id=region.id
            )
            session.add(item)
        item.task_type = region.task_type
        item.target_phrase = region.target_phrase
        item.description = region.note or f"Same as the outlined {region.target_phrase}."
        item.source_level = ScopeLevel(reference.level.value)
    session.flush()
    return count
