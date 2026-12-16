"""Add explicit project storage destination policies."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_project_storage_policies"
down_revision: str | None = "0014_workspaces_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "project_storage_policies",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("purpose", sa.String(32), nullable=False),
        sa.Column("storage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["storage_id"], [f"{schema}.storage_roots.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("project_id", "purpose", name="pk_project_storage_policies"),
        sa.CheckConstraint(
            "purpose IN ('preserved_data','derived_outputs','temporary_workspace','archive')",
            name="ck_project_storage_policy_purpose",
        ),
        schema=schema,
    )
    op.create_table(
        "project_storage_locations",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("storage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["storage_id"], [f"{schema}.storage_roots.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("project_id", "storage_id", name="pk_project_storage_locations"),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("project_storage_locations", schema=schema)
    op.drop_table("project_storage_policies", schema=schema)
