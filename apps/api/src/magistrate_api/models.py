"""The projection tables (PRD §8, design D3): natural keys, nothing about the ingestion."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from magistrate_api.db import JsonColumn, UtcDateTime

__all__ = [
    "Base",
    "CaseResultRow",
    "ComparisonRow",
    "DatasetVersionRow",
    "RunRow",
    "SuiteRow",
]

_NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=_NAMING)


class SuiteRow(Base):
    __tablename__ = "suites"

    name: Mapped[str] = mapped_column(Text, primary_key=True)


class DatasetVersionRow(Base):
    __tablename__ = "dataset_versions"

    suite: Mapped[str] = mapped_column(ForeignKey("suites.name"), primary_key=True)
    dataset_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    first_seen_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)


class RunRow(Base):
    __tablename__ = "runs"
    __table_args__ = (Index("ix_runs_suite_created_at_run_id", "suite", "created_at", "run_id"),)

    run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    suite: Mapped[str] = mapped_column(ForeignKey("suites.name"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    git_commit: Mapped[str | None] = mapped_column(Text)
    git_branch: Mapped[str | None] = mapped_column(Text)
    git_pr: Mapped[int | None] = mapped_column(Integer)
    config_hash: Mapped[str] = mapped_column(Text, nullable=False)
    dataset_hash: Mapped[str] = mapped_column(Text, nullable=False)
    target_version: Mapped[str | None] = mapped_column(Text)
    contracts_version: Mapped[str] = mapped_column(Text, nullable=False)
    derived_from: Mapped[str | None] = mapped_column(Text)
    baseline_run_id: Mapped[str | None] = mapped_column(Text)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False)
    duration_s: Mapped[float] = mapped_column(Float, nullable=False)
    error_rate: Mapped[float] = mapped_column(Float, nullable=False)
    case_count: Mapped[int] = mapped_column(Integer, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JsonColumn, nullable=False)
    aggregates: Mapped[dict[str, Any]] = mapped_column(JsonColumn, nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(Text, nullable=False)


class CaseResultRow(Base):
    __tablename__ = "case_results"

    run_id: Mapped[str] = mapped_column(
        ForeignKey("runs.run_id", ondelete="CASCADE"), primary_key=True
    )
    case_id: Mapped[str] = mapped_column(Text, primary_key=True)
    repetition: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    scores: Mapped[dict[str, Any]] = mapped_column(JsonColumn, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    cached: Mapped[bool] = mapped_column(Boolean, nullable=False)
    trace_system: Mapped[str | None] = mapped_column(Text)
    trace_id: Mapped[str | None] = mapped_column(Text)
    trace_url: Mapped[str | None] = mapped_column(Text)


class ComparisonRow(Base):
    __tablename__ = "comparisons"
    __table_args__ = (
        ForeignKeyConstraint(["base_run_id"], ["runs.run_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["head_run_id"], ["runs.run_id"], ondelete="CASCADE"),
    )

    base_run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    head_run_id: Mapped[str] = mapped_column(Text, primary_key=True)
    stats_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    result: Mapped[dict[str, Any]] = mapped_column(JsonColumn, nullable=False)
