"""Shared fixtures."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from autotate_api import db, models
from common.config import get_settings


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """An empty SQLite database that the application code also uses."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.sqlite")
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    models.Base.metadata.create_all(db.get_engine())
    with db.new_session() as session:
        yield session
    db.get_engine().dispose()
    db.get_engine.cache_clear()
    get_settings.cache_clear()
