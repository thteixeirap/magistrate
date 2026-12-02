"""Initial schema: suites, dataset_versions, runs, case_results, comparisons.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

from magistrate_api.db import JsonColumn, UtcDateTime

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "suites",
        sa.Column("name", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("name", name="pk_suites"),
    )
    op.create_table(
        "dataset_versions",
        sa.Column("suite", sa.Text(), nullable=False),
        sa.Column("dataset_hash", sa.Text(), nullable=False),
        sa.Column("first_seen_at", UtcDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["suite"], ["suites.name"], name="fk_dataset_versions_suite_suites"
        ),
        sa.PrimaryKeyConstraint("suite", "dataset_hash", name="pk_dataset_versions"),
    )
    op.create_table(
        "runs",
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("suite", sa.Text(), nullable=False),
        sa.Column("created_at", UtcDateTime(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("git_commit", sa.Text(), nullable=True),
        sa.Column("git_branch", sa.Text(), nullable=True),
        sa.Column("git_pr", sa.Integer(), nullable=True),
        sa.Column("config_hash", sa.Text(), nullable=False),
        sa.Column("dataset_hash", sa.Text(), nullable=False),
        sa.Column("target_version", sa.Text(), nullable=True),
        sa.Column("contracts_version", sa.Text(), nullable=False),
        sa.Column("derived_from", sa.Text(), nullable=True),
        sa.Column("baseline_run_id", sa.Text(), nullable=True),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("duration_s", sa.Float(), nullable=False),
        sa.Column("error_rate", sa.Float(), nullable=False),
        sa.Column("case_count", sa.Integer(), nullable=False),
        sa.Column("metrics", JsonColumn, nullable=False),
        sa.Column("aggregates", JsonColumn, nullable=False),
        sa.Column("artifact_sha256", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["suite"], ["suites.name"], name="fk_runs_suite_suites"),
        sa.PrimaryKeyConstraint("run_id", name="pk_runs"),
    )
    op.create_index("ix_runs_suite_created_at_run_id", "runs", ["suite", "created_at", "run_id"])
    op.create_table(
        "case_results",
        sa.Column("run_id", sa.Text(), nullable=False),
        sa.Column("case_id", sa.Text(), nullable=False),
        sa.Column("repetition", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("scores", JsonColumn, nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=True),
        sa.Column("cached", sa.Boolean(), nullable=False),
        sa.Column("trace_system", sa.Text(), nullable=True),
        sa.Column("trace_id", sa.Text(), nullable=True),
        sa.Column("trace_url", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.run_id"], name="fk_case_results_run_id_runs", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("run_id", "case_id", "repetition", name="pk_case_results"),
    )
    op.create_table(
        "comparisons",
        sa.Column("base_run_id", sa.Text(), nullable=False),
        sa.Column("head_run_id", sa.Text(), nullable=False),
        sa.Column("stats_hash", sa.Text(), nullable=False),
        sa.Column("result", JsonColumn, nullable=False),
        sa.ForeignKeyConstraint(
            ["base_run_id"],
            ["runs.run_id"],
            name="fk_comparisons_base_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["head_run_id"],
            ["runs.run_id"],
            name="fk_comparisons_head_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("base_run_id", "head_run_id", "stats_hash", name="pk_comparisons"),
    )


def downgrade() -> None:
    op.drop_table("comparisons")
    op.drop_table("case_results")
    op.drop_index("ix_runs_suite_created_at_run_id", table_name="runs")
    op.drop_table("runs")
    op.drop_table("dataset_versions")
    op.drop_table("suites")
