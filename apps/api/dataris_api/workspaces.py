"""Workspace and project management operations over the canonical registry."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import String, delete, insert, select, update

from .authorization import allowed, assign_scoped_role, scoped_permissions
from .identity import audit, users, workspace_projects, workspaces

router = APIRouter(prefix="/api/v1")
ROLE_NAMES = {"workspace_owner", "workspace_admin", "project_admin", "project_member", "viewer"}


class WorkspaceInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=4000)


class ProjectInput(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    registry_project_id: UUID | None = None


class MemberInput(BaseModel):
    user_id: UUID
    role: str


def authenticate_request(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(authenticate_request))


def _concealed(connection, user_id: UUID, scope: str, identity: UUID, permission: str) -> bool:
    return permission in scoped_permissions(connection, user_id, scope, str(identity))


def _require(
    request: Request, permission: str, scope: str, identity: UUID, *, concealed: bool = False
):
    session = request.state.session
    engine = request.app.state.engine
    with engine.begin() as connection:
        permitted = allowed(connection, session["user_id"], permission) or _concealed(
            connection, session["user_id"], scope, identity, permission
        )
    if not permitted:
        raise HTTPException(
            404 if concealed else 403,
            detail="Resource not found" if concealed else "Permission denied",
        )


def _csrf(request: Request) -> None:
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, detail="CSRF validation failed")


def _now() -> datetime:
    return datetime.now(UTC)


def _audit(
    connection,
    actor,
    action,
    resource_type,
    resource_id,
    scope_id,
    outcome="succeeded",
    *,
    details=None,
):
    audit(
        connection,
        actor,
        action,
        outcome,
        _now(),
        resource_type=resource_type,
        resource_id=str(resource_id),
        scope_id=str(scope_id) if scope_id else None,
    )


def _workspace(connection, workspace_id: UUID, *, active: bool = True):
    query = select(workspaces).where(workspaces.c.id == workspace_id)
    if active:
        query = query.where(workspaces.c.status == "active")
    return connection.execute(query).mappings().one_or_none()


def _project(connection, project_id: UUID):
    from dataris.registry import projects

    return (
        connection.execute(select(projects).where(projects.c.id == project_id))
        .mappings()
        .one_or_none()
    )


def _check_workspace(connection, user_id, workspace_id, permission, *, active=True):
    workspace = _workspace(connection, workspace_id, active=active)
    if workspace is None:
        return None
    if permission not in scoped_permissions(
        connection, user_id, "workspace", str(workspace_id)
    ) and not allowed(connection, user_id, permission):
        return None
    return workspace


@router.get("/workspaces")
def list_workspaces(
    request: Request, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)
):
    actor = request.state.session["user_id"]
    from .authorization import assignments

    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(workspaces)
                .join(
                    assignments,
                    (assignments.c.scope_type == "workspace")
                    & (assignments.c.scope_id == workspaces.c.id.cast(String)),
                )
                .where(assignments.c.user_id == actor, workspaces.c.status == "active")
                .order_by(workspaces.c.name)
                .limit(limit)
                .offset(offset)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}


@router.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceInput, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    identity, now = uuid4(), _now()
    with request.app.state.engine.begin() as connection:
        if not allowed(connection, actor, "workspace:create") and not allowed(
            connection, actor, "instance:admin"
        ):
            audit(
                connection,
                actor,
                "workspace.create",
                "denied",
                now,
                resource_type="workspace",
                resource_id=str(identity),
            )
            raise HTTPException(403, "Permission denied")
        connection.execute(
            insert(workspaces).values(
                id=identity,
                name=body.name,
                description=body.description,
                status="active",
                created_at=now,
                updated_at=now,
            )
        )
        assign_scoped_role(connection, actor, "workspace_owner", "workspace", str(identity), now)
        _audit(connection, actor, "workspace.create", "workspace", identity, identity)
        row = (
            connection.execute(select(workspaces).where(workspaces.c.id == identity))
            .mappings()
            .one()
        )
    return dict(row)


@router.get("/workspaces/{workspace_id}")
def get_workspace(workspace_id: UUID, request: Request):
    with request.app.state.engine.begin() as connection:
        row = _check_workspace(
            connection, request.state.session["user_id"], workspace_id, "workspace:read"
        )
    if row is None:
        raise HTTPException(404, "Resource not found")
    return dict(row)


@router.patch("/workspaces/{workspace_id}")
def update_workspace(workspace_id: UUID, body: WorkspaceInput, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    _require(request, "workspace:update", "workspace", workspace_id, concealed=True)
    now = _now()
    with request.app.state.engine.begin() as connection:
        connection.execute(
            update(workspaces)
            .where(workspaces.c.id == workspace_id, workspaces.c.status == "active")
            .values(name=body.name, description=body.description, updated_at=now)
        )
        _audit(connection, actor, "workspace.update", "workspace", workspace_id, workspace_id)
        return dict(
            connection.execute(select(workspaces).where(workspaces.c.id == workspace_id))
            .mappings()
            .one()
        )


@router.post("/workspaces/{workspace_id}/archive")
def archive_workspace(workspace_id: UUID, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    _require(request, "workspace:update", "workspace", workspace_id, concealed=True)
    now = _now()
    with request.app.state.engine.begin() as connection:
        connection.execute(
            update(workspaces)
            .where(workspaces.c.id == workspace_id, workspaces.c.status == "active")
            .values(status="archived", updated_at=now)
        )
        _audit(connection, actor, "workspace.archive", "workspace", workspace_id, workspace_id)
    return {"status": "archived"}


@router.get("/workspaces/{workspace_id}/members")
def list_workspace_members(workspace_id: UUID, request: Request):
    _require(request, "workspace:members", "workspace", workspace_id, concealed=True)
    from .authorization import assignments, roles

    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(users.c.id, users.c.display_name, users.c.email, roles.c.name.label("role"))
                .select_from(
                    assignments.join(roles).join(users, assignments.c.user_id == users.c.id)
                )
                .where(
                    assignments.c.scope_type == "workspace",
                    assignments.c.scope_id == str(workspace_id),
                )
                .order_by(users.c.display_name)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows]}


@router.get("/members/candidates")
def member_candidates(
    request: Request, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)
):
    actor = request.state.session["user_id"]

    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(users.c.id, users.c.display_name, users.c.email)
                .where(users.c.active.is_(True), users.c.id != actor)
                .order_by(users.c.display_name)
                .limit(limit)
                .offset(offset)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}


@router.get("/workspaces/{workspace_id}/registry-project-candidates")
def registry_project_candidates(
    workspace_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    actor = request.state.session["user_id"]
    from dataris.registry import projects, registry_identities

    with request.app.state.engine.begin() as connection:
        if not allowed(
            connection, actor, "project:associate"
        ) and "project:associate" not in scoped_permissions(
            connection, actor, "workspace", str(workspace_id)
        ):
            raise HTTPException(403, "Permission denied")
        rows = (
            connection.execute(
                select(projects.c.id, projects.c.name)
                .join(registry_identities, registry_identities.c.id == projects.c.id)
                .where(registry_identities.c.kind == "project")
                .order_by(projects.c.name)
                .limit(limit)
                .offset(offset)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}


@router.put("/workspaces/{workspace_id}/members")
def set_workspace_member(workspace_id: UUID, body: MemberInput, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    if body.role not in {"workspace_admin", "viewer"}:
        raise HTTPException(422, "Role is not assignable at workspace scope")
    _require(request, "workspace:members", "workspace", workspace_id, concealed=True)
    now = _now()
    with request.app.state.engine.begin() as connection:
        target = connection.execute(
            select(users.c.id).where(users.c.id == body.user_id, users.c.active.is_(True))
        ).scalar_one_or_none()
        if target is None:
            raise HTTPException(404, "Resource not found")
        assign_scoped_role(connection, target, body.role, "workspace", str(workspace_id), now)
        _audit(
            connection,
            actor,
            "workspace.member.assign",
            "user",
            target,
            workspace_id,
            details={"role": body.role},
        )
    return {"status": "assigned"}


@router.delete("/workspaces/{workspace_id}/members/{user_id}")
def remove_workspace_member(workspace_id: UUID, user_id: UUID, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    _require(request, "workspace:members", "workspace", workspace_id, concealed=True)
    from .authorization import assignments, roles

    with request.app.state.engine.begin() as connection:
        role_ids = select(roles.c.id).where(
            roles.c.name.in_(["workspace_owner", "workspace_admin", "viewer"])
        )
        result = connection.execute(
            delete(assignments).where(
                assignments.c.user_id == user_id,
                assignments.c.scope_type == "workspace",
                assignments.c.scope_id == str(workspace_id),
                assignments.c.role_id.in_(role_ids),
            )
        )
        _audit(
            connection,
            actor,
            "workspace.member.remove",
            "user",
            user_id,
            workspace_id,
            details={"removed": result.rowcount},
        )
    return {"status": "removed"}


@router.get("/workspaces/{workspace_id}/projects")
def list_projects(
    workspace_id: UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    actor = request.state.session["user_id"]
    from dataris.registry import projects

    from .authorization import assignments, roles

    with request.app.state.engine.begin() as connection:
        if _workspace(connection, workspace_id) is None:
            raise HTTPException(404, "Resource not found")
        rows = (
            connection.execute(
                select(projects.c.id, projects.c.name, workspace_projects.c.status)
                .select_from(
                    workspace_projects.join(
                        projects, projects.c.id == workspace_projects.c.project_id
                    ).join(
                        assignments,
                        (assignments.c.user_id == actor)
                        & (assignments.c.scope_type == "project")
                        & (assignments.c.scope_id == projects.c.id.cast(String)),
                    )
                )
                .where(
                    workspace_projects.c.workspace_id == workspace_id,
                    workspace_projects.c.status == "active",
                    assignments.c.role_id.in_(
                        select(roles.c.id).where(
                            roles.c.name.in_(["project_admin", "project_member", "viewer"])
                        )
                    ),
                    workspace_projects.c.project_id == projects.c.id,
                )
                .order_by(projects.c.name)
                .limit(limit)
                .offset(offset)
            )
            .mappings()
            .all()
        )
        allowed_rows = [
            dict(row)
            for row in rows
            if "project:read" in scoped_permissions(connection, actor, "project", str(row["id"]))
            and _check_workspace(connection, actor, workspace_id, "workspace:read")
        ]
    return {"items": allowed_rows, "limit": limit, "offset": offset}


@router.post("/workspaces/{workspace_id}/projects", status_code=201)
def create_project(workspace_id: UUID, body: ProjectInput, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    if body.registry_project_id is not None:
        raise HTTPException(403, "Existing registry projects require project:associate")
    _require(request, "project:create", "workspace", workspace_id, concealed=True)
    identity, now = uuid4(), _now()

    from dataris.registry import project_storage_quotas, projects, registry_identities

    with request.app.state.engine.begin() as connection:
        if _workspace(connection, workspace_id) is None:
            raise HTTPException(404, "Resource not found")
        connection.execute(insert(registry_identities).values(id=identity, kind="project"))
        config = {
            "id": str(identity),
            "name": body.name,
            "description": body.description,
            "sources": [],
            "datasets": [],
        }
        connection.execute(
            insert(projects).values(
                id=identity, name=body.name, configuration=config, created_at=now, updated_at=now
            )
        )
        connection.execute(
            insert(project_storage_quotas).values(
                project_id=identity,
                quota_bytes=9223372036854775807,
                operation_limit_bytes=100_000_000,
                temporary_limit_bytes=100_000_000,
            )
        )
        connection.execute(
            insert(workspace_projects).values(
                workspace_id=workspace_id, project_id=identity, status="active", created_at=now
            )
        )
        assign_scoped_role(connection, actor, "project_admin", "project", str(identity), now)
        _audit(connection, actor, "project.create", "project", identity, workspace_id)
    return {
        "id": str(identity),
        "workspace_id": str(workspace_id),
        "name": body.name,
        "description": body.description,
        "status": "active",
    }


@router.post("/workspaces/{workspace_id}/projects/associate", status_code=201)
def associate_project(workspace_id: UUID, body: ProjectInput, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    if body.registry_project_id is None:
        raise HTTPException(422, "registry_project_id is required")
    now = _now()
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from dataris.registry import project_storage_quotas

    with request.app.state.engine.begin() as connection:
        workspace_role_authority = "project:associate" in scoped_permissions(
            connection, actor, "workspace", str(workspace_id)
        )
        if not allowed(connection, actor, "project:associate") and not workspace_role_authority:
            audit(
                connection,
                actor,
                "project.associate",
                "denied",
                now,
                resource_type="project",
                resource_id=str(body.registry_project_id),
                scope_id=str(workspace_id),
            )
            raise HTTPException(403, "Permission denied")
        if _check_workspace(connection, actor, workspace_id, "workspace:read") is None:
            raise HTTPException(404, "Resource not found")
        if (
            _workspace(connection, workspace_id) is None
            or _project(connection, body.registry_project_id) is None
        ):
            raise HTTPException(404, "Resource not found")
        connection.execute(
            pg_insert(workspace_projects)
            .values(
                workspace_id=workspace_id,
                project_id=body.registry_project_id,
                status="active",
                created_at=now,
            )
            .on_conflict_do_nothing(index_elements=["workspace_id", "project_id"])
        )
        connection.execute(
            pg_insert(project_storage_quotas)
            .values(
                project_id=body.registry_project_id,
                quota_bytes=9223372036854775807,
                operation_limit_bytes=100_000_000,
                temporary_limit_bytes=100_000_000,
            )
            .on_conflict_do_nothing(index_elements=[project_storage_quotas.c.project_id])
        )
        assign_scoped_role(
            connection, actor, "project_admin", "project", str(body.registry_project_id), now
        )
        _audit(
            connection,
            actor,
            "project.associate",
            "project",
            body.registry_project_id,
            workspace_id,
        )
    return {"status": "associated", "id": str(body.registry_project_id)}


@router.get("/workspaces/{workspace_id}/projects/{project_id}")
def get_project(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    from dataris.registry import projects

    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(
                    projects.c.id,
                    projects.c.name,
                    projects.c.configuration,
                    workspace_projects.c.status,
                )
                .select_from(
                    projects.join(
                        workspace_projects, workspace_projects.c.project_id == projects.c.id
                    )
                )
                .where(
                    workspace_projects.c.workspace_id == workspace_id,
                    projects.c.id == project_id,
                    workspace_projects.c.status == "active",
                )
            )
            .mappings()
            .one_or_none()
        )
        if (
            row is None
            or "project:read"
            not in scoped_permissions(connection, actor, "project", str(project_id))
            or _check_workspace(connection, actor, workspace_id, "workspace:read") is None
        ):
            raise HTTPException(404, "Resource not found")
    return {
        "id": str(row["id"]),
        "workspace_id": str(workspace_id),
        "name": row["name"],
        "description": row["configuration"].get("description", ""),
        "status": row["status"],
        "registry_project_id": str(row["id"]),
    }


@router.patch("/workspaces/{workspace_id}/projects/{project_id}")
def update_project(workspace_id: UUID, project_id: UUID, body: ProjectInput, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    _require(request, "project:update", "project", project_id, concealed=True)
    from dataris.registry import projects

    with request.app.state.engine.begin() as connection:
        association = (
            connection.execute(
                select(workspace_projects).where(
                    workspace_projects.c.workspace_id == workspace_id,
                    workspace_projects.c.project_id == project_id,
                    workspace_projects.c.status == "active",
                )
            )
            .mappings()
            .one_or_none()
        )
        if association is None:
            raise HTTPException(404, "Resource not found")
        workspace = _check_workspace(connection, actor, workspace_id, "workspace:read")
        if workspace is None:
            raise HTTPException(404, "Resource not found")
        row = (
            connection.execute(select(projects.c.configuration).where(projects.c.id == project_id))
            .mappings()
            .one()
        )
        config = dict(row["configuration"])
        config.update(name=body.name, description=body.description)
        connection.execute(
            update(projects)
            .where(projects.c.id == project_id)
            .values(name=body.name, configuration=config, updated_at=_now())
        )
        _audit(connection, actor, "project.update", "project", project_id, workspace_id)
    return {
        "id": str(project_id),
        "workspace_id": str(workspace_id),
        "name": body.name,
        "description": body.description,
        "status": "active",
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/archive")
def archive_project(workspace_id: UUID, project_id: UUID, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    _require(request, "project:archive", "project", project_id, concealed=True)
    with request.app.state.engine.begin() as connection:
        if _check_workspace(connection, actor, workspace_id, "workspace:read") is None:
            raise HTTPException(404, "Resource not found")
        result = connection.execute(
            update(workspace_projects)
            .where(
                workspace_projects.c.workspace_id == workspace_id,
                workspace_projects.c.project_id == project_id,
                workspace_projects.c.status == "active",
            )
            .values(status="archived")
        )
        if result.rowcount == 0:
            raise HTTPException(404, "Resource not found")
        _audit(connection, actor, "project.archive", "project", project_id, workspace_id)
    return {"status": "archived"}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/members")
def list_project_members(workspace_id: UUID, project_id: UUID, request: Request):
    _require(request, "project:members", "project", project_id, concealed=True)
    from .authorization import assignments, roles

    with request.app.state.engine.begin() as connection:
        if (
            connection.execute(
                select(workspace_projects.c.project_id).where(
                    workspace_projects.c.workspace_id == workspace_id,
                    workspace_projects.c.project_id == project_id,
                    workspace_projects.c.status == "active",
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Resource not found")
        rows = (
            connection.execute(
                select(users.c.id, users.c.display_name, users.c.email, roles.c.name.label("role"))
                .select_from(
                    assignments.join(roles).join(users, assignments.c.user_id == users.c.id)
                )
                .where(
                    assignments.c.scope_type == "project", assignments.c.scope_id == str(project_id)
                )
                .order_by(users.c.display_name)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows]}


@router.put("/workspaces/{workspace_id}/projects/{project_id}/members")
def set_project_member(workspace_id: UUID, project_id: UUID, body: MemberInput, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    if body.role not in {"project_member", "viewer"}:
        raise HTTPException(422, "Role is not assignable by project administrators")
    _require(request, "project:members", "project", project_id, concealed=True)
    now = _now()
    with request.app.state.engine.begin() as connection:
        if (
            connection.execute(
                select(workspace_projects.c.project_id).where(
                    workspace_projects.c.workspace_id == workspace_id,
                    workspace_projects.c.project_id == project_id,
                    workspace_projects.c.status == "active",
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Resource not found")
        association = connection.execute(
            select(workspace_projects).where(
                workspace_projects.c.workspace_id == workspace_id,
                workspace_projects.c.project_id == project_id,
                workspace_projects.c.status == "active",
            )
        ).scalar_one_or_none()
        target = connection.execute(
            select(users.c.id).where(users.c.id == body.user_id, users.c.active.is_(True))
        ).scalar_one_or_none()
        if association is None or target is None:
            raise HTTPException(404, "Resource not found")
        assign_scoped_role(connection, target, body.role, "project", str(project_id), now)
        _audit(
            connection,
            actor,
            "project.member.assign",
            "user",
            target,
            workspace_id,
            details={"role": body.role},
        )
    return {"status": "assigned"}


@router.delete("/workspaces/{workspace_id}/projects/{project_id}/members/{user_id}")
def remove_project_member(workspace_id: UUID, project_id: UUID, user_id: UUID, request: Request):
    _csrf(request)
    actor = request.state.session["user_id"]
    _require(request, "project:members", "project", project_id, concealed=True)
    from .authorization import assignments, roles

    with request.app.state.engine.begin() as connection:
        if (
            connection.execute(
                select(workspace_projects.c.project_id).where(
                    workspace_projects.c.workspace_id == workspace_id,
                    workspace_projects.c.project_id == project_id,
                    workspace_projects.c.status == "active",
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Resource not found")
        role_ids = select(roles.c.id).where(
            roles.c.name.in_(["project_admin", "project_member", "viewer"])
        )
        result = connection.execute(
            delete(assignments).where(
                assignments.c.user_id == user_id,
                assignments.c.scope_type == "project",
                assignments.c.scope_id == str(project_id),
                assignments.c.role_id.in_(role_ids),
            )
        )
        _audit(
            connection,
            actor,
            "project.member.remove",
            "user",
            user_id,
            workspace_id,
            details={"removed": result.rowcount},
        )
    return {"status": "removed"}


@router.get("/workspaces/{workspace_id}/permissions")
def workspace_permissions(workspace_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        if _check_workspace(connection, actor, workspace_id, "workspace:read") is None:
            raise HTTPException(404, "Resource not found")
        return {
            "permissions": scoped_permissions(connection, actor, "workspace", str(workspace_id))
        }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/permissions")
def project_permissions(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        association = connection.execute(
            select(workspace_projects.c.project_id).where(
                workspace_projects.c.workspace_id == workspace_id,
                workspace_projects.c.project_id == project_id,
                workspace_projects.c.status == "active",
            )
        ).scalar_one_or_none()
        if (
            association is None
            or _check_workspace(connection, actor, workspace_id, "workspace:read") is None
        ):
            raise HTTPException(404, "Resource not found")
        return {"permissions": scoped_permissions(connection, actor, "project", str(project_id))}
