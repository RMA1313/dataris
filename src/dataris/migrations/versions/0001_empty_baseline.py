"""Intentional empty operational schema baseline."""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

revision: str = "0001_empty_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create only Alembic's revision tracking table."""


def downgrade() -> None:
    """Remove Alembic's revision tracking table when explicitly requested."""
    connection = op.get_bind()
    connection.execute(text("DROP TABLE dataris_alembic_version"))
