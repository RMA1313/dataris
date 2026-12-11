"""Add direct file acquisition attempt records."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_direct_acquisition"
down_revision: str | None = "0005_assets_storage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    identity = f"{schema}.registry_identities.id"
    op.create_table(
        "acquisitions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("distribution_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("storage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True)),
        sa.Column("requested_url", sa.String(2048), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("failure_category", sa.String(32)),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("byte_size", sa.BigInteger()),
        sa.Column("sha256", sa.String(64)),
        sa.Column(
            "response_metadata",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'failed')", name="ck_acquisitions_status"
        ),
        sa.CheckConstraint("byte_size IS NULL OR byte_size >= 0", name="ck_acquisitions_byte_size"),
        sa.CheckConstraint(
            "sha256 IS NULL OR sha256 ~ '^[a-f0-9]{64}$'", name="ck_acquisitions_sha256"
        ),
        sa.ForeignKeyConstraint(["id"], [identity], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_id"], [f"{schema}.sources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], [f"{schema}.datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "distribution_id"],
            [f"{schema}.distributions.dataset_id", f"{schema}.distributions.id"],
            name="fk_acquisitions_distribution_same_dataset",
        ),
        sa.ForeignKeyConstraint(
            ["storage_id"], [f"{schema}.storage_roots.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["asset_id"], [f"{schema}.assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("acquisitions", schema=schema)
