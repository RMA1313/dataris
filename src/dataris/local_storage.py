"""Safe, bounded inspection of files beneath configured storage roots."""

from __future__ import annotations

import errno
import hashlib
import os
import stat
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Any, BinaryIO
from uuid import UUID, uuid4

from dataris.asset_registry import (
    AssetLocationRecord,
    AssetRecord,
    AssetRegistry,
    StorageRootRecord,
    validate_relative_path,
)
from dataris.registry import Registry, RegistryError, RegistryValidationError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from uuid import UUID

    from sqlalchemy.engine import Connection

_CHUNK_SIZE = 1024 * 1024


def open_local_asset(root: StorageRootRecord, relative_path: str) -> BinaryIO:
    """Open a registered local object after applying the usual containment checks."""
    return resolve_local_path(root, relative_path).open("rb")


class StorageAccessError(OSError):
    """A configured local storage location cannot be safely inspected."""


@dataclass(frozen=True)
class FileInspection:
    observed_sha256: str
    observed_byte_size: int
    inspected_at: datetime


@dataclass(frozen=True)
class StagedAsset:
    operation_id: UUID
    path: Path


@dataclass(frozen=True)
class FinalizationResult:
    asset_id: UUID
    location_id: UUID
    state: str
    integrity_status: str
    observed_sha256: str
    observed_byte_size: int


@dataclass(frozen=True)
class LocationAssessment:
    location_id: UUID
    asset_id: UUID
    status: str
    availability: str
    integrity_status: str
    observed_sha256: str | None = None
    observed_byte_size: int | None = None
    detail: str | None = None
    conflicts: tuple[UUID, ...] = ()


def resolve_local_path(
    root: StorageRootRecord, relative_path: str, *, allow_missing: bool = False
) -> Path:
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
    # Validate that the configured root itself is present before resolving a
    # child. A disconnected mount must never be treated as an empty directory.
    _configured_root(root)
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
        unresolved_path = resolved_root.joinpath(*posix.parts)
        try:
            resolved_path = unresolved_path.resolve(strict=not allow_missing)
        except FileNotFoundError as error:
            if allow_missing:
                resolved_path = unresolved_path.resolve(strict=False)
            else:
                raise StorageAccessError(errno.ENOENT, "Asset location is missing") from error
    except FileNotFoundError as error:
        raise StorageAccessError(errno.ENOENT, "Asset location is missing") from error
    except StorageAccessError:
        raise
    except (OSError, RegistryValidationError) as error:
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
    except FileNotFoundError as error:
        raise StorageAccessError(errno.ENOENT, "Asset location is missing") from error
    except OSError as error:
        if isinstance(error, StorageAccessError):
            raise
        raise StorageAccessError(str(error)) from error
    changed = not _same_file(before, after) or not _same_object(after, after_path)
    if changed or size != after.st_size:
        raise StorageAccessError("Asset changed during inspection")
    return FileInspection(digest.hexdigest(), size, datetime.now(UTC))


def create_staging_file(
    root: StorageRootRecord,
    *,
    operation_id: UUID | None = None,
    owned_path: Path | None = None,
) -> StagedAsset:
    """Create or reopen an operation-owned temporary file beneath a configured root."""
    identity = operation_id or uuid4()
    if root.storage_type == "object_storage":
        from dataris.configuration import materialization_settings

        temporary_root, _ = materialization_settings()
        staging = temporary_root / "dataris-staging" / str(root.id)
        try:
            staging.mkdir(parents=True, exist_ok=True)
            path = staging / str(identity)
            if owned_path is None:
                descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                os.close(descriptor)
            elif owned_path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
                raise StorageAccessError("Recovery path does not match the operation-owned file")
        except FileExistsError as error:
            raise StorageAccessError("Staging operation identity already exists") from error
        except (OSError, ValueError) as error:
            raise StorageAccessError("Could not safely create staging file") from error
        return StagedAsset(identity, path)
    base = _configured_root(root)
    staging = base / ".dataris-staging"
    try:
        staging.mkdir(exist_ok=True)
        resolved_staging = staging.resolve(strict=True)
        resolved_staging.relative_to(base.resolve(strict=True))
        path = resolved_staging / str(identity)
        if owned_path is None:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(descriptor)
        elif owned_path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
            raise StorageAccessError("Recovery path does not match the operation-owned file")
    except FileExistsError as error:
        raise StorageAccessError("Staging operation identity already exists") from error
    except (OSError, ValueError) as error:
        raise StorageAccessError("Could not safely create staging file") from error
    return StagedAsset(identity, path)


