"""Project-scoped acquisition operations over the existing storage registry."""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import os
import re
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import PurePath
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from dataris.asset_registry import AssetRegistry, storage_roots
from dataris.local_storage import (
    create_staging_file,
    discard_staged_file,
    finalize_staged_asset,
)
from dataris.registry import (
    acquisitions,
    application_upload_sessions,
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
MAX_CHUNK_BYTES = 8 * 1024 * 1024
UPLOAD_SESSION_TTL = timedelta(hours=24)
UUID = uuid.UUID
LOGGER = logging.getLogger("dataris.api.acquisition")


def _upload_session(connection: Any, session_id: UUID, project_id: UUID, actor: UUID):
    row = (
        connection.execute(
            select(application_upload_sessions)
            .where(
                application_upload_sessions.c.id == session_id,
                application_upload_sessions.c.project_id == project_id,
                application_upload_sessions.c.user_id == actor,
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Upload session not found")
    if row["status"] == "active" and row["expires_at"] <= datetime.now(UTC):
        connection.execute(
            application_upload_sessions.update()
            .where(application_upload_sessions.c.id == session_id)
            .values(status="expired", updated_at=datetime.now(UTC))
        )
        from .quotas import settle

        settle(connection, row["reservation_id"], 0, commit=False)
        row = dict(row) | {"status": "expired"}
    return row


def _session_path(request: Request, row):
    from dataris.local_storage import create_staging_file

    with request.app.state.engine.connect() as connection:
        root = registry.get_storage_root(connection, row["storage_id"])
    if root is None:
        raise HTTPException(503, "Managed upload storage is unavailable")
    staged = create_staging_file(
        root, operation_id=row["id"], owned_path=_existing_session_path(root, row["id"])
    )
    return root, staged


def _existing_session_path(root, session_id):
    from dataris.local_storage import resolve_local_path

    if root.storage_type == "object_storage":
        from dataris.configuration import materialization_settings

        base, _ = materialization_settings()
        return base / "dataris-staging" / str(root.id) / str(session_id)
    return resolve_local_path(root, f".dataris-staging/{session_id}")


class UploadSizeExceededError(Exception):
    """The streamed file exceeded the application upload limit."""


class RestrictedAcquisition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    dataset_id: UUID
    url: str = Field(min_length=1, max_length=2048)


class AcquisitionPageResponse(BaseModel):
    items: list[dict[str, Any]]
    limit: int
    offset: int
    has_more: bool


class UploadSessionResponse(BaseModel):
    id: UUID
    offset: int
    expected_size: int
    status: str
    expires_at: datetime
    asset_id: UUID | None = None
    sha256: str | None = None


class UploadChunkResponse(BaseModel):
    id: UUID
    offset: int
    expected_size: int
    status: str


class FinalizedUploadResponse(BaseModel):
    asset_id: UUID
    location_id: UUID | None = None
    byte_size: int | None = None
    sha256: str | None = None
    status: str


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
def upload_asset(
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
            while block := file.file.read(CHUNK_SIZE):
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
        file.file.close()
        operation_lock.__exit__(None, None, None)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload-sessions",
    status_code=201,
    response_model=UploadSessionResponse,
)
def create_upload_session(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    dataset_id: UUID = Form(),  # noqa: B008
    filename: str = Form(),  # noqa: B008
    expected_size: int = Form(gt=0),  # noqa: B008
    expected_sha256: str = Form(pattern=r"^[a-f0-9]{64}$"),  # noqa: B008
    description: str = Form(default="", max_length=4000),  # noqa: B008
):
    actor = request.state.session["user_id"]
    if expected_size > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Upload exceeds the configured file-size limit")
    with request.app.state.engine.begin() as connection:
        _can_upload(connection, actor, workspace_id, project_id)
        visible = connection.execute(
            select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.dataset_id == dataset_id,
                project_datasets.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if visible is None:
            raise HTTPException(404, "Dataset is not available in this project")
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
        session_id = uuid.uuid4()
        reservation_id = reserve(
            connection, project_id, str(session_id), "preserved_data", expected_size
        )
        filename = _safe_filename(filename)
        connection.execute(
            application_upload_sessions.insert().values(
                id=session_id,
                project_id=project_id,
                user_id=actor,
                dataset_id=dataset_id,
                storage_id=root.id,
                reservation_id=reservation_id,
                filename=filename,
                media_type=mimetypes.guess_type(filename)[0] or "application/octet-stream",
                description=description,
                expected_size=expected_size,
                expected_sha256=expected_sha256,
                committed_offset=0,
                status="active",
                expires_at=datetime.now(UTC) + UPLOAD_SESSION_TTL,
                asset_id=uuid.uuid4(),
                location_id=uuid.uuid4(),
            )
        )
    try:
        create_staging_file(root, operation_id=session_id)
    except Exception as error:
        with request.app.state.engine.begin() as connection:
            connection.execute(
                application_upload_sessions.update()
                .where(application_upload_sessions.c.id == session_id)
                .values(status="failed")
            )
            settle(connection, reservation_id, 0, commit=False)
        raise HTTPException(503, "Managed upload staging is unavailable") from error
    return {
        "id": str(session_id),
        "offset": 0,
        "expected_size": expected_size,
        "status": "active",
        "expires_at": (datetime.now(UTC) + UPLOAD_SESSION_TTL).isoformat(),
        "asset_id": str(session_id),
        "sha256": None,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload-sessions/{session_id}",
    response_model=UploadSessionResponse,
)
def get_upload_session(workspace_id: UUID, project_id: UUID, session_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _can_upload(connection, actor, workspace_id, project_id)
        row = _upload_session(connection, session_id, project_id, actor)
    if row["status"] == "active":
        _, staged = _session_path(request, row)
        from dataris.local_storage import inspect_file

        actual = inspect_file(staged.path)
        committed = row["committed_offset"]
        if actual.observed_byte_size < committed:
            with request.app.state.engine.begin() as connection:
                connection.execute(
                    application_upload_sessions.update()
                    .where(application_upload_sessions.c.id == session_id)
                    .values(status="failed")
                )
                settle(connection, row["reservation_id"], 0, commit=False)
            raise HTTPException(
                409, "Committed staging bytes are missing; upload session failed safely"
            )
        digest = hashlib.sha256()
        with staged.path.open("rb") as stream:
            remaining = committed
            while remaining:
                block = stream.read(min(CHUNK_SIZE, remaining))
                if not block:
                    break
                digest.update(block)
                remaining -= len(block)
        if remaining or digest.hexdigest() != row["committed_sha256"]:
            with request.app.state.engine.begin() as connection:
                connection.execute(
                    application_upload_sessions.update()
                    .where(application_upload_sessions.c.id == session_id)
                    .values(status="failed")
                )
                settle(connection, row["reservation_id"], 0, commit=False)
            raise HTTPException(409, "Committed staging content failed integrity verification")
        if actual.observed_byte_size != committed:
            with staged.path.open("r+b") as stream:
                stream.truncate(committed)
                stream.flush()
                os.fsync(stream.fileno())
    return {
        "id": str(row["id"]),
        "offset": row["committed_offset"],
        "expected_size": row["expected_size"],
        "status": row["status"],
        "expires_at": row["expires_at"].isoformat(),
        "asset_id": str(row["asset_id"]) if row["asset_id"] else None,
        "sha256": row["sha256"],
    }


@router.patch(
    "/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload-sessions/{session_id}",
    response_model=UploadChunkResponse,
)
async def append_upload_chunk(
    workspace_id: UUID,
    project_id: UUID,
    session_id: UUID,
    request: Request,
    upload_offset: int = Header(ge=0),
    content_length: int | None = Header(default=None),
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _can_upload(connection, actor, workspace_id, project_id)
        row = _upload_session(connection, session_id, project_id, actor)
        if row["status"] != "active":
            raise HTTPException(409, "Upload session is not active")
        if upload_offset != row["committed_offset"]:
            raise HTTPException(409, "Upload offset conflicts with committed progress")
        if (
            content_length is None
            or content_length < 1
            or content_length > MAX_CHUNK_BYTES
            or upload_offset + content_length > row["expected_size"]
        ):
            raise HTTPException(413, "Chunk size is invalid")
        root, staged = _session_path(request, row)
        from dataris.local_storage import inspect_file

        actual = inspect_file(staged.path)
        if actual.observed_byte_size < upload_offset:
            connection.execute(
                application_upload_sessions.update()
                .where(application_upload_sessions.c.id == session_id)
                .values(status="failed")
            )
            settle(connection, row["reservation_id"], 0, commit=False)
            raise HTTPException(
                409, "Committed staging bytes are unavailable; upload failed safely"
            )
        digest = hashlib.sha256()
        with staged.path.open("rb") as stream:
            remaining = upload_offset
            while remaining:
                block = stream.read(min(CHUNK_SIZE, remaining))
                if not block:
                    break
                digest.update(block)
                remaining -= len(block)
        if remaining or digest.hexdigest() != row["committed_sha256"]:
            connection.execute(
                application_upload_sessions.update()
                .where(application_upload_sessions.c.id == session_id)
                .values(status="failed")
            )
            settle(connection, row["reservation_id"], 0, commit=False)
            raise HTTPException(409, "Committed staging content failed integrity verification")
        if actual.observed_byte_size > upload_offset:
            with staged.path.open("r+b") as stream:
                stream.truncate(upload_offset)
                stream.flush()
                os.fsync(stream.fileno())
        locked = connection.execute(
            update(application_upload_sessions)
            .where(
                application_upload_sessions.c.id == session_id,
                application_upload_sessions.c.committed_offset == upload_offset,
                application_upload_sessions.c.status == "active",
            )
            .values(status="finalizing")
            .returning(application_upload_sessions.c.id)
        ).scalar_one_or_none()
        if locked is None:
            raise HTTPException(409, "Upload session is being modified")
    path = staged.path
    try:
        from dataris.local_storage import inspect_file

        current_file = inspect_file(path)
        if current_file.observed_byte_size != upload_offset:
            raise HTTPException(409, "Staged bytes changed during request acquisition")
        written = 0
        with path.open("r+b") as target:
            target.seek(upload_offset)
            async for block in request.stream():
                written += len(block)
                if written > content_length:
                    raise HTTPException(413, "Chunk exceeds declared length")
                target.write(block)
            if written != content_length:
                raise HTTPException(400, "Chunk length does not match request")
            target.flush()
            os.fsync(target.fileno())
        with request.app.state.engine.begin() as connection:
            digest = hashlib.sha256()
            with path.open("rb") as committed_stream:
                remaining = upload_offset + written
                while remaining:
                    block = committed_stream.read(min(CHUNK_SIZE, remaining))
                    if not block:
                        raise HTTPException(409, "Staged bytes disappeared before checkpoint")
                    digest.update(block)
                    remaining -= len(block)
            connection.execute(
                application_upload_sessions.update()
                .where(
                    application_upload_sessions.c.id == session_id,
                    application_upload_sessions.c.status == "finalizing",
                )
                .values(
                    committed_offset=upload_offset + written,
                    committed_sha256=digest.hexdigest(),
                    status="active",
                    updated_at=datetime.now(UTC),
                )
            )
    except BaseException:
        with request.app.state.engine.begin() as connection:
            connection.execute(
                application_upload_sessions.update()
                .where(
                    application_upload_sessions.c.id == session_id,
                    application_upload_sessions.c.status == "finalizing",
                )
                .values(status="active")
            )
        raise
    return {
        "id": str(session_id),
        "offset": upload_offset + written,
        "expected_size": row["expected_size"],
        "status": "active",
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload-sessions/{session_id}/finalize",
    response_model=FinalizedUploadResponse,
)
def finalize_upload_session(
    workspace_id: UUID, project_id: UUID, session_id: UUID, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _can_upload(connection, actor, workspace_id, project_id)
        row = _upload_session(connection, session_id, project_id, actor)
        if row["status"] == "finalized":
            return {
                "asset_id": str(row["asset_id"]),
                "sha256": row["sha256"],
                "byte_size": row["expected_size"],
                "status": "finalized",
            }
        if row["status"] == "finalizing":
            recovered_asset = registry.get_asset(connection, row["asset_id"])
            recovered_locations = registry.list_locations(connection, row["asset_id"])
            recovered_location = next(
                (item for item in recovered_locations if item.id == row["location_id"]), None
            )
            if (
                recovered_asset is not None
                and recovered_asset.state == "finalized"
                and recovered_location is not None
                and recovered_asset.integrity.get("observed_sha256") == row["expected_sha256"]
            ):
                settle(
                    connection,
                    row["reservation_id"],
                    row["expected_size"],
                    commit=True,
                    asset_id=row["asset_id"],
                )
                connection.execute(
                    application_upload_sessions.update()
                    .where(application_upload_sessions.c.id == session_id)
                    .values(status="finalized", sha256=row["expected_sha256"])
                )
                return {
                    "asset_id": str(row["asset_id"]),
                    "location_id": str(row["location_id"]),
                    "sha256": row["expected_sha256"],
                    "byte_size": row["expected_size"],
                    "status": "finalized",
                }
            connection.execute(
                application_upload_sessions.update()
                .where(application_upload_sessions.c.id == session_id)
                .values(status="active")
            )
            row = dict(row) | {"status": "active"}
        if row["status"] != "active" or row["committed_offset"] != row["expected_size"]:
            raise HTTPException(409, "Upload is incomplete or unavailable")
        connection.execute(
            application_upload_sessions.update()
            .where(application_upload_sessions.c.id == session_id)
            .values(status="finalizing")
        )
    root, staged = _session_path(request, row)
    from dataris.local_storage import inspect_file

    inspection = inspect_file(staged.path)
    if inspection.observed_byte_size != row["expected_size"]:
        raise HTTPException(409, "Final size does not match expected size")
    if inspection.observed_sha256 != row["expected_sha256"]:
        raise HTTPException(409, "Selected file content does not match the upload session")
    asset_id, location_id = row["asset_id"], row["location_id"]
    with request.app.state.engine.begin() as connection:
        existing_asset = registry.get_asset(connection, asset_id)
        if existing_asset is None:
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "dataset_ref": str(row["dataset_id"]),
                    "role": "original",
                    "original_filename": row["filename"],
                    "media_type": row["media_type"],
                    "byte_size": inspection.observed_byte_size,
                    "integrity": {"status": "unverified", "verification_scope": "none"},
                    "provenance_refs": [f"application-upload://{session_id}"],
                    "relationships": [],
                    "state": "staging",
                    "metadata": {"description": row["description"]} if row["description"] else {},
                },
            )
        registry.register_location(
            connection,
            {
                "contract_version": "1.0",
                "location_id": str(location_id),
                "asset_ref": str(asset_id),
                "storage_ref": str(root.id),
                "relative_path": f"uploads/{row['dataset_id']}/{asset_id}/{row['filename']}",
                "availability": "available",
                "integrity_status": "unverified",
            },
        )
    result = finalize_staged_asset(
        registry,
        request.app.state.engine.connect,
        asset_id=asset_id,
        location_id=location_id,
        staged=staged,
    )
    if (
        result.observed_sha256 != inspection.observed_sha256
        or result.observed_byte_size != row["expected_size"]
    ):
        raise HTTPException(409, "Final integrity verification failed")
    with request.app.state.engine.begin() as connection:
        settle(
            connection,
            row["reservation_id"],
            result.observed_byte_size,
            commit=True,
            asset_id=result.asset_id,
        )
        connection.execute(
            application_upload_sessions.update()
            .where(application_upload_sessions.c.id == session_id)
            .values(
                status="finalized",
                asset_id=result.asset_id,
                sha256=result.observed_sha256,
                updated_at=datetime.now(UTC),
            )
        )
    return {
        "asset_id": str(result.asset_id),
        "location_id": str(result.location_id),
        "byte_size": result.observed_byte_size,
        "sha256": result.observed_sha256,
        "status": "finalized",
    }


@router.delete(
    "/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload-sessions/{session_id}",
    status_code=204,
)
def cancel_upload_session(workspace_id: UUID, project_id: UUID, session_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _can_upload(connection, actor, workspace_id, project_id)
        row = _upload_session(connection, session_id, project_id, actor)
        if row["status"] == "finalizing":
            raise HTTPException(409, "Upload session finalization is already in progress")
        if row["status"] == "finalized":
            raise HTTPException(409, "Finalized upload cannot be cancelled")
        if row["status"] in {"cancelled", "expired"}:
            return Response(status_code=204)
        connection.execute(
            application_upload_sessions.update()
            .where(application_upload_sessions.c.id == session_id)
            .values(status="cancelled")
        )
        settle(connection, row["reservation_id"], 0, commit=False)
    root, staged = _session_path(request, row)
    with suppress(Exception):
        discard_staged_file(root, staged)
    return Response(status_code=204)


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


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/acquisitions",
    response_model=AcquisitionPageResponse,
)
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


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/acquisitions/{acquisition_id}/cancel"
)
def cancel_acquisition(
    workspace_id: UUID, project_id: UUID, acquisition_id: UUID, request: Request
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permissions = scoped_permissions(connection, actor, "project", str(project_id))
        permissions.extend(scoped_permissions(connection, actor, "workspace", str(workspace_id)))
        if "project:update" not in permissions and not allowed(connection, actor, "project:update"):
            raise HTTPException(404, "Resource not found")
        visible = connection.execute(
            select(project_datasets.c.dataset_id)
            .join(acquisitions, acquisitions.c.dataset_id == project_datasets.c.dataset_id)
            .where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
                acquisitions.c.id == acquisition_id,
            )
        ).scalar_one_or_none()
        if visible is None:
            raise HTTPException(404, "Resource not found")
        row = registry.request_acquisition_cancellation(connection, acquisition_id, actor, now)
        if row is None:
            raise HTTPException(404, "Resource not found")
        if row["status"] in {"succeeded", "failed"}:
            raise HTTPException(409, "Terminal acquisition cannot be cancelled")
        return {
            "acquisition_id": str(acquisition_id),
            "status": row["status"],
            "cancellation_requested": row["cancellation_requested_at"] is not None
            or row["status"] == "running",
            "cancellation_pending": row["status"] == "running",
        }
