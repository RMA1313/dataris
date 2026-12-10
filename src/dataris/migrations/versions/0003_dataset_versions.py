"""Add publisher releases, observed snapshots, and dataset distributions."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_dataset_versions"
down_revision: str | None = "0002_core_registry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create immutable release/snapshot records and distribution references."""
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_unique_constraint(
        "uq_source_datasets_pair",
        "source_datasets",
        ["source_id", "dataset_id"],
        schema=schema,
    )
    op.create_table(
        "dataset_releases",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.String(length=512)),
        sa.Column("version_known", sa.Boolean(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column(
            "metadata", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("supersedes_id", postgresql.UUID(as_uuid=True)),
        sa.CheckConstraint(
            "(version_known AND version IS NOT NULL) OR (NOT version_known AND version IS NULL)",
            name="ck_dataset_releases_version_state",
        ),
        sa.ForeignKeyConstraint(["id"], [f"{schema}.registry_identities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], [f"{schema}.datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "supersedes_id"],
            [f"{schema}.dataset_releases.dataset_id", f"{schema}.dataset_releases.id"],
            name="fk_dataset_releases_supersedes_same_dataset",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_id", "id", name="uq_dataset_releases_dataset_id"),
        sa.UniqueConstraint("dataset_id", "version", name="uq_dataset_releases_dataset_version"),
        schema=schema,
    )
    op.create_table(
        "dataset_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("release_id", postgresql.UUID(as_uuid=True)),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "metadata", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["id"], [f"{schema}.registry_identities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], [f"{schema}.datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "release_id"],
            [f"{schema}.dataset_releases.dataset_id", f"{schema}.dataset_releases.id"],
            name="fk_dataset_snapshots_release_same_dataset",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_id", "id", name="uq_dataset_snapshots_dataset_id"),
        schema=schema,
    )
    op.create_table(
        "distributions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("release_id", postgresql.UUID(as_uuid=True)),
        sa.Column("source_id", postgresql.UUID(as_uuid=True)),
        sa.Column("access_url", sa.String(length=2048), nullable=False),
        sa.Column("media_type", sa.String(length=255)),
        sa.Column("format", sa.String(length=255)),
        sa.Column(
            "metadata", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["id"], [f"{schema}.registry_identities.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], [f"{schema}.datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_id"], [f"{schema}.sources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "release_id"],
            [f"{schema}.dataset_releases.dataset_id", f"{schema}.dataset_releases.id"],
            name="fk_distributions_release_same_dataset",
        ),
        sa.ForeignKeyConstraint(
            ["source_id", "dataset_id"],
            [f"{schema}.source_datasets.source_id", f"{schema}.source_datasets.dataset_id"],
            name="fk_distributions_source_dataset",
        ),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )


def downgrade() -> None:
    """Remove the new structures when explicitly requested."""
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("distributions", schema=schema)
    op.drop_table("dataset_snapshots", schema=schema)
    op.drop_table("dataset_releases", schema=schema)
    op.drop_constraint("uq_source_datasets_pair", "source_datasets", schema=schema, type_="unique")