def discard_staged_file(root: StorageRootRecord, staged: StagedAsset) -> None:
    """Remove only the regular staging file whose operation identity matches."""
    if root.storage_type == "object_storage":
        from dataris.configuration import materialization_settings

        temporary_root, _ = materialization_settings()
        expected = temporary_root / "dataris-staging" / str(root.id) / str(staged.operation_id)
    else:
        expected = _configured_root(root) / ".dataris-staging" / str(staged.operation_id)
    try:
        if staged.path != expected:
            raise StorageAccessError("Refusing to remove a file not owned by this operation")
        try:
            info = staged.path.lstat()
        except FileNotFoundError:
            return
        if not stat.S_ISREG(info.st_mode):
            raise StorageAccessError("Refusing to remove a file not owned by this operation")
        staged.path.unlink()
    except OSError as error:
        raise StorageAccessError("Could not remove operation-owned staging file") from error


def stage_stream(
    staged: StagedAsset,
    source: BinaryIO,
    *,
    chunk_size: int = _CHUNK_SIZE,
    max_bytes: int | None = None,
) -> int:
    """Copy a binary stream with bounded memory into the operation-owned file."""
    if chunk_size < 1 or (
        max_bytes is not None
        and (isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 0)
    ):
        raise ValueError("Stream copy limits must be non-negative")
    size = 0
    try:
        info = staged.path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise StorageAccessError("Staging target is not a regular owned file")
        with staged.path.open("r+b") as destination:
            while block := source.read(chunk_size):
                if max_bytes is not None and size + len(block) > max_bytes:
                    raise ValueError("Stream exceeds configured byte limit")
                destination.write(block)
                size += len(block)
            destination.flush()
            os.fsync(destination.fileno())
    except OSError as error:
        raise StorageAccessError("Could not write staged content") from error
    return size


