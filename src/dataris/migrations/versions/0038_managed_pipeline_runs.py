"""Persist pipeline run and node execution identities."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0038_managed_pipeline_runs"
down_revision: str | None = "0037_pipeline_definitions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "pipeline_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "pipeline_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.pipelines.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("plan", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("submitted_by", sa.Uuid(), nullable=False),
        sa.Column("submission_key", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("id", "pipeline_id", name="uq_pipeline_run_scope"),
        sa.UniqueConstraint("pipeline_id", "submission_key", name="uq_pipeline_run_submission_key"),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled')",
            name="ck_pipeline_runs_status",
        ),
        schema=schema,
    )
    op.create_index(
        "ix_pipeline_runs_pipeline_created",
        "pipeline_runs",
        ["pipeline_id", "created_at"],
        schema=schema,
    )
    op.create_table(
        "pipeline_run_nodes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.pipeline_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("node_id", sa.String(128), nullable=False),
        sa.Column("node_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("operation_id", sa.Uuid()),
        sa.Column("output_asset_ids", postgresql.JSONB(), nullable=False),
        sa.Column("failure", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("run_id", "node_id", name="uq_pipeline_run_node"),
        sa.CheckConstraint(
            "status IN ('blocked','pending','queued','running','succeeded','failed','cancelled')",
            name="ck_pipeline_run_nodes_status",
        ),
        schema=schema,
    )
    op.create_index(
        "ix_pipeline_run_nodes_run_status",
        "pipeline_run_nodes",
        ["run_id", "status"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index(
        "ix_pipeline_run_nodes_run_status", table_name="pipeline_run_nodes", schema=schema
    )
    op.drop_table("pipeline_run_nodes", schema=schema)
    op.drop_index("ix_pipeline_runs_pipeline_created", table_name="pipeline_runs", schema=schema)
    op.drop_table("pipeline_runs", schema=schema)
