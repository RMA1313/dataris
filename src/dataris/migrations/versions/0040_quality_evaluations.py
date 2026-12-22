"""Persist managed quality evaluation evidence."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0040_quality_evaluations"
down_revision: str | None = "0039_quality_rule_management"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "quality_evaluations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "rule_set_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.quality_rule_sets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("rule_set_revision", sa.Integer(), nullable=False),
        sa.Column("input_checksum", sa.String(64), nullable=False),
        sa.Column("configuration_fingerprint", sa.String(64), nullable=False),
        sa.Column("evaluator_version", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("submitted_by", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('succeeded','failed')", name="ck_quality_evaluation_status"),
        sa.CheckConstraint(
            "outcome IN ('passed','failed','unknown')", name="ck_quality_evaluation_outcome"
        ),
        schema=schema,
    )
    op.create_table(
        "quality_evaluation_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "evaluation_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.quality_evaluations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_id", sa.Uuid(), nullable=False),
        sa.Column("rule_revision", sa.Integer(), nullable=False),
        sa.Column("rule_type", sa.String(80), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("evaluated_rows", sa.Integer(), nullable=False),
        sa.Column("violation_count", sa.Integer()),
        sa.Column("coverage", sa.String(16), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "evaluation_id", "rule_id", "rule_revision", name="uq_quality_evaluation_rule"
        ),
        sa.CheckConstraint(
            "outcome IN ('passed','failed','unknown','unevaluated')",
            name="ck_quality_result_outcome",
        ),
        schema=schema,
    )
    op.create_table(
        "quality_acceptance_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.assets.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("asset_checksum", sa.String(64), nullable=False),
        sa.Column(
            "evaluation_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.quality_evaluations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("policy_ref", sa.String(255), nullable=False),
        sa.Column("policy_revision", sa.String(128), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(4000), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('accepted','rejected','review')", name="ck_quality_acceptance_decision"
        ),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("quality_acceptance_decisions", schema=schema)
    op.drop_table("quality_evaluation_results", schema=schema)
    op.drop_table("quality_evaluations", schema=schema)
