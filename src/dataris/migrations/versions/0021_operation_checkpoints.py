"""Persist verified application operation checkpoints."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0021_operation_checkpoints"
down_revision: str | None = "0020_storage_purposes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "application_operation_checkpoints",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("operation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attempt", sa.BigInteger(), nullable=False),
        sa.Column("execution_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage", sa.String(64), nullable=False),
        sa.Column("input_asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("input_sha256", sa.String(64), nullable=False),
        sa.Column("configuration_identity", sa.String(64), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("committed_progress", postgresql.JSONB(), nullable=False),
        sa.Column("verified_outputs", postgresql.JSONB(), nullable=False),
        sa.Column("resume_eligible", sa.Boolean(), nullable=False),
        sa.Column("diagnostics", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "checkpointed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["operation_id"], [f"{schema}.application_operations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"], [f"{schema}.processing_executions.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["input_asset_id"], [f"{schema}.assets.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint(
            "operation_id", "attempt", "stage", name="uq_operation_checkpoint_attempt_stage"
        ),
        sa.CheckConstraint("attempt > 0", name="ck_operation_checkpoint_attempt"),
        sa.CheckConstraint(
            "input_sha256 ~ '^[a-f0-9]{64}$'", name="ck_operation_checkpoint_input_sha256"
        ),
        sa.CheckConstraint(
            "configuration_identity ~ '^[a-f0-9]{64}$'",
            name="ck_operation_checkpoint_config_sha256",
        ),
        sa.CheckConstraint(
            "fingerprint ~ '^[a-f0-9]{64}$'", name="ck_operation_checkpoint_fingerprint_sha256"
        ),
        schema=schema,
    )
    op.create_index(
        "ix_operation_checkpoints_operation",
        "application_operation_checkpoints",
        ["operation_id", "attempt", "checkpointed_at"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index(
        "ix_operation_checkpoints_operation",
        table_name="application_operation_checkpoints",
        schema=schema,
    )
    op.drop_table("application_operation_checkpoints", schema=schema)
