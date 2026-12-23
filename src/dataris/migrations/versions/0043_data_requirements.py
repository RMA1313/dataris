"""Persist project requirements, dataset mappings, and reviewed coverage evidence."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0043_data_requirements"
down_revision: str | None = "0042_managed_product_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "data_requirements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("identifier", sa.String(128), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("priority", sa.String(16), nullable=False),
        sa.Column("owner", sa.String(255), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("acceptance_criteria", postgresql.JSONB(), nullable=False),
        sa.Column("information_need", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "project_id", "identifier", "version", name="uq_data_requirement_version"
        ),
        sa.UniqueConstraint("id", "project_id", name="uq_data_requirement_project"),
        sa.CheckConstraint(
            "priority IN ('low','normal','high','critical')", name="ck_data_requirement_priority"
        ),
        sa.CheckConstraint(
            "status IN ('draft','active','fulfilled','retired')", name="ck_data_requirement_status"
        ),
        schema=schema,
    )
    op.create_table(
        "requirement_dataset_mappings",
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            [f"{schema}.data_requirements.id", f"{schema}.data_requirements.project_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "dataset_id"],
            [f"{schema}.project_datasets.project_id", f"{schema}.project_datasets.dataset_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("requirement_id", "dataset_id"),
        schema=schema,
    )
    op.create_table(
        "requirement_source_mappings",
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            [f"{schema}.data_requirements.id", f"{schema}.data_requirements.project_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "source_id"],
            [f"{schema}.project_sources.project_id", f"{schema}.project_sources.source_id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("requirement_id", "source_id"),
        schema=schema,
    )
    op.create_table(
        "requirement_coverage_reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("decision", sa.String(4000), nullable=False),
        sa.Column(
            "reviewed_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reviewed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            [f"{schema}.data_requirements.id", f"{schema}.data_requirements.project_id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('complete','partial','missing','unknown')",
            name="ck_requirement_coverage_status",
        ),
        schema=schema,
    )
    op.create_index(
        "ix_requirement_coverage_latest",
        "requirement_coverage_reviews",
        ["project_id", "requirement_id", "reviewed_at"],
        schema=schema,
    )
    op.create_table(
        "source_candidates",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "project_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False),
        sa.Column("publisher", sa.String(255)),
        sa.Column("dataset_name", sa.String(255)),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("access_conditions", sa.String(4000), nullable=False),
        sa.Column("license", sa.String(255)),
        sa.Column("limitations", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "canonical_source_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.sources.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "canonical_dataset_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.datasets.id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "reviewed_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
        ),
        sa.Column("review_decision", sa.String(4000)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("project_id", "id", name="uq_source_candidate_project"),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected')", name="ck_source_candidate_status"
        ),
        schema=schema,
    )
    op.create_table(
        "requirement_source_candidates",
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["requirement_id", "project_id"],
            [f"{schema}.data_requirements.id", f"{schema}.data_requirements.project_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "candidate_id"],
            [f"{schema}.source_candidates.project_id", f"{schema}.source_candidates.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("requirement_id", "candidate_id"),
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("requirement_source_candidates", schema=schema)
    op.drop_table("source_candidates", schema=schema)
    op.drop_index(
        "ix_requirement_coverage_latest", table_name="requirement_coverage_reviews", schema=schema
    )
    op.drop_table("requirement_coverage_reviews", schema=schema)
    op.drop_table("requirement_dataset_mappings", schema=schema)
    op.drop_table("requirement_source_mappings", schema=schema)
    op.drop_table("data_requirements", schema=schema)
