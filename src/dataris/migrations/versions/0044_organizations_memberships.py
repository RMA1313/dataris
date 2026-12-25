"""Add organizations, people, and durable organization memberships."""

import os
from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import insert

revision: str = "0044_organizations_memberships"
down_revision: str | None = "0043_data_requirements"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "organizations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.String(80), nullable=False, unique=True),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("original_name", sa.String(255)),
        sa.Column("alternate_name", sa.String(255)),
        sa.Column("description", sa.Text()),
        sa.Column("organization_type", sa.String(32), nullable=False),
        sa.Column("country_code", sa.String(2)),
        sa.Column("website", sa.String(2048)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('active','archived')", name="ck_organizations_status"),
        sa.CheckConstraint(
            "organization_type IN ('internal','customer','partner','publisher','other')",
            name="ck_organizations_type",
        ),
        schema=schema,
    )
    op.create_table(
        "people",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "application_user_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
            unique=True,
        ),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("given_name", sa.String(120)),
        sa.Column("family_name", sa.String(120)),
        sa.Column("preferred_name", sa.String(255)),
        sa.Column("email", sa.String(320)),
        sa.Column("phone", sa.String(40)),
        sa.Column("preferred_language", sa.String(16)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active','inactive')", name="ck_people_status"),
        schema=schema,
    )
    op.create_table(
        "organization_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "person_id",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.people.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("membership_type", sa.String(32), nullable=False),
        sa.Column("job_title", sa.String(160)),
        sa.Column("employee_code", sa.String(80)),
        sa.Column("starts_on", sa.DateTime(timezone=True)),
        sa.Column("ends_on", sa.DateTime(timezone=True)),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "person_id", name="uq_org_membership_person"),
        sa.CheckConstraint(
            "status IN ('pending','active','suspended','ended')", name="ck_org_membership_status"
        ),
        sa.CheckConstraint(
            "ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on",
            name="ck_org_membership_dates",
        ),
        schema=schema,
    )
    op.create_index(
        "ix_org_memberships_org_status",
        "organization_memberships",
        ["organization_id", "status"],
        schema=schema,
    )
    op.add_column(
        "application_role_assignments",
        sa.Column(
            "granted_by",
            sa.Uuid(),
            sa.ForeignKey(f"{schema}.application_users.id", ondelete="RESTRICT"),
        ),
        schema=schema,
    )
    op.add_column(
        "application_role_assignments",
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        schema=schema,
    )
    op.add_column(
        "application_role_assignments",
        sa.Column("valid_from", sa.DateTime(timezone=True)),
        schema=schema,
    )
    op.add_column(
        "application_role_assignments",
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        schema=schema,
    )
    op.drop_constraint(
        "ck_application_assignment_scope", "application_role_assignments", schema=schema
    )
    op.create_check_constraint(
        "ck_application_assignment_scope",
        "application_role_assignments",
        "scope_type IN ('platform','organization','workspace','project','resource')",
        schema=schema,
    )
    roles = sa.table(
        "application_roles",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        schema=schema,
    )
    permissions = sa.table(
        "application_permissions",
        sa.column("id", sa.Uuid()),
        sa.column("name", sa.String()),
        schema=schema,
    )
    links = sa.table(
        "application_role_permissions",
        sa.column("role_id", sa.Uuid()),
        sa.column("permission_id", sa.Uuid()),
        schema=schema,
    )
    capabilities = {
        "organization_admin": (
            "organization:read",
            "organization:update",
            "organization:archive",
            "organization:members:read",
            "organization:membership:details:read",
            "organization:members:manage",
            "organization:members:suspend",
            "organization:members:end",
            "organization:roles:read",
            "organization:roles:manage",
            "organization:roles:assign",
            "organization:roles:assign_admin",
            "organization:roles:revoke",
        ),
        "organization_manager": (
            "organization:read",
            "organization:members:read",
            "organization:members:manage",
            "organization:members:suspend",
            "organization:members:end",
            "organization:roles:read",
            "organization:roles:assign",
            "organization:roles:revoke",
        ),
        "organization_member": ("organization:read", "organization:members:read"),
        "organization_viewer": ("organization:read",),
    }
    role_ids: dict[str, object] = {}
    permission_ids: dict[str, object] = {}
    bind = op.get_bind()
    for role_name, names in capabilities.items():
        role_id = uuid4()
        bind.execute(
            insert(roles)
            .values(id=role_id, name=role_name)
            .on_conflict_do_nothing(index_elements=["name"])
        )
        role_ids[role_name] = bind.execute(
            sa.select(roles.c.id).where(roles.c.name == role_name)
        ).scalar_one()
        for name in names:
            permission_id = uuid4()
            bind.execute(
                insert(permissions)
                .values(id=permission_id, name=name)
                .on_conflict_do_nothing(index_elements=["name"])
            )
            permission_ids[name] = bind.execute(
                sa.select(permissions.c.id).where(permissions.c.name == name)
            ).scalar_one()
            bind.execute(
                insert(links)
                .values(role_id=role_ids[role_name], permission_id=permission_ids[name])
                .on_conflict_do_nothing()
            )
    for name in (
        "organization:create",
        "organization:members:read",
        "organization:profile:self:update",
        "organization:people:search",
        "authorization:effective:read",
    ):
        bind.execute(
            insert(permissions)
            .values(id=uuid4(), name=name)
            .on_conflict_do_nothing(index_elements=["name"])
        )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_constraint(
        "ck_application_assignment_scope", "application_role_assignments", schema=schema
    )
    op.create_check_constraint(
        "ck_application_assignment_scope",
        "application_role_assignments",
        "scope_type IN ('platform','workspace','project','resource')",
        schema=schema,
    )
    op.drop_column("application_role_assignments", "revoked_at", schema=schema)
    op.drop_column("application_role_assignments", "valid_until", schema=schema)
    op.drop_column("application_role_assignments", "valid_from", schema=schema)
    op.drop_column("application_role_assignments", "granted_by", schema=schema)
    op.drop_index(
        "ix_org_memberships_org_status", table_name="organization_memberships", schema=schema
    )
    op.drop_table("organization_memberships", schema=schema)
    op.drop_table("people", schema=schema)
    op.drop_table("organizations", schema=schema)
    # Role and permission definitions may already be referenced by assignments; schema rollback
    # intentionally leaves globally shared authorization vocabulary intact.
