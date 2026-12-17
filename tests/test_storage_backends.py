"""Storage backend capability and key-safety contracts."""

from __future__ import annotations

import json
import socket
from uuid import uuid4

import pytest

from dataris.asset_registry import StorageRootRecord
from dataris.local_storage import StorageAccessError
from dataris.storage_backends import S3StorageBackend, capabilities_for
from dataris.storage_lifecycle import recover_materialization_directories
from dataris.validation import SchemaRegistry


def _object_root() -> StorageRootRecord:
    bucket = "dataris-test-bucket"
    return StorageRootRecord(
        uuid4(),
        "object_storage",
        "preserved_data",
        {
            "root": {
                "uri": f"s3://{bucket}/project",
                "bucket": bucket,
                "region": "us-east-1",
                "prefix": "project",
            },
            "access": {"read": "allowed", "write": "allowed"},
        },
    )


def test_backend_capabilities_do_not_conflate_filesystem_and_transfer_semantics() -> None:
    local = capabilities_for("local_filesystem")
    mounted = capabilities_for("network_filesystem")
    transfer = capabilities_for("rclone_remote")
    s3 = capabilities_for("object_storage")

    assert local.exclusive_create and local.atomic_rename and local.random_access
    assert mounted.listing_consistency == "unknown" and not mounted.exclusive_create
    assert mounted.direct_write and not mounted.atomic_rename
    assert transfer.mode == "transfer_only" and not transfer.direct_read
    assert s3.range_read and s3.direct_write and not s3.read_only
    assert s3.conditional_create
    reader = capabilities_for("object_storage", read_only=True)
    assert reader.range_read and reader.read_only and not reader.direct_write


@pytest.mark.parametrize("path", ["../escape", "/absolute", "a\\b", "a//b", "C:/drive"])
def test_s3_object_keys_reject_filesystem_escape_shapes(path: str) -> None:
    backend = S3StorageBackend(_object_root(), client=object())
    with pytest.raises((StorageAccessError, ValueError)):
        backend.key(path)


def test_s3_prefix_and_asset_key_remain_separate() -> None:
    backend = S3StorageBackend(_object_root(), client=object())
    assert backend.key("nested/data.csv") == "project/nested/data.csv"


def test_rclone_storage_contract_is_transfer_only_and_schema_compatible() -> None:
    root = {
        "contract_version": "1.0",
        "storage_id": str(uuid4()),
        "type": "rclone_remote",
        "role": "preserved_data",
        "root": {"uri": "archive:datasets", "remote": "archive"},
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "optional",
    }
    SchemaRegistry().validate("https://dataris.invalid/schemas/storage.schema.json", root)
    transfer = capabilities_for("rclone_remote")
    assert transfer.mode == "transfer_only"
    assert not transfer.direct_read and not transfer.direct_write and not transfer.random_access
    invalid = {**root, "root": {"uri": "s3://bucket/path", "remote": "archive"}}
    with pytest.raises(ValueError, match="pattern"):
        SchemaRegistry().validate("https://dataris.invalid/schemas/storage.schema.json", invalid)


def test_materialization_recovery_uses_operation_owner_and_preserves_unknown(tmp_path, monkeypatch):
    dead = tmp_path / "dataris-materialize-dead"
    active = tmp_path / "dataris-materialize-active"
    unknown = tmp_path / "dataris-materialize-unknown"
    for path in (dead, active, unknown):
        path.mkdir()
    (dead / ".dataris-owner.json").write_text(
        json.dumps({"operation_id": "dead", "owner_pid": 123, "owner_host": socket.gethostname()}),
        encoding="utf-8",
    )
    (dead / "payload.csv").write_bytes(b"synthetic")
    (active / ".dataris-owner.json").write_text(
        json.dumps(
            {"operation_id": "active", "owner_pid": 456, "owner_host": socket.gethostname()}
        ),
        encoding="utf-8",
    )
    (unknown / "payload.csv").write_bytes(b"unknown ownership")

    monkeypatch.setattr("dataris.storage_lifecycle._owner_process_stopped", lambda pid: pid == 123)
    planned = recover_materialization_directories(tmp_path, dry_run=True)
    assert [item["operation_id"] for item in planned] == ["dead"]
    assert dead.exists() and active.exists() and unknown.exists()
    recovered = recover_materialization_directories(tmp_path, dry_run=False)
    assert recovered == planned
    assert not dead.exists()
    assert active.exists() and unknown.exists()
