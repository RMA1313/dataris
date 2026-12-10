"""Create canonical publisher, source, collector, and dataset registries."""

import os
from collections.abc import Sequence

from alembic import op

from dataris.registry import registry_metadata_for_schema

revision: str = "0002_core_registry"
down_revision: str | None = "0001_empty_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the normalized core registry tables and indexes."""
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    registry_metadata_for_schema(schema).create_all(op.get_bind(), checkfirst=False)


def downgrade() -> None:
    """Remove the core registry tables when explicitly requested."""
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    registry_metadata_for_schema(schema).drop_all(op.get_bind(), checkfirst=False)
