"""Persist API extraction checkpoints."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_api_checkpoints"
down_revision: str | None = "0006_direct_acquisition"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "api_checkpoints",
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope_key", sa.String(512), nullable=False),
        sa.Column("cursor", sa.String(2048)),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["source_id"], [f"{schema}.sources.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], [f"{schema}.datasets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("source_id", "dataset_id", "scope_key"),
        schema=schema,
    )
    op.alter_column(
        "acquisitions",
        "distribution_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
        schema=schema,
    )


def downgrade() -> None:
    op.alter_column(
        "acquisitions",
        "distribution_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
        schema=os.environ.get("DATARIS_DATABASE_SCHEMA", "public"),
    )
    op.drop_table("api_checkpoints", schema=os.environ.get("DATARIS_DATABASE_SCHEMA", "public"))
