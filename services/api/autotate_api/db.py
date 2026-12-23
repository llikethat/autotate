"""Database engine and sessions, shared by the API and the worker."""

from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from common.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Return the process-wide engine for DATABASE_URL."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def new_session() -> Session:
    """Return a new database session. The caller closes it."""
    return sessionmaker(get_engine(), expire_on_commit=False)()
