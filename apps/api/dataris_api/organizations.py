"""Organization directory, membership lifecycle, and scoped role operations."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import and_, exists, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from .authorization import (
    allowed,
    applicable_permissions,
    assign_scoped_role,
    assignments,
    effective_scoped_grants,
    permissions,
    role_permissions,
    roles,
    scoped_permissions,
)
from .identity import (
    audit,
    audit_events,
    memberships,
    organizational_unit_memberships,
    organizational_units,
    organizations,
    people,
    team_memberships,
    teams,
    users,
)

router = APIRouter(prefix="/api/v1")


def authenticate_request(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(authenticate_request))


class OrganizationInput(BaseModel):
    code: str = Field(min_length=2, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    display_name: str = Field(min_length=1, max_length=255)
    original_name: str | None = Field(default=None, max_length=255)
    alternate_name: str | None = Field(default=None, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    organization_type: str = "other"
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    website: str | None = Field(default=None, max_length=2048)


class PersonInput(BaseModel):
    display_name: str = Field(min_length=1, max_length=255)
    given_name: str | None = Field(default=None, max_length=120)
    family_name: str | None = Field(default=None, max_length=120)
    preferred_name: str | None = Field(default=None, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=40)
    preferred_language: str | None = Field(default=None, max_length=16)


class SelfProfileInput(BaseModel):
    preferred_name: str | None = Field(default=None, max_length=255)
    preferred_language: str | None = Field(default=None, max_length=16)


class MembershipInput(BaseModel):
    person_id: UUID
    membership_type: str = Field(default="employee", max_length=32)
    job_title: str | None = Field(default=None, max_length=160)
    employee_code: str | None = Field(default=None, max_length=80)


class RoleInput(BaseModel):
    code: str = Field(min_length=2, max_length=80, pattern=r"^[a-z][a-z0-9_-]*$")
    display_name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    permission_codes: list[str] = Field(default_factory=list, max_length=100)
    revision: int | None = Field(default=None, ge=1)


class RolePermissionProposal(BaseModel):
    permission_codes: list[str] = Field(max_length=100)
    revision: int | None = Field(default=None, ge=1)


class RoleMetadataInput(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    revision: int = Field(ge=1)


class UnitInput(BaseModel):
    code: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    name: str = Field(min_length=1, max_length=255)
    parent_id: UUID | None = None
    description: str | None = Field(default=None, max_length=4000)
    unit_type: str | None = Field(default=None, max_length=80)
    display_order: int = 0


class TeamInput(BaseModel):
    code: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")
    name: str = Field(min_length=1, max_length=255)
    category: str = Field(min_length=1, max_length=80)
    unit_id: UUID | None = None
    description: str | None = Field(default=None, max_length=4000)
    purpose: str | None = Field(default=None, max_length=4000)


class UnitUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    code: str | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$"
    )
    description: str | None = Field(default=None, max_length=4000)
    unit_type: str | None = Field(default=None, max_length=80)
    parent_id: UUID | None = None
    display_order: int | None = None
    revision: datetime


class TeamUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, min_length=1, max_length=80)
    unit_id: UUID | None = None
    description: str | None = Field(default=None, max_length=4000)
    purpose: str | None = Field(default=None, max_length=4000)
    starts_on: datetime | None = None
    expected_end_on: datetime | None = None
    revision: datetime


class UnitLeadershipInput(BaseModel):
    membership_id: UUID | None
    revision: datetime


class UnitPlacementInput(BaseModel):
    membership_id: UUID
    is_primary: bool = False
    responsibility: str | None = Field(default=None, max_length=120)
    unit_title: str | None = Field(default=None, max_length=160)
    revision: datetime | None = None


class UnitTransferInput(BaseModel):
    membership_id: UUID
    destination_unit_id: UUID
    reason: str | None = Field(default=None, max_length=2000)
    revision: datetime | None = None


def _session(request: Request) -> UUID:
    return request.state.session["user_id"]


def _permission(request: Request, permission: str, organization_id: UUID | None = None):
    actor = _session(request)
    with request.app.state.engine.connect() as connection:
        ok = allowed(connection, actor, permission)
        if organization_id is not None:
            ok = ok or permission in scoped_permissions(
                connection, actor, "organization", str(organization_id)
            )
    if not ok:
        raise HTTPException(403, "Permission denied")


def _require_permission(connection, actor: UUID, permission: str, organization_id: UUID) -> None:
    if not allowed(connection, actor, permission) and permission not in scoped_permissions(
        connection, actor, "organization", str(organization_id)
    ):
        raise HTTPException(403, "Permission denied")


def _audit(connection, actor, event, resource_type, resource_id, scope_id=None, details=None):
    audit(
        connection,
        actor,
        event,
        "succeeded",
        datetime.now(UTC),
        resource_type=resource_type,
        resource_id=str(resource_id),
        scope_id=str(scope_id) if scope_id else None,
        details=jsonable_encoder(details) if details is not None else None,
    )


def _audit_details(connection, actor, event, resource_type, resource_id, scope_id, details):
    audit(
        connection,
        actor,
        event,
        "succeeded",
        datetime.now(UTC),
        resource_type=resource_type,
        resource_id=str(resource_id),
        scope_id=str(scope_id) if scope_id else None,
        details=jsonable_encoder(details),
    )


def _lock_organization(connection, organization_id: UUID) -> None:
    found = connection.execute(
        select(organizations.c.id).where(organizations.c.id == organization_id).with_for_update()
    ).scalar_one_or_none()
    if found is None:
        raise HTTPException(404, "Organization not found")


def _effective_admin_user_ids(connection, organization_id: UUID, now: datetime) -> set[UUID]:
    rows = connection.execute(
        select(people.c.application_user_id)
        .select_from(assignments)
        .join(roles, roles.c.id == assignments.c.role_id)
        .join(role_permissions, role_permissions.c.role_id == roles.c.id)
        .join(permissions, permissions.c.id == role_permissions.c.permission_id)
        .join(people, people.c.application_user_id == assignments.c.user_id)
        .join(users, users.c.id == assignments.c.user_id)
        .join(memberships, memberships.c.person_id == people.c.id)
        .join(organizations, organizations.c.id == memberships.c.organization_id)
        .where(
            memberships.c.organization_id == organization_id,
            memberships.c.status == "active",
            or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= now),
            or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= now),
            people.c.status == "active",
            users.c.active.is_(True),
            organizations.c.status == "active",
            assignments.c.scope_type == "organization",
            assignments.c.scope_id == str(organization_id),
            assignments.c.revoked_at.is_(None),
            or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= now),
            or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= now),
            permissions.c.name == "organization:roles:assign_admin",
            roles.c.status == "active",
            or_(roles.c.archived_at.is_(None), roles.c.archived_at > now),
        )
    ).scalars()
    return set(rows)


def _ensure_administrator_remains(
    connection, organization_id: UUID, now: datetime, *, excluded_user_ids: set[UUID] | None = None
) -> None:
    remaining = _effective_admin_user_ids(connection, organization_id, now) - (
        excluded_user_ids or set()
    )
    if not remaining:
        raise HTTPException(409, "Cannot remove the last active organization administrator")


def _organization_origins(connection, organization_id: UUID, now):
    """Return effective organization grants, grouped by member and permission."""
    grouped = {}
    grants = effective_scoped_grants(
        connection, "organization", str(organization_id), evaluated_at=now
    )
    for grant in grants:
        key = (grant["user_id"], grant["permission_code"])
        grouped.setdefault(key, []).append(
            {
                "assignment_id": grant["assignment_id"],
                "origin_type": "role_assignment",
                "role_id": grant["role_id"],
                "role_code": grant["role_code"],
                "role_display_name": grant["role_display_name"],
                "scope_type": grant["scope_type"],
                "scope_id": grant["scope_id"],
                "valid_from": grant["valid_from"],
                "valid_until": grant["valid_until"],
            }
        )
    return grouped


def _effective_permission_origins(connection, organization_id: UUID, user_id: UUID, now):
    grouped = _organization_origins(connection, organization_id, now)
    return [
        {
            "permission_code": code,
            "scope_type": "organization",
            "scope_id": str(organization_id),
            "origins": origins,
        }
        for (member_id, code), origins in sorted(grouped.items(), key=lambda item: item[0][1])
        if member_id == user_id
    ]


def _delegated_permissions(connection, actor: UUID, organization_id: UUID) -> dict[str, UUID]:
    current_time = func.statement_timestamp()
    platform_authorized = allowed(connection, actor, "instance:admin")
    if platform_authorized:
        rows = connection.execute(
            select(permissions.c.name, permissions.c.id).where(
                permissions.c.name.like("organization:%")
            )
        )
        return {row.name: row.id for row in rows}
    rows = connection.execute(
        select(permissions.c.name, permissions.c.id)
        .join(role_permissions, role_permissions.c.permission_id == permissions.c.id)
        .join(roles, roles.c.id == role_permissions.c.role_id)
        .join(assignments, assignments.c.role_id == roles.c.id)
        .where(
            assignments.c.user_id == actor,
            assignments.c.scope_type == "organization",
            assignments.c.scope_id == str(organization_id),
            assignments.c.revoked_at.is_(None),
            or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= current_time),
            or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= current_time),
            roles.c.status == "active",
            permissions.c.name.like("organization:%"),
            permissions.c.delegable.is_(True),
            permissions.c.restricted.is_(False),
            memberships.c.organization_id == organization_id,
            memberships.c.status == "active",
            or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= current_time),
            or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= current_time),
            people.c.status == "active",
            users.c.active.is_(True),
            organizations.c.status == "active",
        )
        .join(people, people.c.application_user_id == assignments.c.user_id)
        .join(users, users.c.id == assignments.c.user_id)
        .join(memberships, memberships.c.person_id == people.c.id)
        .join(organizations, organizations.c.id == memberships.c.organization_id)
    )
    return {row.name: row.id for row in rows}


@router.get("/organizations")
def list_organizations(
    request: Request, search: str | None = None, limit: int = Query(50, ge=1, le=100)
):
    actor = _session(request)
    with request.app.state.engine.connect() as connection:
        if allowed(connection, actor, "organization:read"):
            query = select(organizations).where(organizations.c.status == "active")
        else:
            query = (
                select(organizations)
                .join(memberships, memberships.c.organization_id == organizations.c.id)
                .join(people, people.c.id == memberships.c.person_id)
                .where(
                    people.c.application_user_id == actor,
                    memberships.c.status == "active",
                    organizations.c.status == "active",
                )
            )
        if search:
            query = query.where(organizations.c.display_name.ilike(f"%{search}%"))
        return [
            dict(row)
            for row in connection.execute(
                query.order_by(organizations.c.display_name).limit(limit)
            ).mappings()
        ]


@router.post("/organizations", status_code=201)
def create_organization(payload: OrganizationInput, request: Request):
    actor = _session(request)
    _permission(request, "organization:create")
    identity, now = uuid4(), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        values = payload.model_dump() | {
            "id": identity,
            "created_by": actor,
            "created_at": now,
            "updated_at": now,
        }
        connection.execute(insert(organizations).values(**values))
        _audit(connection, actor, "organization.create", "organization", identity)
    return {
        "id": identity,
        **payload.model_dump(),
        "status": "active",
        "created_at": now,
        "updated_at": now,
    }


@router.get("/organizations/{organization_id}")
def get_organization(organization_id: UUID, request: Request):
    _permission(request, "organization:read", organization_id)
    with request.app.state.engine.connect() as connection:
        row = (
            connection.execute(
                select(organizations).where(
                    organizations.c.id == organization_id, organizations.c.status == "active"
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        raise HTTPException(404, "Organization not found")
    return dict(row)


@router.patch("/organizations/{organization_id}")
def update_organization(organization_id: UUID, payload: OrganizationInput, request: Request):
    _permission(request, "organization:update", organization_id)
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        result = connection.execute(
            update(organizations)
            .where(organizations.c.id == organization_id, organizations.c.status == "active")
            .values(**payload.model_dump(), updated_at=now)
        )
        if not result.rowcount:
            raise HTTPException(404, "Organization not found")
        _audit(
            connection,
            _session(request),
            "organization.update",
            "organization",
            organization_id,
            organization_id,
        )
        return dict(
            connection.execute(select(organizations).where(organizations.c.id == organization_id))
            .mappings()
            .one()
        )


@router.post("/organizations/{organization_id}/archive")
def archive_organization(organization_id: UUID, request: Request):
    _permission(request, "organization:archive", organization_id)
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        result = connection.execute(
            update(organizations)
            .where(organizations.c.id == organization_id, organizations.c.status == "active")
            .values(status="archived", archived_at=now, updated_at=now)
        )
        if not result.rowcount:
            raise HTTPException(404, "Organization not found")
        _audit(
            connection,
            _session(request),
            "organization.archive",
            "organization",
            organization_id,
            organization_id,
        )
    return {"status": "archived"}


@router.post("/organizations/{organization_id}/restore")
def restore_organization(organization_id: UUID, request: Request):
    _permission(request, "organization:update", organization_id)
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        result = connection.execute(
            update(organizations)
            .where(organizations.c.id == organization_id, organizations.c.status == "archived")
            .values(status="active", archived_at=None, updated_at=now)
        )
        if not result.rowcount:
            raise HTTPException(404, "Organization not found")
        _audit(
            connection,
            _session(request),
            "organization.restore",
            "organization",
            organization_id,
            organization_id,
        )
    return {"status": "active"}


@router.post("/organizations/{organization_id}/people", status_code=201)
def create_person(organization_id: UUID, payload: PersonInput, request: Request):
    _permission(request, "organization:members:manage", organization_id)
    identity, now, actor = uuid4(), datetime.now(UTC), _session(request)
    with request.app.state.engine.begin() as connection:
        exists = connection.execute(
            select(organizations.c.id).where(
                organizations.c.id == organization_id, organizations.c.status == "active"
            )
        ).scalar_one_or_none()
        if exists is None:
            raise HTTPException(404, "Organization not found")
        connection.execute(
            insert(people).values(
                id=identity,
                created_by=actor,
                created_at=now,
                updated_at=now,
                **payload.model_dump(),
            )
        )
    return {"id": identity, **payload.model_dump(), "application_user_id": None}


@router.get("/people/me")
def get_own_profile(request: Request):
    actor = _session(request)
    with request.app.state.engine.connect() as connection:
        row = (
            connection.execute(select(people).where(people.c.application_user_id == actor))
            .mappings()
            .one_or_none()
        )
        if row is None:
            user = connection.execute(select(users).where(users.c.id == actor)).mappings().one()
            return {"id": None, "display_name": user["display_name"], "application_user_id": actor}
        return {key: value for key, value in dict(row).items() if key not in {"email", "phone"}}


@router.patch("/people/me")
def update_own_profile(payload: SelfProfileInput, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        result = connection.execute(
            update(people)
            .where(people.c.application_user_id == actor)
            .values(**payload.model_dump(), updated_at=now)
        )
        if not result.rowcount:
            raise HTTPException(404, "Person profile not found")
    return {"status": "updated"}


@router.get("/organizations/{organization_id}/people")
def search_people(
    organization_id: UUID,
    request: Request,
    search: str = Query(min_length=1, max_length=120),
    limit: int = Query(20, ge=1, le=50),
):
    _permission(request, "organization:people:search", organization_id)
    with request.app.state.engine.connect() as connection:
        rows = connection.execute(
            select(people.c.id, people.c.display_name)
            .join(memberships, memberships.c.person_id == people.c.id)
            .where(
                memberships.c.organization_id == organization_id,
                memberships.c.status == "active",
                people.c.display_name.ilike(f"%{search}%"),
            )
            .order_by(people.c.display_name)
            .limit(limit)
        ).mappings()
        return [dict(row) for row in rows]


@router.get("/organizations/{organization_id}/members")
def list_members(organization_id: UUID, request: Request, limit: int = Query(50, ge=1, le=100)):
    _permission(request, "organization:members:read", organization_id)
    actor = _session(request)
    with request.app.state.engine.connect() as connection:
        rows = connection.execute(
            select(
                memberships.c.id,
                memberships.c.organization_id,
                memberships.c.person_id,
                memberships.c.status,
                memberships.c.membership_type,
                memberships.c.job_title,
                memberships.c.created_at,
                people.c.display_name,
            )
            .join(people, people.c.id == memberships.c.person_id)
            .where(
                memberships.c.organization_id == organization_id, memberships.c.status != "ended"
            )
            .order_by(people.c.display_name)
            .limit(limit)
        ).mappings()
        protected = "organization:membership:details:read" in scoped_permissions(
            connection, actor, "organization", str(organization_id)
        ) or allowed(connection, actor, "organization:membership:details:read")
        return [
            dict(row)
            | (
                {
                    "employee_code": connection.execute(
                        select(memberships.c.employee_code).where(memberships.c.id == row["id"])
                    ).scalar_one()
                }
                if protected
                else {}
            )
            for row in rows
        ]


@router.post("/organizations/{organization_id}/members", status_code=201)
def create_membership(organization_id: UUID, payload: MembershipInput, request: Request):
    _permission(request, "organization:members:manage", organization_id)
    actor, identity, now = _session(request), uuid4(), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        connection.execute(
            select(organizations.c.id)
            .where(organizations.c.id == organization_id)
            .with_for_update()
        ).scalar_one_or_none() or (_ for _ in ()).throw(
            HTTPException(404, "Organization not found")
        )
        if (
            connection.execute(
                select(people.c.id).where(people.c.id == payload.person_id)
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Person not found")
        existing = connection.execute(
            select(memberships.c.id, memberships.c.status)
            .where(
                memberships.c.organization_id == organization_id,
                memberships.c.person_id == payload.person_id,
            )
            .with_for_update()
        ).one_or_none()
        if existing and existing.status != "ended":
            raise HTTPException(409, "Person already has a current membership")
        if existing:
            connection.execute(
                update(memberships)
                .where(memberships.c.id == existing.id)
                .values(
                    status="active",
                    ends_on=None,
                    updated_at=now,
                    membership_type=payload.membership_type,
                    job_title=payload.job_title,
                    employee_code=payload.employee_code,
                )
            )
            identity = existing.id
        else:
            connection.execute(
                insert(memberships).values(
                    id=identity,
                    organization_id=organization_id,
                    person_id=payload.person_id,
                    status="active",
                    starts_on=now,
                    created_by=actor,
                    created_at=now,
                    updated_at=now,
                    **payload.model_dump(),
                )
            )
        _audit(connection, actor, "membership.create", "membership", identity, organization_id)
    return {
        "id": identity,
        "organization_id": organization_id,
        "person_id": payload.person_id,
        "status": "active",
    }


@router.patch("/organizations/{organization_id}/members/{membership_id}")
def update_membership(
    organization_id: UUID, membership_id: UUID, payload: MembershipInput, request: Request
):
    _permission(request, "organization:members:manage", organization_id)
    with request.app.state.engine.begin() as connection:
        result = connection.execute(
            update(memberships)
            .where(
                memberships.c.id == membership_id,
                memberships.c.organization_id == organization_id,
                memberships.c.status.in_(["active", "pending", "suspended"]),
            )
            .values(**payload.model_dump(), updated_at=datetime.now(UTC))
        )
        if not result.rowcount:
            raise HTTPException(404, "Membership not found")
    return {"id": membership_id, "status": "updated"}


def _transition(
    organization_id: UUID, membership_id: UUID, request: Request, status: str, permission: str
):
    _permission(request, permission, organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        now = datetime.now(UTC)
        _require_permission(connection, actor, permission, organization_id)
        row = (
            connection.execute(
                select(memberships)
                .where(
                    memberships.c.id == membership_id,
                    memberships.c.organization_id == organization_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Membership not found")
        if row["status"] == "active" and status != "active":
            target_user = connection.execute(
                select(people.c.application_user_id).where(people.c.id == row["person_id"])
            ).scalar_one_or_none()
            if target_user in _effective_admin_user_ids(connection, organization_id, now):
                _ensure_administrator_remains(
                    connection, organization_id, now, excluded_user_ids={target_user}
                )
        end = now if status == "ended" else None
        if status == "active" and row["status"] != "active":
            connection.execute(
                update(assignments)
                .where(
                    assignments.c.user_id
                    == select(people.c.application_user_id)
                    .where(people.c.id == row["person_id"])
                    .scalar_subquery(),
                    assignments.c.scope_type == "organization",
                    assignments.c.scope_id == str(organization_id),
                    assignments.c.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
        connection.execute(
            update(memberships)
            .where(memberships.c.id == membership_id)
            .values(status=status, ends_on=end, updated_at=now)
        )
        _audit(
            connection, actor, f"membership.{status}", "membership", membership_id, organization_id
        )
    return {"id": membership_id, "status": status}


@router.post("/organizations/{organization_id}/members/{membership_id}/suspend")
def suspend_membership(organization_id: UUID, membership_id: UUID, request: Request):
    return _transition(
        organization_id, membership_id, request, "suspended", "organization:members:suspend"
    )


@router.post("/organizations/{organization_id}/members/{membership_id}/reactivate")
def reactivate_membership(organization_id: UUID, membership_id: UUID, request: Request):
    return _transition(
        organization_id, membership_id, request, "active", "organization:members:manage"
    )


@router.post("/organizations/{organization_id}/members/{membership_id}/end")
def end_membership(organization_id: UUID, membership_id: UUID, request: Request):
    return _transition(organization_id, membership_id, request, "ended", "organization:members:end")


@router.get("/organizations/{organization_id}/members/{membership_id}")
def get_membership(organization_id: UUID, membership_id: UUID, request: Request):
    actor = _session(request)
    _permission(request, "organization:members:read", organization_id)
    with request.app.state.engine.connect() as connection:
        row = (
            connection.execute(
                select(memberships).where(
                    memberships.c.id == membership_id,
                    memberships.c.organization_id == organization_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        protected = allowed(connection, actor, "organization:membership:details:read") or (
            "organization:membership:details:read"
            in scoped_permissions(connection, actor, "organization", str(organization_id))
        )
    if row is None:
        raise HTTPException(404, "Membership not found")
    details = dict(row)
    if not protected:
        details.pop("employee_code", None)
    return details


@router.get("/organizations/{organization_id}/roles")
def list_roles(
    organization_id: UUID,
    request: Request,
    status: str = Query("active", pattern="^(active|archived|all)$"),
    role_type: str = Query("all", alias="type", pattern="^(system|custom|all)$"),
    scope_type: str | None = None,
    search: str | None = Query(None, max_length=120),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    _permission(request, "organization:roles:read", organization_id)
    with request.app.state.engine.connect() as connection:
        query = select(roles).where(
            or_(
                roles.c.organization_id == organization_id,
                roles.c.name.in_(
                    (
                        "organization_admin",
                        "organization_manager",
                        "organization_member",
                        "organization_viewer",
                    )
                ),
            )
        )
        if status != "all":
            query = query.where(roles.c.status == status)
        if role_type == "custom":
            query = query.where(roles.c.organization_id == organization_id)
        elif role_type == "system":
            query = query.where(roles.c.organization_id.is_(None))
        if scope_type:
            query = query.where(roles.c.scope_type == scope_type)
        if search:
            query = query.where(
                or_(
                    roles.c.name.ilike(f"%{search}%"),
                    roles.c.display_name.ilike(f"%{search}%"),
                )
            )
        return [
            dict(row)
            for row in connection.execute(
                query.order_by(roles.c.name, roles.c.id).limit(limit).offset(offset)
            ).mappings()
        ]


@router.get("/organizations/{organization_id}/roles/{role_id}")
def get_role(organization_id: UUID, role_id: UUID, request: Request):
    _permission(request, "organization:roles:read", organization_id)
    with request.app.state.engine.connect() as connection:
        role = (
            connection.execute(
                select(roles).where(
                    roles.c.id == role_id,
                    or_(
                        roles.c.organization_id == organization_id,
                        roles.c.name.in_(
                            (
                                "organization_admin",
                                "organization_manager",
                                "organization_member",
                                "organization_viewer",
                            )
                        ),
                    ),
                )
            )
            .mappings()
            .one_or_none()
        )
        if role is None:
            raise HTTPException(404, "Role not found")
        codes = (
            connection.execute(
                select(permissions.c.name)
                .join(role_permissions, role_permissions.c.permission_id == permissions.c.id)
                .where(role_permissions.c.role_id == role_id)
                .order_by(permissions.c.name)
            )
            .scalars()
            .all()
        )
        return dict(role) | {"permission_codes": codes}


@router.get("/organizations/{organization_id}/permissions")
def permission_catalog(organization_id: UUID, request: Request):
    actor = _session(request)
    _permission(request, "organization:roles:read", organization_id)
    with request.app.state.engine.connect() as connection:
        delegated = _delegated_permissions(connection, actor, organization_id)
        effective = set(scoped_permissions(connection, actor, "organization", str(organization_id)))
        rows = connection.execute(
            select(permissions)
            .where(permissions.c.name.like("organization:%"))
            .order_by(permissions.c.name)
        ).mappings()
        return [
            {
                "code": row["name"],
                "domain": row["name"].split(":", 1)[0],
                "label_key": row["name"],
                "description_key": f"{row['name']}.description",
                "scope_types": ["organization"],
                "delegable": row["delegable"],
                "existing": True,
                "visible": True,
                "assignable": row["name"] in delegated,
                "effective": row["name"] in effective,
            }
            for row in rows
        ]


@router.post("/organizations/{organization_id}/roles", status_code=201)
def create_role(organization_id: UUID, payload: RoleInput, request: Request):
    _permission(request, "organization:roles:manage", organization_id)
    actor, now, role_id = _session(request), datetime.now(UTC), uuid4()
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:roles:manage", organization_id)
        catalog = _delegated_permissions(connection, actor, organization_id)
        known = set(connection.execute(select(permissions.c.name)).scalars())
        if len(set(payload.permission_codes)) != len(payload.permission_codes) or any(
            code not in known for code in payload.permission_codes
        ):
            raise HTTPException(422, "Unsupported permission code")
        if any(code not in catalog for code in payload.permission_codes):
            raise HTTPException(403, "Cannot delegate permissions beyond your authority")
        if payload.code in {
            "organization_admin",
            "organization_manager",
            "organization_member",
            "organization_viewer",
        }:
            raise HTTPException(409, "Protected system role name")
        connection.execute(
            insert(roles).values(
                id=role_id,
                name=payload.code,
                organization_id=organization_id,
                display_name=payload.display_name,
                description=payload.description,
                scope_type="organization",
                status="active",
                revision=1,
                created_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
        if payload.permission_codes:
            connection.execute(
                insert(role_permissions),
                [
                    {"role_id": role_id, "permission_id": catalog[code]}
                    for code in payload.permission_codes
                ],
            )
        _audit(connection, actor, "role.create", "role", role_id, organization_id)
    return {
        "id": role_id,
        "code": payload.code,
        "display_name": payload.display_name,
        "permission_codes": payload.permission_codes,
        "revision": 1,
    }


@router.post("/organizations/{organization_id}/roles/{role_id}/duplicate", status_code=201)
def duplicate_role(organization_id: UUID, role_id: UUID, payload: RoleInput, request: Request):
    _permission(request, "organization:roles:manage", organization_id)
    actor, now, new_id = _session(request), datetime.now(UTC), uuid4()
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:roles:manage", organization_id)
        source = (
            connection.execute(
                select(roles).where(
                    roles.c.id == role_id,
                    roles.c.status == "active",
                    or_(
                        roles.c.organization_id == organization_id,
                        roles.c.name.in_(
                            (
                                "organization_admin",
                                "organization_manager",
                                "organization_member",
                                "organization_viewer",
                            )
                        ),
                    ),
                )
            )
            .mappings()
            .one_or_none()
        )
        if source is None:
            raise HTTPException(404, "Role not found")
        catalog = _delegated_permissions(connection, actor, organization_id)
        source_codes = set(
            connection.execute(
                select(permissions.c.name)
                .join(role_permissions, role_permissions.c.permission_id == permissions.c.id)
                .where(role_permissions.c.role_id == role_id)
            ).scalars()
        )
        requested = set(payload.permission_codes) if payload.permission_codes else source_codes
        known = set(connection.execute(select(permissions.c.name)).scalars())
        if len(set(payload.permission_codes)) != len(payload.permission_codes) or requested - known:
            raise HTTPException(422, "Unsupported permission code")
        if requested - set(catalog):
            raise HTTPException(
                403, "Cannot duplicate permissions beyond your delegation authority"
            )
        connection.execute(
            insert(roles).values(
                id=new_id,
                name=payload.code,
                organization_id=organization_id,
                display_name=payload.display_name,
                description=payload.description,
                scope_type="organization",
                status="active",
                revision=1,
                created_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
        if requested:
            ids = dict(
                connection.execute(
                    select(permissions.c.name, permissions.c.id).where(
                        permissions.c.name.in_(requested)
                    )
                ).all()
            )
            connection.execute(
                insert(role_permissions),
                [{"role_id": new_id, "permission_id": ids[name]} for name in sorted(requested)],
            )
        _audit(connection, actor, "role.duplicate", "role", new_id, organization_id)
    return {
        "id": new_id,
        "code": payload.code,
        "permission_codes": sorted(requested),
        "revision": 1,
    }


@router.post("/organizations/{organization_id}/roles/{role_id}/archive")
def archive_role(organization_id: UUID, role_id: UUID, request: Request):
    _permission(request, "organization:roles:manage", organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:roles:manage", organization_id)
        role = (
            connection.execute(
                select(roles)
                .where(roles.c.id == role_id, roles.c.organization_id == organization_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if role is None:
            raise HTTPException(404, "Custom role not found")
        count = connection.execute(
            select(func.count())
            .select_from(assignments)
            .where(
                assignments.c.role_id == role_id,
                assignments.c.scope_type == "organization",
                assignments.c.scope_id == str(organization_id),
                assignments.c.revoked_at.is_(None),
                or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= now),
                or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= now),
            )
        ).scalar_one()
        if count:
            raise HTTPException(
                409, {"message": "Role has active assignments", "active_assignment_count": count}
            )
        connection.execute(
            update(roles)
            .where(roles.c.id == role_id)
            .values(
                status="archived", archived_at=now, revision=roles.c.revision + 1, updated_at=now
            )
        )
        _audit_details(
            connection,
            actor,
            "role.archive",
            "role",
            role_id,
            organization_id,
            {
                "before_status": "active",
                "after_status": "archived",
                "before_revision": role["revision"],
                "after_revision": role["revision"] + 1,
            },
        )
    return {"id": role_id, "status": "archived"}


@router.post("/organizations/{organization_id}/roles/{role_id}/restore")
def restore_role(organization_id: UUID, role_id: UUID, request: Request):
    _permission(request, "organization:roles:manage", organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:roles:manage", organization_id)
        archived = connection.execute(
            select(roles.c.revision).where(
                roles.c.id == role_id,
                roles.c.organization_id == organization_id,
                roles.c.status == "archived",
            )
        ).scalar_one_or_none()
        result = connection.execute(
            update(roles)
            .where(
                roles.c.id == role_id,
                roles.c.organization_id == organization_id,
                roles.c.status == "archived",
            )
            .values(
                status="active", archived_at=None, revision=roles.c.revision + 1, updated_at=now
            )
        )
        if not result.rowcount:
            raise HTTPException(404, "Archived custom role not found")
        _audit_details(
            connection,
            actor,
            "role.restore",
            "role",
            role_id,
            organization_id,
            {
                "before_status": "archived",
                "after_status": "active",
                "before_revision": archived,
                "after_revision": archived + 1,
            },
        )
    return {"id": role_id, "status": "active"}


@router.put("/organizations/{organization_id}/roles/{role_id}")
def replace_role(organization_id: UUID, role_id: UUID, payload: RoleInput, request: Request):
    _permission(request, "organization:roles:manage", organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        now = datetime.now(UTC)
        _require_permission(connection, actor, "organization:roles:manage", organization_id)
        role = (
            connection.execute(
                select(roles)
                .where(roles.c.id == role_id, roles.c.organization_id == organization_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if role is None:
            raise HTTPException(404, "Role not found")
        if role["status"] != "active":
            raise HTTPException(409, "Archived role cannot be edited")
        if role["revision"] != payload.revision:
            raise HTTPException(409, "Role revision conflict")
        if payload.code != role["name"]:
            raise HTTPException(409, "Role identity is immutable; edit display metadata instead")
        if payload.code in {
            "organization_admin",
            "organization_manager",
            "organization_member",
            "organization_viewer",
        }:
            raise HTTPException(409, "Protected system role name")
        catalog = _delegated_permissions(connection, actor, organization_id)
        known = set(connection.execute(select(permissions.c.name)).scalars())
        if len(set(payload.permission_codes)) != len(payload.permission_codes) or any(
            code not in known for code in payload.permission_codes
        ):
            raise HTTPException(422, "Unsupported permission code")
        if any(code not in catalog for code in payload.permission_codes):
            raise HTTPException(403, "Cannot delegate permissions beyond your authority")
        if role["name"] in {
            "organization_admin",
            "organization_manager",
            "organization_member",
            "organization_viewer",
        }:
            raise HTTPException(403, "Protected system role cannot be modified")
        removes_admin_authority = (
            "organization:roles:assign_admin" not in payload.permission_codes
            and connection.execute(
                select(role_permissions.c.permission_id)
                .join(permissions, permissions.c.id == role_permissions.c.permission_id)
                .where(
                    role_permissions.c.role_id == role_id,
                    permissions.c.name == "organization:roles:assign_admin",
                )
            ).first()
            is not None
        )
        if removes_admin_authority:
            effective_admins = _effective_admin_user_ids(connection, organization_id, now)
            assigned_users = set(
                connection.execute(
                    select(assignments.c.user_id).where(
                        assignments.c.role_id == role_id,
                        assignments.c.scope_type == "organization",
                        assignments.c.scope_id == str(organization_id),
                        assignments.c.revoked_at.is_(None),
                        or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= now),
                        or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= now),
                    )
                ).scalars()
            )
            _ensure_administrator_remains(
                connection,
                organization_id,
                now,
                excluded_user_ids=effective_admins & assigned_users,
            )
        old_codes = sorted(
            connection.execute(
                select(permissions.c.name)
                .join(role_permissions, role_permissions.c.permission_id == permissions.c.id)
                .where(role_permissions.c.role_id == role_id)
            ).scalars()
        )
        connection.execute(
            update(roles)
            .where(roles.c.id == role_id)
            .values(
                name=payload.code,
                display_name=payload.display_name,
                description=payload.description,
                revision=roles.c.revision + 1,
                updated_at=now,
            )
        )
        connection.execute(role_permissions.delete().where(role_permissions.c.role_id == role_id))
        if payload.permission_codes:
            connection.execute(
                insert(role_permissions),
                [
                    {"role_id": role_id, "permission_id": catalog[code]}
                    for code in payload.permission_codes
                ],
            )
        # Audit records capture the actual replacement without personal data.
        audit(
            connection,
            actor,
            "role.permissions.replace",
            "succeeded",
            now,
            resource_type="role",
            resource_id=str(role_id),
            scope_id=str(organization_id),
            details={
                "before_permissions": old_codes,
                "after_permissions": sorted(payload.permission_codes),
                "added_permissions": sorted(set(payload.permission_codes) - set(old_codes)),
                "removed_permissions": sorted(set(old_codes) - set(payload.permission_codes)),
            },
        )
        return {
            "id": role_id,
            "code": payload.code,
            "permission_codes": payload.permission_codes,
            "revision": role["revision"] + 1,
        }


@router.patch("/organizations/{organization_id}/roles/{role_id}/metadata")
def update_role_metadata(
    organization_id: UUID, role_id: UUID, payload: RoleMetadataInput, request: Request
):
    _permission(request, "organization:roles:manage", organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:roles:manage", organization_id)
        role = (
            connection.execute(
                select(roles)
                .where(roles.c.id == role_id, roles.c.organization_id == organization_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if role is None:
            raise HTTPException(404, "Custom role not found")
        if role["status"] != "active":
            raise HTTPException(409, "Archived role cannot be edited")
        if payload.revision != role["revision"]:
            raise HTTPException(409, "Role revision conflict")
        before = {"display_name": role["display_name"], "description": role["description"]}
        after = {
            "display_name": payload.display_name.strip(),
            "description": payload.description.strip() if payload.description else None,
        }
        if not after["display_name"]:
            raise HTTPException(422, "Role display name cannot be blank")
        connection.execute(
            update(roles)
            .where(roles.c.id == role_id)
            .values(
                display_name=after["display_name"],
                description=after["description"],
                revision=roles.c.revision + 1,
                updated_at=now,
            )
        )
        audit(
            connection,
            actor,
            "role.metadata.update",
            "succeeded",
            now,
            resource_type="role",
            resource_id=str(role_id),
            scope_id=str(organization_id),
            details={
                "before": before,
                "after": after,
                "changed_fields": [key for key in before if before[key] != after[key]],
            },
        )
        return {"id": role_id, "code": role["name"], **after, "revision": role["revision"] + 1}


@router.post("/organizations/{organization_id}/roles/{role_id}/permission-impact")
def role_permission_impact(
    organization_id: UUID,
    role_id: UUID,
    payload: RolePermissionProposal,
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    _permission(request, "organization:roles:manage", organization_id)
    actor = _session(request)
    with request.app.state.engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        now = connection.execute(select(func.statement_timestamp())).scalar_one()
        _require_permission(connection, actor, "organization:roles:manage", organization_id)
        role = (
            connection.execute(
                select(roles).where(
                    roles.c.id == role_id, roles.c.organization_id == organization_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if role is None:
            raise HTTPException(404, "Custom role not found")
        if role["status"] != "active":
            raise HTTPException(409, "Archived role cannot be edited")
        if payload.revision is not None and payload.revision != role["revision"]:
            raise HTTPException(409, "Role revision conflict")
        if len(set(payload.permission_codes)) != len(payload.permission_codes):
            raise HTTPException(422, "Duplicate permission codes")
        catalog = _delegated_permissions(connection, actor, organization_id)
        known = set(connection.execute(select(permissions.c.name)).scalars())
        proposed = set(payload.permission_codes)
        if proposed - known:
            raise HTTPException(422, "Unsupported permission code")
        if proposed - set(catalog):
            raise HTTPException(403, "Cannot delegate permissions beyond your authority")
        current_role_codes = set(
            connection.execute(
                select(permissions.c.name)
                .join(role_permissions, role_permissions.c.permission_id == permissions.c.id)
                .where(role_permissions.c.role_id == role_id)
            ).scalars()
        )
        origins = _organization_origins(connection, organization_id, now)
        assigned_effective = set(
            connection.execute(
                select(assignments.c.user_id)
                .join(roles, roles.c.id == assignments.c.role_id)
                .join(users, users.c.id == assignments.c.user_id)
                .join(people, people.c.application_user_id == users.c.id)
                .join(
                    memberships,
                    and_(
                        memberships.c.person_id == people.c.id,
                        memberships.c.organization_id == organization_id,
                    ),
                )
                .join(organizations, organizations.c.id == memberships.c.organization_id)
                .where(
                    assignments.c.role_id == role_id,
                    assignments.c.scope_type == "organization",
                    assignments.c.scope_id == str(organization_id),
                    assignments.c.revoked_at.is_(None),
                    or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= now),
                    or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= now),
                    users.c.active.is_(True),
                    people.c.status == "active",
                    memberships.c.status == "active",
                    or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= now),
                    or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= now),
                    roles.c.status == "active",
                    or_(roles.c.archived_at.is_(None), roles.c.archived_at > now),
                    organizations.c.status == "active",
                )
            ).scalars()
        )
        affected = assigned_effective
        changes = []
        gain_members, lose_members, retain_members, unchanged_members = set(), set(), set(), set()
        for member in sorted(affected, key=str):
            before = {code for (uid, code) in origins if uid == member}
            other_origin_codes = {
                code
                for (uid, code), member_origins in origins.items()
                if uid == member and any(origin["role_id"] != role_id for origin in member_origins)
            }
            removed_effective = current_role_codes - other_origin_codes
            after = before - removed_effective
            if member in assigned_effective:
                after |= proposed
            gained, lost = sorted(after - before), sorted(before - after)
            if gained:
                gain_members.add(member)
            if lost:
                lose_members.add(member)
            if (current_role_codes - proposed) & other_origin_codes:
                retain_members.add(member)
            if not gained and not lost:
                unchanged_members.add(member)
            changes.append(
                {
                    "user_id": member,
                    "gained_permissions": gained,
                    "lost_permissions": lost,
                    "retained_permissions": sorted(before & after),
                }
            )
        admin_conflict = False
        if (
            "organization:roles:assign_admin" in current_role_codes
            and "organization:roles:assign_admin" not in proposed
        ):
            active_admins = _effective_admin_user_ids(connection, organization_id, now)
            assigned_admins = {
                uid for uid in affected if (uid, "organization:roles:assign_admin") in origins
            }
            admin_conflict = not (active_admins - assigned_admins)
        ordered = sorted(changes, key=lambda row: str(row["user_id"]))
        return {
            "role_id": role_id,
            "current_revision": role["revision"],
            "proposed_additions": sorted(proposed - current_role_codes),
            "proposed_removals": sorted(current_role_codes - proposed),
            "eligible_assigned_members": len(affected),
            "members_gaining": len(gain_members),
            "members_losing": len(lose_members),
            "members_retaining_permissions": len(retain_members),
            "members_unchanged": len(unchanged_members),
            "last_administrator_conflict": admin_conflict,
            "policy_conflicts": (
                ["last_active_organization_administrator"] if admin_conflict else []
            ),
            "evaluation_scope": "effective organization role assignments",
            "uncertainties": [],
            "evaluation_time": now,
            "counts_are_distinct": False,
            "items": ordered[offset : offset + limit],
            "limit": limit,
            "offset": offset,
            "total": len(ordered),
        }


@router.post(
    "/organizations/{organization_id}/members/{membership_id}/roles/{role_name}", status_code=201
)
def grant_role(organization_id: UUID, membership_id: UUID, role_name: str, request: Request):
    _permission(request, "organization:roles:assign", organization_id)
    if role_name not in {
        "organization_admin",
        "organization_manager",
        "organization_member",
        "organization_viewer",
    }:
        raise HTTPException(404, "Role not found")
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        now = datetime.now(UTC)
        _require_permission(connection, actor, "organization:roles:assign", organization_id)
        row = connection.execute(
            select(
                memberships.c.person_id,
                memberships.c.status,
                memberships.c.starts_on,
                memberships.c.ends_on,
            )
            .where(
                memberships.c.id == membership_id, memberships.c.organization_id == organization_id
            )
            .with_for_update()
        ).one_or_none()
        if row is None or row.status != "active":
            raise HTTPException(404, "Active membership not found")
        if (row.starts_on is not None and row.starts_on > now) or (
            row.ends_on is not None and row.ends_on < now
        ):
            raise HTTPException(409, "Membership is outside its validity period")
        user_id = connection.execute(
            select(people.c.application_user_id).where(people.c.id == row.person_id)
        ).scalar_one_or_none()
        if user_id is None:
            raise HTTPException(409, "Membership person has no authenticated account")
        target_person_active = connection.execute(
            select(people.c.status).where(people.c.id == row.person_id)
        ).scalar_one_or_none()
        if target_person_active != "active":
            raise HTTPException(409, "Membership person is inactive")
        target_user_active = connection.execute(
            select(users.c.active).where(users.c.id == user_id)
        ).scalar_one_or_none()
        if not target_user_active:
            raise HTTPException(409, "Membership account is inactive")
        if role_name in {"organization_manager", "organization_admin"}:
            delegated = {
                permission
                for permission in scoped_permissions(
                    connection, actor, "organization", str(organization_id)
                )
                if permission.startswith("organization:")
            }
            target_permissions = {
                "organization:read",
                "organization:members:read",
                "organization:members:manage",
                "organization:members:suspend",
                "organization:members:end",
                "organization:roles:read",
                "organization:roles:assign",
                "organization:roles:revoke",
            }
            if role_name == "organization_admin":
                target_permissions |= {
                    "organization:update",
                    "organization:archive",
                    "organization:membership:details:read",
                    "organization:roles:assign_admin",
                }
            if not target_permissions.issubset(delegated) and not allowed(
                connection, actor, "organization:roles:assign_admin"
            ):
                raise HTTPException(403, "Cannot delegate privileges beyond your authority")
        if (
            role_name == "organization_admin"
            and "organization:roles:assign_admin"
            not in scoped_permissions(connection, actor, "organization", str(organization_id))
            and not allowed(connection, actor, "organization:roles:assign_admin")
        ):
            raise HTTPException(403, "Cannot delegate organization administrator privileges")
        role_id = connection.execute(
            select(roles.c.id).where(roles.c.name == role_name)
        ).scalar_one_or_none()
        if role_id is None:
            raise HTTPException(404, "Role not found")
        assign_scoped_role(
            connection,
            user_id,
            role_name,
            "organization",
            str(organization_id),
            now,
            granted_by=actor,
        )
        connection.execute(
            update(assignments)
            .where(
                assignments.c.user_id == user_id,
                assignments.c.role_id == role_id,
                assignments.c.scope_type == "organization",
                assignments.c.scope_id == str(organization_id),
                assignments.c.revoked_at.is_(None),
            )
            .values(granted_by=actor)
        )
        _audit(
            connection,
            actor,
            "role.grant",
            "membership",
            membership_id,
            organization_id,
            {"role_code": role_name, "before_status": "inactive", "after_status": "active"},
        )
    return {"membership_id": membership_id, "role": role_name, "scope": str(organization_id)}


@router.delete("/organizations/{organization_id}/members/{membership_id}/roles/{role_name}")
def revoke_role(organization_id: UUID, membership_id: UUID, role_name: str, request: Request):
    _permission(request, "organization:roles:revoke", organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        now = datetime.now(UTC)
        _require_permission(connection, actor, "organization:roles:revoke", organization_id)
        person_id = connection.execute(
            select(memberships.c.person_id).where(
                memberships.c.id == membership_id,
                memberships.c.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if person_id is None:
            raise HTTPException(404, "Role assignment not found")
        user_id = connection.execute(
            select(people.c.application_user_id).where(people.c.id == person_id)
        ).scalar_one_or_none()
        role_id = connection.execute(
            select(roles.c.id).where(roles.c.name == role_name)
        ).scalar_one_or_none()
        if user_id is None or role_id is None:
            raise HTTPException(404, "Role assignment not found")
        grants_admin_authority = (
            connection.execute(
                select(role_permissions.c.permission_id)
                .join(permissions, permissions.c.id == role_permissions.c.permission_id)
                .where(
                    role_permissions.c.role_id == role_id,
                    permissions.c.name == "organization:roles:assign_admin",
                )
            ).first()
            is not None
        )
        if grants_admin_authority and user_id in _effective_admin_user_ids(
            connection, organization_id, now
        ):
            _ensure_administrator_remains(
                connection, organization_id, now, excluded_user_ids={user_id}
            )
        result = connection.execute(
            update(assignments)
            .where(
                assignments.c.user_id == user_id,
                assignments.c.role_id == role_id,
                assignments.c.scope_type == "organization",
                assignments.c.scope_id == str(organization_id),
                assignments.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        if not result.rowcount:
            raise HTTPException(404, "Role assignment not found")
        _audit(
            connection,
            actor,
            "role.revoke",
            "membership",
            membership_id,
            organization_id,
            {"role_code": role_name, "before_status": "active", "after_status": "revoked"},
        )
    return {"membership_id": membership_id, "role": role_name, "status": "revoked"}


@router.post(
    "/organizations/{organization_id}/members/{membership_id}/role-assignments/{role_id}",
    status_code=201,
)
def grant_custom_role(organization_id: UUID, membership_id: UUID, role_id: UUID, request: Request):
    _permission(request, "organization:roles:assign", organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:roles:assign", organization_id)
        role = (
            connection.execute(
                select(roles)
                .where(
                    roles.c.id == role_id,
                    roles.c.organization_id == organization_id,
                    roles.c.status == "active",
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if role is None:
            raise HTTPException(404, "Active custom role not found")
        row = connection.execute(
            select(
                memberships.c.person_id,
                memberships.c.status,
                memberships.c.starts_on,
                memberships.c.ends_on,
            )
            .where(
                memberships.c.id == membership_id, memberships.c.organization_id == organization_id
            )
            .with_for_update()
        ).one_or_none()
        if row is None or row.status != "active":
            raise HTTPException(404, "Active membership not found")
        if (row.starts_on is not None and row.starts_on > now) or (
            row.ends_on is not None and row.ends_on < now
        ):
            raise HTTPException(409, "Membership is outside its validity period")
        user_id = connection.execute(
            select(people.c.application_user_id).where(
                people.c.id == row.person_id, people.c.status == "active"
            )
        ).scalar_one_or_none()
        if (
            user_id is None
            or not connection.execute(
                select(users.c.active).where(users.c.id == user_id)
            ).scalar_one_or_none()
        ):
            raise HTTPException(409, "Membership person has no active authenticated account")
        delegated = set(_delegated_permissions(connection, actor, organization_id))
        role_codes = set(
            connection.execute(
                select(permissions.c.name)
                .join(role_permissions, role_permissions.c.permission_id == permissions.c.id)
                .where(role_permissions.c.role_id == role_id)
            ).scalars()
        )
        if role_codes - delegated:
            raise HTTPException(403, "Cannot delegate privileges beyond your authority")
        assign_scoped_role(
            connection,
            user_id,
            role["name"],
            "organization",
            str(organization_id),
            now,
            granted_by=actor,
        )
        _audit(
            connection,
            actor,
            "role.grant",
            "membership",
            membership_id,
            organization_id,
            {"role_id": str(role_id), "before_status": "inactive", "after_status": "active"},
        )
    return {"membership_id": membership_id, "role_id": role_id, "status": "active"}


@router.delete(
    "/organizations/{organization_id}/members/{membership_id}/role-assignments/{role_id}"
)
def revoke_custom_role(organization_id: UUID, membership_id: UUID, role_id: UUID, request: Request):
    _permission(request, "organization:roles:revoke", organization_id)
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:roles:revoke", organization_id)
        row = connection.execute(
            select(memberships.c.person_id).where(
                memberships.c.id == membership_id,
                memberships.c.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        role = (
            connection.execute(
                select(roles)
                .where(
                    roles.c.id == role_id,
                    roles.c.organization_id == organization_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None or role is None:
            raise HTTPException(404, "Role assignment not found")
        user_id = connection.execute(
            select(people.c.application_user_id).where(people.c.id == row)
        ).scalar_one_or_none()
        if user_id is None:
            raise HTTPException(404, "Role assignment not found")
        admin_permission = connection.execute(
            select(role_permissions.c.permission_id)
            .join(permissions, permissions.c.id == role_permissions.c.permission_id)
            .where(
                role_permissions.c.role_id == role_id,
                permissions.c.name == "organization:roles:assign_admin",
            )
        ).first()
        if admin_permission and user_id in _effective_admin_user_ids(
            connection, organization_id, now
        ):
            _ensure_administrator_remains(
                connection, organization_id, now, excluded_user_ids={user_id}
            )
        result = connection.execute(
            update(assignments)
            .where(
                assignments.c.user_id == user_id,
                assignments.c.role_id == role_id,
                assignments.c.scope_type == "organization",
                assignments.c.scope_id == str(organization_id),
                assignments.c.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        if not result.rowcount:
            raise HTTPException(404, "Role assignment not found")
        _audit(
            connection,
            actor,
            "role.revoke",
            "membership",
            membership_id,
            organization_id,
            {"role_id": str(role_id), "before_status": "active", "after_status": "revoked"},
        )
    return {"membership_id": membership_id, "role_id": role_id, "status": "revoked"}


@router.get("/auth/organization-context")
def organization_context(request: Request):
    actor = _session(request)
    with request.app.state.engine.connect() as connection:
        person_id = connection.execute(
            select(people.c.id).where(people.c.application_user_id == actor)
        ).scalar_one_or_none()
        if person_id is None:
            return {"organizations": [], "permissions": []}
        rows = connection.execute(
            select(organizations.c.id, organizations.c.code, organizations.c.display_name)
            .join(memberships, memberships.c.organization_id == organizations.c.id)
            .where(
                memberships.c.person_id == person_id,
                memberships.c.status == "active",
                organizations.c.status == "active",
            )
        ).mappings()
        return {
            "organizations": [dict(row) for row in rows],
            "permissions": applicable_permissions(connection, actor),
        }


@router.get("/organizations/{organization_id}/role-assignments")
def list_role_assignments(
    organization_id: UUID,
    request: Request,
    role_id: UUID | None = None,
    membership_id: UUID | None = None,
    search: str | None = Query(None, max_length=120),
    status: str = Query("active", pattern="^(active|historical|all)$"),
    effective: bool | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    _permission(request, "organization:roles:read", organization_id)
    with request.app.state.engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        now = connection.execute(select(func.statement_timestamp())).scalar_one()
        query = (
            select(
                assignments.c.id,
                assignments.c.user_id,
                memberships.c.id.label("membership_id"),
                people.c.display_name,
                roles.c.id.label("role_id"),
                roles.c.name.label("role"),
                roles.c.display_name.label("role_display_name"),
                assignments.c.scope_type,
                assignments.c.scope_id,
                assignments.c.granted_by,
                assignments.c.created_at,
                assignments.c.valid_from,
                assignments.c.valid_until,
                assignments.c.revoked_at,
                roles.c.status.label("role_status"),
                memberships.c.status.label("membership_status"),
                users.c.active.label("user_active"),
                people.c.status.label("person_status"),
                organizations.c.status.label("organization_status"),
            )
            .join(roles, roles.c.id == assignments.c.role_id)
            .join(users, users.c.id == assignments.c.user_id)
            .join(people, people.c.application_user_id == users.c.id)
            .join(
                memberships,
                and_(
                    memberships.c.person_id == people.c.id,
                    memberships.c.organization_id == organization_id,
                ),
            )
            .join(organizations, organizations.c.id == organization_id)
            .where(
                assignments.c.scope_type == "organization",
                assignments.c.scope_id == str(organization_id),
            )
        )
        if role_id:
            query = query.where(assignments.c.role_id == role_id)
        if membership_id:
            query = query.where(memberships.c.id == membership_id)
        if search:
            query = query.where(
                or_(
                    people.c.display_name.ilike(f"%{search}%"),
                    roles.c.display_name.ilike(f"%{search}%"),
                    roles.c.name.ilike(f"%{search}%"),
                )
            )
        if status == "active":
            query = query.where(assignments.c.revoked_at.is_(None))
        elif status == "historical":
            query = query.where(assignments.c.revoked_at.is_not(None))
        effective_condition = and_(
            assignments.c.revoked_at.is_(None),
            or_(assignments.c.valid_from.is_(None), assignments.c.valid_from <= now),
            or_(assignments.c.valid_until.is_(None), assignments.c.valid_until >= now),
            roles.c.status == "active",
            or_(roles.c.archived_at.is_(None), roles.c.archived_at > now),
            users.c.active.is_(True),
            people.c.status == "active",
            memberships.c.status == "active",
            or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= now),
            or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= now),
            organizations.c.status == "active",
        )
        if effective is True:
            query = query.where(effective_condition)
        elif effective is False:
            query = query.where(~effective_condition)
        total = connection.execute(
            select(func.count(func.distinct(assignments.c.id))).select_from(
                query.order_by(None).subquery()
            )
        ).scalar_one()
        query = query.order_by(
            people.c.display_name,
            assignments.c.user_id,
            roles.c.name,
            assignments.c.created_at,
            assignments.c.id,
        )
        rows = [
            dict(row) for row in connection.execute(query.limit(limit).offset(offset)).mappings()
        ]
        items = []
        for row in rows:
            current = (
                row["revoked_at"] is None
                and (row["valid_from"] is None or row["valid_from"] <= now)
                and (row["valid_until"] is None or row["valid_until"] >= now)
                and row["role_status"] == "active"
                and row["user_active"]
                and row["person_status"] == "active"
                and row["membership_status"] == "active"
                and row["organization_status"] == "active"
            )
            row["effective"] = current
            row["non_revoked"] = row["revoked_at"] is None
            row["historical"] = row["revoked_at"] is not None
            row["assignment_state"] = (
                "revoked" if row["revoked_at"] else "effective" if current else "inactive"
            )
            row.pop("role_status")
            row.pop("membership_status")
            row.pop("user_active")
            row.pop("person_status")
            row.pop("organization_status")
            items.append(row)
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "evaluation_time": now,
        }


@router.get("/organizations/{organization_id}/members/{membership_id}/effective-permissions")
def member_effective_permissions(
    organization_id: UUID,
    membership_id: UUID,
    request: Request,
    permission: str | None = Query(None, max_length=100),
):
    actor = _session(request)
    with request.app.state.engine.connect() as connection:
        own = (
            connection.execute(
                select(memberships.c.person_id)
                .join(people, people.c.id == memberships.c.person_id)
                .where(
                    memberships.c.id == membership_id,
                    memberships.c.organization_id == organization_id,
                    people.c.application_user_id == actor,
                )
            ).scalar_one_or_none()
            is not None
        )
        if not own:
            _require_permission(connection, actor, "organization:roles:read", organization_id)
        target = connection.execute(
            select(people.c.application_user_id)
            .select_from(memberships.join(people, people.c.id == memberships.c.person_id))
            .where(
                memberships.c.id == membership_id, memberships.c.organization_id == organization_id
            )
        ).scalar_one_or_none()
        if target is None:
            raise HTTPException(404, "Membership not found")
        now = connection.execute(select(func.statement_timestamp())).scalar_one()
        values = _effective_permission_origins(connection, organization_id, target, now)
        if permission:
            values = [value for value in values if value["permission_code"] == permission]
        return {"membership_id": membership_id, "permissions": values, "evaluation_time": now}


@router.get("/auth/effective-permissions")
def effective_permissions(request: Request):
    actor = _session(request)
    with request.app.state.engine.connect() as connection:
        return {
            "system": applicable_permissions(connection, actor),
            "organizations": {
                str(organization_id): scoped_permissions(
                    connection, actor, "organization", str(organization_id)
                )
                for organization_id in connection.execute(
                    select(organizations.c.id)
                    .join(memberships, memberships.c.organization_id == organizations.c.id)
                    .join(people, people.c.id == memberships.c.person_id)
                    .where(people.c.application_user_id == actor, memberships.c.status == "active")
                ).scalars()
            },
        }


@router.get("/organizations/{organization_id}/units")
def list_units(organization_id: UUID, request: Request, include_archived: bool = False):
    _permission(request, "organization:read", organization_id)
    with request.app.state.engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                select(organizational_units)
                .where(
                    organizational_units.c.organization_id == organization_id,
                    *([] if include_archived else [organizational_units.c.status == "active"]),
                )
                .order_by(organizational_units.c.display_order, organizational_units.c.name)
            ).mappings()
        ]


@router.post("/organizations/{organization_id}/units", status_code=201)
def create_unit(organization_id: UUID, payload: UnitInput, request: Request):
    _permission(request, "organization:members:manage", organization_id)
    actor, now, unit_id = _session(request), datetime.now(UTC), uuid4()
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        if (
            payload.parent_id is not None
            and connection.execute(
                select(organizational_units.c.id).where(
                    organizational_units.c.id == payload.parent_id,
                    organizational_units.c.organization_id == organization_id,
                    organizational_units.c.status == "active",
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Parent unit not found")
        connection.execute(
            insert(organizational_units).values(
                id=unit_id,
                organization_id=organization_id,
                **payload.model_dump(),
                responsible_membership_id=None,
                status="active",
                created_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
        _audit(connection, actor, "unit.create", "organizational_unit", unit_id, organization_id)
    return {
        "id": unit_id,
        **payload.model_dump(),
        "organization_id": organization_id,
        "status": "active",
    }


@router.get("/organizations/{organization_id}/units/hierarchy")
def unit_hierarchy(organization_id: UUID, request: Request):
    rows = list_units(organization_id, request)
    by_parent: dict[str | None, list[dict]] = {}
    for row in rows:
        by_parent.setdefault(str(row["parent_id"]) if row["parent_id"] else None, []).append(row)

    def build(parent: str | None) -> list[dict]:
        return [{**row, "children": build(str(row["id"]))} for row in by_parent.get(parent, [])]

    return build(None)


@router.put("/organizations/{organization_id}/units/{unit_id}/leadership")
def set_unit_leadership(
    organization_id: UUID, unit_id: UUID, payload: UnitLeadershipInput, request: Request
):
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        unit = (
            connection.execute(
                select(organizational_units)
                .where(
                    organizational_units.c.id == unit_id,
                    organizational_units.c.organization_id == organization_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if unit is None:
            raise HTTPException(404, "Organizational unit not found")
        if unit["status"] != "active":
            raise HTTPException(409, "Archived unit cannot receive leadership")
        if unit["updated_at"] != payload.revision:
            raise HTTPException(409, "Organizational unit revision conflict")
        if payload.membership_id is not None:
            eligible = connection.execute(
                select(memberships.c.id)
                .join(people, people.c.id == memberships.c.person_id)
                .where(
                    memberships.c.id == payload.membership_id,
                    memberships.c.organization_id == organization_id,
                    memberships.c.status == "active",
                    people.c.status == "active",
                    or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= now),
                    or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= now),
                )
                .with_for_update(of=memberships)
            ).scalar_one_or_none()
            if eligible is None:
                raise HTTPException(409, "Eligible organization membership not found")
        before = unit["responsible_membership_id"]
        if before == payload.membership_id:
            raise HTTPException(409, "Leadership assignment is unchanged")
        connection.execute(
            update(organizational_units)
            .where(
                organizational_units.c.id == unit_id,
                organizational_units.c.updated_at == payload.revision,
            )
            .values(responsible_membership_id=payload.membership_id, updated_at=now)
        )
        _audit(
            connection,
            actor,
            "unit.leadership.change",
            "organizational_unit",
            unit_id,
            organization_id,
            {
                "before": {"membership_id": str(before) if before else None},
                "after": {
                    "membership_id": (str(payload.membership_id) if payload.membership_id else None)
                },
            },
        )
    return {
        "unit_id": unit_id,
        "membership_id": payload.membership_id,
        "updated_at": now,
    }


@router.get("/organizations/{organization_id}/units/{unit_id}/leadership-history")
def unit_leadership_history(organization_id: UUID, unit_id: UUID, request: Request):
    _permission(request, "organization:members:read", organization_id)
    with request.app.state.engine.connect() as connection:
        unit = connection.execute(
            select(organizational_units.c.id).where(
                organizational_units.c.id == unit_id,
                organizational_units.c.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if unit is None:
            raise HTTPException(404, "Organizational unit not found")
        events = connection.execute(
            select(audit_events.c.actor_user_id, audit_events.c.created_at, audit_events.c.details)
            .where(
                audit_events.c.event == "unit.leadership.change",
                audit_events.c.resource_type == "organizational_unit",
                audit_events.c.resource_id == str(unit_id),
                audit_events.c.scope_id == str(organization_id),
            )
            .order_by(audit_events.c.created_at, audit_events.c.id)
        ).all()
    history = []
    for index, event in enumerate(events):
        membership_id = event.details.get("after", {}).get("membership_id")
        if membership_id is None:
            continue
        ending_event = next(
            (
                later
                for later in events[index + 1 :]
                if later.details.get("before", {}).get("membership_id") == membership_id
            ),
            None,
        )
        history.append(
            {
                "membership_id": membership_id,
                "started_at": event.created_at,
                "ended_at": ending_event.created_at if ending_event else None,
                "assigned_by": event.actor_user_id,
                "ended_by": ending_event.actor_user_id if ending_event else None,
            }
        )
    return history


@router.get("/organizations/{organization_id}/leadership/reassignments")
def leadership_reassignments(organization_id: UUID, request: Request):
    _permission(request, "organization:members:read", organization_id)
    now = datetime.now(UTC)
    eligible_membership = (
        select(memberships.c.id)
        .join(people, people.c.id == memberships.c.person_id)
        .where(
            memberships.c.id == organizational_units.c.responsible_membership_id,
            memberships.c.organization_id == organization_id,
            memberships.c.status == "active",
            people.c.status == "active",
            or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= now),
            or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= now),
        )
        .exists()
    )
    eligible_team_membership = (
        select(team_memberships.c.id)
        .join(memberships, memberships.c.id == team_memberships.c.membership_id)
        .join(people, people.c.id == memberships.c.person_id)
        .where(
            team_memberships.c.team_id == teams.c.id,
            team_memberships.c.status == "active",
            team_memberships.c.responsibility == "lead",
            memberships.c.organization_id == organization_id,
            memberships.c.status == "active",
            people.c.status == "active",
            or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= now),
            or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= now),
        )
        .exists()
    )
    with request.app.state.engine.connect() as connection:
        units = connection.execute(
            select(organizational_units.c.id)
            .where(
                organizational_units.c.organization_id == organization_id,
                organizational_units.c.status == "active",
                organizational_units.c.responsible_membership_id.is_not(None),
                ~eligible_membership,
            )
            .order_by(organizational_units.c.id)
            .limit(500)
        ).scalars()
        teams_needing_leads = connection.execute(
            select(teams.c.id)
            .join(
                team_memberships,
                (team_memberships.c.team_id == teams.c.id)
                & (team_memberships.c.organization_id == organization_id)
                & (team_memberships.c.status == "active")
                & (team_memberships.c.responsibility == "lead"),
            )
            .where(
                teams.c.organization_id == organization_id,
                teams.c.status == "active",
                ~eligible_team_membership,
            )
            .order_by(teams.c.id)
            .limit(500)
        ).scalars()
        return [
            {
                "resource_type": "organizational_unit",
                "resource_id": str(unit_id),
                "reason_code": "unit_lead_membership_ineligible",
            }
            for unit_id in units
        ] + [
            {
                "resource_type": "team",
                "resource_id": str(team_id),
                "reason_code": "team_lead_membership_ineligible",
            }
            for team_id in teams_needing_leads
        ]


@router.get("/organizations/{organization_id}/units/{unit_id}")
def get_unit(organization_id: UUID, unit_id: UUID, request: Request):
    _permission(request, "organization:read", organization_id)
    with request.app.state.engine.connect() as connection:
        row = (
            connection.execute(
                select(organizational_units).where(
                    organizational_units.c.id == unit_id,
                    organizational_units.c.organization_id == organization_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Organizational unit not found")
        return dict(row)


@router.patch("/organizations/{organization_id}/units/{unit_id}")
def update_unit(organization_id: UUID, unit_id: UUID, payload: UnitUpdate, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    values = payload.model_dump(exclude={"revision"}, exclude_unset=True)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        current = (
            connection.execute(
                select(organizational_units)
                .where(
                    organizational_units.c.id == unit_id,
                    organizational_units.c.organization_id == organization_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if current is None:
            raise HTTPException(404, "Organizational unit not found")
        if current["updated_at"] != payload.revision:
            raise HTTPException(409, "Organizational unit revision conflict")
        if current["status"] != "active":
            raise HTTPException(409, "Archived unit cannot be changed")
        parent_id = values.get("parent_id", current["parent_id"])
        if parent_id is not None:
            parent = connection.execute(
                select(organizational_units.c.id, organizational_units.c.status).where(
                    organizational_units.c.id == parent_id,
                    organizational_units.c.organization_id == organization_id,
                )
            ).one_or_none()
            if parent is None:
                raise HTTPException(404, "Parent unit not found")
            if parent.status != "active":
                raise HTTPException(409, "Archived parent cannot receive active children")
            if parent_id == unit_id:
                raise HTTPException(409, "Unit cannot be its own parent")
            ancestors_cte = (
                select(organizational_units.c.id, organizational_units.c.parent_id)
                .where(
                    organizational_units.c.id == parent_id,
                    organizational_units.c.organization_id == organization_id,
                )
                .cte("ancestors", recursive=True)
            )
            next_unit = organizational_units.alias("next_unit")
            ancestors_cte = ancestors_cte.union(
                select(next_unit.c.id, next_unit.c.parent_id)
                .select_from(
                    ancestors_cte.join(next_unit, next_unit.c.id == ancestors_cte.c.parent_id)
                )
                .where(next_unit.c.organization_id == organization_id)
            )
            creates_cycle = connection.execute(
                select(
                    exists(
                        select(1).select_from(ancestors_cte).where(ancestors_cte.c.id == unit_id)
                    )
                )
            ).scalar_one()
            reaches_root = connection.execute(
                select(
                    exists(
                        select(1)
                        .select_from(ancestors_cte)
                        .where(ancestors_cte.c.parent_id.is_(None))
                    )
                )
            ).scalar_one()
            if not reaches_root:
                raise HTTPException(409, "Parent hierarchy is invalid or cyclic")
            if creates_cycle:
                raise HTTPException(409, "Hierarchy move would create a cycle")
        before = {key: current[key] for key in values}
        connection.execute(
            update(organizational_units)
            .where(
                organizational_units.c.id == unit_id,
                organizational_units.c.updated_at == payload.revision,
            )
            .values(**values, updated_at=now)
        )
        _audit(
            connection,
            actor,
            "unit.update",
            "organizational_unit",
            unit_id,
            organization_id,
            {"before": before, "after": values},
        )
        return dict(
            connection.execute(
                select(organizational_units).where(organizational_units.c.id == unit_id)
            )
            .mappings()
            .one()
        )


@router.post("/organizations/{organization_id}/units/{unit_id}/archive")
def archive_unit(organization_id: UUID, unit_id: UUID, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        unit = (
            connection.execute(
                select(organizational_units)
                .where(
                    organizational_units.c.id == unit_id,
                    organizational_units.c.organization_id == organization_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if unit is None:
            raise HTTPException(404, "Organizational unit not found")
        if connection.execute(
            select(organizational_units.c.id).where(
                organizational_units.c.parent_id == unit_id,
                organizational_units.c.status == "active",
            )
        ).first():
            raise HTTPException(409, "Reassign or archive child units before archiving this unit")
        if connection.execute(
            select(teams.c.id).where(teams.c.unit_id == unit_id, teams.c.status == "active")
        ).first():
            raise HTTPException(409, "Reassign active teams before archiving this unit")
        if connection.execute(
            select(organizational_unit_memberships.c.id).where(
                organizational_unit_memberships.c.unit_id == unit_id,
                organizational_unit_memberships.c.status == "active",
            )
        ).first():
            raise HTTPException(
                409, "End or transfer active unit placements before archiving this unit"
            )
        connection.execute(
            update(organizational_units)
            .where(organizational_units.c.id == unit_id)
            .values(status="archived", updated_at=now)
        )
        _audit(
            connection,
            actor,
            "unit.archive",
            "organizational_unit",
            unit_id,
            organization_id,
            {"status_before": unit["status"], "status_after": "archived"},
        )
    return {"id": unit_id, "status": "archived"}


@router.post("/organizations/{organization_id}/units/{unit_id}/restore")
def restore_unit(organization_id: UUID, unit_id: UUID, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        unit = (
            connection.execute(
                select(organizational_units)
                .where(
                    organizational_units.c.id == unit_id,
                    organizational_units.c.organization_id == organization_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if unit is None:
            raise HTTPException(404, "Organizational unit not found")
        if (
            unit["parent_id"] is not None
            and connection.execute(
                select(organizational_units.c.id).where(
                    organizational_units.c.id == unit["parent_id"],
                    organizational_units.c.status == "archived",
                )
            ).first()
        ):
            raise HTTPException(409, "Restore the parent unit first")
        connection.execute(
            update(organizational_units)
            .where(organizational_units.c.id == unit_id)
            .values(status="active", updated_at=now)
        )
        _audit(connection, actor, "unit.restore", "organizational_unit", unit_id, organization_id)
    return {"id": unit_id, "status": "active"}


@router.get("/organizations/{organization_id}/units/{unit_id}/placements")
def list_unit_placements(
    organization_id: UUID, unit_id: UUID, request: Request, include_history: bool = False
):
    _permission(request, "organization:members:read", organization_id)
    with request.app.state.engine.connect() as connection:
        unit = connection.execute(
            select(organizational_units.c.id).where(
                organizational_units.c.id == unit_id,
                organizational_units.c.organization_id == organization_id,
            )
        ).scalar_one_or_none()
        if unit is None:
            raise HTTPException(404, "Organizational unit not found")
        query = select(organizational_unit_memberships).where(
            organizational_unit_memberships.c.organization_id == organization_id,
            organizational_unit_memberships.c.unit_id == unit_id,
        )
        if not include_history:
            query = query.where(organizational_unit_memberships.c.status == "active")
        return [
            dict(row)
            for row in connection.execute(
                query.order_by(organizational_unit_memberships.c.created_at)
            ).mappings()
        ]


@router.post("/organizations/{organization_id}/units/{unit_id}/placements", status_code=201)
def create_unit_placement(
    organization_id: UUID, unit_id: UUID, payload: UnitPlacementInput, request: Request
):
    actor, now, placement_id = _session(request), datetime.now(UTC), uuid4()
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        unit = connection.execute(
            select(organizational_units.c.id)
            .where(
                organizational_units.c.id == unit_id,
                organizational_units.c.organization_id == organization_id,
                organizational_units.c.status == "active",
            )
            .with_for_update()
        ).scalar_one_or_none()
        member = connection.execute(
            select(memberships.c.id)
            .where(
                memberships.c.id == payload.membership_id,
                memberships.c.organization_id == organization_id,
                memberships.c.status == "active",
                or_(memberships.c.starts_on.is_(None), memberships.c.starts_on <= now),
                or_(memberships.c.ends_on.is_(None), memberships.c.ends_on >= now),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if unit is None:
            raise HTTPException(404, "Active organizational unit not found")
        if member is None:
            raise HTTPException(409, "Eligible organization membership not found")
        if payload.is_primary:
            existing = connection.execute(
                select(organizational_unit_memberships.c.id).where(
                    organizational_unit_memberships.c.membership_id == payload.membership_id,
                    organizational_unit_memberships.c.is_primary.is_(True),
                    organizational_unit_memberships.c.status == "active",
                )
            ).scalar_one_or_none()
            if existing:
                raise HTTPException(409, "Membership already has an active primary unit")
        duplicate = connection.execute(
            select(organizational_unit_memberships.c.id).where(
                organizational_unit_memberships.c.unit_id == unit_id,
                organizational_unit_memberships.c.membership_id == payload.membership_id,
                organizational_unit_memberships.c.status == "active",
            )
        ).scalar_one_or_none()
        if duplicate:
            raise HTTPException(409, "Active unit placement already exists")
        connection.execute(
            insert(organizational_unit_memberships).values(
                id=placement_id,
                organization_id=organization_id,
                unit_id=unit_id,
                membership_id=payload.membership_id,
                is_primary=payload.is_primary,
                responsibility=payload.responsibility,
                unit_title=payload.unit_title,
                status="active",
                starts_on=now,
                ends_on=None,
                created_by=actor,
                created_at=now,
            )
        )
        _audit(
            connection,
            actor,
            "unit.placement.assign",
            "unit_placement",
            placement_id,
            organization_id,
            {
                "unit_id": str(unit_id),
                "membership_id": str(payload.membership_id),
                "is_primary": payload.is_primary,
            },
        )
    return {
        "id": placement_id,
        "unit_id": unit_id,
        "membership_id": payload.membership_id,
        "is_primary": payload.is_primary,
        "status": "active",
        "starts_on": now,
    }


@router.post("/organizations/{organization_id}/placements/transfer")
def transfer_unit_placement(organization_id: UUID, payload: UnitTransferInput, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        destination = connection.execute(
            select(organizational_units.c.id)
            .where(
                organizational_units.c.id == payload.destination_unit_id,
                organizational_units.c.organization_id == organization_id,
                organizational_units.c.status == "active",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if destination is None:
            raise HTTPException(404, "Active destination unit not found")
        member = connection.execute(
            select(memberships.c.id)
            .where(
                memberships.c.id == payload.membership_id,
                memberships.c.organization_id == organization_id,
                memberships.c.status == "active",
            )
            .with_for_update()
        ).scalar_one_or_none()
        if member is None:
            raise HTTPException(409, "Eligible organization membership not found")
        current = (
            connection.execute(
                select(organizational_unit_memberships)
                .where(
                    organizational_unit_memberships.c.membership_id == payload.membership_id,
                    organizational_unit_memberships.c.organization_id == organization_id,
                    organizational_unit_memberships.c.is_primary.is_(True),
                    organizational_unit_memberships.c.status == "active",
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if current is None:
            raise HTTPException(409, "Membership has no active primary placement")
        if payload.revision is not None and current["created_at"] != payload.revision:
            raise HTTPException(409, "Placement revision conflict")
        if current["unit_id"] == payload.destination_unit_id:
            raise HTTPException(409, "Membership is already placed in the destination unit")
        connection.execute(
            update(organizational_unit_memberships)
            .where(
                organizational_unit_memberships.c.id == current["id"],
                organizational_unit_memberships.c.status == "active",
            )
            .values(status="ended", ends_on=now)
        )
        placement_id = uuid4()
        connection.execute(
            insert(organizational_unit_memberships).values(
                id=placement_id,
                organization_id=organization_id,
                unit_id=payload.destination_unit_id,
                membership_id=payload.membership_id,
                is_primary=True,
                responsibility=current["responsibility"],
                unit_title=current["unit_title"],
                status="active",
                starts_on=now,
                ends_on=None,
                created_by=actor,
                created_at=now,
            )
        )
        _audit(
            connection,
            actor,
            "unit.transfer",
            "unit_placement",
            placement_id,
            organization_id,
            {
                "before": {"unit_id": str(current["unit_id"]), "placement_id": str(current["id"])},
                "after": {
                    "unit_id": str(payload.destination_unit_id),
                    "placement_id": str(placement_id),
                },
                "reason": payload.reason,
            },
        )
    return {
        "id": placement_id,
        "membership_id": payload.membership_id,
        "unit_id": payload.destination_unit_id,
        "is_primary": True,
        "status": "active",
        "starts_on": now,
    }


@router.get("/organizations/{organization_id}/teams")
def list_teams(
    organization_id: UUID,
    request: Request,
    category: str | None = None,
    unit_id: UUID | None = None,
    search: str | None = None,
    include_archived: bool = False,
):
    _permission(request, "organization:read", organization_id)
    query = select(teams).where(
        teams.c.organization_id == organization_id,
        *([] if include_archived else [teams.c.status == "active"]),
    )
    if category:
        query = query.where(teams.c.category == category)
    if unit_id:
        query = query.where(teams.c.unit_id == unit_id)
    if search:
        query = query.where(teams.c.name.ilike(f"%{search}%"))
    with request.app.state.engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(query.order_by(teams.c.name).limit(100)).mappings()
        ]


@router.post("/organizations/{organization_id}/teams", status_code=201)
def create_team(organization_id: UUID, payload: TeamInput, request: Request):
    actor, now, team_id = _session(request), datetime.now(UTC), uuid4()
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        if (
            payload.unit_id
            and connection.execute(
                select(organizational_units.c.id).where(
                    organizational_units.c.id == payload.unit_id,
                    organizational_units.c.organization_id == organization_id,
                    organizational_units.c.status == "active",
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Organizational unit not found")
        connection.execute(
            insert(teams).values(
                id=team_id,
                organization_id=organization_id,
                **payload.model_dump(),
                status="active",
                created_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
        _audit(connection, actor, "team.create", "team", team_id, organization_id)
    return {
        "id": team_id,
        **payload.model_dump(),
        "organization_id": organization_id,
        "status": "active",
    }


@router.get("/organizations/{organization_id}/teams/{team_id}")
def get_team(organization_id: UUID, team_id: UUID, request: Request):
    _permission(request, "organization:read", organization_id)
    with request.app.state.engine.connect() as connection:
        row = (
            connection.execute(
                select(teams).where(
                    teams.c.id == team_id, teams.c.organization_id == organization_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Team not found")
        return dict(row)


@router.patch("/organizations/{organization_id}/teams/{team_id}")
def update_team(organization_id: UUID, team_id: UUID, payload: TeamUpdate, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    values = payload.model_dump(exclude={"revision"}, exclude_unset=True)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        team = (
            connection.execute(
                select(teams)
                .where(teams.c.id == team_id, teams.c.organization_id == organization_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if team is None:
            raise HTTPException(404, "Team not found")
        if team["updated_at"] != payload.revision:
            raise HTTPException(409, "Team revision conflict")
        if team["status"] != "active":
            raise HTTPException(409, "Archived team cannot be changed")
        if (
            values.get("unit_id") is not None
            and connection.execute(
                select(organizational_units.c.id).where(
                    organizational_units.c.id == values["unit_id"],
                    organizational_units.c.organization_id == organization_id,
                    organizational_units.c.status == "active",
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Active organizational unit not found")
        before = {key: team[key] for key in values}
        connection.execute(
            update(teams)
            .where(teams.c.id == team_id, teams.c.updated_at == payload.revision)
            .values(**values, updated_at=now)
        )
        _audit(
            connection,
            actor,
            "team.update",
            "team",
            team_id,
            organization_id,
            {"before": before, "after": values},
        )
        return dict(connection.execute(select(teams).where(teams.c.id == team_id)).mappings().one())


@router.post("/organizations/{organization_id}/teams/{team_id}/restore")
def restore_team(organization_id: UUID, team_id: UUID, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        team = (
            connection.execute(
                select(teams)
                .where(teams.c.id == team_id, teams.c.organization_id == organization_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if team is None:
            raise HTTPException(404, "Team not found")
        if (
            team["unit_id"] is not None
            and connection.execute(
                select(organizational_units.c.id).where(
                    organizational_units.c.id == team["unit_id"],
                    organizational_units.c.status == "archived",
                )
            ).first()
        ):
            raise HTTPException(409, "Restore or change the associated unit first")
        connection.execute(
            update(teams).where(teams.c.id == team_id).values(status="active", updated_at=now)
        )
        _audit(connection, actor, "team.restore", "team", team_id, organization_id)
    return {"id": team_id, "status": "active"}


@router.get("/organizations/{organization_id}/teams/{team_id}/members")
def list_team_members(
    organization_id: UUID,
    team_id: UUID,
    request: Request,
    include_history: bool = False,
    responsibility: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    _permission(request, "organization:members:read", organization_id)
    with request.app.state.engine.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                select(
                    team_memberships.c.id,
                    team_memberships.c.responsibility,
                    team_memberships.c.status,
                    memberships.c.id.label("membership_id"),
                    people.c.display_name,
                )
                .join(memberships, memberships.c.id == team_memberships.c.membership_id)
                .join(people, people.c.id == memberships.c.person_id)
                .where(
                    team_memberships.c.organization_id == organization_id,
                    team_memberships.c.team_id == team_id,
                    *([] if include_history else [team_memberships.c.status == "active"]),
                    *(
                        []
                        if responsibility is None
                        else [team_memberships.c.responsibility == responsibility]
                    ),
                )
                .order_by(people.c.display_name)
                .limit(limit)
                .offset(offset)
            ).mappings()
        ]


@router.post("/organizations/{organization_id}/teams/{team_id}/members", status_code=201)
def add_team_member(
    organization_id: UUID,
    team_id: UUID,
    membership_id: UUID,
    request: Request,
    responsibility: str = "member",
):
    if responsibility not in {"lead", "deputy", "member", "specialist", "reviewer"}:
        raise HTTPException(422, "Unsupported team responsibility")
    actor, now, link_id = _session(request), datetime.now(UTC), uuid4()
    try:
        with request.app.state.engine.begin() as connection:
            _lock_organization(connection, organization_id)
            _require_permission(connection, actor, "organization:members:manage", organization_id)
            member = connection.execute(
                select(memberships.c.id).where(
                    memberships.c.id == membership_id,
                    memberships.c.organization_id == organization_id,
                    memberships.c.status == "active",
                )
            ).scalar_one_or_none()
            team = connection.execute(
                select(teams.c.id).where(
                    teams.c.id == team_id,
                    teams.c.organization_id == organization_id,
                    teams.c.status == "active",
                )
            ).scalar_one_or_none()
            if member is None or team is None:
                raise HTTPException(404, "Team or active organization membership not found")
            active_participation = connection.execute(
                select(team_memberships.c.id).where(
                    team_memberships.c.team_id == team_id,
                    team_memberships.c.membership_id == membership_id,
                    team_memberships.c.status == "active",
                )
            ).scalar_one_or_none()
            if active_participation is not None:
                raise HTTPException(409, "Active team membership already exists")
            if responsibility == "lead":
                previous_lead = (
                    connection.execute(
                        select(team_memberships)
                        .where(
                            team_memberships.c.team_id == team_id,
                            team_memberships.c.responsibility == "lead",
                            team_memberships.c.status == "active",
                        )
                        .with_for_update()
                    )
                    .mappings()
                    .one_or_none()
                )
                if previous_lead is not None and previous_lead["membership_id"] != membership_id:
                    connection.execute(
                        update(team_memberships)
                        .where(team_memberships.c.id == previous_lead["id"])
                        .values(responsibility="member", updated_at=now)
                    )
            connection.execute(
                insert(team_memberships).values(
                    id=link_id,
                    organization_id=organization_id,
                    team_id=team_id,
                    membership_id=membership_id,
                    responsibility=responsibility,
                    operational_title=None,
                    starts_on=now,
                    ends_on=None,
                    status="active",
                    assigned_by=actor,
                    created_at=now,
                    updated_at=now,
                )
            )
            _audit(
                connection,
                actor,
                "team.membership.add",
                "team_membership",
                link_id,
                organization_id,
                {"membership_id": str(membership_id), "responsibility": responsibility},
            )
    except IntegrityError as error:
        diagnostic = getattr(error.orig, "diag", None)
        sqlstate = getattr(error.orig, "sqlstate", None) or getattr(error.orig, "pgcode", None)
        if sqlstate == "23505" and getattr(diagnostic, "constraint_name", None) == (
            "uq_team_membership_active"
        ):
            raise HTTPException(409, "Active team membership already exists") from error
        raise
    return {
        "id": link_id,
        "team_id": team_id,
        "membership_id": membership_id,
        "responsibility": responsibility,
        "status": "active",
    }


@router.patch("/organizations/{organization_id}/teams/{team_id}/members/{membership_id}")
def change_team_member_responsibility(
    organization_id: UUID,
    team_id: UUID,
    membership_id: UUID,
    request: Request,
    responsibility: str,
    revision: datetime | None = None,
):
    if responsibility not in {"lead", "deputy", "member", "specialist", "reviewer"}:
        raise HTTPException(422, "Unsupported team responsibility")
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        row = (
            connection.execute(
                select(team_memberships)
                .where(
                    team_memberships.c.organization_id == organization_id,
                    team_memberships.c.team_id == team_id,
                    team_memberships.c.membership_id == membership_id,
                    team_memberships.c.status == "active",
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Active team membership not found")
        if revision is not None and row["updated_at"] != revision:
            raise HTTPException(409, "Team membership revision conflict")
        if responsibility == "lead":
            connection.execute(
                update(team_memberships)
                .where(
                    team_memberships.c.team_id == team_id,
                    team_memberships.c.responsibility == "lead",
                    team_memberships.c.status == "active",
                    team_memberships.c.id != row["id"],
                )
                .values(responsibility="member", updated_at=now)
            )
        connection.execute(
            update(team_memberships)
            .where(team_memberships.c.id == row["id"])
            .values(responsibility=responsibility, updated_at=now)
        )
        _audit(
            connection,
            actor,
            "team.membership.responsibility",
            "team_membership",
            row["id"],
            organization_id,
            {"before": row["responsibility"], "after": responsibility},
        )
    return {
        "id": row["id"],
        "team_id": team_id,
        "membership_id": membership_id,
        "responsibility": responsibility,
        "status": "active",
        "updated_at": now,
    }


@router.delete(
    "/organizations/{organization_id}/teams/{team_id}/members/{membership_id}", status_code=204
)
def end_team_member(organization_id: UUID, team_id: UUID, membership_id: UUID, request: Request):
    actor, now = _session(request), datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _lock_organization(connection, organization_id)
        _require_permission(connection, actor, "organization:members:manage", organization_id)
        row = (
            connection.execute(
                select(team_memberships)
                .where(
                    team_memberships.c.organization_id == organization_id,
                    team_memberships.c.team_id == team_id,
                    team_memberships.c.membership_id == membership_id,
                    team_memberships.c.status == "active",
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Active team membership not found")
        connection.execute(
            update(team_memberships)
            .where(team_memberships.c.id == row["id"])
            .values(status="ended", ends_on=now, updated_at=now)
        )
        _audit(
            connection,
            actor,
            "team.membership.end",
            "team_membership",
            row["id"],
            organization_id,
            {"membership_id": str(membership_id), "responsibility": row["responsibility"]},
        )


@router.post("/organizations/{organization_id}/teams/{team_id}/archive")
def archive_team(organization_id: UUID, team_id: UUID, request: Request):
    _permission(request, "organization:members:manage", organization_id)
    now, actor = datetime.now(UTC), _session(request)
    with request.app.state.engine.begin() as connection:
        result = connection.execute(
            update(teams)
            .where(
                teams.c.id == team_id,
                teams.c.organization_id == organization_id,
                teams.c.status == "active",
            )
            .values(status="archived", updated_at=now)
        )
        if not result.rowcount:
            raise HTTPException(404, "Team not found")
        connection.execute(
            update(team_memberships)
            .where(team_memberships.c.team_id == team_id, team_memberships.c.status == "active")
            .values(status="ended", ends_on=now, updated_at=now)
        )
        _audit(connection, actor, "team.archive", "team", team_id, organization_id)
    return {"status": "archived"}
