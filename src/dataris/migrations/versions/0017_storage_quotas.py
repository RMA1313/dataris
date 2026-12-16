"""Add storage availability and project quota reservations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017_storage_quotas"
down_revision: str | None = "0016_rclone_storage_type"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.add_column(
        "storage_roots",
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        schema=schema,
    )
    op.create_table(
        "project_storage_quotas",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("quota_bytes", sa.BigInteger(), nullable=False),
        sa.Column("operation_limit_bytes", sa.BigInteger(), nullable=False),
        sa.Column("temporary_limit_bytes", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "quota_bytes >= 0 AND operation_limit_bytes >= 0 AND temporary_limit_bytes >= 0",
            name="ck_project_storage_quota_nonnegative",
        ),
        schema=schema,
    )
    projects = sa.table("projects", sa.column("id", postgresql.UUID(as_uuid=True)), schema=schema)
    quotas = sa.table(
        "project_storage_quotas",
        sa.column("project_id", postgresql.UUID(as_uuid=True)),
        sa.column("quota_bytes", sa.BigInteger()),
        sa.column("operation_limit_bytes", sa.BigInteger()),
        sa.column("temporary_limit_bytes", sa.BigInteger()),
        schema=schema,
    )
    op.get_bind().execute(
        sa.insert(quotas).from_select(
            ["project_id", "quota_bytes", "operation_limit_bytes", "temporary_limit_bytes"],
            sa.select(
                projects.c.id,
                sa.literal(9223372036854775807, type_=sa.BigInteger()),
                sa.literal(100000000, type_=sa.BigInteger()),
                sa.literal(100000000, type_=sa.BigInteger()),
            ),
        )
    )
    op.create_table(
        "project_storage_reservations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation_id", sa.String(128), nullable=False),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("reserved_bytes", sa.BigInteger(), nullable=False),
        sa.Column("actual_bytes", sa.BigInteger()),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True)),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["asset_id"], [f"{schema}.assets.id"], ondelete="SET NULL"),
        sa.UniqueConstraint(
            "project_id", "operation_id", name="uq_project_storage_reservation_operation"
        ),
        sa.CheckConstraint(
            "reserved_bytes >= 0 AND (actual_bytes IS NULL OR actual_bytes >= 0)",
            name="ck_project_storage_reservation_bytes",
        ),
        sa.CheckConstraint(
            "state IN ('active','committed','released')",
            name="ck_project_storage_reservation_state",
        ),
        sa.CheckConstraint(
            "(state = 'committed' AND actual_bytes IS NOT NULL AND asset_id IS NOT NULL) "
            "OR (state <> 'committed' AND actual_bytes IS NULL AND asset_id IS NULL)",
            name="ck_project_storage_reservation_commit_evidence",
        ),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("project_storage_reservations", schema=schema)
    op.drop_table("project_storage_quotas", schema=schema)
    op.drop_column("storage_roots", "enabled", schema=schema)
