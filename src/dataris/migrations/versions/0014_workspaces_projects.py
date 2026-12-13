"""Add workspace context and registry project associations."""

import os
from collections.abc import Sequence
from uuid import uuid4

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014_workspaces_projects"
down_revision: str | None = "0013_application_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    op.create_table(
        "application_workspaces",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('active','archived')", name="ck_application_workspace_status"
        ),
        schema=schema,
    )
    op.create_table(
        "application_workspace_projects",
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{schema}.application_workspaces.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{schema}.projects.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('active','archived')", name="ck_application_workspace_project_status"
        ),
        schema=schema,
    )
    op.create_index(
        "ix_application_workspace_projects_project",
        "application_workspace_projects",
        ["project_id"],
        schema=schema,
    )
    op.create_index(
        "ix_application_role_assignments_scope",
        "application_role_assignments",
        ["scope_type", "scope_id", "role_id"],
        schema=schema,
    )
    op.add_column(
        "application_security_audit", sa.Column("resource_type", sa.String(32)), schema=schema
    )
    op.add_column(
        "application_security_audit", sa.Column("resource_id", sa.String(128)), schema=schema
    )
    op.add_column(
        "application_security_audit", sa.Column("scope_id", sa.String(128)), schema=schema
    )
    op.add_column(
        "application_security_audit",
        sa.Column(
            "details", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        schema=schema,
    )
    role_names = {
        "workspace_owner": (
            "workspace:read",
            "workspace:update",
            "workspace:members",
            "project:create",
            "project:read",
            "project:update",
            "project:archive",
            "project:members",
            "project:associate",
        ),
        "workspace_admin": (
            "workspace:read",
            "workspace:update",
            "workspace:members",
            "project:create",
            "project:read",
            "project:update",
            "project:archive",
            "project:members",
        ),
        "project_admin": ("project:read", "project:update", "project:archive", "project:members"),
        "project_member": ("project:read",),
        "viewer": ("project:read", "workspace:read"),
    }
    connection = op.get_bind()
    roles_table = sa.table(
        "application_roles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String()),
        schema=schema,
    )
    permissions_table = sa.table(
        "application_permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("name", sa.String()),
        schema=schema,
    )
    link_table = sa.table(
        "application_role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
        schema=schema,
    )
    role_ids = {}
    for name in role_names:
        role_id = connection.execute(
            sa.select(roles_table.c.id).where(roles_table.c.name == name)
        ).scalar_one_or_none()
        if role_id is None:
            role_id = uuid4()
            connection.execute(sa.insert(roles_table).values(id=role_id, name=name))
        role_ids[name] = role_id
    permission_ids = {}
    for _role_name, names in role_names.items():
        for permission_name in names:
            if permission_name not in permission_ids:
                permission_id = connection.execute(
                    sa.select(permissions_table.c.id).where(
                        permissions_table.c.name == permission_name
                    )
                ).scalar_one_or_none()
                if permission_id is None:
                    permission_id = uuid4()
                    connection.execute(
                        sa.insert(permissions_table).values(id=permission_id, name=permission_name)
                    )
                permission_ids[permission_name] = permission_id
    for role_name, names in role_names.items():
        for permission_name in names:
            exists = connection.execute(
                sa.select(link_table.c.role_id).where(
                    link_table.c.role_id == role_ids[role_name],
                    link_table.c.permission_id == permission_ids[permission_name],
                )
            ).first()
            if exists is None:
                connection.execute(
                    sa.insert(link_table).values(
                        role_id=role_ids[role_name],
                        permission_id=permission_ids[permission_name],
                    )
                )


def downgrade() -> None:
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    for column in ("details", "scope_id", "resource_id", "resource_type"):
        op.drop_column("application_security_audit", column, schema=schema)
    op.drop_index(
        "ix_application_role_assignments_scope",
        table_name="application_role_assignments",
        schema=schema,
    )
    op.drop_index(
        "ix_application_workspace_projects_project",
        table_name="application_workspace_projects",
        schema=schema,
    )
    op.drop_table("application_workspace_projects", schema=schema)
    op.drop_table("application_workspaces", schema=schema)
