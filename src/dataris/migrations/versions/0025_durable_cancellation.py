"""Persist cancellation intent and dispatch handoff state."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_durable_cancellation"
down_revision: str | None = "0024_execution_process_owners"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.add_column(
        "application_operations",
        sa.Column("cancellation_requested_at", sa.DateTime(timezone=True)),
        schema=schema,
    )
    op.add_column(
        "application_operations", sa.Column("cancellation_requested_by", sa.Uuid()), schema=schema
    )
    op.add_column(
        "application_operations",
        sa.Column("dispatch_handed_off_at", sa.DateTime(timezone=True)),
        schema=schema,
    )
    op.create_check_constraint(
        "ck_application_operations_cancellation_actor",
        "application_operations",
        "(cancellation_requested_at IS NULL) = (cancellation_requested_by IS NULL)",
        schema=schema,
    )
    op.drop_constraint(
        "ck_application_operations_status", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_status",
        "application_operations",
        "status IN ('queued','running','succeeded','failed','cancelled')",
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_application_operations_status", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_status",
        "application_operations",
        "status IN ('queued','running','succeeded','failed')",
        schema=schema,
    )
    op.drop_constraint(
        "ck_application_operations_cancellation_actor",
        "application_operations",
        schema=schema,
        type_="check",
    )
    for column in (
        "dispatch_handed_off_at",
        "cancellation_requested_by",
        "cancellation_requested_at",
    ):
        op.drop_column("application_operations", column, schema=schema)
