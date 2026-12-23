"""Project-scoped storage visibility and destination policy operations."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from dataris.asset_registry import AssetRegistry, StorageRootRecord, storage_roots
from dataris.configuration import materialization_settings
from dataris.local_storage import resolve_local_path
from dataris.registry import (
    application_operations,
    asset_locations,
    assets,
    project_datasets,
    project_storage_locations,
    project_storage_policies,
    project_storage_quotas,
    storage_transfers,
)
from dataris.storage_backends import S3StorageBackend, UnsupportedStorageOperation, capabilities_for
from dataris.storage_lifecycle import (
    reconcile_bronze_outputs,
    reconcile_project_operations,
    recover_materialization_directories,
    transfer_asset,
)

from .authorization import allowed
from .catalog import _authorized_project
from .identity import audit, workspaces
from .quotas import usage

router = APIRouter(prefix="/api/v1")


class PermittedLocations(BaseModel):
    storage_ids: list[UUID]


class StoragePolicy(BaseModel):
    purpose: str
    storage_id: UUID


class StorageRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    storage_id: UUID = Field(default_factory=uuid4)
    type: str
    role: str
    configuration: dict


class StorageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    configuration: dict | None = None
    enabled: bool | None = None


class QuotaConfiguration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quota_bytes: int = Field(ge=0)
    operation_limit_bytes: int = Field(ge=0)
    temporary_limit_bytes: int = Field(ge=0)


class StorageTransferRequest(BaseModel):
    source_location_id: UUID
    destination_storage_id: UUID
    destination_path: str = Field(min_length=1, max_length=4096)
    operation_id: UUID = Field(default_factory=uuid4)
    relocate: bool = False


class RecoveryRequest(BaseModel):
    dry_run: bool = True


def _capabilities(root: StorageRootRecord) -> dict:
    read_only = root.configuration.get("access", {}).get("write") == "denied"
    if root.storage_type == "object_storage":
        backend = S3StorageBackend(root)
        if root.configuration.get("access", {}).get("read") != "allowed":
            return capabilities_for(root.storage_type, read_only=True).__dict__
        try:
            return backend.validate_connectivity().__dict__
        except UnsupportedStorageOperation:
            raise
        except Exception:
            return capabilities_for(root.storage_type, read_only=read_only).__dict__
    return capabilities_for(root.storage_type, read_only=read_only).__dict__


class StorageCapabilitiesResponse(BaseModel):
    mode: str
    direct_read: bool
    direct_write: bool
    random_access: bool
    range_read: bool
    conditional_create: bool
    atomic_rename: bool
    exclusive_create: bool
    resumable_transfer: bool
    listing_consistency: str
    read_only: bool
    verification: str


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


def _manage_project_quota(connection, actor: UUID, workspace_id: UUID, project_id: UUID) -> None:
    _authorized_project(connection, actor, workspace_id, project_id)
    from .authorization import scoped_permissions

    if "workspace:update" not in scoped_permissions(
        connection, actor, "workspace", str(workspace_id)
    ) and "project:update" not in scoped_permissions(connection, actor, "project", str(project_id)):
        raise HTTPException(404, "Resource not found")


def _storage_admin(connection, actor: UUID, workspace_id: UUID) -> None:
    from .authorization import scoped_permissions

    if "workspace:update" not in scoped_permissions(
        connection, actor, "workspace", str(workspace_id)
    ) and not allowed(connection, actor, "instance:admin"):
        raise HTTPException(404, "Resource not found")


@router.post("/workspaces/{workspace_id}/storage/registered", status_code=201, response_model=dict)
def register_storage(workspace_id: UUID, body: StorageRegistration, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    document = {
        "contract_version": "1.0",
        "storage_id": str(body.storage_id),
        "type": body.type,
        "role": body.role,
        **body.configuration,
    }
    with request.app.state.engine.begin() as connection:
        _storage_admin(connection, actor, workspace_id)
        try:
            root = AssetRegistry().register_storage_root(connection, document)
        except (ValueError, KeyError) as error:
            raise HTTPException(422, "Storage configuration is invalid") from error
        audit(
            connection,
            actor,
            "storage.root.register",
            "succeeded",
            datetime.now(UTC),
            resource_type="storage",
            resource_id=str(root.id),
            scope_id=str(workspace_id),
        )
    return {
        "id": str(root.id),
        "type": root.storage_type,
        "role": root.role,
        "configuration": _safe_configuration(root.configuration),
        "enabled": True,
        "capabilities": _capabilities(root),
    }


@router.patch("/workspaces/{workspace_id}/storage/registered/{storage_id}")
def update_storage(workspace_id: UUID, storage_id: UUID, body: StorageUpdate, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _storage_admin(connection, actor, workspace_id)
        row = (
            connection.execute(
                select(storage_roots).where(storage_roots.c.id == storage_id).with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Storage root not found")
        if body.configuration is not None:
            references = connection.execute(
                select(project_storage_locations.c.project_id).where(
                    project_storage_locations.c.storage_id == storage_id
                )
            ).first()
            if references and body.configuration != row["configuration"]:
                raise HTTPException(
                    409, "Referenced storage configuration is immutable; register a new root"
                )
            updated = {
                **body.configuration,
                "storage_id": str(storage_id),
                "type": row["storage_type"],
                "role": row["role"],
                "contract_version": "1.0",
            }
            try:
                AssetRegistry()._validate(
                    "https://dataris.invalid/schemas/storage.schema.json", updated
                )
            except Exception as error:
                raise HTTPException(422, "Storage configuration is invalid") from error
            connection.execute(
                update(storage_roots)
                .where(storage_roots.c.id == storage_id)
                .values(configuration=updated, updated_at=datetime.now(UTC))
            )
        if body.enabled is False:
            required = connection.execute(
                select(project_storage_policies.c.project_id).where(
                    project_storage_policies.c.storage_id == storage_id
                )
            ).first()
            if required:
                raise HTTPException(409, "Storage root is selected by an active project policy")
        if body.enabled is not None:
            connection.execute(
                update(storage_roots)
                .where(storage_roots.c.id == storage_id)
                .values(enabled=body.enabled, updated_at=datetime.now(UTC))
            )
        audit(
            connection,
            actor,
            "storage.root.update",
            "succeeded",
            datetime.now(UTC),
            resource_type="storage",
            resource_id=str(storage_id),
            scope_id=str(workspace_id),
        )
    return {
        "id": str(storage_id),
        "enabled": body.enabled if body.enabled is not None else row["enabled"],
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/storage/quota")
def get_project_quota(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        values = usage(connection, project_id)
    return values


@router.put("/workspaces/{workspace_id}/projects/{project_id}/storage/quota")
def set_project_quota(
    workspace_id: UUID, project_id: UUID, body: QuotaConfiguration, request: Request
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _manage_project_quota(connection, actor, workspace_id, project_id)
        current = usage(connection, project_id)
        committed = current["committed_bytes"] or 0
        reserved = current["reserved_bytes"] or 0
        if committed + reserved > body.quota_bytes:
            raise HTTPException(409, "Quota cannot be lower than committed and reserved usage")
        connection.execute(
            pg_insert(project_storage_quotas)
            .values(project_id=project_id, **body.model_dump())
            .on_conflict_do_update(
                index_elements=[project_storage_quotas.c.project_id],
                set_={**body.model_dump(), "updated_at": datetime.now(UTC)},
            )
        )
        audit(
            connection,
            actor,
            "storage.project_quota.update",
            "succeeded",
            datetime.now(UTC),
            resource_type="project",
            resource_id=str(project_id),
            scope_id=str(project_id),
        )
        values = usage(connection, project_id)
    return values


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
                "enabled": root["enabled"],
                "type": root["storage_type"],
                "role": root["role"],
                "configuration": _safe_configuration(root["configuration"]),
                "capabilities": _capabilities(
                    StorageRootRecord(
                        root["id"], root["storage_type"], root["role"], root["configuration"]
                    )
                ),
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
                "active": row["enabled"],
                "configuration": _safe_configuration(row["configuration"]),
                "selected_for": row["purpose"],
                "capabilities": _capabilities(
                    StorageRootRecord(
                        row["id"], row["storage_type"], row["role"], row["configuration"]
                    )
                ),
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
        rows = (
            connection.execute(
                select(storage_roots.c.id).where(
                    storage_roots.c.id.in_(body.storage_ids or [UUID(int=0)]),
                    storage_roots.c.enabled.is_(True),
                )
            )
            .scalars()
            .all()
        )
        if set(rows) != set(body.storage_ids):
            raise HTTPException(422, "One or more storage locations are not registered")
        # A location cannot remain selected once it is removed from this project's allowlist.
        required = connection.execute(
            select(project_storage_policies.c.storage_id)
            .where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.storage_id.not_in(body.storage_ids or [UUID(int=0)]),
            )
            .limit(1)
        ).first()
        if required:
            raise HTTPException(409, "A selected project destination must remain permitted")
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
    purposes = {
        "preserved_data",
        "bronze_outputs",
        "silver_outputs",
        "gold_outputs",
        "supporting_evidence",
        "temporary_workspace",
        "packages",
        "delivery",
    }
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
        if not root["enabled"]:
            raise HTTPException(409, "Storage location is inactive")
        caps = capabilities_for(
            root["storage_type"],
            read_only=root["configuration"].get("access", {}).get("write") == "denied",
        )
        if body.purpose not in {"preserved_data", "temporary_workspace"} and not caps.direct_write:
            raise HTTPException(422, "Storage backend cannot perform this operation")
        compatible_roles = {
            "preserved_data": {"preserved_data"},
            "bronze_outputs": {"derived_outputs"},
            "silver_outputs": {"derived_outputs"},
            "gold_outputs": {"derived_outputs"},
            "supporting_evidence": {"derived_outputs", "archive"},
            "temporary_workspace": {"temporary_workspace"},
            "packages": {"archive", "derived_outputs"},
            "delivery": {"archive"},
        }
        if root["role"] not in compatible_roles[body.purpose]:
            raise HTTPException(422, "Storage root role is incompatible with this operation")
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
        if not row["enabled"]:
            raise HTTPException(409, "Storage location is inactive")
        root = StorageRootRecord(storage_id, row["storage_type"], row["role"], row["configuration"])
    if root.storage_type == "object_storage":
        try:
            capabilities = S3StorageBackend(root).validate_connectivity()
        except UnsupportedStorageOperation as error:
            raise HTTPException(
                501,
                detail={"code": error.code, "message": "Storage operation is unsupported"},
            ) from error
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


@router.post("/workspaces/{workspace_id}/projects/{project_id}/storage/assets/{asset_id}/transfers")
def create_storage_transfer(
    workspace_id: UUID,
    project_id: UUID,
    asset_id: UUID,
    body: StorageTransferRequest,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit_project(connection, actor, workspace_id, project_id)
        asset = connection.execute(
            select(assets.c.id).where(
                assets.c.id == asset_id,
                assets.c.dataset_id.in_(
                    select(project_datasets.c.dataset_id).where(
                        project_datasets.c.project_id == project_id,
                        project_datasets.c.enabled.is_(True),
                    )
                ),
            )
        ).scalar_one_or_none()
        if asset is None:
            raise HTTPException(404, "Asset not found")
        allowed_ids = set(
            connection.execute(
                select(project_storage_locations.c.storage_id).where(
                    project_storage_locations.c.project_id == project_id
                )
            ).scalars()
        )
        source = (
            connection.execute(
                select(asset_locations).where(
                    asset_locations.c.id == body.source_location_id,
                    asset_locations.c.asset_id == asset_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if source is None or source["storage_id"] not in allowed_ids:
            raise HTTPException(404, "Asset location not found")
        if body.destination_storage_id not in allowed_ids:
            raise HTTPException(404, "Destination storage not authorized")
    try:
        result = transfer_asset(
            AssetRegistry(),
            request.app.state.engine.connect,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=body.source_location_id,
            destination_storage_id=body.destination_storage_id,
            destination_path=body.destination_path,
            allowed_storage_ids=allowed_ids,
            relocate=body.relocate,
            operation_id=body.operation_id,
        )
    except Exception as error:
        raise HTTPException(409, "Verified storage transfer could not be completed") from error
    return _transfer_payload(result)


@router.get("/workspaces/{workspace_id}/projects/{project_id}/storage/transfers")
def list_storage_transfers(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = connection.execute(
            select(storage_transfers)
            .where(storage_transfers.c.project_id == project_id)
            .order_by(storage_transfers.c.created_at.desc())
            .limit(100)
        ).mappings()
        return [_transfer_payload(row) for row in rows]


@router.post("/workspaces/{workspace_id}/projects/{project_id}/storage/recovery")
def recover_project_storage(
    workspace_id: UUID, project_id: UUID, body: RecoveryRequest, request: Request
):
    actor = request.state.session["user_id"]
    if not body.dry_run and not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit_project(connection, actor, workspace_id, project_id)
        return reconcile_project_operations(connection, project_id, dry_run=body.dry_run)


@router.post("/workspaces/{workspace_id}/projects/{project_id}/storage/bronze-orphans/reconcile")
def reconcile_project_bronze_orphans(
    workspace_id: UUID,
    project_id: UUID,
    body: RecoveryRequest,
    request: Request,
    storage_id: UUID,
    operation_id: UUID | None = None,
):
    actor = request.state.session["user_id"]
    if not body.dry_run and not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit_project(connection, actor, workspace_id, project_id)
        permitted = connection.execute(
            select(project_storage_locations.c.storage_id).where(
                project_storage_locations.c.project_id == project_id,
                project_storage_locations.c.storage_id == storage_id,
            )
        ).scalar_one_or_none()
        if permitted is None:
            raise HTTPException(404, "Storage location not found")
        if operation_id is not None:
            owned = connection.execute(
                select(application_operations.c.id).where(
                    application_operations.c.id == operation_id,
                    application_operations.c.project_id == project_id,
                    application_operations.c.output_storage_id == storage_id,
                )
            ).scalar_one_or_none()
            if owned is None:
                raise HTTPException(404, "Operation not found")
    return reconcile_bronze_outputs(
        AssetRegistry(),
        request.app.state.engine.connect,
        storage_id=storage_id,
        operation_id=operation_id,
        dry_run=body.dry_run,
    )


@router.post("/workspaces/{workspace_id}/storage/recovery/materializations")
def recover_materializations(workspace_id: UUID, body: RecoveryRequest, request: Request):
    actor = request.state.session["user_id"]
    if not body.dry_run and not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _storage_admin(connection, actor, workspace_id)
    temporary_root, _ = materialization_settings()
    diagnostics = recover_materialization_directories(temporary_root, dry_run=body.dry_run)
    return {
        "dry_run": body.dry_run,
        "orphaned_materializations": [
            {"operation_id": item["operation_id"]} for item in diagnostics
        ],
    }


def _transfer_payload(row) -> dict:
    visible = {
        "id",
        "project_id",
        "asset_id",
        "source_location_id",
        "destination_storage_id",
        "destination_path",
        "kind",
        "status",
        "attempts",
        "integrity",
        "recovery",
        "destination_location_id",
        "created_at",
        "updated_at",
    }
    return {
        key: (str(value) if isinstance(value, UUID) else value)
        for key, value in row.items()
        if key in visible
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
