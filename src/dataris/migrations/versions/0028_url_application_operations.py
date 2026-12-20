"""Allow authenticated URL acquisition operations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028_url_application_operations"
down_revision: str | None = "0027_acquisition_cancellation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    inspector = sa.inspect(op.get_bind())
    columns = {
        column["name"] for column in inspector.get_columns("application_operations", schema=schema)
    }
    if "source_id" not in columns:
        op.add_column(
            "application_operations",
            sa.Column("source_id", sa.Uuid(), nullable=True),
            schema=schema,
        )
    if "requested_url" not in columns:
        op.add_column(
            "application_operations", sa.Column("requested_url", sa.Text()), schema=schema
        )
    if "dataset_id" not in columns:
        op.add_column(
            "application_operations",
            sa.Column("dataset_id", sa.Uuid(), nullable=True),
            schema=schema,
        )
    foreign_keys = {
        item["name"] for item in inspector.get_foreign_keys("application_operations", schema=schema)
    }
    if "fk_application_operations_dataset" not in foreign_keys:
        op.create_foreign_key(
            "fk_application_operations_dataset",
            "application_operations",
            "datasets",
            ["dataset_id"],
            ["id"],
            source_schema=schema,
            referent_schema=schema,
            ondelete="RESTRICT",
        )
    if "fk_application_operations_source" not in foreign_keys:
        op.create_foreign_key(
            "fk_application_operations_source",
            "application_operations",
            "sources",
            ["source_id"],
            ["id"],
            source_schema=schema,
            referent_schema=schema,
            ondelete="RESTRICT",
        )
    op.drop_constraint(
        "ck_application_operations_kind", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url')",
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_application_operations_kind", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_kind", "application_operations", "kind = 'bronze'", schema=schema
    )
    op.drop_constraint(
        "fk_application_operations_source",
        "application_operations",
        schema=schema,
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_application_operations_dataset",
        "application_operations",
        schema=schema,
        type_="foreignkey",
    )
    op.drop_column("application_operations", "source_id", schema=schema)
    op.drop_column("application_operations", "dataset_id", schema=schema)
    op.drop_column("application_operations", "requested_url", schema=schema)
