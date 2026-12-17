"""Persist authenticated application upload sessions."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022_resumable_upload_sessions"
down_revision: str | None = "0021_operation_checkpoints"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "application_upload_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("storage_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("reservation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("filename", sa.String(180), nullable=False),
        sa.Column("media_type", sa.String(255), nullable=False),
        sa.Column("description", sa.String(4000), nullable=False, server_default=""),
        sa.Column("expected_size", sa.BigInteger(), nullable=False),
        sa.Column("expected_sha256", sa.String(64), nullable=False),
        sa.Column("committed_offset", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "committed_sha256",
            sa.String(64),
            nullable=False,
            server_default=sa.text(
                "'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'"
            ),
        ),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True)),
        sa.Column("location_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sha256", sa.String(64)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["project_id"], [f"{schema}.projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], [f"{schema}.datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["storage_id"], [f"{schema}.storage_roots.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["reservation_id"], [f"{schema}.project_storage_reservations.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "expected_size > 0 AND committed_offset >= 0 AND committed_offset <= expected_size",
            name="ck_upload_session_offsets",
        ),
        sa.CheckConstraint("expected_sha256 ~ '^[a-f0-9]{64}$'", name="ck_upload_session_sha256"),
        sa.CheckConstraint(
            "committed_sha256 ~ '^[a-f0-9]{64}$'", name="ck_upload_committed_sha256"
        ),
        sa.CheckConstraint(
            "status IN ('active','finalizing','finalized','cancelled','expired','failed')",
            name="ck_upload_session_status",
        ),
        schema=schema,
    )
    op.create_index(
        "ix_upload_sessions_project",
        "application_upload_sessions",
        ["project_id", "user_id", "status"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index(
        "ix_upload_sessions_project", table_name="application_upload_sessions", schema=schema
    )
    op.drop_table("application_upload_sessions", schema=schema)
