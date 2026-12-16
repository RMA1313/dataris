"""Small persisted permission vocabulary and fail-closed evaluator."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    insert,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from sqlalchemy.engine import Connection

from .identity import identity_metadata

authorization_metadata = identity_metadata
roles = Table(
    "application_roles",
    authorization_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("name", String(80), nullable=False, unique=True),
)
permissions = Table(
    "application_permissions",
    authorization_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("name", String(100), nullable=False, unique=True),
)
role_permissions = Table(
    "application_role_permissions",
    authorization_metadata,
    Column(
        "role_id",
        Uuid(as_uuid=True),
        ForeignKey("application_roles.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "permission_id",
        Uuid(as_uuid=True),
        ForeignKey("application_permissions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)
assignments = Table(
    "application_role_assignments",
    authorization_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "user_id",
        Uuid(as_uuid=True),
        ForeignKey("application_users.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "role_id",
        Uuid(as_uuid=True),
        ForeignKey("application_roles.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("scope_type", String(24), nullable=False),
    Column("scope_id", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "user_id", "role_id", "scope_type", "scope_id", name="uq_application_role_assignment"
    ),
)
Index(
    "ix_application_role_assignments_user_scope",
    assignments.c.user_id,
    assignments.c.scope_type,
    assignments.c.scope_id,
)
Index(
    "ix_application_role_assignments_scope",
    assignments.c.scope_type,
    assignments.c.scope_id,
    assignments.c.role_id,
)


def applicable_permissions(connection: Connection, user_id: UUID) -> list[str]:
    rows = connection.execute(
        select(permissions.c.name)
        .select_from(
            assignments.join(
                role_permissions, assignments.c.role_id == role_permissions.c.role_id
            ).join(permissions, permissions.c.id == role_permissions.c.permission_id)
        )
        .where(
            assignments.c.user_id == user_id,
            assignments.c.scope_type == "platform",
            assignments.c.scope_id == "*",
        )
    ).scalars()
    return sorted(set(rows))


def allowed(connection: Connection, user_id: UUID, permission: str) -> bool:
    return permission in applicable_permissions(connection, user_id)


def scoped_permissions(
    connection: Connection, user_id: UUID, scope_type: str, scope_id: str
) -> list[str]:
    rows = connection.execute(
        select(permissions.c.name)
        .select_from(
            assignments.join(
                role_permissions, assignments.c.role_id == role_permissions.c.role_id
            ).join(permissions, permissions.c.id == role_permissions.c.permission_id)
        )
        .where(
            assignments.c.user_id == user_id,
            assignments.c.scope_type == scope_type,
            assignments.c.scope_id.in_([scope_id, "*"]),
        )
    ).scalars()
    return sorted(set(rows))


ROLE_PERMISSIONS = {
    "workspace_owner": (
        "workspace:read",
        "workspace:update",
        "workspace:members",
        "project:create",
        "project:read",
        "project:update",
        "project:execute",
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
        "project:execute",
        "project:archive",
        "project:members",
    ),
    "project_admin": (
        "project:read",
        "project:update",
        "project:execute",
        "project:archive",
        "project:members",
        "project:associate",
        "asset:content:read",
    ),
    "project_member": ("project:read", "project:associate", "asset:content:read"),
    "viewer": ("project:read", "workspace:read"),
    "platform_admin": (
        "workspace:create",
        "workspace:read",
        "workspace:update",
        "workspace:members",
        "project:create",
        "project:read",
        "project:update",
        "project:archive",
        "project:members",
        "project:associate",
        "asset:content:read",
    ),
}


def ensure_role(connection: Connection, role_name: str) -> UUID:
    from uuid import uuid4

    role = connection.execute(
        select(roles.c.id).where(roles.c.name == role_name)
    ).scalar_one_or_none()
    if role is None:
        role = uuid4()
        connection.execute(insert(roles).values(id=role, name=role_name))
    for permission_name in ROLE_PERMISSIONS[role_name]:
        permission = connection.execute(
            select(permissions.c.id).where(permissions.c.name == permission_name)
        ).scalar_one_or_none()
        if permission is None:
            permission = uuid4()
            connection.execute(insert(permissions).values(id=permission, name=permission_name))
        connection.execute(
            pg_insert(role_permissions)
            .values(role_id=role, permission_id=permission)
            .on_conflict_do_nothing(index_elements=["role_id", "permission_id"])
        )
    return role


def assign_scoped_role(
    connection: Connection,
    user_id: UUID,
    role_name: str,
    scope_type: str,
    scope_id: str,
    now: datetime,
) -> None:
    from uuid import uuid4

    role_id = ensure_role(connection, role_name)
    connection.execute(
        pg_insert(assignments)
        .values(
            id=uuid4(),
            user_id=user_id,
            role_id=role_id,
            scope_type=scope_type,
            scope_id=scope_id,
            created_at=now,
        )
        .on_conflict_do_nothing(constraint="uq_application_role_assignment")
    )


def bootstrap_admin(
    connection: Connection,
    user_id: UUID,
    now: datetime,
    *,
    audit_event: str = "administrator_bootstrap",
    actor_user_id: UUID | None = None,
) -> UUID:
    from uuid import uuid4

    from .identity import audit

    role = connection.execute(
        select(roles.c.id).where(roles.c.name == "platform_admin")
    ).scalar_one_or_none()
    if role is None:
        role = uuid4()
        connection.execute(insert(roles).values(id=role, name="platform_admin"))
    permission_ids: dict[str, UUID] = {}
    for name in ("identity:read", "authorization:probe", "instance:admin"):
        permission_id = connection.execute(
            select(permissions.c.id).where(permissions.c.name == name)
        ).scalar_one_or_none()
        if permission_id is None:
            permission_id = uuid4()
            connection.execute(insert(permissions).values(id=permission_id, name=name))
        permission_ids[name] = permission_id
    for permission_id in permission_ids.values():
        connection.execute(
            pg_insert(role_permissions)
            .values(role_id=role, permission_id=permission_id)
            .on_conflict_do_nothing(index_elements=["role_id", "permission_id"])
        )
    existing = connection.execute(
        select(assignments.c.id).where(
            assignments.c.user_id == user_id,
            assignments.c.role_id == role,
            assignments.c.scope_type == "platform",
            assignments.c.scope_id == "*",
        )
    ).scalar_one_or_none()
    if existing is not None:
        audit(
            connection,
            actor_user_id,
            audit_event,
            "succeeded",
            now,
            target=user_id,
            details={"assignment": "existing"},
        )
        return existing
    assignment_id = uuid4()
    connection.execute(
        insert(assignments).values(
            id=assignment_id,
            user_id=user_id,
            role_id=role,
            scope_type="platform",
            scope_id="*",
            created_at=now,
        )
    )
    audit(connection, actor_user_id, audit_event, "succeeded", now, target=user_id)
    return assignment_id
