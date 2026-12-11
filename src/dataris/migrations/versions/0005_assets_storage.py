"""Add logical assets, storage roots, locations, and distribution links."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_assets_storage"
down_revision: str | None = "0004_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    identity = f"{schema}.registry_identities.id"
    op.create_unique_constraint(
        "uq_distributions_dataset_id", "distributions", ["dataset_id", "id"], schema=schema
    )
    op.create_table(
        "storage_roots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("storage_type", sa.String(32), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "storage_type IN ('local_filesystem', 'network_filesystem', 'object_storage')",
            name="ck_storage_roots_type",
        ),
        sa.ForeignKeyConstraint(["id"], [identity], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )
    op.create_table(
        "assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True)),
        sa.Column("release_id", postgresql.UUID(as_uuid=True)),
        sa.Column("snapshot_id", postgresql.UUID(as_uuid=True)),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("original_filename", sa.String()),
        sa.Column("media_type", sa.String(255)),
        sa.Column("byte_size", sa.BigInteger(), nullable=False),
        sa.Column("integrity", postgresql.JSONB(), nullable=False),
        sa.Column("provenance_refs", postgresql.JSONB(), nullable=False),
        sa.Column("relationships", postgresql.JSONB(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column(
            "metadata", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("byte_size >= 0", name="ck_assets_byte_size"),
        sa.CheckConstraint(
            "role IN ('original', 'extracted', 'derived', 'supporting_evidence')",
            name="ck_assets_role",
        ),
        sa.CheckConstraint(
            "state IN ('staging', 'finalized', 'incomplete')", name="ck_assets_state"
        ),
        sa.CheckConstraint(
            "(release_id IS NULL OR dataset_id IS NOT NULL) AND "
            "(snapshot_id IS NULL OR dataset_id IS NOT NULL)",
            name="ck_assets_version_requires_dataset",
        ),
        sa.ForeignKeyConstraint(["id"], [identity], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], [f"{schema}.datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "release_id"],
            [f"{schema}.dataset_releases.dataset_id", f"{schema}.dataset_releases.id"],
            name="fk_assets_release_same_dataset",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "snapshot_id"],
            [f"{schema}.dataset_snapshots.dataset_id", f"{schema}.dataset_snapshots.id"],
            name="fk_assets_snapshot_same_dataset",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_id", "id", name="uq_assets_dataset_id"),
        schema=schema,
    )
    op.create_table(
        "asset_distributions",
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("distribution_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_id", "asset_id"],
            [f"{schema}.assets.dataset_id", f"{schema}.assets.id"],
            name="fk_asset_distributions_asset_same_dataset",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "distribution_id"],
            [f"{schema}.distributions.dataset_id", f"{schema}.distributions.id"],
            name="fk_asset_distributions_distribution_same_dataset",
        ),
        sa.PrimaryKeyConstraint("asset_id", "distribution_id"),
        schema=schema,
    )
    op.create_table(
        "asset_locations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("storage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("relative_path", sa.String(4096), nullable=False),
        sa.Column("availability", sa.String(32), nullable=False),
        sa.Column("integrity_status", sa.String(32), nullable=False),
        sa.Column("verification", postgresql.JSONB()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "availability IN ('available', 'missing', 'inaccessible', 'deleted')",
            name="ck_asset_locations_availability",
        ),
        sa.CheckConstraint(
            "integrity_status IN ('unverified', 'verified', 'corrupted')",
            name="ck_asset_locations_integrity",
        ),
        sa.ForeignKeyConstraint(["id"], [identity], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["asset_id"], [f"{schema}.assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["storage_id"], [f"{schema}.storage_roots.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_id", "relative_path", name="uq_asset_locations_root_path"),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("asset_locations", schema=schema)
    op.drop_table("asset_distributions", schema=schema)
    op.drop_table("assets", schema=schema)
    op.drop_table("storage_roots", schema=schema)
    op.drop_constraint(
        "uq_distributions_dataset_id", "distributions", schema=schema, type_="unique"
    )
