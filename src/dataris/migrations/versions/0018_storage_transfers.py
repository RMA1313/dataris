"""Persist scoped replication and relocation operations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018_storage_transfers"
down_revision: str | None = "0017_storage_quotas"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.add_column(
        "project_storage_reservations",
        sa.Column("owner_pid", sa.BigInteger(), nullable=True),
        schema=schema,
    )
    op.add_column(
        "project_storage_reservations",
        sa.Column("owner_host", sa.String(255), nullable=True),
        schema=schema,
    )
    op.create_table(
        "storage_transfers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_location_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("destination_storage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("destination_path", sa.String(4096), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("owner_pid", sa.BigInteger()),
        sa.Column("owner_host", sa.String(255)),
        sa.Column("integrity", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("recovery", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("destination_location_id", postgresql.UUID(as_uuid=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["asset_id"], [f"{schema}.assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["source_location_id"], [f"{schema}.asset_locations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["destination_storage_id"], [f"{schema}.storage_roots.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["destination_location_id"], [f"{schema}.asset_locations.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("kind IN ('replicate','relocate')", name="ck_storage_transfer_kind"),
        sa.CheckConstraint(
            "status IN ('pending','running','failed','verified','completed')",
            name="ck_storage_transfer_status",
        ),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("storage_transfers", schema=schema)
    op.drop_column("project_storage_reservations", "owner_host", schema=schema)
    op.drop_column("project_storage_reservations", "owner_pid", schema=schema)
