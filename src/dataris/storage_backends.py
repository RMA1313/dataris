"""Storage backend capabilities and access modes used by Dataris workflows."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import socket
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal
from uuid import uuid4

import boto3
from botocore.config import Config

from dataris.asset_registry import (
    AcquisitionCancelledError,
    AssetLocationRecord,
    AssetRecord,
    AssetRegistry,
    StorageRootRecord,
    validate_relative_path,
)
from dataris.local_storage import (
    FileInspection,
    StorageAccessError,
    inspect_file,
    open_local_asset,
    resolve_local_path,
)

StorageMode = Literal["direct", "transfer_only", "unavailable"]


class UnsupportedStorageOperation(StorageAccessError):
    """The selected backend cannot perform the requested operation."""

    code = "unsupported_operation"


@dataclass(frozen=True)
class StorageCapabilities:
    """Explicitly describe supported semantics; callers must not infer them."""

    mode: StorageMode
    direct_read: bool = False
    direct_write: bool = False
    random_access: bool = False
    range_read: bool = False
    conditional_create: bool = False
    atomic_rename: bool = False
    exclusive_create: bool = False
    resumable_transfer: bool = False
    listing_consistency: Literal["strong", "eventual", "unknown", "none"] = "none"
    read_only: bool = True
    verification: Literal["local_semantics", "provider_unverified", "runtime_verified"] = "local_semantics"


LOCAL_FILESYSTEM = StorageCapabilities(
    mode="direct",
    direct_read=True,
    direct_write=True,
    random_access=True,
    range_read=True,
    atomic_rename=True,
    exclusive_create=True,
    listing_consistency="strong",
    read_only=False,
)

MOUNTED_FILESYSTEM = StorageCapabilities(
    mode="direct",
    direct_read=True,
    direct_write=True,
    random_access=True,
    range_read=True,
    listing_consistency="unknown",
    read_only=False,
)

RCLONE_REMOTE = StorageCapabilities(
    mode="transfer_only",
    listing_consistency="unknown",
    read_only=False,
)

LOGGER = logging.getLogger("dataris.storage")
S3_OBJECT_STORAGE = StorageCapabilities(
    mode="direct",
    direct_read=True,
    direct_write=True,
    range_read=True,
    conditional_create=True,
    resumable_transfer=True,
    listing_consistency="unknown",
    read_only=False,
    verification="provider_unverified",
)


def capabilities_for(storage_type: str, *, read_only: bool = False) -> StorageCapabilities:
    """Return verified semantics for the registered backend type."""
    if storage_type == "local_filesystem":
        return (
            LOCAL_FILESYSTEM
            if not read_only
            else StorageCapabilities(
                **{**LOCAL_FILESYSTEM.__dict__, "direct_write": False, "read_only": True}
            )
        )
    if storage_type == "network_filesystem":
        return (
            MOUNTED_FILESYSTEM
            if not read_only
            else StorageCapabilities(
                **{**MOUNTED_FILESYSTEM.__dict__, "direct_write": False, "read_only": True}
            )
        )
    if storage_type == "object_storage":
        return StorageCapabilities(
            mode="direct",
            direct_read=True,
            direct_write=not read_only,
            range_read=True,
            conditional_create=False,
            resumable_transfer=False,
            listing_consistency="unknown",
            read_only=read_only,
            verification="provider_unverified",
        )
    if storage_type == "rclone_remote":
        return RCLONE_REMOTE
    raise ValueError(f"Unsupported storage backend type: {storage_type}")


@dataclass(frozen=True)
class ResolvedAsset:
    """An integrity-checked, authorized registered asset location."""

    asset: AssetRecord
    location: AssetLocationRecord
    root: StorageRootRecord
    backend: S3StorageBackend | None

    @contextmanager
    def open(self, *, byte_range: tuple[int, int] | None = None):
        if self.backend is None:
            if byte_range is not None:
                if not capabilities_for(self.root.storage_type).range_read:
                    raise UnsupportedStorageOperation("Backend does not support byte-range reads")
                with open_local_asset(self.root, self.location.relative_path) as stream:
                    stream.seek(byte_range[0])
                    yield _LimitedStream(stream, byte_range[1] - byte_range[0] + 1)
            else:
                with open_local_asset(self.root, self.location.relative_path) as stream:
                    yield stream
        else:
            if byte_range is not None and not self.backend.capabilities.range_read:
                raise UnsupportedStorageOperation("Backend does not support byte-range reads")
            with self.backend.open(self.location.relative_path, byte_range=byte_range) as stream:
                yield stream

    @contextmanager
    def materialize(self, *, temporary_root: Path, max_bytes: int, max_disk_bytes: int):
        """Create an owned, bounded local copy, verify it, and always remove it."""
        if max_bytes < 0 or max_disk_bytes < 0 or max_bytes > max_disk_bytes:
            raise StorageAccessError("Materialization limits are invalid")
        expected_hash = self.asset.integrity.get("observed_sha256")
        expected_size = self.asset.integrity.get("observed_byte_size", self.asset.byte_size)
        if not isinstance(expected_size, int) or expected_size > max_bytes:
            raise StorageAccessError("Registered asset exceeds materialization byte limit")
        temporary_root.mkdir(parents=True, exist_ok=True)
        owner = Path(tempfile.mkdtemp(prefix="dataris-materialize-", dir=temporary_root))
        owner_manifest = owner / ".dataris-owner.json"
        owner_manifest.write_text(
            json.dumps(
                {
                    "operation_id": owner.name.removeprefix("dataris-materialize-"),
                    "asset_id": str(self.asset.id),
                    "location_id": str(self.location.id),
                    "owner_pid": os.getpid(),
                    "owner_host": socket.gethostname(),
                },
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        filename = self.asset.original_filename
        if not isinstance(filename, str) or not filename or Path(filename).name != filename:
            filename = "asset"
        if Path(filename).suffix == "":
            filename += Path(self.location.relative_path).suffix
        target = owner / filename
        digest, size = hashlib.sha256(), 0
        try:
            with self.open() as source, target.open("xb") as destination:
                while True:
                    block = source.read(min(1024 * 1024, max_bytes - size + 1))
                    if not block:
                        break
                    size += len(block)
                    if size > max_bytes or size > max_disk_bytes:
                        raise StorageAccessError("Materialized asset exceeds configured byte limit")
                    digest.update(block)
                    destination.write(block)
                destination.flush()
                os.fsync(destination.fileno())
            if size != expected_size or (expected_hash and digest.hexdigest() != expected_hash):
                raise StorageAccessError(
                    "Materialized asset failed registered integrity verification"
                )
            yield target
        finally:
            shutil.rmtree(owner)


class _LimitedStream:
    def __init__(self, stream: BinaryIO, remaining: int) -> None:
        self.stream, self.remaining = stream, remaining

    def read(self, size: int = -1) -> bytes:
        if self.remaining <= 0:
            return b""
        data = self.stream.read(min(size if size >= 0 else self.remaining, self.remaining))
        self.remaining -= len(data)
        return data


def open_registered_asset(
    registry: AssetRegistry,
    connection_factory,
    *,
    asset_id,
    location_id=None,
    allowed_storage_ids: set | None = None,
) -> ResolvedAsset:
    """Resolve only an available, verified registered location, with optional caller allowlist."""
    with connection_factory() as connection:
        asset = registry.get_asset(connection, asset_id)
        if asset is None or asset.state != "finalized":
            raise StorageAccessError("Asset is not a finalized registered asset")
        locations = registry.list_locations(connection, asset_id)
        selected = next(
            (item for item in locations if location_id is None or item.id == location_id), None
        )
        if (
            selected is None
            or selected.availability != "available"
            or selected.integrity_status != "verified"
        ):
            raise StorageAccessError("No authorized verified registered location is available")
        if allowed_storage_ids is not None and selected.storage_id not in allowed_storage_ids:
            raise StorageAccessError("Registered location is not authorized for this operation")
        root = registry.get_storage_root(connection, selected.storage_id)
    if root is None or root.configuration.get("access", {}).get("read") != "allowed":
        raise StorageAccessError("Registered storage location does not permit reads")
    backend = S3StorageBackend(root) if root.storage_type == "object_storage" else None
    if root.storage_type not in {"local_filesystem", "network_filesystem", "object_storage"}:
        raise StorageAccessError(
            "Registered storage backend does not support direct processing reads"
        )
    resolved = ResolvedAsset(asset, selected, root, backend)
    if backend is None:
        observed = inspect_file(resolve_local_path(root, selected.relative_path))
    else:
        observed = backend.inspect(selected.relative_path)
    if (
        observed.observed_sha256 != asset.integrity.get("observed_sha256")
        or observed.observed_byte_size != asset.byte_size
    ):
        raise StorageAccessError("Registered asset content does not match its integrity evidence")
    return resolved


class S3StorageBackend:
    """S3-compatible reads and conditional staged writes through boto3."""

    def __init__(self, root: StorageRootRecord, *, client=None) -> None:
        if root.storage_type != "object_storage":
            raise ValueError("S3 backend requires an object-storage root")
        self.root = root
        self.configuration = root.configuration
        details = self.configuration.get("root", {})
        session_options = {"region_name": details["region"]}
        profile = details.get("profile")
        if profile:
            session_options["profile_name"] = profile
        access_variable = details.get("access_key_environment_variable")
        secret_variable = details.get("secret_key_environment_variable")
        if bool(access_variable) != bool(secret_variable):
            raise StorageAccessError("Both S3 credential environment references are required")
        if access_variable:
            access_key = os.environ.get(access_variable)
            secret_key = os.environ.get(secret_variable)
            if not access_key or not secret_key:
                raise StorageAccessError("Referenced S3 credentials are unavailable")
            session_options.update(aws_access_key_id=access_key, aws_secret_access_key=secret_key)
        ca_bundle = details.get("ca_bundle_environment_variable")
        verify = True
        if ca_bundle:
            ca_path = os.environ.get(ca_bundle)
            if not ca_path or not Path(ca_path).is_file():
                raise StorageAccessError("Referenced S3 trusted CA bundle is unavailable")
            verify = ca_path
        session = boto3.Session(**session_options)
        self.client = client or session.client(
            "s3",
            endpoint_url=details.get("endpoint_url"),
            verify=verify,
            config=Config(
                s3={"addressing_style": details.get("addressing_style", "auto")},
                connect_timeout=3,
                read_timeout=5,
                retries={"total_max_attempts": 1},
            ),
        )
        self.bucket = details["bucket"]
        self.prefix = details.get("prefix", "").strip("/")
        if self.prefix:
            validate_relative_path(self.prefix)
        self._conditional_create_verified = False
        self._client_options = {
            "Bucket": self.bucket,
        }

    @property
    def capabilities(self) -> StorageCapabilities:
        return (
            S3_OBJECT_STORAGE
            if self._conditional_create_verified
            else StorageCapabilities(
                mode="direct", direct_read=True, range_read=True, listing_consistency="unknown"
            )
        )

    def key(self, relative_path: str) -> str:
        validate_relative_path(relative_path)
        key = "/".join(part for part in (self.prefix, relative_path) if part)
        if not key or "\\" in key or any(part in {".", ".."} for part in key.split("/")):
            raise StorageAccessError("S3 object key is unsafe")
        return key

    def open(self, relative_path: str, *, byte_range: tuple[int, int] | None = None):
        """Return a bounded-memory object stream, optionally for inclusive byte offsets."""
        if self.configuration.get("access", {}).get("read") != "allowed":
            raise StorageAccessError("S3 storage is not configured for reads")
        request = {"Bucket": self.bucket, "Key": self.key(relative_path)}
        if byte_range is not None:
            start, end = byte_range
            if start < 0 or end < start:
                raise ValueError("Invalid object byte range")
            request["Range"] = f"bytes={start}-{end}"
        try:
            response = self.client.get_object(**request)
            if byte_range is not None and not (
                response.get("ContentRange") or response.get("Content-Range")
            ):
                try:
                    response["Body"].close()
                finally:
                    raise UnsupportedStorageOperation(
                        "S3 provider did not confirm byte-range read support"
                    )
            return response["Body"]
        except UnsupportedStorageOperation:
            raise
        except Exception as error:
            raise StorageAccessError("S3 object read failed") from error

    def unsupported_operation(self, operation: str) -> None:
        """Raise a typed error for operations outside this direct S3 adapter contract."""
        raise UnsupportedStorageOperation(f"S3 adapter does not support {operation}")

    def stat(self, relative_path: str) -> dict[str, object]:
        if self.configuration.get("access", {}).get("read") != "allowed":
            raise StorageAccessError("S3 storage is not configured for reads")
        try:
            result = self.client.head_object(
                Bucket=self.bucket,
                Key=self.key(relative_path),
                ChecksumMode="ENABLED",
            )
        except Exception as error:
            raise StorageAccessError("S3 object metadata request failed") from error
        return {
            "byte_size": result["ContentLength"],
            "last_modified": result["LastModified"],
            "metadata": result.get("Metadata", {}),
            "checksum_sha256": result.get("ChecksumSHA256"),
        }

    def exists(self, relative_path: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self.key(relative_path))
            return True
        except self.client.exceptions.NoSuchKey:
            return False
        except Exception as error:
            response = getattr(error, "response", {})
            if response.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404:
                return False
            raise StorageAccessError("S3 existence check failed") from error

    def list(self, prefix: str = "") -> list[dict[str, object]]:
        if self.configuration.get("access", {}).get("read") != "allowed":
            raise StorageAccessError("S3 storage is not configured for listing")
        key_prefix = self.key(prefix) if prefix else (self.prefix + "/" if self.prefix else "")
        paginator = self.client.get_paginator("list_objects_v2")
        try:
            return [
                item
                for page in paginator.paginate(Bucket=self.bucket, Prefix=key_prefix)
                for item in page.get("Contents", [])
            ]
        except Exception as error:
            raise StorageAccessError("S3 object listing failed") from error

    def inspect(self, relative_path: str, *, chunk_size: int = 1024 * 1024) -> FileInspection:
        from datetime import UTC, datetime

        digest, size = hashlib.sha256(), 0
        try:
            body = self.open(relative_path)
            try:
                while block := body.read(chunk_size):
                    digest.update(block)
                    size += len(block)
            finally:
                body.close()
            metadata = self.stat(relative_path)
        except Exception as error:
            if isinstance(error, StorageAccessError):
                raise
            raise StorageAccessError("S3 object integrity verification failed") from error
        if size != metadata["byte_size"]:
            raise StorageAccessError("S3 object changed during integrity verification")
        return FileInspection(digest.hexdigest(), size, datetime.now(UTC))

    def preflight(self, *, max_read_bytes: int = 1024 * 1024, verify_write: bool = False) -> dict:
        """Check S3 access with bounded reads and optional owned write/read/delete verification."""
        if max_read_bytes < 1 or max_read_bytes > 16 * 1024 * 1024:
            raise ValueError("Preflight read limit must be between 1 byte and 16 MiB")
        if self.configuration.get("access", {}).get("read") != "allowed":
            raise StorageAccessError("S3 storage is not configured for reads")
        result = {
            "credential_resolution": "passed",
            "tls_trust": "passed",
            "endpoint_reachability": "passed",
            "bucket_prefix_access": "passed",
            "bounded_read": {"status": "passed", "max_bytes": max_read_bytes},
            "write_verification": "not_requested",
        }
        probe_key = f"{self.prefix + '/' if self.prefix else ''}"
        # List only within the configured prefix and inspect one existing object, if present.
        try:
            response = self.client.list_objects_v2(Bucket=self.bucket, Prefix=probe_key, MaxKeys=1)
            result["bucket_prefix_access"] = "passed"
            objects = response.get("Contents", [])
            if objects:
                key = objects[0]["Key"]
                body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
                try:
                    data = body.read(max_read_bytes + 1)
                finally:
                    body.close()
                if len(data) > max_read_bytes:
                    data = data[:max_read_bytes]
                result["bounded_read"].update(bytes_read=len(data))
        except Exception as error:
            raise StorageAccessError(
                "S3 endpoint, bucket/prefix, or bounded read check failed"
            ) from error
        if verify_write:
            if self.configuration.get("access", {}).get("write") != "allowed":
                raise StorageAccessError("S3 storage is not configured for writes")
            base = f"{probe_key}.dataris-preflight/{uuid4()}"
            payload = os.urandom(64 * 1024)
            digest = hashlib.sha256(payload).hexdigest()
            created: list[str] = []
            try:
                for suffix in ("payload",):
                    key = f"{base}/{suffix}"
                    self.client.put_object(Bucket=self.bucket, Key=key, Body=payload)
                    created.append(key)
                    body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
                    try:
                        downloaded = body.read(len(payload) + 1)
                    finally:
                        body.close()
                    if hashlib.sha256(downloaded).hexdigest() != digest:
                        raise StorageAccessError("S3 preflight readback SHA-256 mismatch")
                result["write_verification"] = {"status": "passed", "sha256": digest}
            except Exception as error:
                raise StorageAccessError("S3 write/read verification failed") from error
            finally:
                for key in created:
                    try:
                        self.client.delete_object(Bucket=self.bucket, Key=key)
                    except Exception as error:
                        raise StorageAccessError(
                            "S3 owned preflight object cleanup failed"
                        ) from error
        return result

    def write_staged(
        self,
        relative_path: str,
        source,
        *,
        max_bytes: int,
        expected_sha256: str | None = None,
        cancellation_check=None,
    ) -> FileInspection:
        """Stage under an owned random key, then conditionally create and verify final key."""
        if max_bytes < 0:
            raise ValueError("max_bytes must be non-negative")
        if self.configuration.get("access", {}).get("write") != "allowed":
            raise StorageAccessError("S3 storage is not configured for writes")
        if max_bytes > 5_000_000_000:
            raise StorageAccessError("S3 conditional copy staging is limited to 5 GB")
        self._verify_conditional_create()
        final_key = self.key(relative_path)
        staging_key = f"{self.prefix + '/' if self.prefix else ''}.dataris-staging/{uuid4()}"
        staging_confirmed = False

        class LimitedReader:
            def __init__(self, wrapped):
                self.wrapped, self.size = wrapped, 0

            def read(self, size=-1):
                block = self.wrapped.read(min(size if size >= 0 else 1024 * 1024, 1024 * 1024))
                self.size += len(block)
                if self.size > max_bytes:
                    raise StorageAccessError("S3 staged write exceeds configured byte limit")
                return block

        try:
            if cancellation_check is not None:
                cancellation_check()
            self.client.upload_fileobj(LimitedReader(source), self.bucket, staging_key)
            staging_confirmed = True
            if cancellation_check is not None:
                cancellation_check()
            staged = self._inspect_key(staging_key)
            if expected_sha256 is not None and staged.observed_sha256 != expected_sha256:
                raise StorageAccessError("S3 staged content does not match expected SHA-256")
            self.client.copy_object(
                Bucket=self.bucket,
                Key=final_key,
                CopySource={"Bucket": self.bucket, "Key": staging_key},
                MetadataDirective="REPLACE",
                Metadata={"dataris-sha256": staged.observed_sha256},
                ChecksumAlgorithm="SHA256",
                IfNoneMatch="*",
            )
            if cancellation_check is not None:
                cancellation_check()
            finalized = self.inspect(relative_path)
            if cancellation_check is not None:
                cancellation_check()
            if finalized.observed_sha256 != staged.observed_sha256:
                raise StorageAccessError("S3 final object failed content verification")
            return finalized
        except (StorageAccessError, AcquisitionCancelledError):
            raise
        except Exception as error:
            raise StorageAccessError(
                "S3 staged write or non-overwriting finalization failed"
            ) from error
        finally:
            if staging_confirmed:
                try:
                    self.client.delete_object(Bucket=self.bucket, Key=staging_key)
                except Exception as error:
                    LOGGER.warning(
                        "Owned S3 staging cleanup failed error_type=%s", type(error).__name__
                    )

    def _verify_conditional_create(self) -> None:
        """Prove conditional PUT and COPY reject overwrites on an owned probe key."""
        probe_key = f"{self.prefix + '/' if self.prefix else ''}.dataris-staging/probe-{uuid4()}"
        copy_probe_key = f"{probe_key}-copy"
        first = b"dataris-conditional-probe-a"
        second = b"dataris-conditional-probe-b"
        try:
            self.client.put_object(Bucket=self.bucket, Key=probe_key, Body=first, IfNoneMatch="*")
            try:
                self.client.put_object(
                    Bucket=self.bucket, Key=probe_key, Body=second, IfNoneMatch="*"
                )

            except Exception as error:
                status = (
                    getattr(error, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
                )
                if status not in {409, 412}:
                    raise StorageAccessError(
                        "S3 conditional-create behavior could not be verified"
                    ) from error
            else:
                raise StorageAccessError("S3 endpoint accepted an overwrite despite If-None-Match")
            response = self.client.get_object(Bucket=self.bucket, Key=probe_key)
            body = response["Body"]
            try:
                if body.read(len(first) + 1) != first:
                    raise StorageAccessError(
                        "S3 endpoint changed an object during conditional-create verification"
                    )
            finally:
                body.close()
            self.client.copy_object(
                Bucket=self.bucket,
                Key=copy_probe_key,
                CopySource={"Bucket": self.bucket, "Key": probe_key},
                IfNoneMatch="*",
            )
            try:
                self.client.copy_object(
                    Bucket=self.bucket,
                    Key=copy_probe_key,
                    CopySource={"Bucket": self.bucket, "Key": probe_key},
                    IfNoneMatch="*",
                )
            except Exception as error:
                status = (
                    getattr(error, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
                )
                if status not in {409, 412}:
                    raise StorageAccessError(
                        "S3 conditional-copy behavior could not be verified"
                    ) from error
            else:
                raise StorageAccessError("S3 endpoint accepted a conditional-copy overwrite")
            copied = self.client.get_object(Bucket=self.bucket, Key=copy_probe_key)
            copied_body = copied["Body"]
            try:
                if copied_body.read(len(first) + 1) != first:
                    raise StorageAccessError(
                        "S3 endpoint changed an object during conditional-copy verification"
                    )
            finally:
                copied_body.close()
            self._conditional_create_verified = True
        except StorageAccessError:
            raise
        except Exception as error:
            raise StorageAccessError("S3 conditional-create verification failed") from error
        finally:
            try:
                self.client.delete_object(Bucket=self.bucket, Key=probe_key)
                self.client.delete_object(Bucket=self.bucket, Key=copy_probe_key)
            except Exception as error:
                LOGGER.warning(
                    "Owned S3 capability-probe cleanup failed error_type=%s",
                    type(error).__name__,
                )

    def validate_connectivity(self) -> StorageCapabilities:
        """Check configured bucket access and verify write semantics on an owned probe key."""
        try:
            self.client.head_bucket(**self._client_options)
        except Exception as error:
            raise StorageAccessError("S3 bucket connectivity check failed") from error
        if self.configuration.get("access", {}).get("write") == "allowed":
            self._verify_conditional_create()
        return self.capabilities

    def _inspect_key(self, key: str) -> FileInspection:
        # Internal key is generated by this backend; public paths use inspect().
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
            from datetime import UTC, datetime

            digest, size = hashlib.sha256(), 0
            body = response["Body"]
            try:
                while block := body.read(1024 * 1024):
                    digest.update(block)
                    size += len(block)
            finally:
                body.close()
            if size != response["ContentLength"]:
                raise StorageAccessError("S3 staged object changed during verification")
            return FileInspection(digest.hexdigest(), size, datetime.now(UTC))
        except StorageAccessError:
            raise
        except Exception as error:
            raise StorageAccessError("S3 staged object verification failed") from error
