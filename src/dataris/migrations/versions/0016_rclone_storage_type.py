"""Allow registered transfer-only rclone storage roots."""

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0016_rclone_storage_type"
down_revision: str | None = "0015_project_storage_policies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint("ck_storage_roots_type", "storage_roots", schema=schema, type_="check")
    op.create_check_constraint(
        "ck_storage_roots_type",
        "storage_roots",
        "storage_type IN ('local_filesystem', 'network_filesystem', 'object_storage', "
        "'rclone_remote')",
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint("ck_storage_roots_type", "storage_roots", schema=schema, type_="check")
    op.create_check_constraint(
        "ck_storage_roots_type",
        "storage_roots",
        "storage_type IN ('local_filesystem', 'network_filesystem', 'object_storage')",
        schema=schema,
    )
