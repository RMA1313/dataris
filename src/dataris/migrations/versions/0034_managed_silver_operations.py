"""Persist managed Silver operation identity and input binding."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034_managed_silver_operations"
down_revision: str | None = "0033_transformation_recipes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _schema() -> str:
    return os.environ.get("DATARIS_DATABASE_SCHEMA", "public")


def upgrade() -> None:
    schema = _schema()
    op.drop_constraint("ck_application_operations_kind", "application_operations", schema=schema)
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api','crawl','silver')",
        schema=schema,
    )
    op.add_column(
        "application_operations",
        sa.Column("recipe_id", postgresql.UUID(as_uuid=True)),
        schema=schema,
    )
    op.add_column(
        "application_operations",
        sa.Column("reference_asset_ids", postgresql.JSONB(), nullable=False, server_default="[]"),
        schema=schema,
    )
    op.add_column(
        "application_operations", sa.Column("recipe_revision", sa.Integer()), schema=schema
    )
    op.add_column(
        "application_operations",
        sa.Column("configuration_fingerprint", sa.String(64)),
        schema=schema,
    )
    op.create_check_constraint(
        "ck_application_operations_silver_binding",
        "application_operations",
        "kind <> 'silver' OR (recipe_id IS NOT NULL AND recipe_revision IS NOT NULL "
        "AND configuration_fingerprint IS NOT NULL AND input_asset_id IS NOT NULL "
        "AND output_storage_id IS NOT NULL)",
        schema=schema,
    )
    op.create_index(
        "ix_application_operations_recipe",
        "application_operations",
        ["recipe_id", "recipe_revision"],
        schema=schema,
    )


def downgrade() -> None:
    schema = _schema()
    op.drop_index(
        "ix_application_operations_recipe", table_name="application_operations", schema=schema
    )
    op.drop_constraint(
        "ck_application_operations_silver_binding", "application_operations", schema=schema
    )
    op.drop_column("application_operations", "reference_asset_ids", schema=schema)
    op.drop_column("application_operations", "configuration_fingerprint", schema=schema)
    op.drop_column("application_operations", "recipe_revision", schema=schema)
    op.drop_column("application_operations", "recipe_id", schema=schema)
    op.drop_constraint("ck_application_operations_kind", "application_operations", schema=schema)
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api','crawl')",
        schema=schema,
    )
