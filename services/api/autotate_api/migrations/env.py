"""Alembic environment. The database URL comes from Settings (DATABASE_URL)."""

from alembic import context
from sqlalchemy import create_engine

from autotate_api.models import Base
from common.config import Settings


def run_migrations() -> None:
    """Apply migrations to the database named by DATABASE_URL."""
    engine = create_engine(Settings().database_url)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=Base.metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
