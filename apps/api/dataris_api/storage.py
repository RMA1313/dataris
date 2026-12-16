"""Project-scoped storage visibility and destination policy operations."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, select

from dataris.asset_registry import StorageRootRecord, storage_roots
from dataris.local_storage import resolve_local_path
from dataris.registry import project_storage_locations, project_storage_policies
from dataris.storage_backends import S3StorageBackend, capabilities_for

from .catalog import _authorized_project
from .identity import audit, workspaces

router = APIRouter(prefix="/api/v1")


class PermittedLocations(BaseModel):
    storage_ids: list[UUID]


class StoragePolicy(BaseModel):
    purpose: str
    storage_id: UUID


def authenticate_request(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(authenticate_request))


def _edit_project(connection, actor: UUID, workspace_id: UUID, project_id: UUID) -> None:
    _authorized_project(connection, actor, workspace_id, project_id, "project:update")


def _manage_project_locations(
    connection, actor: UUID, workspace_id: UUID, project_id: UUID
) -> None:
    _authorized_project(connection, actor, workspace_id, project_id)
    from .authorization import scoped_permissions

    if "workspace:update" not in scoped_permissions(
        connection, actor, "workspace", str(workspace_id)
    ):
        raise HTTPException(404, "Resource not found")


@router.get("/workspaces/{workspace_id}/storage/registered")
def list_registered_storage(workspace_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        workspace = connection.execute(
            select(workspaces.c.id).where(
                workspaces.c.id == workspace_id, workspaces.c.status == "active"
            )
        ).scalar_one_or_none()
        from .authorization import scoped_permissions

        if workspace is None or "workspace:update" not in scoped_permissions(
            connection, actor, "workspace", str(workspace_id)
        ):
            raise HTTPException(404, "Resource not found")
        roots = (
            connection.execute(select(storage_roots).order_by(storage_roots.c.id)).mappings().all()
        )
    return {
        "items": [
            {
                "id": str(root["id"]),
                "type": root["storage_type"],
                "role": root["role"],
                "configuration": _safe_configuration(root["configuration"]),
                "capabilities": capabilities_for(
                    root["storage_type"],
                    read_only=root["configuration"].get("access", {}).get("write") == "denied",
                ).__dict__,
            }
            for root in roots
        ]
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/storage")
def list_project_storage(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = (
            connection.execute(
                select(storage_roots, project_storage_policies.c.purpose)
                .join(
                    project_storage_locations,
                    project_storage_locations.c.storage_id == storage_roots.c.id,
                )
                .outerjoin(
                    project_storage_policies,
                    (
                        project_storage_policies.c.project_id
                        == project_storage_locations.c.project_id
                    )
                    & (project_storage_policies.c.storage_id == storage_roots.c.id),
                )
                .where(project_storage_locations.c.project_id == project_id)
                .order_by(storage_roots.c.id)
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {
                "id": str(row["id"]),
                "type": row["storage_type"],
                "role": row["role"],
                "configuration": _safe_configuration(row["configuration"]),
                "selected_for": row["purpose"],
                "capabilities": capabilities_for(
                    row["storage_type"],
                    read_only=row["configuration"].get("access", {}).get("write") == "denied",
                ).__dict__,
            }
            for row in rows
        ]
    }


@router.put("/workspaces/{workspace_id}/projects/{project_id}/storage/locations")
def set_permitted_locations(
    workspace_id: UUID, project_id: UUID, body: PermittedLocations, request: Request
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _manage_project_locations(connection, actor, workspace_id, project_id)
        if body.storage_ids:
            rows = (
                connection.execute(
                    select(storage_roots.c.id).where(storage_roots.c.id.in_(body.storage_ids))
                )
                .scalars()
                .all()
            )
            if set(rows) != set(body.storage_ids):
                raise HTTPException(422, "One or more storage locations are not registered")
        connection.execute(
            delete(project_storage_locations).where(
                project_storage_locations.c.project_id == project_id
            )
        )
        for storage_id in set(body.storage_ids):
            connection.execute(
                project_storage_locations.insert().values(
                    project_id=project_id, storage_id=storage_id
                )
            )
        # A location cannot remain selected once it is removed from this project's allowlist.
        connection.execute(
            delete(project_storage_policies).where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.storage_id.not_in(body.storage_ids or [UUID(int=0)]),
            )
        )
        audit(
            connection,
            actor,
            "storage.project_locations.update",
            "succeeded",
            datetime.now(UTC),
            resource_type="project",
            resource_id=str(project_id),
            scope_id=str(project_id),
        )
    return {"storage_ids": [str(item) for item in sorted(set(body.storage_ids), key=str)]}


@router.put("/workspaces/{workspace_id}/projects/{project_id}/storage/policies")
def set_storage_policy(workspace_id: UUID, project_id: UUID, body: StoragePolicy, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    purposes = {"preserved_data", "derived_outputs", "temporary_workspace", "archive"}
    with request.app.state.engine.begin() as connection:
        _edit_project(connection, actor, workspace_id, project_id)
        if body.purpose not in purposes:
            raise HTTPException(422, "Storage purpose is invalid")
        permitted = connection.execute(
            select(project_storage_locations.c.storage_id).where(
                project_storage_locations.c.project_id == project_id,
                project_storage_locations.c.storage_id == body.storage_id,
            )
        ).scalar_one_or_none()
        root = (
            connection.execute(select(storage_roots).where(storage_roots.c.id == body.storage_id))
            .mappings()
            .one_or_none()
        )
        if permitted is None or root is None:
            raise HTTPException(404, "Storage location is not permitted for this project")
        if root["role"] != body.purpose:
            raise HTTPException(422, "Storage location does not support this purpose")
        connection.execute(
            project_storage_policies.delete().where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == body.purpose,
            )
        )
        connection.execute(
            project_storage_policies.insert().values(
                project_id=project_id, purpose=body.purpose, storage_id=body.storage_id
            )
        )
        audit(
            connection,
            actor,
            "storage.project_policy.update",
            "succeeded",
            datetime.now(UTC),
            resource_type="project",
            resource_id=str(project_id),
            scope_id=str(project_id),
        )
    return {"purpose": body.purpose, "storage_id": str(body.storage_id)}


@router.post("/workspaces/{workspace_id}/projects/{project_id}/storage/{storage_id}/validate")
def validate_storage_location(
    workspace_id: UUID, project_id: UUID, storage_id: UUID, request: Request
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        permitted = connection.execute(
            select(project_storage_locations.c.storage_id).where(
                project_storage_locations.c.project_id == project_id,
                project_storage_locations.c.storage_id == storage_id,
            )
        ).scalar_one_or_none()
        row = (
            connection.execute(select(storage_roots).where(storage_roots.c.id == storage_id))
            .mappings()
            .one_or_none()
        )
        if permitted is None or row is None:
            raise HTTPException(404, "Storage location is not permitted for this project")
        root = StorageRootRecord(storage_id, row["storage_type"], row["role"], row["configuration"])
    if root.storage_type == "object_storage":
        capabilities = S3StorageBackend(root).validate_connectivity()
        capacity = {"state": "unknown"}
    else:
        resolved = resolve_local_path(root, "dataris-connectivity-check", allow_missing=True)
        usage = shutil.disk_usage(resolved.parent)
        capabilities = capabilities_for(
            root.storage_type,
            read_only=root.configuration.get("access", {}).get("write") == "denied",
        )
        capacity = {"state": "available", "free_bytes": usage.free, "total_bytes": usage.total}
    return {
        "status": "available",
        "capabilities": capabilities.__dict__,
        "capacity": capacity,
    }


def _safe_configuration(value):
    """Return backend facts without paths, endpoints, or credential references."""
    root = value.get("root", {})
    return {
        "type": value.get("type"),
        "root": {"configured": bool(root.get("uri") or root.get("environment_variable"))},
        "access": value.get("access", {}),
        "availability": value.get("availability"),
    }
