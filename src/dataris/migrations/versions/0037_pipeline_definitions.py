"""Persist project scoped pipelines and immutable revisions."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0037_pipeline_definitions"
down_revision: str | None = "0036_managed_gold_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "pipelines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("current_revision", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('draft','active','archived')", name="ck_pipelines_status"),
        schema=schema,
    )
    op.create_index(
        "ix_pipelines_project", "pipelines", ["project_id", "archived_at"], schema=schema
    )
    op.create_table(
        "pipeline_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "pipeline_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.pipelines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("definition", postgresql.JSONB(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("pipeline_id", "revision", name="uq_pipeline_revision"),
        schema=schema,
    )
    op.create_index(
        "ix_pipeline_revisions_pipeline",
        "pipeline_revisions",
        ["pipeline_id", "revision"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index("ix_pipeline_revisions_pipeline", table_name="pipeline_revisions", schema=schema)
    op.drop_table("pipeline_revisions", schema=schema)
    op.drop_index("ix_pipelines_project", table_name="pipelines", schema=schema)
    op.drop_table("pipelines", schema=schema)
