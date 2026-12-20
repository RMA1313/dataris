"""Persist schedule execution principal and dispatcher claim fencing."""

import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.sql.elements import quoted_name

revision: str = "0032_schedule_execution_principal"
down_revision: str | None = "0031_acquisition_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("DATARIS_DATABASE_SCHEMA is invalid")
    op.add_column(
        "acquisition_schedules",
        sa.Column("execution_principal_id", sa.Uuid(), nullable=True),
        schema=schema,
    )
    schedules = sa.table(
        "acquisition_schedules",
        sa.column("execution_principal_id", sa.Uuid()),
        sa.column("created_by", sa.Uuid()),
        schema=quoted_name(schema, True),
    )
    op.execute(
        sa.update(schedules).values({schedules.c.execution_principal_id: schedules.c.created_by})
    )
    op.alter_column(
        "acquisition_schedules", "execution_principal_id", nullable=False, schema=schema
    )
    op.add_column(
        "acquisition_schedule_runs",
        sa.Column("claim_token", sa.Uuid(), nullable=True),
        schema=schema,
    )
    op.add_column(
        "application_operations",
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("DATARIS_DATABASE_SCHEMA is invalid")
    op.drop_column("acquisition_schedule_runs", "claim_token", schema=schema)
    op.drop_column("application_operations", "request_fingerprint", schema=schema)
    op.drop_column("acquisition_schedules", "execution_principal_id", schema=schema)
