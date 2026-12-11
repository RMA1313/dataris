"""Safe, bounded inspection of files beneath configured storage roots."""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING

from dataris.asset_registry import StorageRootRecord, validate_relative_path
from dataris.registry import RegistryValidationError

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from sqlalchemy.engine import Connection

    from dataris.asset_registry import AssetLocationRecord, AssetRegistry

_CHUNK_SIZE = 1024 * 1024


class StorageAccessError(OSError):
    """A configured local storage location cannot be safely inspected."""


@dataclass(frozen=True)
class FileInspection:
    observed_sha256: str
    observed_byte_size: int
    inspected_at: datetime


def resolve_local_path(root: StorageRootRecord, relative_path: str) -> Path:
    """Resolve a portable location and enforce real filesystem containment."""
    validate_relative_path(relative_path)
    windows = PureWindowsPath(relative_path)
    posix = PurePosixPath(relative_path)
    if windows.is_absolute() or windows.drive or posix.is_absolute():
        raise RegistryValidationError("Asset location must be a portable relative path")
    configuration = root.configuration
    root_config = configuration.get("root", {})
    if configuration.get("type") == "object_storage":
        raise StorageAccessError("Object storage is not a local filesystem root")
    environment_variable = root_config.get("environment_variable")
    configured = root_config.get("fallback_uri") if environment_variable else root_config.get("uri")
    if environment_variable:
        configured = os.environ.get(environment_variable, configured)
    if not isinstance(configured, str) or not configured:
        raise StorageAccessError("Storage root is not configured")
    if configured.startswith("file://"):
        from urllib.parse import unquote, urlsplit

        parsed = urlsplit(configured)
        configured = unquote(parsed.path)
        if parsed.netloc:
            configured = f"//{parsed.netloc}{configured}"
        if (
            os.name == "nt"
            and len(configured) > 2
            and configured[0] == "/"
            and configured[2] == ":"
        ):
            configured = configured[1:]
    base = Path(configured)
    if not base.is_absolute():
        raise StorageAccessError("Storage root must resolve to an absolute path")
    try:
        resolved_root = base.resolve(strict=True)
        resolved_path = resolved_root.joinpath(*posix.parts).resolve(strict=True)
    except OSError as error:
        raise StorageAccessError(str(error)) from error
    try:
        resolved_path.relative_to(resolved_root)
    except ValueError as error:
        raise StorageAccessError("Resolved asset path escapes its storage root") from error
    return resolved_path


def inspect_file(path: Path, *, chunk_size: int = _CHUNK_SIZE) -> FileInspection:
    """Hash a regular file with bounded reads and reject observable mutation."""
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    try:
        before_path = path.stat()
        if not stat.S_ISREG(before_path.st_mode):
            raise StorageAccessError("Asset location is not a regular file")
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or not _same_object(before_path, before):
                raise StorageAccessError("Asset changed while opening for inspection")
            digest = hashlib.sha256()
            size = 0
            while chunk := stream.read(chunk_size):
                digest.update(chunk)
                size += len(chunk)
            after = os.fstat(stream.fileno())
        after_path = path.stat()
    except OSError as error:
        if isinstance(error, StorageAccessError):
            raise
        raise StorageAccessError(str(error)) from error
    changed = not _same_file(before, after) or not _same_object(after, after_path)
    if changed or size != after.st_size:
        raise StorageAccessError("Asset changed during inspection")
    return FileInspection(digest.hexdigest(), size, datetime.now(UTC))


def _same_file(left: os.stat_result, right: os.stat_result) -> bool:
    left_identity = (
        left.st_dev,
        left.st_ino,
        left.st_mode,
        left.st_size,
        left.st_mtime_ns,
        left.st_ctime_ns,
    )
    right_identity = (
        right.st_dev,
        right.st_ino,
        right.st_mode,
        right.st_size,
        right.st_mtime_ns,
        right.st_ctime_ns,
    )
    return left_identity == right_identity


def _same_object(left: os.stat_result, right: os.stat_result) -> bool:
    return (left.st_dev, left.st_ino, left.st_mode, left.st_size) == (
        right.st_dev,
        right.st_ino,
        right.st_mode,
        right.st_size,
    )


def inspect_location(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    location_id: UUID,
) -> AssetLocationRecord:
    """Inspect outside a transaction, then persist evidence after identity revalidation."""
    location, root, asset = registry.load_inspection_context(connection_factory, location_id)
    path = resolve_local_path(root, location.relative_path)
    inspection = inspect_file(path)
    expected = asset.integrity.get("expected_sha256")
    expected_size = asset.integrity.get("expected_byte_size")
    checksum_match = expected is not None and expected == inspection.observed_sha256
    size_match = expected_size is not None and expected_size == inspection.observed_byte_size
    checksum_mismatch = expected is not None and not checksum_match
    size_mismatch = expected_size is not None and not size_match
    if checksum_match and (expected_size is None or size_match):
        status = "verified"
    elif checksum_mismatch or size_mismatch:
        status = "corrupted"
    else:
        status = "unverified"
    verification = {
        "verified_at": inspection.inspected_at.isoformat(),
        "evidence_ref": f"asset-location://{location.id}/verification/{inspection.inspected_at.isoformat()}",
        "observed_sha256": inspection.observed_sha256,
        "observed_byte_size": inspection.observed_byte_size,
    }
    return registry.record_inspection(
        connection_factory,
        location_id=location.id,
        asset_id=asset.id,
        storage_id=root.id,
        relative_path=location.relative_path,
        verification=verification,
        integrity_status=status,
    )
