"""Create the original publisher, source, collector, and dataset registry."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_core_registry"
down_revision: str | None = "0001_empty_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create only the structures defined by this historical revision."""
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "registry_identities",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_registry_identities"),
        schema=schema,
    )
    op.create_table(
        "publishers",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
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
        sa.ForeignKeyConstraint(
            ["id"],
            [f"{schema}.registry_identities.id"],
            name="fk_publishers_id_registry_identities",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_publishers"),
        schema=schema,
    )
    op.create_table(
        "collectors",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("version", sa.String(length=255), nullable=False),
        sa.Column("descriptor", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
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
        sa.ForeignKeyConstraint(
            ["id"],
            [f"{schema}.registry_identities.id"],
            name="fk_collectors_id_registry_identities",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_collectors"),
        sa.UniqueConstraint("name", "version", name="uq_collectors_name_version"),
        schema=schema,
    )
    op.create_table(
        "datasets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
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
        sa.ForeignKeyConstraint(
            ["id"],
            [f"{schema}.registry_identities.id"],
            name="fk_datasets_id_registry_identities",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_datasets"),
        schema=schema,
    )
    op.create_table(
        "sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("publisher_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("configuration", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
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
        sa.ForeignKeyConstraint(
            ["id"],
            [f"{schema}.registry_identities.id"],
            name="fk_sources_id_registry_identities",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["publisher_id"],
            [f"{schema}.publishers.id"],
            name="fk_sources_publisher_id_publishers",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sources"),
        schema=schema,
    )
    op.create_table(
        "external_identifiers",
        sa.Column("scheme", sa.String(length=255), nullable=False),
        sa.Column("value", sa.String(length=2048), nullable=False),
        sa.Column("entity_kind", sa.String(length=32), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("scheme", "value", name="pk_external_identifiers"),
        sa.UniqueConstraint(
            "entity_kind", "entity_id", "scheme", "value", name="uq_external_identifiers_entity"
        ),
        schema=schema,
    )
    op.create_index(
        "ix_external_identifiers_entity",
        "external_identifiers",
        ["entity_kind", "entity_id"],
        unique=False,
        schema=schema,
    )
    op.create_table(
        "source_collectors",
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("collector_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["collector_id"],
            [f"{schema}.collectors.id"],
            name="fk_source_collectors_collector_id_collectors",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            [f"{schema}.sources.id"],
            name="fk_source_collectors_source_id_sources",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("source_id", "collector_id", name="pk_source_collectors"),
        schema=schema,
    )
    op.create_table(
        "source_datasets",
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            [f"{schema}.datasets.id"],
            name="fk_source_datasets_dataset_id_datasets",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            [f"{schema}.sources.id"],
            name="fk_source_datasets_source_id_sources",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("source_id", "dataset_id", name="pk_source_datasets"),
        schema=schema,
    )


def downgrade() -> None:
    """Remove only the structures owned by this revision."""
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("source_datasets", schema=schema)
    op.drop_table("source_collectors", schema=schema)
    op.drop_index(
        "ix_external_identifiers_entity", table_name="external_identifiers", schema=schema
    )
    op.drop_table("external_identifiers", schema=schema)
    op.drop_table("sources", schema=schema)
    op.drop_table("datasets", schema=schema)
    op.drop_table("collectors", schema=schema)
    op.drop_table("publishers", schema=schema)
    op.drop_table("registry_identities", schema=schema)