def finalize_staged_asset(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    *,
    asset_id: UUID,
    location_id: UUID,
    staged: StagedAsset,
    cleanup_staging: bool = True,
    acquisition_id: UUID | None = None,
    cancellation_check: Callable[[], None] | None = None,
) -> FinalizationResult:
    """Verify and publish staged bytes, then persist evidence in short transactions."""
    location, root, asset = registry.load_inspection_context(connection_factory, location_id)
    if asset.id != asset_id:
        raise RegistryValidationError("Staging target does not match asset location")
    if acquisition_id is not None:
        with connection_factory() as connection:
            registry.assert_acquisition_running(connection, acquisition_id)
    if cancellation_check is not None:
        cancellation_check()
    if root.storage_type == "object_storage":
        from dataris.storage_backends import S3StorageBackend

        if asset.state != "staging":
            raise RegistryValidationError(f"Asset in {asset.state} state cannot be finalized")
        inspection = inspect_file(staged.path)
        expected_hash = asset.integrity.get("expected_sha256")
        expected_size = asset.integrity.get("expected_byte_size")
        if (expected_hash is not None and expected_hash != inspection.observed_sha256) or (
            expected_size is not None and expected_size != inspection.observed_byte_size
        ):
            evidence = {
                "verified_at": inspection.inspected_at.isoformat(),
                "evidence_ref": f"asset-location://{location.id}/assessment/{inspection.inspected_at.isoformat()}",
                "observed_sha256": inspection.observed_sha256,
                "observed_byte_size": inspection.observed_byte_size,
            }
            registry.mark_location_integrity(
                connection_factory,
                location_id=location.id,
                asset_id=asset.id,
                storage_id=root.id,
                relative_path=location.relative_path,
                verification=evidence,
                integrity_status="corrupted",
            )
            registry.transition_asset(
                connection_factory, asset.id, expected_state="staging", state="incomplete"
            )
            raise StorageAccessError("Staged content does not match expected integrity")
        try:
            backend = S3StorageBackend(root)
            with staged.path.open("rb") as source:
                published = backend.write_staged(
                    location.relative_path,
                    source,
                    max_bytes=inspection.observed_byte_size,
                    expected_sha256=inspection.observed_sha256,
                    cancellation_check=cancellation_check,
                )
        finally:
            if cleanup_staging and staged.path.exists():
                discard_staged_file(root, staged)
        integrity = {
            **asset.integrity,
            "status": "verified",
            "verification_scope": "full_content",
            "observed_sha256": published.observed_sha256,
            "observed_byte_size": published.observed_byte_size,
            "verified_at": published.inspected_at.isoformat(),
            "verification_evidence_ref": f"asset-location://{location.id}/verification/{published.inspected_at.isoformat()}",
        }
        return _complete_publication(
            registry,
            connection_factory,
            location,
            root,
            asset,
            published,
            integrity,
            acquisition_id=acquisition_id,
        )
    if asset.state == "finalized":
        destination = resolve_local_path(root, location.relative_path)
        inspection = _inspect_published_file(destination)
        if asset.integrity.get("observed_sha256") != inspection.observed_sha256:
            raise StorageAccessError("Finalized asset evidence conflicts with destination")
        if location.integrity_status != "verified":
            _complete_publication(
                registry, connection_factory, location, root, asset, inspection, asset.integrity
            )
        if cleanup_staging and staged.path.exists():
            discard_staged_file(root, staged)
        return FinalizationResult(
            asset.id,
            location.id,
            "finalized",
            "verified",
            inspection.observed_sha256,
            inspection.observed_byte_size,
        )
    if asset.state != "staging":
        raise RegistryValidationError(f"Asset in {asset.state} state cannot be finalized")
    staged_root = _configured_root(root) / ".dataris-staging"
    try:
        if staged.path.parent.resolve(strict=True) != staged_root.resolve(strict=True):
            raise StorageAccessError("Staging file is outside the configured staging directory")
        stage_info = staged.path.lstat()
        if not stat.S_ISREG(stage_info.st_mode):
            raise StorageAccessError("Staging content is not a regular file")
        inspection = inspect_file(staged.path)
    except OSError as error:
        if asset.state == "staging":
            registry.transition_asset(
                connection_factory, asset.id, expected_state="staging", state="incomplete"
            )
        raise StorageAccessError(str(error)) from error
    expected_hash = asset.integrity.get("expected_sha256")
    expected_size = asset.integrity.get("expected_byte_size")
    if (expected_hash is not None and expected_hash != inspection.observed_sha256) or (
        expected_size is not None and expected_size != inspection.observed_byte_size
    ):
        evidence = {
            "verified_at": inspection.inspected_at.isoformat(),
            "evidence_ref": f"asset-location://{location.id}/assessment/{inspection.inspected_at.isoformat()}",
            "observed_sha256": inspection.observed_sha256,
            "observed_byte_size": inspection.observed_byte_size,
        }
        registry.mark_location_integrity(
            connection_factory,
            location_id=location.id,
            asset_id=asset.id,
            storage_id=root.id,
            relative_path=location.relative_path,
            verification=evidence,
            integrity_status="corrupted",
        )
        if asset.state == "staging":
            registry.transition_asset(
                connection_factory, asset.id, expected_state="staging", state="incomplete"
            )
        raise StorageAccessError("Staged content does not match expected integrity")
    destination = _safe_destination(root, location.relative_path)
    # link() is exclusive and same-filesystem; it cannot replace an existing file.
    try:
        os.link(staged.path, destination)
    except FileExistsError as error:
        existing = _inspect_published_file(destination)
        if existing.observed_sha256 != inspection.observed_sha256:
            raise StorageAccessError("Destination already contains different content") from error
        current_location, current_root, current_asset = registry.load_inspection_context(
            connection_factory, location.id
        )
        if current_asset.id != asset.id or current_asset.state != "finalized":
            raise StorageAccessError("Concurrent publication has not been finalized") from error
        if current_asset.integrity.get("observed_sha256") != existing.observed_sha256:
            raise StorageAccessError(
                "Finalized asset evidence conflicts with destination"
            ) from error
        if current_location.integrity_status == "verified":
            result = FinalizationResult(
                current_asset.id,
                current_location.id,
                "finalized",
                "verified",
                existing.observed_sha256,
                existing.observed_byte_size,
            )
        else:
            result = _complete_publication(
                registry,
                connection_factory,
                current_location,
                current_root,
                current_asset,
                existing,
                current_asset.integrity,
            )
        if cleanup_staging:
            discard_staged_file(root, staged)
        return result
    except OSError as error:
        if error.errno == errno.EXDEV:
            raise StorageAccessError(
                "Staging and destination are on different filesystems"
            ) from error
        raise StorageAccessError("Could not atomically publish staged content") from error
    verification = {
        "verified_at": inspection.inspected_at.isoformat(),
        "evidence_ref": f"asset-location://{location.id}/verification/{inspection.inspected_at.isoformat()}",
        "observed_sha256": inspection.observed_sha256,
        "observed_byte_size": inspection.observed_byte_size,
    }
    integrity = {
        **asset.integrity,
        "status": "verified",
        "verification_scope": "full_content",
        "observed_sha256": inspection.observed_sha256,
        "observed_byte_size": inspection.observed_byte_size,
        "verified_at": inspection.inspected_at.isoformat(),
        "verification_evidence_ref": verification["evidence_ref"],
    }
    result = _complete_publication(
        registry,
        connection_factory,
        location,
        root,
        asset,
        inspection,
        integrity,
        acquisition_id=acquisition_id,
    )
    if cleanup_staging:
        discard_staged_file(root, staged)
    return result


