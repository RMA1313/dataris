"""Project-scoped acquisition operations over the existing storage registry."""

from __future__ import annotations

import logging
import mimetypes
import re
import uuid
from contextlib import suppress
from pathlib import PurePath
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from dataris.asset_registry import AssetRegistry, storage_roots
from dataris.local_storage import (
    create_staging_file,
    discard_staged_file,
    finalize_staged_asset,
)
from dataris.registry import (
    acquisitions,
    datasets,
    project_datasets,
    project_sources,
    project_storage_locations,
    project_storage_policies,
    sources,
)
from dataris.storage_lifecycle import operation_liveness_lock

from .authorization import allowed, scoped_permissions
from .catalog import _authorized_project
from .quotas import extend, reserve, settle

router = APIRouter(prefix="/api/v1")
registry = AssetRegistry()
MAX_UPLOAD_BYTES = 100_000_000
MAX_REQUEST_BYTES = 101_000_000
CHUNK_SIZE = 1024 * 1024
UUID = uuid.UUID
LOGGER = logging.getLogger("dataris.api.acquisition")


class UploadSizeExceededError(Exception):
    """The streamed file exceeded the application upload limit."""


class RestrictedAcquisition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    dataset_id: UUID
    url: str = Field(min_length=1, max_length=2048)


def _authenticate(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(_authenticate))


def _can_upload(connection: Any, actor: UUID, workspace_id: UUID, project_id: UUID) -> None:
    _authorized_project(connection, actor, workspace_id, project_id)
    permissions = scoped_permissions(connection, actor, "project", str(project_id))
    permissions.extend(scoped_permissions(connection, actor, "workspace", str(workspace_id)))
    if "project:update" not in permissions and not allowed(connection, actor, "project:update"):
        raise HTTPException(404, "Resource not found")


def _safe_filename(value: str) -> str:
    name = PurePath(value.replace("\\", "/")).name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")[:180]
    if not name or name in {".", ".."}:
        return "upload.bin"
    return name


