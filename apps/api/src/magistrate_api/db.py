"""Engine, sessions and the URL helpers of the projection database (design D2)."""

import sqlite3
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Engine, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect, make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry
from sqlalchemy.types import TypeDecorator

__all__ = ["JsonColumn", "UtcDateTime", "make_engine", "mask_url", "new_session", "normalize_url"]

JsonColumn = JSON().with_variant(JSONB(), "postgresql")
"""JSON everywhere, JSONB on Postgres."""


class UtcDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC datetimes; SQLite drops the zone, so values read back are re-tagged."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            msg = "naive datetime: the projection only stores timezone-aware values"
            raise ValueError(msg)
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def normalize_url(url: str) -> str:
    """`postgresql://` and `postgres://` use the psycopg 3 driver (`postgresql+psycopg://`)."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def mask_url(url: str) -> str:
    """The URL with the password hidden: the only form that may reach any output."""
    try:
        return make_url(url).render_as_string(hide_password=True)
    except Exception:  # an unparseable URL may hold a secret: show nothing of it
        return "<invalid database url>"


def make_engine(url: str) -> Engine:
    engine = create_engine(normalize_url(url))
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def _foreign_keys(connection: sqlite3.Connection, _record: ConnectionPoolEntry) -> None:
            connection.execute("PRAGMA foreign_keys=ON")

    return engine


def new_session(engine: Engine) -> Session:
    return sessionmaker(engine, expire_on_commit=False)()
