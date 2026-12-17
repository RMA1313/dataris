"""Allow an upload session to reserve its future asset identity."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_upload_asset_fk"
down_revision: str | None = "0022_resumable_upload_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    inspector = sa.inspect(op.get_bind())
    foreign_keys = inspector.get_foreign_keys("application_upload_sessions", schema=schema)
    for constraint_name in ("application_upload_sessions_asset_id_fkey", "fk_upload_session_asset"):
        if any(item["name"] == constraint_name for item in foreign_keys):
            op.drop_constraint(
                constraint_name,
                "application_upload_sessions",
                schema=schema,
                type_="foreignkey",
            )


def downgrade() -> None:
    raise RuntimeError(
        "Upload sessions may reference planned assets that do not exist until finalization."
    )
