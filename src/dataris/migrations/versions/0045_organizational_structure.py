"""Add configurable organization roles, units, and teams."""

import os
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045_organizational_structure"
down_revision: str | None = "0044_organizations_memberships"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.add_column("application_roles", sa.Column("organization_id", sa.Uuid()), schema=schema)
    op.add_column("application_roles", sa.Column("display_name", sa.String(160)), schema=schema)
    op.add_column("application_roles", sa.Column("description", sa.String(2000)), schema=schema)
    op.add_column(
        "application_roles",
        sa.Column("scope_type", sa.String(24), nullable=False, server_default="platform"),
        schema=schema,
    )
    op.add_column(
        "application_roles",
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        schema=schema,
    )
    op.add_column(
        "application_roles",
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        schema=schema,
    )
    op.add_column("application_roles", sa.Column("created_by", sa.Uuid()), schema=schema)
    op.add_column(
        "application_roles", sa.Column("created_at", sa.DateTime(timezone=True)), schema=schema
    )
    op.add_column(
        "application_roles", sa.Column("updated_at", sa.DateTime(timezone=True)), schema=schema
    )
    op.add_column(
        "application_roles", sa.Column("archived_at", sa.DateTime(timezone=True)), schema=schema
    )
    op.add_column(
        "application_permissions",
        sa.Column("delegable", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=schema,
    )
    op.add_column(
        "application_permissions",
        sa.Column("restricted", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=schema,
    )
    permissions = sa.table(
        "application_permissions",
        sa.column("name", sa.String()),
        sa.column("delegable", sa.Boolean()),
        sa.column("restricted", sa.Boolean()),
        schema=schema,
    )
    op.get_bind().execute(
        sa.update(permissions)
        .where(
            permissions.c.name.in_(
                ("organization:read", "organization:members:read", "organization:roles:read")
            )
        )
        .values(delegable=True, restricted=False)
    )
    op.create_foreign_key(
        "fk_application_roles_organization",
        "application_roles",
        "organizations",
        ["organization_id"],
        ["id"],
        ondelete="RESTRICT",
        source_schema=schema,
        referent_schema=schema,
    )
    op.create_foreign_key(
        "fk_application_roles_creator",
        "application_roles",
        "application_users",
        ["created_by"],
        ["id"],
        ondelete="RESTRICT",
        source_schema=schema,
        referent_schema=schema,
    )
    op.create_check_constraint(
        "ck_application_roles_scope",
        "application_roles",
        "scope_type IN ('platform','organization','workspace','project','resource','team')",
        schema=schema,
    )
    op.create_check_constraint(
        "ck_application_roles_status",
        "application_roles",
        "status IN ('active','archived')",
        schema=schema,
    )
    op.create_index(
        "uq_application_roles_org_name",
        "application_roles",
        ["organization_id", "name"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("organization_id IS NOT NULL"),
    )
    op.create_table(
        "organizational_units",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid()),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("unit_type", sa.String(80)),
        sa.Column("responsible_membership_id", sa.Uuid()),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], [f"{schema}.organizations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], [f"{schema}.application_users.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_org_units_org_id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_org_units_code"),
        sa.CheckConstraint(
            "parent_id IS NULL OR parent_id <> id", name="ck_org_units_not_self_parent"
        ),
        sa.CheckConstraint("status IN ('active','archived')", name="ck_org_units_status"),
        schema=schema,
    )
    op.create_foreign_key(
        "fk_org_units_parent_same_org",
        "organizational_units",
        "organizational_units",
        ["organization_id", "parent_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
        source_schema=schema,
        referent_schema=schema,
    )
    op.create_foreign_key(
        "fk_org_units_responsible",
        "organizational_units",
        "organization_memberships",
        ["responsible_membership_id"],
        ["id"],
        ondelete="RESTRICT",
        source_schema=schema,
        referent_schema=schema,
    )
    op.create_index(
        "ix_org_units_org_parent",
        "organizational_units",
        ["organization_id", "parent_id", "display_order"],
        schema=schema,
    )
    op.create_table(
        "organizational_unit_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("unit_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("responsibility", sa.String(120)),
        sa.Column("unit_title", sa.String(160)),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("starts_on", sa.DateTime(timezone=True)),
        sa.Column("ends_on", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], [f"{schema}.application_users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["unit_id"], [f"{schema}.organizational_units.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["membership_id"], [f"{schema}.organization_memberships.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint("status IN ('active','ended')", name="ck_unit_membership_status"),
        schema=schema,
    )
    op.create_index(
        "uq_unit_membership_active",
        "organizational_unit_memberships",
        ["unit_id", "membership_id"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "uq_unit_primary_active",
        "organizational_unit_memberships",
        ["membership_id"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("is_primary AND status = 'active'"),
    )
    op.create_table(
        "teams",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("unit_id", sa.Uuid()),
        sa.Column("purpose", sa.Text()),
        sa.Column("starts_on", sa.Date()),
        sa.Column("expected_end_on", sa.Date()),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"], [f"{schema}.organizations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], [f"{schema}.application_users.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_teams_org_id"),
        sa.UniqueConstraint("organization_id", "code", name="uq_teams_code"),
        sa.CheckConstraint("status IN ('active','archived')", name="ck_teams_status"),
        schema=schema,
    )
    op.create_foreign_key(
        "fk_teams_unit",
        "teams",
        "organizational_units",
        ["organization_id", "unit_id"],
        ["organization_id", "id"],
        source_schema=schema,
        referent_schema=schema,
        ondelete="RESTRICT",
    )
    op.create_table(
        "team_memberships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("membership_id", sa.Uuid(), nullable=False),
        sa.Column("responsibility", sa.String(40), nullable=False),
        sa.Column("operational_title", sa.String(160)),
        sa.Column("starts_on", sa.DateTime(timezone=True)),
        sa.Column("ends_on", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("assigned_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["team_id"], [f"{schema}.teams.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["membership_id"], [f"{schema}.organization_memberships.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"], [f"{schema}.application_users.id"], ondelete="RESTRICT"
        ),
        sa.CheckConstraint(
            "responsibility IN ('lead','deputy','member','specialist','reviewer')",
            name="ck_team_membership_responsibility",
        ),
        sa.CheckConstraint("status IN ('active','ended')", name="ck_team_membership_status"),
        schema=schema,
    )
    op.create_index(
        "uq_team_membership_active",
        "team_memberships",
        ["team_id", "membership_id"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "uq_team_lead_active",
        "team_memberships",
        ["team_id"],
        unique=True,
        schema=schema,
        postgresql_where=sa.text("responsibility = 'lead' AND status = 'active'"),
    )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.drop_table("team_memberships", schema=schema)
    op.drop_table("teams", schema=schema)
    op.drop_table("organizational_unit_memberships", schema=schema)
    op.drop_table("organizational_units", schema=schema)
    op.drop_index("uq_application_roles_org_name", table_name="application_roles", schema=schema)
    op.drop_constraint("ck_application_roles_status", "application_roles", schema=schema)
    op.drop_constraint("ck_application_roles_scope", "application_roles", schema=schema)
    op.drop_constraint("fk_application_roles_creator", "application_roles", schema=schema)
    op.drop_constraint("fk_application_roles_organization", "application_roles", schema=schema)
    op.drop_column("application_permissions", "restricted", schema=schema)
    op.drop_column("application_permissions", "delegable", schema=schema)
    for column in (
        "archived_at",
        "updated_at",
        "created_at",
        "created_by",
        "revision",
        "status",
        "scope_type",
        "description",
        "display_name",
        "organization_id",
    ):
        op.drop_column("application_roles", column, schema=schema)
