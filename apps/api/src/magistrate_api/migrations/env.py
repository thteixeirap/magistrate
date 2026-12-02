"""Alembic environment: the database URL comes from `Config.attributes`, never from a file."""

from alembic import context
from sqlalchemy import create_engine

from magistrate_api.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations_online() -> None:
    engine = create_engine(config.attributes["url"])
    with engine.begin() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations_online()
