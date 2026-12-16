"""Allow the project storage purposes already exposed by the application API."""

import os
from collections.abc import Sequence

from alembic import op

revision: str = "0020_storage_purposes"
down_revision: str | None = "0019_application_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PURPOSES = (
    "purpose IN ('preserved_data','derived_outputs','temporary_workspace','archive',"
    "'bronze_outputs','silver_outputs','gold_outputs','supporting_evidence','packages','delivery')"
)


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_project_storage_policy_purpose",
        "project_storage_policies",
        type_="check",
        schema=schema,
    )
    op.create_check_constraint(
        "ck_project_storage_policy_purpose",
        "project_storage_policies",
        _PURPOSES,
        schema=schema,
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_project_storage_policy_purpose",
        "project_storage_policies",
        type_="check",
        schema=schema,
    )
    op.create_check_constraint(
        "ck_project_storage_policy_purpose",
        "project_storage_policies",
        "purpose IN ('preserved_data','derived_outputs','temporary_workspace','archive')",
        schema=schema,
    )