@router.post("/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload")
async def upload_asset(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    dataset_id: UUID = Form(),  # noqa: B008
    source_id: UUID | None = Form(default=None),  # noqa: B008
    description: str = Form(default="", max_length=4000),  # noqa: B008
    file: UploadFile = File(),  # noqa: B008
):
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            request_size = int(declared)
        except ValueError as error:
            raise HTTPException(400, "Invalid request size") from error
        if request_size > MAX_REQUEST_BYTES:
            raise HTTPException(413, "Upload request exceeds the configured limit")
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _can_upload(connection, actor, workspace_id, project_id)
        dataset = connection.execute(
            select(datasets.c.id)
            .join(project_datasets, project_datasets.c.dataset_id == datasets.c.id)
            .where(
                datasets.c.id == dataset_id,
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if dataset is None:
            raise HTTPException(404, "Dataset is not available in this project")
        if source_id is not None:
            visible_source = connection.execute(
                select(sources.c.id)
                .join(project_sources, project_sources.c.source_id == sources.c.id)
                .where(
                    sources.c.id == source_id,
                    project_sources.c.project_id == project_id,
                    project_sources.c.enabled.is_(True),
                )
            ).scalar_one_or_none()
            if visible_source is None:
                raise HTTPException(404, "Source is not available in this project")
        root_row = (
            connection.execute(
                select(storage_roots)
                .join(
                    project_storage_policies,
                    project_storage_policies.c.storage_id == storage_roots.c.id,
                )
                .join(
                    project_storage_locations,
                    (project_storage_locations.c.storage_id == storage_roots.c.id)
                    & (
                        project_storage_locations.c.project_id
                        == project_storage_policies.c.project_id
                    ),
                )
                .where(
                    project_storage_policies.c.project_id == project_id,
                    project_storage_policies.c.purpose == "preserved_data",
                    storage_roots.c.role == "preserved_data",
                    storage_roots.c.enabled.is_(True),
                )
            )
            .mappings()
            .one_or_none()
        )
        if root_row is None:
            raise HTTPException(409, "This project has no authorized preserved-data destination")
        root = registry.get_storage_root(connection, root_row["id"])
    if root is None:
        raise HTTPException(503, "Managed upload storage is unavailable")
    asset_id, location_id, operation_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        reservation_id = reserve(connection, project_id, str(operation_id), "preserved_data", 0)
    filename = _safe_filename(file.filename or "upload.bin")
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    staging = create_staging_file(root, operation_id=operation_id)
    operation_lock = operation_liveness_lock(request.app.state.engine.connect, operation_id)
    try:
        operation_lock.__enter__()
    except Exception:
        with request.app.state.engine.begin() as connection:
            settle(connection, reservation_id, 0, commit=False)
        discard_staged_file(root, staging)
        raise
    registered = False
    try:
        size = 0
        reserved_bytes = 0
        if not staging.path.is_file():
            raise HTTPException(503, "Managed upload staging is unavailable")
        with staging.path.open("wb") as destination:
            while block := await file.read(CHUNK_SIZE):
                if size + len(block) > MAX_UPLOAD_BYTES:
                    raise UploadSizeExceededError
                if size + len(block) > reserved_bytes:
                    extension = min(
                        size + len(block) - reserved_bytes, MAX_UPLOAD_BYTES - reserved_bytes
                    )
                    with request.app.state.engine.begin() as connection:
                        extend(connection, reservation_id, extension)
                    reserved_bytes += extension
                destination.write(block)
                size += len(block)
            destination.flush()
            import os

            os.fsync(destination.fileno())
        with request.app.state.engine.begin() as connection:
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "dataset_ref": str(dataset_id),
                    "role": "original",
                    "original_filename": filename,
                    "media_type": media_type,
                    "byte_size": size,
                    "integrity": {"status": "unverified", "verification_scope": "none"},
                    "provenance_refs": [f"application-upload://{operation_id}"],
                    "relationships": [],
                    "state": "staging",
                    "metadata": {"description": description} if description else {},
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(asset_id),
                    "storage_ref": str(root.id),
                    "relative_path": f"uploads/{dataset_id}/{asset_id}/{filename}",
                    "availability": "available",
                    "integrity_status": "unverified",
                },
            )
            registered = True
        result = finalize_staged_asset(
            registry,
            request.app.state.engine.connect,
            asset_id=asset_id,
            location_id=location_id,
            staged=staging,
        )
        with request.app.state.engine.begin() as connection:
            settle(
                connection,
                reservation_id,
                result.observed_byte_size,
                commit=True,
                asset_id=result.asset_id,
            )
        return {
            "asset_id": str(result.asset_id),
            "location_id": str(result.location_id),
            "byte_size": result.observed_byte_size,
            "sha256": result.observed_sha256,
            "state": result.state,
            "integrity_status": result.integrity_status,
        }
    except UploadSizeExceededError as error:
        with request.app.state.engine.begin() as connection:
            settle(connection, reservation_id, 0, commit=False)
        if registered:
            registry.transition_asset(
                request.app.state.engine.connect,
                asset_id,
                expected_state="staging",
                state="incomplete",
            )
        discard_staged_file(root, staging)
        raise HTTPException(413, "Upload exceeds the configured file-size limit") from error
    except ValueError as error:
        with request.app.state.engine.begin() as connection:
            settle(connection, reservation_id, 0, commit=False)
        if registered:
            registry.transition_asset(
                request.app.state.engine.connect,
                asset_id,
                expected_state="staging",
                state="incomplete",
            )
        with suppress(Exception):
            discard_staged_file(root, staging)
        LOGGER.warning("Upload registration rejected error_type=%s", type(error).__name__)
        raise HTTPException(422, "Upload could not be registered safely") from error
    except Exception:
        with suppress(Exception), request.app.state.engine.begin() as connection:
            settle(connection, reservation_id, 0, commit=False)
        LOGGER.exception("Upload failed outside expected validation")
        if registered:
            with suppress(Exception):
                registry.transition_asset(
                    request.app.state.engine.connect,
                    asset_id,
                    expected_state="staging",
                    state="incomplete",
                )
        with suppress(Exception):
            discard_staged_file(root, staging)
        raise
    finally:
        try:
            await file.close()
        finally:
            operation_lock.__exit__(None, None, None)


@router.post("/workspaces/{workspace_id}/projects/{project_id}/acquisitions/url", status_code=501)
def submit_url_acquisition(
    workspace_id: UUID, project_id: UUID, payload: RestrictedAcquisition, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _can_upload(connection, actor, workspace_id, project_id)
        raise HTTPException(
            501,
            detail={
                "code": "network_acquisition_unavailable",
                "message": (
                    "User URL acquisition is unavailable until the worker enforces an "
                    "approved destination boundary."
                ),
            },
        )


@router.get("/workspaces/{workspace_id}/projects/{project_id}/acquisitions")
def acquisition_history(workspace_id: UUID, project_id: UUID, request: Request, limit: int = 50):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = (
            connection.execute(
                select(acquisitions)
                .where(
                    acquisitions.c.dataset_id.in_(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    )
                )
                .order_by(acquisitions.c.started_at.desc())
                .limit(max(1, min(limit, 100)))
            )
            .mappings()
            .all()
        )
    return jsonable_encoder({"items": [dict(row) for row in rows]})
