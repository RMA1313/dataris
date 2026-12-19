"""Allow confirmed cancellations to terminalize processing executions."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026_processing_cancellation"
down_revision: str | None = "0025_durable_cancellation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_processing_executions_status",
        "processing_executions",
        schema=schema,
        type_="check",
    )
    op.create_check_constraint(
        "ck_processing_executions_status",
        "processing_executions",
        "status IN ('running', 'succeeded', 'failed', 'cancelled')",
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    cancelled = (
        op.get_bind()
        .execute(
            sa.text(f'SELECT 1 FROM "{schema}".processing_executions WHERE status=:status LIMIT 1'),  # noqa: S608 - schema is the configured Alembic target
            {"status": "cancelled"},
        )
        .first()
    )
    if cancelled is not None:
        raise RuntimeError("Cannot downgrade while cancelled processing executions exist")
    op.drop_constraint(
        "ck_processing_executions_status",
        "processing_executions",
        schema=schema,
        type_="check",
    )
    op.create_check_constraint(
        "ck_processing_executions_status",
        "processing_executions",
        "status IN ('running', 'succeeded', 'failed')",
        schema=schema,
    )
