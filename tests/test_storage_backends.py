"""Storage backend capability and key-safety contracts."""

from __future__ import annotations

from uuid import uuid4

import pytest

from dataris.asset_registry import StorageRootRecord
from dataris.local_storage import StorageAccessError
from dataris.storage_backends import S3StorageBackend, capabilities_for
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