def _complete_publication(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    location: AssetLocationRecord,
    root: StorageRootRecord,
    asset: AssetRecord,
    inspection: FileInspection,
    integrity: Mapping[str, Any],
    acquisition_id: UUID | None = None,
) -> FinalizationResult:
    verification = {
        "verified_at": inspection.inspected_at.isoformat(),
        "evidence_ref": f"asset-location://{location.id}/verification/{inspection.inspected_at.isoformat()}",
        "observed_sha256": inspection.observed_sha256,
        "observed_byte_size": inspection.observed_byte_size,
    }
    if acquisition_id is not None:
        with connection_factory() as connection, connection.begin():
            registry.record_acquisition_publication(
                connection,
                acquisition_id=acquisition_id,
                location_id=location.id,
                asset_id=asset.id,
                storage_id=root.id,
                relative_path=location.relative_path,
                byte_size=inspection.observed_byte_size,
                integrity=integrity,
                verification=verification,
            )
    elif asset.state == "staging":
        registry.transition_asset(
            connection_factory,
            asset.id,
            expected_state="staging",
            state="finalized",
            byte_size=inspection.observed_byte_size,
            integrity=integrity,
        )
    registry.record_location_publication(
        connection_factory,
        location_id=location.id,
        asset_id=asset.id,
        storage_id=root.id,
        relative_path=location.relative_path,
        verification=verification,
        integrity_status="verified",
    )
    return FinalizationResult(
        asset.id,
        location.id,
        "finalized",
        "verified",
        inspection.observed_sha256,
        inspection.observed_byte_size,
    )


def _inspect_published_file(path: Path) -> FileInspection:
    """Retry once when concurrent hard-link cleanup changes metadata during inspection."""
    try:
        return inspect_file(path)
    except StorageAccessError as error:
        if str(error) != "Asset changed during inspection":
            raise
        return inspect_file(path)


def _configured_root(root: StorageRootRecord) -> Path:
    configuration = root.configuration
    root_config = configuration.get("root", {})
    configured = (
        root_config.get("fallback_uri")
        if root_config.get("environment_variable")
        else root_config.get("uri")
    )
    if root_config.get("environment_variable"):
        configured = os.environ.get(root_config["environment_variable"], configured)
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
        raise StorageAccessError("Storage root must be absolute")
    try:
        resolved = base.resolve(strict=True)
        if not resolved.is_dir():
            raise StorageAccessError("Configured storage root is not a directory")
        return resolved
    except OSError as error:
        raise StorageAccessError("Configured storage root is unavailable") from error


def _safe_destination(root: StorageRootRecord, relative_path: str) -> Path:
    validate_relative_path(relative_path)
    base = _configured_root(root)
    candidate = base.joinpath(*PurePosixPath(relative_path).parts)
    parent = candidate.parent
    _create_contained_parents(base, parent)
    try:
        parent.resolve(strict=True).relative_to(base)
    except (ValueError, OSError) as error:
        raise StorageAccessError("Destination parent escapes configured root") from error
    if candidate.is_symlink():
        raise StorageAccessError("Destination cannot be a symlink")
    return candidate


def prepare_local_destination(root: StorageRootRecord, relative_path: str) -> Path:
    """Create contained destination parents and reject symlink based escapes."""
    return _safe_destination(root, relative_path)


def _create_contained_parents(base: Path, parent: Path) -> None:
    """Create missing destination directories while rejecting symlink ancestors."""
    relative = parent.relative_to(base)
    current = base
    for part in relative.parts:
        current = current / part
        with suppress(FileExistsError):
            current.mkdir()
        try:
            resolved = current.resolve(strict=True)
            resolved.relative_to(base)
            if current.is_symlink() or not resolved.is_dir():
                raise StorageAccessError("Destination path contains a symlink or non-directory")
        except (ValueError, OSError) as error:
            raise StorageAccessError("Destination parent escapes configured root") from error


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
    if expected is None:
        expected = asset.integrity.get("observed_sha256")
    expected_size = asset.integrity.get("expected_byte_size")
    if expected_size is None:
        expected_size = asset.integrity.get("observed_byte_size")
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


