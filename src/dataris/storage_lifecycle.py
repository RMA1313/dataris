"""Verified, project-scoped replication and relocation for registered assets."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import stat
import tempfile
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from dataris.local_storage import (
    StorageAccessError,
    inspect_file,
    prepare_local_destination,
    resolve_local_path,
)
from dataris.registry import (
    asset_locations,
    project_storage_reservations,
    storage_transfers,
)
from dataris.storage_backends import S3StorageBackend, open_registered_asset

if TYPE_CHECKING:
    from dataris.asset_registry import AssetRegistry


def transfer_asset(
    registry: AssetRegistry,
    connection_factory: Any,
    *,
    project_id: UUID,
    asset_id: UUID,
    source_location_id: UUID,
    destination_storage_id: UUID,
    destination_path: str,
    allowed_storage_ids: set[UUID],
    relocate: bool = False,
    operation_id: UUID | None = None,
) -> dict[str, Any]:
    identity = operation_id or uuid4()
    with operation_liveness_lock(connection_factory, identity):
        return _transfer_asset_locked(
            registry,
            connection_factory,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=source_location_id,
            destination_storage_id=destination_storage_id,
            destination_path=destination_path,
            allowed_storage_ids=allowed_storage_ids,
            relocate=relocate,
            operation_id=identity,
        )


@contextmanager
def operation_liveness_lock(connection_factory: Any, operation_id: UUID | str):
    """Hold a PostgreSQL session lock for the lifetime of one active operation."""
    key = _advisory_key(operation_id)
    connection = connection_factory()
    try:
        connection.execute(select(func.pg_advisory_lock(key)))
        yield
    finally:
        with suppress(Exception):
            connection.execute(select(func.pg_advisory_unlock(key)))
        connection.close()


def _advisory_key(operation_id: UUID | str) -> int:
    import hashlib

    return int.from_bytes(
        hashlib.sha256(str(operation_id).encode()).digest()[:8], "big", signed=True
    )


def _transfer_asset_locked(
    registry: AssetRegistry,
    connection_factory: Any,
    *,
    project_id: UUID,
    asset_id: UUID,
    source_location_id: UUID,
    destination_storage_id: UUID,
    destination_path: str,
    allowed_storage_ids: set[UUID],
    relocate: bool = False,
    operation_id: UUID | None = None,
) -> dict[str, Any]:
    """Copy and verify bytes before registering the new location; retries are idempotent."""
    identity = operation_id or uuid4()
    if destination_storage_id not in allowed_storage_ids:
        raise StorageAccessError("Destination storage is not authorized for this project")
    source = open_registered_asset(
        registry,
        connection_factory,
        asset_id=asset_id,
        location_id=source_location_id,
        allowed_storage_ids=allowed_storage_ids,
    )
    with connection_factory() as connection:
        existing = (
            connection.execute(select(storage_transfers).where(storage_transfers.c.id == identity))
            .mappings()
            .one_or_none()
        )
        if existing and existing["status"] in {"verified", "completed"}:
            return dict(existing)
        destination = registry.get_storage_root(connection, destination_storage_id)
        if (
            destination is None
            or destination.configuration.get("access", {}).get("write") != "allowed"
        ):
            raise StorageAccessError("Destination storage does not permit writes")
        known_destination = (
            connection.execute(
                select(asset_locations).where(
                    asset_locations.c.storage_id == destination_storage_id,
                    asset_locations.c.relative_path == destination_path,
                )
            )
            .mappings()
            .one_or_none()
        )
        if known_destination is not None and (
            known_destination["asset_id"] != asset_id
            or known_destination["integrity_status"] != "verified"
            or known_destination["availability"] != "available"
        ):
            raise StorageAccessError("Destination path is already claimed by another location")
        if existing is None:
            connection.execute(
                storage_transfers.insert().values(
                    id=identity,
                    project_id=project_id,
                    asset_id=asset_id,
                    source_location_id=source_location_id,
                    destination_storage_id=destination_storage_id,
                    destination_path=destination_path,
                    kind="relocate" if relocate else "replicate",
                    status="running",
                    attempts=1,
                    owner_pid=os.getpid(),
                    owner_host=socket.gethostname(),
                    recovery={"retry_is_resumable": False},
                )
            )
        else:
            fixed = (
                existing["project_id"],
                existing["asset_id"],
                existing["source_location_id"],
                existing["destination_storage_id"],
                existing["destination_path"],
                existing["kind"],
            )
            requested = (
                project_id,
                asset_id,
                source_location_id,
                destination_storage_id,
                destination_path,
                "relocate" if relocate else "replicate",
            )
            if fixed != requested:
                raise StorageAccessError("Operation identity is already bound to another transfer")
            connection.execute(
                update(storage_transfers)
                .where(storage_transfers.c.id == identity)
                .values(
                    status="running",
                    attempts=storage_transfers.c.attempts + 1,
                    owner_pid=os.getpid(),
                    owner_host=socket.gethostname(),
                    recovery={"retry_is_resumable": False},
                    updated_at=datetime.now(UTC),
                )
            )
        connection.commit()
    expected_hash = source.asset.integrity.get("observed_sha256")
    expected_size = source.asset.byte_size
    temp_path: Path | None = None
    try:
        digest, size = hashlib.sha256(), 0
        if destination.storage_type == "object_storage":
            backend = S3StorageBackend(destination)
            if backend.exists(destination_path):
                observed = backend.inspect(destination_path)
                if (
                    observed.observed_sha256 != expected_hash
                    or observed.observed_byte_size != expected_size
                ):
                    raise StorageAccessError(
                        "Destination already exists with different content; overwrite is prohibited"
                    )
            else:
                with source.open() as stream:
                    observed = backend.write_staged(
                        destination_path,
                        stream,
                        max_bytes=expected_size,
                        expected_sha256=expected_hash,
                    )
        elif destination.storage_type in {"local_filesystem", "network_filesystem"}:
            target = prepare_local_destination(destination, destination_path)
            descriptor, name = tempfile.mkstemp(prefix=".dataris-transfer-", dir=target.parent)
            temp_path = Path(name)
            try:
                with os.fdopen(descriptor, "wb") as output, source.open() as stream:
                    while block := stream.read(1024 * 1024):
                        size += len(block)
                        if size > expected_size:
                            raise StorageAccessError("Source exceeds registered asset size")
                        digest.update(block)
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
                if size != expected_size or digest.hexdigest() != expected_hash:
                    raise StorageAccessError("Source bytes failed full SHA-256 verification")
                os.link(temp_path, target)
            except FileExistsError as error:
                observed = inspect_file(target)
                if (
                    observed.observed_sha256 != expected_hash
                    or observed.observed_byte_size != expected_size
                ):
                    raise StorageAccessError(
                        "Destination already exists with different content; overwrite is prohibited"
                    ) from error
            observed = inspect_file(target)
            temp_path.unlink(missing_ok=True)
            temp_path = None
        else:
            raise StorageAccessError("Destination backend does not support verified replication")
        if (
            observed.observed_sha256 != expected_hash
            or observed.observed_byte_size != expected_size
        ):
            raise StorageAccessError("Destination failed full SHA-256 verification")
        location_id = known_destination["id"] if known_destination is not None else uuid4()
        now = datetime.now(UTC).isoformat()
        with connection_factory() as connection, connection.begin():
            if known_destination is None:
                registry.register_location(
                    connection,
                    {
                        "contract_version": "1.0",
                        "location_id": str(location_id),
                        "asset_ref": str(asset_id),
                        "storage_ref": str(destination_storage_id),
                        "relative_path": destination_path,
                        "availability": "available",
                        "integrity_status": "verified",
                        "verification": {
                            "verified_at": now,
                            "evidence_ref": f"storage-transfer://{identity}/verification",
                            "observed_sha256": expected_hash,
                            "observed_byte_size": expected_size,
                        },
                    },
                )
        with connection_factory() as connection, connection.begin():
            connection.execute(
                update(storage_transfers)
                .where(storage_transfers.c.id == identity)
                .values(
                    status="verified",
                    destination_location_id=location_id,
                    integrity={"sha256": expected_hash, "byte_size": expected_size},
                    updated_at=datetime.now(UTC),
                )
            )
        if relocate:
            with connection_factory() as connection, connection.begin():
                locations = registry.list_locations(connection, asset_id)
                surviving = [
                    item
                    for item in locations
                    if item.id != source_location_id
                    and item.availability == "available"
                    and item.integrity_status == "verified"
                ]
                if not surviving:
                    raise StorageAccessError("Relocation cannot retire the only verified copy")
                connection.execute(
                    update(asset_locations)
                    .where(asset_locations.c.id == source_location_id)
                    .values(availability="deleted", updated_at=datetime.now(UTC))
                )
            if source.backend is None:
                resolve_local_path(source.root, source.location.relative_path).unlink()
            else:
                source.backend.client.delete_object(
                    Bucket=source.backend.bucket,
                    Key=source.backend.key(source.location.relative_path),
                )
            with connection_factory() as connection, connection.begin():
                connection.execute(
                    update(storage_transfers)
                    .where(storage_transfers.c.id == identity)
                    .values(status="completed", updated_at=datetime.now(UTC))
                )
        with connection_factory() as connection:
            return dict(
                connection.execute(
                    select(storage_transfers).where(storage_transfers.c.id == identity)
                )
                .mappings()
                .one()
            )
    except Exception as error:
        with connection_factory() as connection, connection.begin():
            connection.execute(
                update(storage_transfers)
                .where(storage_transfers.c.id == identity)
                .values(
                    status="failed",
                    recovery={"error": type(error).__name__, "retry_is_resumable": False},
                    updated_at=datetime.now(UTC),
                )
            )
        raise
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def recover_materialization_directories(
    temporary_root: str | os.PathLike[str], *, dry_run: bool = True
) -> list[dict[str, str]]:
    """Inspect/remove marked materializations whose same-host owner process exited."""
    root = Path(temporary_root)
    if not root.exists():
        return []
    current_host = socket.gethostname()
    diagnostics: list[dict[str, str]] = []
    for owner in root.iterdir():
        try:
            owner_info = owner.lstat()
            if not owner.name.startswith("dataris-materialize-") or not stat.S_ISDIR(
                owner_info.st_mode
            ):
                continue
            marker = owner / ".dataris-owner.json"
            if not stat.S_ISREG(marker.lstat().st_mode):
                continue
            record = json.loads(marker.read_text(encoding="utf-8"))
            operation_id = owner.name.removeprefix("dataris-materialize-")
            if (
                record.get("operation_id") != operation_id
                or record.get("owner_host") != current_host
                or not isinstance(record.get("owner_pid"), int)
                or record["owner_pid"] < 1
            ):
                continue
            children = list(owner.iterdir())
            if len(children) > 2 or any(
                not stat.S_ISREG(child.lstat().st_mode) for child in children
            ):
                continue
            if not _owner_process_stopped(record["owner_pid"]):
                continue
            diagnostics.append({"operation_id": operation_id, "path": str(owner)})
            if not dry_run:
                shutil.rmtree(owner)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            continue
    return diagnostics


def reconcile_project_operations(connection, project_id: UUID, *, dry_run: bool) -> dict[str, Any]:
    """Report or close project operations only when their recorded local owner is gone."""
    diagnostics: list[dict[str, str]] = []
    candidates: list[tuple[str, UUID]] = []
    host = socket.gethostname()
    for kind, table, state_column, active_state in (
        ("reservation", project_storage_reservations, "state", "active"),
        ("transfer", storage_transfers, "status", "running"),
    ):
        records = connection.execute(
            select(table).where(
                table.c.project_id == project_id, getattr(table.c, state_column) == active_state
            )
        ).mappings()
        for record in records:
            pid = record["owner_pid"]
            operation_identity = record["operation_id"] if kind == "reservation" else record["id"]
            lock_available = connection.execute(
                select(func.pg_try_advisory_xact_lock(_advisory_key(operation_identity)))
            ).scalar_one()
            if not lock_available:
                liveness = "operation lock active; preserved"
            elif pid is None:
                liveness = "unknown; preserved"
            elif record["owner_host"] != host:
                liveness = "operation lock released; original host unavailable"
                candidates.append((kind, record["id"]))
            elif _owner_process_stopped(pid):
                liveness = "owner process stopped"
                candidates.append((kind, record["id"]))
            else:
                liveness = "owner process active or liveness uncertain; preserved"
            diagnostics.append(
                {"kind": kind, "id": str(record["id"]), "state": active_state, "liveness": liveness}
            )
    if not dry_run:
        for kind, identity in candidates:
            if kind == "reservation":
                connection.execute(
                    update(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.id == identity,
                        project_storage_reservations.c.project_id == project_id,
                        project_storage_reservations.c.state == "active",
                    )
                    .values(state="released", updated_at=datetime.now(UTC))
                )
            else:
                connection.execute(
                    update(storage_transfers)
                    .where(
                        storage_transfers.c.id == identity,
                        storage_transfers.c.project_id == project_id,
                        storage_transfers.c.status == "running",
                    )
                    .values(
                        status="failed",
                        recovery={
                            "interrupted": True,
                            "retry_is_resumable": False,
                            "destination_requires_verification": True,
                        },
                        updated_at=datetime.now(UTC),
                    )
                )
    return {
        "dry_run": dry_run,
        "candidates": [{"kind": kind, "id": str(identity)} for kind, identity in candidates],
        "diagnostics": diagnostics,
    }


def _owner_process_stopped(process_id: int) -> bool:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        process = kernel.OpenProcess(0x1000 | 0x00100000, False, process_id)
        if not process:
            return ctypes.get_last_error() == 87
        try:
            return kernel.WaitForSingleObject(process, 0) == 0
        finally:
            kernel.CloseHandle(process)
    try:
        os.kill(process_id, 0)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return False
