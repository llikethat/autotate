from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from autotate_api.models import Base
from common import schemas

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"


def test_migration_matches_models_and_reverses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = f"sqlite:///{tmp_path}/db.sqlite"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ALEMBIC_INI))
    command.upgrade(config, "head")
    engine = create_engine(url)
    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    command.downgrade(config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()


TABLE_NAMES = {
    "ScopeDoc": "scope_doc",
    "ScopeItem": "scope_item",
    "AppSetting": "app_setting",
    "ReferenceRegion": "reference_region",
}


@pytest.mark.parametrize(
    "name",
    [
        "Show",
        "Sequence",
        "ScopeDoc",
        "Shot",
        "ScopeItem",
        "Track",
        "Annotation",
        "Flag",
        "Job",
        "AppSetting",
        "Reference",
        "ReferenceRegion",
    ],
)
def test_table_columns_match_schema_fields(name: str) -> None:
    table = Base.metadata.tables[TABLE_NAMES.get(name, name.lower())]
    assert set(table.columns.keys()) == set(getattr(schemas, name).model_fields)