def reconcile_locations(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    *,
    apply: bool = False,
) -> tuple[LocationAssessment, ...]:
    """Inspect registered local locations; metadata writes require explicit apply."""
    with connection_factory() as connection:
        rows = registry.list_locations_with_storage(connection)
    assessments: list[LocationAssessment] = []
    verifications: list[Mapping[str, Any] | None] = []
    conflict_indexes: set[int] = set()
    for asset, location, root in rows:
        try:
            path = resolve_local_path(root, location.relative_path)
            inspection = inspect_file(path)
            expected = asset.integrity.get("expected_sha256")
            expected_size = asset.integrity.get("expected_byte_size")
            mismatch = (expected is not None and expected != inspection.observed_sha256) or (
                expected_size is not None and expected_size != inspection.observed_byte_size
            )
            changed = location.verification is not None and (
                location.verification.get("observed_sha256") != inspection.observed_sha256
                or location.verification.get("observed_byte_size") != inspection.observed_byte_size
            )
            integrity_status = "corrupted" if mismatch else "verified"
            availability = "available"
            verification = {
                "verified_at": inspection.inspected_at.isoformat(),
                "evidence_ref": f"asset-location://{location.id}/verification/{inspection.inspected_at.isoformat()}",
                "observed_sha256": inspection.observed_sha256,
                "observed_byte_size": inspection.observed_byte_size,
            }
            assessment = LocationAssessment(
                location.id,
                asset.id,
                "corrupted" if mismatch else "changed" if changed else "verified",
                availability,
                integrity_status,
                inspection.observed_sha256,
                inspection.observed_byte_size,
                (
                    "Observed content differs from expected integrity metadata"
                    if mismatch
                    else "Observed content differs from prior location evidence"
                    if changed
                    else None
                ),
            )
            verifications.append(verification)
        except StorageAccessError as error:
            # Only an explicit ENOENT from the storage operation confirms
            # absence. Retrying through Path.exists() can hide backend errors.
            missing = error.errno == errno.ENOENT
            availability = "missing" if missing else "inaccessible"
            verification = None
            assessment = LocationAssessment(
                location.id, asset.id, availability, availability, "unverified", detail=availability
            )
            verifications.append(None)
        assessments.append(assessment)
    by_path: dict[tuple[UUID, str], list[int]] = {}
    for index, (_, location, _) in enumerate(rows):
        by_path.setdefault((location.storage_id, location.relative_path.casefold()), []).append(
            index
        )
    for indexes in by_path.values():
        if len(indexes) > 1:
            for index in indexes:
                conflict_indexes.add(index)
                current = assessments[index]
                conflicts = tuple(
                    assessments[other].location_id for other in indexes if other != index
                )
                assessments[index] = LocationAssessment(
                    current.location_id,
                    current.asset_id,
                    "conflict",
                    current.availability,
                    current.integrity_status,
                    current.observed_sha256,
                    current.observed_byte_size,
                    "Multiple logical assets claim one registered storage path",
                    conflicts,
                )
    if apply:
        rows_by_location = {location.id: (location, root) for _, location, root in rows}
        for index, assessment in enumerate(assessments):
            if index in conflict_indexes:
                continue
            location, root = rows_by_location[assessment.location_id]
            availability = assessment.availability
            verification = verifications[index]
            registry.record_location_assessment(
                connection_factory,
                location_id=assessment.location_id,
                asset_id=assessment.asset_id,
                storage_id=root.id,
                relative_path=location.relative_path,
                availability=availability,
                integrity_status=assessment.integrity_status,
                verification=verification,
            )
    return tuple(assessments)


