"""Add authenticated API acquisition operations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0029_api_application_operations"
down_revision: str | None = "0028_url_application_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    inspector = sa.inspect(op.get_bind())
    columns = {
        item["name"] for item in inspector.get_columns("application_operations", schema=schema)
    }
    if "request_configuration" not in columns:
        op.add_column(
            "application_operations",
            sa.Column("request_configuration", postgresql.JSONB()),
            schema=schema,
        )
    op.drop_constraint(
        "ck_application_operations_kind", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api')",
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_application_operations_kind", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url')",
        schema=schema,
    )
    op.drop_column("application_operations", "request_configuration", schema=schema)
