"""Persist project web crawl configurations, runs, and discovered candidates."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0030_web_crawl_discovery"
down_revision: str | None = "0029_api_application_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.alter_column(
        "application_operations",
        "input_asset_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
        schema=schema,
    )
    op.alter_column(
        "application_operations",
        "output_storage_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
        schema=schema,
    )
    op.drop_constraint(
        "ck_application_operations_kind", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api','crawl')",
        schema=schema,
    )
    op.create_table(
        "web_crawl_configurations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_id"], [f"{schema}.sources.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("project_id", "name", name="uq_web_crawl_configurations_project_name"),
        schema=schema,
    )
    op.create_table(
        "web_crawl_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("configuration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operation_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("progress", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("failure", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["configuration_id"], [f"{schema}.web_crawl_configurations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["operation_id"], [f"{schema}.application_operations.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled')",
            name="ck_web_crawl_runs_status",
        ),
        schema=schema,
    )
    op.create_index(
        "ix_web_crawl_runs_configuration_created",
        "web_crawl_runs",
        ["configuration_id", "created_at"],
        schema=schema,
    )
    op.create_table(
        "web_crawl_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("url_sha256", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("content_type", sa.String(255)),
        sa.Column("status_code", sa.Integer()),
        sa.Column("depth", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("provenance", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("selected_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["run_id"], [f"{schema}.web_crawl_runs.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("run_id", "url_sha256", name="uq_web_crawl_candidates_run_url"),
        sa.CheckConstraint(
            "url_sha256 ~ '^[a-f0-9]{64}$'", name="ck_web_crawl_candidates_url_sha256"
        ),
        schema=schema,
    )
    op.create_index(
        "ix_web_crawl_candidates_run_created",
        "web_crawl_candidates",
        ["run_id", "created_at"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("web_crawl_candidates", schema=schema)
    op.drop_index(
        "ix_web_crawl_runs_configuration_created", table_name="web_crawl_runs", schema=schema
    )
    op.drop_table("web_crawl_runs", schema=schema)
    op.drop_table("web_crawl_configurations", schema=schema)
    op.drop_constraint(
        "ck_application_operations_kind", "application_operations", schema=schema, type_="check"
    )
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api')",
        schema=schema,
    )
    op.alter_column(
        "application_operations",
        "input_asset_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
        schema=schema,
    )
    op.alter_column(
        "application_operations",
        "output_storage_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
        schema=schema,
    )