def register_existing_file(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    *,
    asset_id: UUID,
    dataset_id: UUID,
    storage_id: UUID,
    source_path: Path,
    relative_path: str,
    provenance_ref: str,
) -> tuple[AssetRecord, AssetLocationRecord, FileInspection, tuple[AssetRecord, ...]]:
    """Register an existing file by reading and hashing it; the source is never changed."""
    with connection_factory() as connection:
        root = registry.get_storage_root(connection, storage_id)
        if root is None:
            raise RegistryError(f"Unknown storage root {storage_id}")
        dataset = Registry().get(connection, "dataset", dataset_id)
        if dataset is None:
            raise RegistryError(f"Unknown dataset identity {dataset_id}")
    selected_path = source_path.resolve(strict=True)
    contained = resolve_local_path(root, relative_path)
    if selected_path != contained:
        raise StorageAccessError(
            "Selected file does not match the registered root and relative path"
        )
    inspection = inspect_file(selected_path)
    with connection_factory() as connection:
        candidates = tuple(
            registry.find_reusable_assets(connection, observed_sha256=inspection.observed_sha256)
        )
    existing_locations = []
    with connection_factory() as connection:
        current = registry.get_asset(connection, asset_id)
        if current is not None:
            existing_locations = registry.list_locations(connection, asset_id)
    if current is not None:
        if current.dataset_id != dataset_id:
            raise RegistryError("Canonical asset identity is already assigned to another dataset")
        expected = current.integrity.get("observed_sha256")
        if expected and expected != inspection.observed_sha256:
            raise RegistryError("Canonical asset identity has conflicting observed content")
        matches = [
            location
            for location in existing_locations
            if location.storage_id == storage_id and location.relative_path == relative_path
        ]
        if matches:
            return current, matches[0], inspection, candidates
        return _register_additional_location(
            registry, connection_factory, current, storage_id, relative_path, inspection, candidates
        )

    integrity = {
        "status": "verified",
        "verification_scope": "full_content",
        "observed_sha256": inspection.observed_sha256,
        "observed_byte_size": inspection.observed_byte_size,
        "verified_at": inspection.inspected_at.isoformat(),
        "verification_evidence_ref": f"asset://{asset_id}/verification/{inspection.inspected_at.isoformat()}",
    }
    document = {
        "contract_version": "1.0",
        "asset_id": str(asset_id),
        "dataset_ref": str(dataset_id),
        "role": "original",
        "original_filename": selected_path.name,
        "byte_size": inspection.observed_byte_size,
        "integrity": integrity,
        "provenance_refs": [provenance_ref],
        "relationships": [],
        "state": "finalized",
    }
    location_document = {
        "contract_version": "1.0",
        "location_id": str(uuid4()),
        "asset_ref": str(asset_id),
        "storage_ref": str(storage_id),
        "relative_path": relative_path,
        "availability": "available",
        "integrity_status": "verified",
        "verification": {
            "verified_at": inspection.inspected_at.isoformat(),
            "evidence_ref": integrity["verification_evidence_ref"],
            "observed_sha256": inspection.observed_sha256,
            "observed_byte_size": inspection.observed_byte_size,
        },
    }
    with connection_factory() as connection, connection.begin():
        asset = registry.register_asset(connection, document)
        location = registry.register_location(connection, location_document)
    return asset, location, inspection, candidates


def _register_additional_location(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    asset: AssetRecord,
    storage_id: UUID,
    relative_path: str,
    inspection: FileInspection,
    candidates: tuple[AssetRecord, ...],
) -> tuple[AssetRecord, AssetLocationRecord, FileInspection, tuple[AssetRecord, ...]]:
    if (
        asset.state != "finalized"
        or asset.integrity.get("observed_sha256") != inspection.observed_sha256
    ):
        raise RegistryError("Existing logical asset does not match observed file integrity")
    location_id = uuid4()
    document = {
        "contract_version": "1.0",
        "location_id": str(location_id),
        "asset_ref": str(asset.id),
        "storage_ref": str(storage_id),
        "relative_path": relative_path,
        "availability": "available",
        "integrity_status": "verified",
        "verification": {
            "verified_at": inspection.inspected_at.isoformat(),
            "evidence_ref": f"asset-location://{location_id}/verification/{inspection.inspected_at.isoformat()}",
            "observed_sha256": inspection.observed_sha256,
            "observed_byte_size": inspection.observed_byte_size,
        },
    }
    with connection_factory() as connection, connection.begin():
        location = registry.register_location(connection, document)
    return asset, location, inspection, candidates


def inspect_registered_file(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    *,
    storage_id: UUID,
    relative_path: str,
) -> FileInspection:
    """Hash a registered local path without writing registry metadata."""
    with connection_factory() as connection:
        root = registry.get_storage_root(connection, storage_id)
    if root is None:
        raise RegistryError(f"Unknown storage root {storage_id}")
    return inspect_file(resolve_local_path(root, relative_path))
