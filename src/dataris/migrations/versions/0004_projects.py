"""Add project configuration and source/dataset associations."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_projects"
down_revision: str | None = "0003_dataset_versions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["id"], [f"{schema}.registry_identities.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        schema=schema,
    )
    for table, entity, scope in (
        ("project_sources", "source", "source"),
        ("project_datasets", "dataset", "dataset"),
    ):
        op.create_table(
            table,
            sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column(f"{entity}_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("scope", sa.String(32), server_default="project", nullable=False),
            sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column(
                "configuration",
                postgresql.JSONB(),
                server_default=sa.text("'{}'::jsonb"),
                nullable=False,
            ),
            sa.CheckConstraint(f"scope IN ('project', '{scope}')", name=f"ck_{table}_scope"),
            sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(
                [f"{entity}_id"], [f"{schema}.{entity}s.id"], ondelete="RESTRICT"
            ),
            sa.PrimaryKeyConstraint("project_id", f"{entity}_id"),
            schema=schema,
        )
        op.create_index(
            f"ix_{table}_{entity}_project", table, [f"{entity}_id", "project_id"], schema=schema
        )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    for table, entity in (("project_datasets", "dataset"), ("project_sources", "source")):
        op.drop_index(f"ix_{table}_{entity}_project", table_name=table, schema=schema)
        op.drop_table(table, schema=schema)
    op.drop_table("projects", schema=schema)
