"""Persist project quality libraries, immutable revisions and assignments."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0039_quality_rule_management"
down_revision: str | None = "0038_managed_pipeline_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "quality_rules",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("current_revision", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("project_id", "name", name="uq_quality_rules_project_name"),
        schema=schema,
    )
    op.create_table(
        "quality_rule_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rule_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.quality_rules.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("rule_type", sa.String(80), nullable=False),
        sa.Column("scope", sa.String(24), nullable=False),
        sa.Column("column_name", sa.String(255)),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("parameters", postgresql.JSONB(), nullable=False),
        sa.Column("threshold", postgresql.JSONB()),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("rule_id", "revision", name="uq_quality_rule_revision"),
        sa.CheckConstraint("scope IN ('column','dataset')", name="ck_quality_rule_scope"),
        sa.CheckConstraint(
            "severity IN ('info','warning','error','critical')", name="ck_quality_rule_severity"
        ),
        schema=schema,
    )
    op.create_table(
        "quality_rule_sets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("current_revision", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("project_id", "name", name="uq_quality_rule_sets_project_name"),
        schema=schema,
    )
    op.create_table(
        "quality_rule_set_revisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rule_set_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.quality_rule_sets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("bindings", postgresql.JSONB(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("rule_set_id", "revision", name="uq_quality_rule_set_revision"),
        schema=schema,
    )
    op.create_table(
        "quality_rule_set_assignments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "rule_set_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.quality_rule_sets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("rule_set_revision", sa.Integer(), nullable=False),
        sa.Column("dataset_id", sa.Uuid()),
        sa.Column("asset_id", sa.Uuid()),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(dataset_id IS NULL) <> (asset_id IS NULL)", name="ck_quality_assignment_subject"
        ),
        sa.UniqueConstraint(
            "rule_set_id", "dataset_id", "asset_id", name="uq_quality_assignment_subject"
        ),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    for table in (
        "quality_rule_set_assignments",
        "quality_rule_set_revisions",
        "quality_rule_sets",
        "quality_rule_revisions",
        "quality_rules",
    ):
        op.drop_table(table, schema=schema)
