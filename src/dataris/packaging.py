"""Build immutable, locally validated Data Package and BagIt bundles."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Any
from uuid import UUID

import bagit

from dataris.configuration import materialization_settings
from dataris.local_storage import StorageAccessError, inspect_file, resolve_local_path
from dataris.registry import RegistryValidationError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from dataris.asset_registry import AssetRegistry


class PackageError(RuntimeError):
    """A package cannot be safely constructed or validated."""


@dataclass(frozen=True)
class PackageResult:
    package_id: str
    path: Path
    fingerprint: str
    resources: int
    reused: bool


@dataclass(frozen=True)
class _Source:
    asset_id: UUID
    path: Path
    payload_path: str
    byte_size: int
    sha256: str
    media_type: str | None
    filename: str
    provenance_refs: tuple[str, ...]
    metadata: Mapping[str, Any]
    temporary_owner: Path | None = None


def build_package(
    registry: AssetRegistry,
    connection_factory: Any,
    *,
    asset_ids: Sequence[UUID],
    destination_root: Path,
    payload_paths: Mapping[UUID, str] | None = None,
    package_metadata: Mapping[str, Any] | None = None,
    resource_metadata: Mapping[UUID, Mapping[str, Any]] | None = None,
) -> PackageResult:
    """Package explicitly selected finalized assets without changing their bytes.

    The destination is ``<destination_root>/<package fingerprint>``. Construction
    occurs in a sibling operation-owned directory and publishes by same-filesystem
    rename. This is local package creation only; it grants no external delivery right.
    """
    if not asset_ids or len(set(asset_ids)) != len(asset_ids):
        raise PackageError("Select one or more distinct asset identities")
    metadata = dict(package_metadata or {})
    if any(
        key in metadata
        for key in (
            "$schema",
            "resources",
            "dataris:assets",
            "dataris:package_fingerprint",
        )
    ):
        raise PackageError("Package metadata cannot replace generated inventory or identity")
    resource_metadata = resource_metadata or {}
    if set(resource_metadata) - set(asset_ids):
        raise PackageError("Resource metadata references an unselected asset")
    root = _destination_root(destination_root)
    sources = []
    try:
        for asset_id in asset_ids:
            sources.append(
                _inspect_source(
                    registry,
                    connection_factory,
                    asset_id,
                    (payload_paths or {}).get(asset_id),
                    dict(resource_metadata.get(asset_id, {})),
                )
            )
    except Exception:
        for source in sources:
            if source.temporary_owner is not None:
                shutil.rmtree(source.temporary_owner, ignore_errors=True)
        raise
    sources.sort(key=lambda item: str(item.asset_id))
    paths = [source.payload_path for source in sources]
    if len(set(paths)) != len(paths):
        raise PackageError("Selected assets resolve to duplicate payload paths")
    fingerprint = _fingerprint(sources, metadata)
    package_id = fingerprint
    destination = root / package_id
    if destination.exists() or destination.is_symlink():
        try:
            validate_package(destination, expected_fingerprint=fingerprint)
            return PackageResult(package_id, destination, fingerprint, len(sources), True)
        finally:
            _cleanup_sources(sources)

    staging = Path(tempfile.mkdtemp(prefix=f".dataris-package-{package_id[:12]}-", dir=root))
    try:
        resources = []
        for source in sources:
            target = staging.joinpath(*PurePosixPath(source.payload_path).parts[1:])
            _copy_verified(source, target)
            resource = {
                "name": str(source.asset_id),
                "path": source.payload_path,
                "dataris:asset_id": str(source.asset_id),
                "dataris:byte_size": source.byte_size,
                "dataris:sha256": source.sha256,
                "dataris:provenance_refs": list(source.provenance_refs),
            }
            if source.media_type:
                resource["mediatype"] = source.media_type
            resource.update(source.metadata)
            resources.append(resource)
        descriptor = {
            "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
            **metadata,
            "resources": resources,
            "dataris:assets": [str(source.asset_id) for source in sources],
            "dataris:package_fingerprint": fingerprint,
        }
        _write_json(staging / "datapackage.json", descriptor)
        bagit.make_bag(staging, bag_info={}, processes=1, checksums=["sha256"])
        # Data Package's descriptor is a BagIt tag file, so keep it at the bag root.
        (staging / "data" / "datapackage.json").replace(staging / "datapackage.json")
        bag = bagit.Bag(str(staging))
        bag.save(processes=1, manifests=True)
        validate_package(staging, expected_fingerprint=fingerprint)
        if destination.exists() or destination.is_symlink():
            validate_package(destination, expected_fingerprint=fingerprint)
            return PackageResult(package_id, destination, fingerprint, len(sources), True)
        os.rename(staging, destination)
        return PackageResult(package_id, destination, fingerprint, len(sources), False)
    except Exception as error:
        _remove_owned_staging(staging, root)
        if isinstance(error, PackageError):
            raise
        raise PackageError("Package construction failed; owned staging was removed") from error
    finally:
        _cleanup_sources(sources)


def validate_package(path: Path, *, expected_fingerprint: str | None = None) -> dict[str, Any]:
    """Independently validate BagIt fixity and the Data Package resource inventory."""
    package = path.resolve(strict=True)
    if not package.is_dir() or path.is_symlink():
        raise PackageError("Package path must be a real directory")
    try:
        bag = bagit.Bag(str(package))
        bag.validate(processes=1)
    except (bagit.BagError, OSError, ValueError) as error:
        raise PackageError("BagIt validation failed") from error
    descriptor_path = package / "datapackage.json"
    try:
        descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise PackageError("Data Package descriptor is missing or invalid JSON") from error
    if not isinstance(descriptor, dict):
        raise PackageError("Data Package descriptor must be a JSON object")
    if (
        descriptor.get("$schema") != "https://datapackage.org/profiles/2.0/datapackage.json"
        or not isinstance(descriptor.get("resources"), list)
        or not descriptor["resources"]
    ):
        raise PackageError("Data Package requires the v2 profile and at least one resource")
    fingerprint = descriptor.get("dataris:package_fingerprint")
    if expected_fingerprint is not None and fingerprint != expected_fingerprint:
        raise PackageError("Existing package identity conflicts with selected assets")
    resource_paths: set[str] = set()
    fingerprint_resources = []
    for resource in descriptor["resources"]:
        if not isinstance(resource, dict):
            raise PackageError("Data Package resources must be objects")
        relative_path = resource.get("path")
        asset_id = resource.get("dataris:asset_id")
        expected_size = resource.get("dataris:byte_size")
        expected_hash = resource.get("dataris:sha256")
        try:
            UUID(asset_id)
        except (TypeError, ValueError) as error:
            raise PackageError("Data Package resource lacks a Dataris asset identity") from error
        if (
            not isinstance(relative_path, str)
            or relative_path in resource_paths
            or not isinstance(expected_size, int)
            or isinstance(expected_size, bool)
            or expected_size < 0
            or not isinstance(expected_hash, str)
            or re.fullmatch(r"[a-f0-9]{64}", expected_hash) is None
        ):
            raise PackageError("Data Package resource has invalid path or integrity metadata")
        resource_paths.add(relative_path)
        if resource.get("name") != asset_id:
            raise PackageError("Data Package resource name does not match its asset identity")
        provenance_refs = resource.get("dataris:provenance_refs")
        if not isinstance(provenance_refs, list) or not all(
            isinstance(reference, str) and reference.strip() for reference in provenance_refs
        ):
            raise PackageError("Data Package resource provenance references are invalid")
        payload = _resolve_package_payload(package, relative_path)
        observed = inspect_file(payload)
        if (
            observed.observed_byte_size != expected_size
            or observed.observed_sha256 != expected_hash
        ):
            raise PackageError("Data Package resource integrity does not match its payload")
        generated_fields = {
            "name",
            "path",
            "mediatype",
            "dataris:asset_id",
            "dataris:byte_size",
            "dataris:sha256",
            "dataris:provenance_refs",
        }
        fingerprint_resources.append(
            {
                "asset_id": asset_id,
                "path": relative_path,
                "byte_size": expected_size,
                "sha256": expected_hash,
                "media_type": resource.get("mediatype"),
                "provenance_refs": provenance_refs,
                "metadata": {
                    key: value for key, value in resource.items() if key not in generated_fields
                },
            }
        )
    if descriptor.get("dataris:assets") != sorted(
        item["asset_id"] for item in fingerprint_resources
    ):
        raise PackageError("Data Package asset inventory does not match its resources")
    package_metadata = {
        key: value
        for key, value in descriptor.items()
        if key not in {"$schema", "resources", "dataris:assets", "dataris:package_fingerprint"}
    }
    if fingerprint != _fingerprint_records(fingerprint_resources, package_metadata):
        raise PackageError("Data Package metadata conflicts with its stable package identity")
    try:
        from frictionless import Package

        # Validate the Data Package descriptor independently of resource contents.
        # Resource schema conformity is a processing/quality outcome; raw packaging
        # must preserve a valid source file even when its values fail that schema.
        Package.from_descriptor(descriptor, basepath=str(package)).to_descriptor(validate=True)
    except PackageError:
        raise
    except Exception as error:
        raise PackageError("Frictionless Data Package validation failed") from error
    return {"valid": True, "fingerprint": fingerprint, "resources": len(descriptor["resources"])}


def _inspect_source(
    registry: AssetRegistry,
    connection_factory: Any,
    asset_id: UUID,
    requested_path: str | None,
    metadata: Mapping[str, Any],
) -> _Source:
    with connection_factory() as connection:
        asset = registry.get_asset(connection, asset_id)
        locations = registry.list_locations(connection, asset_id)
    if asset is None or asset.state != "finalized":
        raise PackageError(f"Asset {asset_id} is not finalized")
    candidates = [
        location
        for location in locations
        if location.integrity_status == "verified" and location.availability == "available"
    ]
    if not candidates:
        raise PackageError(f"Asset {asset_id} has no verified local location")
    location, root, current_asset = registry.load_inspection_context(
        connection_factory, candidates[0].id
    )
    if current_asset.id != asset_id or current_asset.state != "finalized":
        raise PackageError(f"Asset {asset_id} changed while its package source was selected")
    asset = current_asset
    expected_hash = asset.integrity.get("observed_sha256")
    expected_size = asset.integrity.get("observed_byte_size")
    if not isinstance(expected_hash, str) or not isinstance(expected_size, int):
        raise PackageError(f"Asset {asset_id} lacks full-content integrity evidence")
    try:
        if root.storage_type == "object_storage":
            from dataris.storage_backends import open_registered_asset

            temp_root, max_bytes = materialization_settings()
            resolved = open_registered_asset(
                registry,
                connection_factory,
                asset_id=asset_id,
                location_id=location.id,
            )
            with tempfile.TemporaryDirectory(
                prefix="dataris-package-source-", dir=temp_root
            ) as owner:
                owner_path = Path(owner)
                source_path = owner_path / "verified-source"
                with resolved.open() as origin, source_path.open("xb") as destination:
                    digest = hashlib.sha256()
                    size = 0
                    while block := origin.read(1024 * 1024):
                        size += len(block)
                        if size > max_bytes:
                            raise PackageError(
                                "Registered source exceeds packaging materialization limit"
                            )
                        destination.write(block)
                        digest.update(block)
                if size != expected_size or digest.hexdigest() != expected_hash:
                    raise PackageError(
                        "Registered source failed packaging integrity verification"
                    )
                retained_owner = Path(
                    tempfile.mkdtemp(prefix="dataris-package-source-copy-", dir=temp_root)
                )
                retained_source = retained_owner / "verified-source"
                shutil.copyfile(source_path, retained_source)
                source_path = retained_source
                inspection = inspect_file(source_path)
                temporary_owner = retained_owner
        else:
            source_path = resolve_local_path(root, location.relative_path)
            inspection = inspect_file(source_path)
            temporary_owner = None
    except (OSError, RegistryValidationError, StorageAccessError) as error:
        raise PackageError(f"Asset {asset_id} source integrity could not be verified") from error
    if (
        inspection.observed_sha256 != expected_hash
        or inspection.observed_byte_size != expected_size
    ):
        raise PackageError(f"Asset {asset_id} source integrity does not match registry evidence")
    filename = asset.original_filename or PurePosixPath(location.relative_path).name
    payload_path = _payload_path(asset_id, filename, requested_path)
    reserved = {
        "name",
        "path",
        "mediatype",
        "dataris:asset_id",
        "dataris:byte_size",
        "dataris:sha256",
        "dataris:provenance_refs",
    }
    if reserved.intersection(metadata):
        raise PackageError("Resource metadata cannot replace generated identity or integrity facts")
    return _Source(
        asset_id,
        source_path,
        payload_path,
        expected_size,
        expected_hash,
        asset.media_type,
        filename,
        asset.provenance_refs,
        metadata,
        temporary_owner,
    )


def _payload_path(asset_id: UUID, filename: str, requested_path: str | None) -> str:
    candidate = requested_path if requested_path is not None else f"data/{asset_id}/{filename}"
    return _validate_payload_path(candidate)


def _validate_payload_path(candidate: str) -> str:
    windows = PureWindowsPath(candidate)
    posix = PurePosixPath(candidate)
    if (
        not candidate
        or "\\" in candidate
        or windows.drive
        or windows.is_absolute()
        or posix.is_absolute()
        or any(part in {"", ".", ".."} for part in posix.parts)
        or posix.parts[0] != "data"
        or len(posix.parts) < 2
    ):
        raise PackageError("Payload paths must be safe portable paths beneath data/")
    return posix.as_posix()


def _resolve_package_payload(package: Path, relative_path: str) -> Path:
    normalized = _validate_payload_path(relative_path)
    target = package.joinpath(*PurePosixPath(normalized).parts)
    try:
        if any(part.is_symlink() for part in (target, *target.parents) if part != package.parent):
            raise PackageError("Package payload cannot contain symlinks")
        resolved = target.resolve(strict=True)
        resolved.relative_to(package)
        return resolved
    except (OSError, ValueError) as error:
        raise PackageError("Package payload is missing or escapes its package root") from error


def _fingerprint(sources: list[_Source], metadata: Mapping[str, Any]) -> str:
    records = [
        {
            "asset_id": str(source.asset_id),
            "path": source.payload_path,
            "byte_size": source.byte_size,
            "sha256": source.sha256,
            "media_type": source.media_type,
            "provenance_refs": list(source.provenance_refs),
            "metadata": source.metadata,
        }
        for source in sources
    ]
    return _fingerprint_records(records, metadata)


def _fingerprint_records(records: Sequence[Mapping[str, Any]], metadata: Mapping[str, Any]) -> str:
    identity = {
        "assets": sorted(records, key=lambda item: str(item["asset_id"])),
        "metadata": metadata,
    }
    try:
        encoded = json.dumps(
            identity,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as error:
        raise PackageError("Package metadata must be JSON-serializable") from error
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _copy_verified(source: _Source, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with source.path.open("rb") as origin, target.open("xb") as destination:
            digest = hashlib.sha256()
            size = 0
            while block := origin.read(1024 * 1024):
                destination.write(block)
                digest.update(block)
                size += len(block)
            destination.flush()
            os.fsync(destination.fileno())
        if digest.hexdigest() != source.sha256 or size != source.byte_size:
            raise PackageError(f"Asset {source.asset_id} changed while packaging")
    except OSError as error:
        raise PackageError(f"Could not copy asset {source.asset_id} into package") from error


def _cleanup_sources(sources: list[_Source]) -> None:
    for source in sources:
        if source.temporary_owner is not None:
            shutil.rmtree(source.temporary_owner, ignore_errors=True)


def _destination_root(path: Path) -> Path:
    try:
        path.mkdir(parents=True, exist_ok=True)
        root = path.resolve(strict=True)
        if not root.is_dir() or path.is_symlink():
            raise PackageError("Package destination root must be a real directory")
        return root
    except OSError as error:
        raise PackageError("Package destination root is unavailable") from error


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    try:
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
    except (OSError, TypeError, ValueError) as error:
        raise PackageError("Could not write package descriptor") from error


def _remove_owned_staging(staging: Path, root: Path) -> None:
    try:
        if staging.parent.resolve(strict=True) == root and staging.name.startswith(
            ".dataris-package-"
        ):
            shutil.rmtree(staging)
    except OSError:
        pass
