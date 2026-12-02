"""Database fixtures: a temporary SQLite file, or `MAGISTRATE_TEST_DATABASE_URL` (design D2)."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text

from magistrate_api.db import make_engine
from magistrate_api.migrations import upgrade
from magistrate_api.models import Base

TEST_DATABASE_URL = "MAGISTRATE_TEST_DATABASE_URL"


def _clean(engine: Engine) -> None:
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))


@pytest.fixture
def bare_database_url(tmp_path: Path) -> Iterator[str]:
    """An empty database (no tables)."""
    url = os.environ.get(TEST_DATABASE_URL)
    if url is None:
        yield f"sqlite:///{tmp_path / 'projection.db'}"
        return
    engine = make_engine(url)
    _clean(engine)
    yield url
    _clean(engine)
    engine.dispose()


@pytest.fixture
def database_url(bare_database_url: str) -> str:
    """A database migrated to the latest schema."""
    upgrade(bare_database_url)
    return bare_database_url


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    engine = make_engine(database_url)
    yield engine
    engine.dispose()
