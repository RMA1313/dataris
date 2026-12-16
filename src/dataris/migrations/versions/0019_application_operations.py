"""Persist application submitted engineering operations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019_application_operations"
down_revision: str | None = "0018_storage_transfers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "application_operations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submitted_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("input_asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("output_storage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("airflow_run_id", sa.String(250), nullable=False, unique=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("attempt", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("execution_id", postgresql.UUID(as_uuid=True)),
        sa.Column("output_asset_ids", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("failure", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["input_asset_id"], [f"{schema}.assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["output_storage_id"], [f"{schema}.storage_roots.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["execution_id"], [f"{schema}.processing_executions.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("kind = 'bronze'", name="ck_application_operations_kind"),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed')",
            name="ck_application_operations_status",
        ),
        sa.CheckConstraint("attempt >= 0", name="ck_application_operations_attempt"),
        schema=schema,
    )
    op.create_index(
        "ix_application_operations_project_created",
        "application_operations",
        ["project_id", "created_at"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index(
        "ix_application_operations_project_created",
        table_name="application_operations",
        schema=schema,
    )
    op.drop_table("application_operations", schema=schema)
