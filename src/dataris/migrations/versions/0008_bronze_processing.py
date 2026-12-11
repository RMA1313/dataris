"""Persist Bronze processing executions and evidence references."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_bronze_processing"
down_revision: str | None = "0007_api_checkpoints"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "processing_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("configuration_identity", sa.String(64), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("stage_outcomes", postgresql.JSONB(), nullable=False),
        sa.Column(
            "evidence_refs",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')",
            name="ck_processing_executions_status",
        ),
        sa.CheckConstraint(
            "configuration_identity ~ '^[a-f0-9]{64}$'",
            name="ck_processing_executions_config_sha256",
        ),
        sa.CheckConstraint(
            "fingerprint ~ '^[a-f0-9]{64}$'", name="ck_processing_executions_fingerprint_sha256"
        ),
        sa.ForeignKeyConstraint(["id"], [f"{schema}.registry_identities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["asset_id"], [f"{schema}.assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )
    op.create_index(
        "ix_processing_executions_reuse",
        "processing_executions",
        ["asset_id", "fingerprint", "status", "completed_at"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index(
        "ix_processing_executions_reuse", table_name="processing_executions", schema=schema
    )
    op.drop_table("processing_executions", schema=schema)
