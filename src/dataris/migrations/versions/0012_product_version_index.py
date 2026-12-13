"""Index logical product versions by product and registration time."""

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0012_product_version_index"
down_revision: str | None = "0011_gold_products"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_index(
        "ix_data_product_product",
        "data_product_versions",
        ["product_ref", "created_at"],
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_index(
        "ix_data_product_product",
        table_name="data_product_versions",
        schema=schema,
    )
