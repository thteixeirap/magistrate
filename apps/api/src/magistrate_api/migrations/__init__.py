"""Alembic migrations of the projection schema, configured by code (no `alembic.ini`)."""

from pathlib import Path

from alembic import command
from alembic.config import Config

from magistrate_api.db import normalize_url

__all__ = ["upgrade"]


def _config(url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent))
    config.attributes["url"] = normalize_url(url)
    return config


def upgrade(url: str, revision: str = "head") -> None:
    """Apply the migrations up to `revision` (the latest by default)."""
    command.upgrade(_config(url), revision)
