"""FastAPI dependencies."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from autotate_api import db
from autotate_api.queue import JobQueue, get_queue
from common.config import Settings, get_settings
from common.paths import UnsafePathError, resolve_under
from common.schemas import PlateRoot
from common.segmentation import RefineRequest, RefineResponse
from common.segmenter_http import post_json


def get_session() -> Iterator[Session]:
    """Yield a database session for one request."""
    with db.new_session() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
Refiner = Callable[[RefineRequest], RefineResponse]
REFINE_TIMEOUT_SECONDS = 120


def get_refiner(settings: SettingsDep) -> Refiner:
    """Return the call that asks the segmenter to add to or remove from a selection."""
    return lambda request: post_json(
        settings.segmenter_base_url,
        "/v1/segment/refine",
        request,
        RefineResponse,
        REFINE_TIMEOUT_SECONDS,
    )


RefinerDep = Annotated[Refiner, Depends(get_refiner)]


def root_path(settings: Settings, root: PlateRoot) -> Path:
    """Take a root name; return its folder."""
    return settings.plates_root if root == PlateRoot.PLATES else settings.uploads_root


def safe_path(root: Path, relative: str) -> Path:
    """Take a root and a client-supplied path; return the joined path or answer 400."""
    try:
        return resolve_under(root, relative)
    except UnsafePathError as error:
        raise HTTPException(400, str(error)) from error
