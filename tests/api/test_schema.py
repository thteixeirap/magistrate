"""The Alembic migration and the models describe the same schema."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

from magistrate_api.db import mask_url, normalize_url
from magistrate_api.models import Base


def test_migration_matches_the_models(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        diff = compare_metadata(context, Base.metadata)

    assert diff == []


def test_tables_of_the_prd(engine: Engine) -> None:
    names = set(inspect(engine).get_table_names())

    assert {"suites", "dataset_versions", "runs", "case_results", "comparisons"} <= names


def test_mask_url_hides_the_password() -> None:
    assert "secret" not in mask_url("postgresql://user:secret@host/db")
    assert "secret" not in mask_url("postgresql://user:secret@host:notaport/db")
    assert mask_url("sqlite:///x.db") == "sqlite:///x.db"


def test_normalize_url_selects_psycopg() -> None:
    assert normalize_url("postgresql://u@h/d") == "postgresql+psycopg://u@h/d"
    assert normalize_url("postgres://u@h/d") == "postgresql+psycopg://u@h/d"
    assert normalize_url("sqlite:///x") == "sqlite:///x"
