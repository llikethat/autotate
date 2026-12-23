"""Reading and writing scope text in the database, shared by the API and the worker."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from autotate_api import models
from common.departments import ROTO_PAINT
from common.schemas import Department, ScopeLevel, ScopeSourceName

DEPARTMENTS_KEY = "enabled_departments"


def enabled_departments(session: Session, known: list[Department]) -> list[str]:
    """Take the session and the defined departments; return the enabled codes."""
    setting = session.get(models.AppSetting, DEPARTMENTS_KEY)
    if setting is None:
        return [d.code for d in known if d.annotates]
    return [d.code for d in known if d.code in setting.value]


def owners(session: Session, shot: models.Shot) -> dict[ScopeLevel, int]:
    """Take a shot; return the id that owns its scope text at each level."""
    sequence = session.get_one(models.Sequence, shot.sequence_id)
    return {
        ScopeLevel.SHOW: sequence.show_id,
        ScopeLevel.SEQUENCE: sequence.id,
        ScopeLevel.SHOT: shot.id,
    }


def find_doc(
    session: Session, level: ScopeLevel, owner_id: int, source: ScopeSourceName
) -> models.ScopeDoc | None:
    """Return the roto and paint (or all-department) scope of one owner from one source."""
    query = select(models.ScopeDoc).where(
        models.ScopeDoc.level == level,
        models.ScopeDoc.owner_id == owner_id,
        models.ScopeDoc.source == source,
        or_(models.ScopeDoc.department.is_(None), models.ScopeDoc.department == ROTO_PAINT),
    )
    return session.scalars(query).first()


def save_doc(
    session: Session, level: ScopeLevel, owner_id: int, source: ScopeSourceName, text: str
) -> None:
    """Create, replace or (for empty text) delete the scope of one owner from one source."""
    doc = find_doc(session, level, owner_id, source)
    if not text.strip():
        if doc:
            session.delete(doc)
    elif doc:
        doc.raw_text = text
    else:
        session.add(models.ScopeDoc(level=level, owner_id=owner_id, source=source, raw_text=text))


def level_texts(session: Session, shot: models.Shot) -> tuple[dict[ScopeLevel, str], str, str]:
    """Take a shot; return (typed text per level, fetched shot text, shot text to parse).

    Returns the typed text so it can be edited, and the fetched text so it can be shown.
    """
    typed: dict[ScopeLevel, str] = {}
    for level, owner_id in owners(session, shot).items():
        doc = find_doc(session, level, owner_id, ScopeSourceName.TYPED)
        typed[level] = doc.raw_text if doc else ""
    other = find_doc(session, ScopeLevel.SHOT, shot.id, ScopeSourceName.MOCK)
    fetched = other.raw_text if other else ""
    shot_text = "\n".join(t for t in (fetched, typed[ScopeLevel.SHOT]) if t)
    return typed, fetched, shot_text
