"""Small persisted permission vocabulary and fail-closed evaluator."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    and_,
    func,
    insert,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .identity import identity_metadata, memberships, organizations, people, users

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from sqlalchemy.engine import Connection

authorization_metadata = identity_metadata
roles = Table(
    "application_roles",
    authorization_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("name", String(80), nullable=False, unique=True),
    Column("organization_id", Uuid(as_uuid=True)),
    Column("display_name", String(160)),
    Column("description", String(2000)),
    Column("scope_type", String(24), nullable=False, server_default="platform"),
    Column("status", String(16), nullable=False, server_default="active"),
    Column("revision", Integer, nullable=False, server_default="1"),
    Column("created_by", Uuid(as_uuid=True)),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
    Column("archived_at", DateTime(timezone=True)),
    ForeignKeyConstraint(
        ["organization_id"],
        ["organizations.id"],
        name="fk_application_roles_organization",
        ondelete="RESTRICT",
    ),
    ForeignKeyConstraint(
        ["created_by"],
        ["application_users.id"],
        name="fk_application_roles_creator",
        ondelete="RESTRICT",
    ),
    CheckConstraint(
        "scope_type IN ('platform','organization','workspace','project','resource','team')",
        name="ck_application_roles_scope",
    ),
    CheckConstraint("status IN ('active','archived')", name="ck_application_roles_status"),
)
permissions = Table(
    "application_permissions",
    authorization_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("name", String(100), nullable=False, unique=True),
    Column("delegable", Boolean, nullable=False, server_default="false"),
    Column("restricted", Boolean, nullable=False, server_default="false"),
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
    Column(
        "granted_by", Uuid(as_uuid=True), ForeignKey("application_users.id", ondelete="RESTRICT")
    ),
    Column("revoked_at", DateTime(timezone=True)),
    Column("valid_from", DateTime(timezone=True)),
    Column("valid_until", DateTime(timezone=True)),
    CheckConstraint(
        "scope_type IN ('platform','organization','workspace','project','resource')",
        name="ck_application_assignment_scope",
    ),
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
Index(
    "uq_application_roles_org_name",
    roles.c.organization_id,
    roles.c.name,
    unique=True,
    postgresql_where=roles.c.organization_id.is_not(None),
)


def applicable_permissions(connection: Connection, user_id: UUID) -> list[str]:
    current_time = func.statement_timestamp()
    rows = connection.execute(
        select(permissions.c.name)
        .select_from(
            assignments.join(
                role_permissions, assignments.c.role_id == role_permissions.c.role_id
            ).join(permissions, permissions.c.id == role_permissions.c.permission_id)
        )
        .join(roles, roles.c.id == assignments.c.role_id)
        .join(users, users.c.id == assignments.c.user_id)
        .where(
            assignments.c.user_id == user_id,
            assignments.c.scope_type == "platform",
            assignments.c.scope_id == "*",
            assignments.c.revoked_at.is_(None),
            or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= current_time),
            or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= current_time),
            roles.c.status == "active",
            users.c.active.is_(True),
        )
    ).scalars()
    return sorted(set(rows))


def allowed(connection: Connection, user_id: UUID, permission: str) -> bool:
    return permission in applicable_permissions(connection, user_id)


def effective_scoped_grants(
    connection: Connection,
    scope_type: str,
    scope_id: str,
    *,
    user_id: UUID | None = None,
    evaluated_at: datetime | None = None,
) -> list[dict[str, object]]:
    """Resolve effective grants and their assignment provenance using policy rules."""
    current_time = evaluated_at or func.statement_timestamp()
    query = (
        select(
            assignments.c.user_id,
            assignments.c.id.label("assignment_id"),
            assignments.c.scope_type,
            assignments.c.scope_id,
            assignments.c.valid_from,
            assignments.c.valid_until,
            roles.c.id.label("role_id"),
            roles.c.name.label("role_code"),
            roles.c.display_name.label("role_display_name"),
            permissions.c.name.label("permission_code"),
        )
        .select_from(
            assignments.join(
                role_permissions, assignments.c.role_id == role_permissions.c.role_id
            ).join(permissions, permissions.c.id == role_permissions.c.permission_id)
        )
        .join(roles, roles.c.id == assignments.c.role_id)
        .outerjoin(people, people.c.application_user_id == assignments.c.user_id)
        .outerjoin(users, users.c.id == assignments.c.user_id)
        .outerjoin(
            memberships,
            and_(
                assignments.c.scope_type == "organization",
                assignments.c.scope_id == memberships.c.organization_id.cast(String),
                memberships.c.person_id == people.c.id,
            ),
        )
        .outerjoin(organizations, organizations.c.id == memberships.c.organization_id)
        .where(
            assignments.c.revoked_at.is_(None),
            or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= current_time),
            or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= current_time),
            assignments.c.scope_type == scope_type,
            assignments.c.scope_id.in_([scope_id, "*"]),
            roles.c.status == "active",
            (assignments.c.scope_type != "organization")
            | (
                (people.c.status == "active")
                & (users.c.active.is_(True))
                & (organizations.c.status == "active")
                & (memberships.c.status == "active")
                & (memberships.c.starts_on.is_(None) | (memberships.c.starts_on <= current_time))
                & (memberships.c.ends_on.is_(None) | (memberships.c.ends_on >= current_time))
            ),
        )
        .order_by(assignments.c.user_id, permissions.c.name, roles.c.id, assignments.c.id)
    )
    if user_id is not None:
        query = query.where(assignments.c.user_id == user_id)
    return [dict(row) for row in connection.execute(query).mappings()]


def scoped_permissions(
    connection: Connection, user_id: UUID, scope_type: str, scope_id: str
) -> list[str]:
    grants = effective_scoped_grants(connection, scope_type, scope_id, user_id=user_id)
    return sorted({str(grant["permission_code"]) for grant in grants})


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
    for permission_name in ROLE_PERMISSIONS.get(role_name, ()):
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
    granted_by: UUID | None = None,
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
            granted_by=granted_by,
        )
        .on_conflict_do_update(
            constraint="uq_application_role_assignment",
            set_={"revoked_at": None, "granted_by": granted_by, "created_at": now},
        )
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
