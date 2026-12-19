"""Persist independent acquisition cancellation intent."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_acquisition_cancellation"
down_revision: str | None = "0026_processing_cancellation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.add_column(
        "acquisitions",
        sa.Column("cancellation_requested_at", sa.DateTime(timezone=True)),
        schema=schema,
    )
    op.add_column("acquisitions", sa.Column("cancellation_requested_by", sa.Uuid()), schema=schema)
    op.create_check_constraint(
        "ck_acquisitions_cancellation_actor",
        "acquisitions",
        "(cancellation_requested_at IS NULL) = (cancellation_requested_by IS NULL)",
        schema=schema,
    )
    op.drop_constraint("ck_acquisitions_status", "acquisitions", schema=schema, type_="check")
    op.create_check_constraint(
        "ck_acquisitions_status",
        "acquisitions",
        "status IN ('running','succeeded','failed','cancelled')",
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint("ck_acquisitions_status", "acquisitions", schema=schema, type_="check")
    op.create_check_constraint(
        "ck_acquisitions_status",
        "acquisitions",
        "status IN ('running','succeeded','failed')",
        schema=schema,
    )
    op.drop_constraint(
        "ck_acquisitions_cancellation_actor", "acquisitions", schema=schema, type_="check"
    )
    op.drop_column("acquisitions", "cancellation_requested_by", schema=schema)
    op.drop_column("acquisitions", "cancellation_requested_at", schema=schema)
