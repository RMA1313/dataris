"""Persist process identity for durable execution ownership observations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_execution_process_owners"
down_revision: str | None = "0023_upload_asset_fk"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    for table in ("acquisitions", "application_operations"):
        op.add_column(table, sa.Column("owner_host", sa.String(255)), schema=schema)
        op.add_column(table, sa.Column("owner_boot_id", sa.String(128)), schema=schema)
        op.add_column(table, sa.Column("owner_pid", sa.BigInteger()), schema=schema)
        op.add_column(table, sa.Column("owner_started_at", sa.Float()), schema=schema)
    op.add_column(
        "processing_executions", sa.Column("application_operation_id", sa.Uuid()), schema=schema
    )
    op.add_column(
        "processing_executions", sa.Column("application_attempt", sa.BigInteger()), schema=schema
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    for table in ("application_operations", "acquisitions"):
        for column in ("owner_started_at", "owner_pid", "owner_boot_id", "owner_host"):
            op.drop_column(table, column, schema=schema)
    for column in ("application_attempt", "application_operation_id"):
        op.drop_column("processing_executions", column, schema=schema)
