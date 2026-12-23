"""Settings, scope text and scope items."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from autotate_api import models, scope_store
from autotate_api.deps import QueueDep, SessionDep, SettingsDep
from autotate_api.jobs import latest_job, queue_job, require_idle
from common import schemas as s
from common.departments import ROTO_PAINT, load_departments
from common.scope import effective_scope

router = APIRouter()


class DepartmentState(s.Department):
    enabled: bool


class DepartmentSelection(BaseModel):
    enabled: list[str]


class LevelScope(BaseModel):
    level: s.ScopeLevel
    owner_id: int
    text: str


class ShotScope(BaseModel):
    levels: list[LevelScope]
    fetched: str
    """Text read from an external scope source; empty when scope is only typed."""
    effective: str
    items: list[s.ScopeItem]
    job: s.Job | None
    note: str | None
    """Why there are no items after a parse."""


class ScopeText(BaseModel):
    text: str = Field(max_length=20000)


def _departments(session: Session, settings: SettingsDep) -> list[DepartmentState]:
    known = load_departments(settings.prompts_root)
    enabled = scope_store.enabled_departments(session, known)
    return [DepartmentState(**d.model_dump(), enabled=d.code in enabled) for d in known]


@router.get("/departments", response_model=list[DepartmentState])
def departments(session: SessionDep, settings: SettingsDep) -> list[DepartmentState]:
    """List the studio's departments and which are enabled."""
    return _departments(session, settings)


@router.put("/settings/departments", response_model=list[DepartmentState])
def select_departments(
    selection: DepartmentSelection, session: SessionDep, settings: SettingsDep
) -> list[DepartmentState]:
    """Save which departments are enabled."""
    known = {d.code for d in load_departments(settings.prompts_root)}
    unknown = sorted(set(selection.enabled) - known)
    if unknown:
        raise HTTPException(422, f"unknown departments: {', '.join(unknown)}")
    setting = session.get(models.AppSetting, scope_store.DEPARTMENTS_KEY)
    if setting is None:
        setting = models.AppSetting(key=scope_store.DEPARTMENTS_KEY, value=[])
        session.add(setting)
    setting.value = sorted(set(selection.enabled))
    session.commit()
    return _departments(session, settings)


def _shot(session: Session, shot_id: int) -> models.Shot:
    shot = session.get(models.Shot, shot_id)
    if shot is None:
        raise HTTPException(404, "no such shot")
    return shot


def _note(job: models.Job | None, effective: str, items: list[s.ScopeItem]) -> str | None:
    if items or job is None or job.state != s.JobState.SUCCEEDED:
        return None
    return "no roto and paint work found" if effective else "no scope found"


@router.get("/shots/{shot_id}/scope", response_model=ShotScope)
def shot_scope(shot_id: int, session: SessionDep) -> ShotScope:
    """Return a shot's scope text at each level, the merged text and its tasks."""
    shot = _shot(session, shot_id)
    owners = scope_store.owners(session, shot)
    typed, fetched, shot_text = scope_store.level_texts(session, shot)
    effective = effective_scope(typed | {s.ScopeLevel.SHOT: shot_text})
    query = select(models.ScopeItem).where(models.ScopeItem.shot_id == shot_id)
    ordered = query.order_by(models.ScopeItem.priority, models.ScopeItem.id)
    items = [s.ScopeItem.model_validate(row) for row in session.scalars(ordered)]
    job = latest_job(session, shot_id, "parse_scope", "pipeline")
    return ShotScope(
        levels=[LevelScope(level=k, owner_id=v, text=typed[k]) for k, v in owners.items()],
        fetched=fetched,
        effective=effective,
        items=items,
        job=s.Job.model_validate(job) if job else None,
        note=_note(job, effective, items),
    )


@router.put("/scope/{level}/{owner_id}", response_model=ScopeText)
def save_scope(
    level: s.ScopeLevel, owner_id: int, body: ScopeText, session: SessionDep
) -> ScopeText:
    """Save the typed scope of a show, sequence or shot. Empty text removes it."""
    owner_types: dict[s.ScopeLevel, type[models.Base]] = {
        s.ScopeLevel.SHOW: models.Show,
        s.ScopeLevel.SEQUENCE: models.Sequence,
        s.ScopeLevel.SHOT: models.Shot,
    }
    if session.get(owner_types[level], owner_id) is None:
        raise HTTPException(404, f"no such {level.value}")
    scope_store.save_doc(session, level, owner_id, s.ScopeSourceName.TYPED, body.text)
    session.commit()
    return body


@router.post("/shots/{shot_id}/scope/parse", response_model=s.Job)
def parse_scope(shot_id: int, session: SessionDep, settings: SettingsDep, queue: QueueDep) -> s.Job:
    """Queue scope parsing. It replaces the shot's tasks."""
    shot = _shot(session, shot_id)
    enabled = {d.code for d in _departments(session, settings) if d.enabled}
    if ROTO_PAINT not in enabled:
        raise HTTPException(409, "roto and paint is turned off in Settings")
    if shot.first_frame is None:
        raise HTTPException(409, "ingest the shot first")
    require_idle(session, shot_id)
    return s.Job.model_validate(queue_job(session, shot, "parse_scope", queue.parse_scope))


@router.post("/shots/{shot_id}/scope-items", response_model=s.ScopeItem)
def add_item(shot_id: int, body: s.ScopeItemFields, session: SessionDep) -> s.ScopeItem:
    """Add a task by hand."""
    _shot(session, shot_id)
    item = models.ScopeItem(shot_id=shot_id, source_level=s.ScopeLevel.SHOT, **body.model_dump())
    session.add(item)
    session.commit()
    return s.ScopeItem.model_validate(item)


def _item(session: Session, item_id: int) -> models.ScopeItem:
    item = session.get(models.ScopeItem, item_id)
    if item is None:
        raise HTTPException(404, "no such task")
    return item


@router.put("/scope-items/{item_id}", response_model=s.ScopeItem)
def update_item(item_id: int, body: s.ScopeItemFields, session: SessionDep) -> s.ScopeItem:
    """Change a task."""
    item = _item(session, item_id)
    for name, value in body.model_dump().items():
        setattr(item, name, value)
    session.commit()
    return s.ScopeItem.model_validate(item)


@router.delete("/scope-items/{item_id}", response_model=s.ScopeItem)
def delete_item(item_id: int, session: SessionDep) -> s.ScopeItem:
    """Delete a task and return what it was."""
    item = _item(session, item_id)
    removed = s.ScopeItem.model_validate(item)
    session.delete(item)
    session.commit()
    return removed
