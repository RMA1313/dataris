"""Allow managed package and publication operations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042_managed_product_operations"
down_revision: str | None = "0041_data_products"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint("ck_application_operations_kind", "application_operations", schema=schema)
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api','crawl','silver','gold','package','publication')",
        schema=schema,
    )
    op.add_column(
        "application_operations",
        sa.Column(
            "product_version_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.data_product_versions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        schema=schema,
    )
    op.add_column(
        "application_operations",
        sa.Column(
            "delivery_destination_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.delivery_destinations.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint("ck_application_operations_kind", "application_operations", schema=schema)
    op.drop_column("application_operations", "delivery_destination_id", schema=schema)
    op.drop_column("application_operations", "product_version_id", schema=schema)
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api','crawl','silver','gold')",
        schema=schema,
    )
