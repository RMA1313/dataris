"""Persist immutable Gold recipe configuration revisions."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0035_gold_recipe_revisions"
down_revision: str | None = "0034_managed_silver_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "gold_recipe_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("recipe_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("input_dependencies", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("recipe_id", "revision", name="uq_gold_recipe_revision"),
        schema=schema,
    )
    op.create_index(
        "ix_gold_recipe_revisions_recipe",
        "gold_recipe_revisions",
        ["recipe_id", "revision"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index(
        "ix_gold_recipe_revisions_recipe", table_name="gold_recipe_revisions", schema=schema
    )
    op.drop_table("gold_recipe_revisions", schema=schema)
