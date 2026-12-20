"""Persist recurring acquisition schedules and dispatch history."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0031_acquisition_schedules"
down_revision: str | None = "0030_web_crawl_discovery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "acquisition_schedules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column("schedule_type", sa.String(16), nullable=False),
        sa.Column("schedule_value", sa.String(255), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("next_run_at", sa.DateTime(timezone=True)),
        sa.Column("next_dispatch_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("project_id", "name", name="uq_acquisition_schedules_project_name"),
        sa.CheckConstraint("kind IN ('url','api','crawl')", name="ck_acquisition_schedules_kind"),
        sa.CheckConstraint(
            "schedule_type IN ('once','interval','cron')", name="ck_acquisition_schedules_type"
        ),
        schema=schema,
    )
    op.create_table(
        "acquisition_schedule_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("schedule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operation_id", postgresql.UUID(as_uuid=True)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("failure", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["schedule_id"], [f"{schema}.acquisition_schedules.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["operation_id"], [f"{schema}.application_operations.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "schedule_id", "scheduled_for", name="uq_acquisition_schedule_runs_tick"
        ),
        sa.CheckConstraint(
            "status IN ('queued','skipped','failed')", name="ck_acquisition_schedule_runs_status"
        ),
        schema=schema,
    )
    op.create_index(
        "ix_acquisition_schedules_due",
        "acquisition_schedules",
        ["enabled", "next_dispatch_at"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index("ix_acquisition_schedules_due", table_name="acquisition_schedules", schema=schema)
    op.drop_table("acquisition_schedule_runs", schema=schema)
    op.drop_table("acquisition_schedules", schema=schema)
