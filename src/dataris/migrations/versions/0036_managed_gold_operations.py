"""Persist managed Gold operation kinds and recipe bindings."""

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0036_managed_gold_operations"
down_revision: str | None = "0035_gold_recipe_revisions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint("ck_application_operations_kind", "application_operations", schema=schema)
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api','crawl','silver','gold')",
        schema=schema,
    )
    op.create_check_constraint(
        "ck_application_operations_gold_binding",
        "application_operations",
        "kind <> 'gold' OR (recipe_id IS NOT NULL AND recipe_revision IS NOT NULL "
        "AND configuration_fingerprint IS NOT NULL AND request_configuration IS NOT NULL "
        "AND output_storage_id IS NOT NULL)",
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_application_operations_gold_binding", "application_operations", schema=schema
    )
    op.drop_constraint("ck_application_operations_kind", "application_operations", schema=schema)
    op.create_check_constraint(
        "ck_application_operations_kind",
        "application_operations",
        "kind IN ('bronze','url','api','crawl','silver')",
        schema=schema,
    )
