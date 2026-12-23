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
    assert not s3.conditional_create and s3.verification == "provider_unverified"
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


def test_s3_independent_endpoints_keep_identity_and_connection_configuration_separate(monkeypatch) -> None:
    roots = []
    for endpoint, bucket, access_ref in [
        ("https://one.invalid", "one", "ONE_ACCESS"),
        ("https://two.invalid", "two", "TWO_ACCESS"),
    ]:
        root = _object_root()
        root.configuration["root"].update(
            endpoint_url=endpoint,
            bucket=bucket,
            access_key_environment_variable=access_ref,
            secret_key_environment_variable=access_ref.replace("ACCESS", "SECRET"),
        )
        monkeypatch.setenv(access_ref, "synthetic-access")
        monkeypatch.setenv(access_ref.replace("ACCESS", "SECRET"), "synthetic-secret")
        roots.append((root, S3StorageBackend(root)))
    assert roots[0][1].root.id != roots[1][1].root.id
    assert roots[0][1].client.meta.endpoint_url == "https://one.invalid"
    assert roots[1][1].client.meta.endpoint_url == "https://two.invalid"
    assert roots[0][1].bucket == "one" and roots[1][1].bucket == "two"


def test_s3_range_read_requires_provider_confirmation() -> None:
    class Body:
        closed = False

        def close(self):
            self.closed = True

    body = Body()

    class Client:
        def get_object(self, **kwargs):
            assert kwargs["Range"] == "bytes=1-2"
            return {"Body": body}

    with pytest.raises(Exception, match="did not confirm byte-range"):
        S3StorageBackend(_object_root(), client=Client()).open("file.csv", byte_range=(1, 2))
    assert body.closed


def test_s3_client_uses_endpoint_addressing_and_trusted_ca(tmp_path, monkeypatch) -> None:
    ca_bundle = tmp_path / "company-ca.pem"
    ca_bundle.write_text("synthetic CA bundle", encoding="utf-8")
    root = _object_root()
    root.configuration["root"].update(
        endpoint_url="https://objects.example.invalid",
        addressing_style="path",
        ca_bundle_environment_variable="DATARIS_TEST_CA_BUNDLE",
        access_key_environment_variable="DATARIS_TEST_S3_ACCESS",
        secret_key_environment_variable="DATARIS_TEST_KEY_VARIABLE",
    )
    monkeypatch.setenv("DATARIS_TEST_CA_BUNDLE", str(ca_bundle))
    monkeypatch.setenv("DATARIS_TEST_S3_ACCESS", "synthetic-access")
    monkeypatch.setenv("DATARIS_TEST_KEY_VARIABLE", "synthetic-secret")
    backend = S3StorageBackend(root)

    assert backend.client.meta.endpoint_url == "https://objects.example.invalid"
    assert backend.client.meta.config.s3["addressing_style"] == "path"
    assert backend.client._endpoint.http_session._verify == str(ca_bundle)


def test_s3_missing_trusted_ca_is_actionable_and_sanitized(monkeypatch) -> None:
    root = _object_root()
    root.configuration["root"]["ca_bundle_environment_variable"] = "DATARIS_TEST_CA_BUNDLE"
    monkeypatch.delenv("DATARIS_TEST_CA_BUNDLE", raising=False)

    with pytest.raises(StorageAccessError, match="trusted CA bundle is unavailable"):
        S3StorageBackend(root)


def test_s3_preflight_bounds_read_and_verifies_then_cleans_owned_write() -> None:
    class Body:
        def __init__(self, value):
            self.value = value

        def read(self, size=-1):
            return self.value[:size]

        def close(self):
            pass

    class Client:
        exceptions = type("Exceptions", (), {"NoSuchKey": type("NoSuchKey", (Exception,), {})})

        def __init__(self):
            self.objects = {"project/existing": b"x" * 100}
            self.deleted = []

        def list_objects_v2(self, **kwargs):
            assert kwargs["MaxKeys"] == 1
            return {"Contents": [{"Key": "project/existing"}]}

        def get_object(self, **kwargs):
            return {"Body": Body(self.objects[kwargs["Key"]])}

        def put_object(self, **kwargs):
            self.objects[kwargs["Key"]] = kwargs["Body"]

        def delete_object(self, **kwargs):
            self.deleted.append(kwargs["Key"])
            del self.objects[kwargs["Key"]]

    root = _object_root()
    client = Client()
    result = S3StorageBackend(root, client=client).preflight(max_read_bytes=7, verify_write=True)
    assert result["bounded_read"]["bytes_read"] == 7
    assert result["write_verification"]["status"] == "passed"
    assert len(client.deleted) == 1
    assert client.deleted[0].startswith("project/.dataris-preflight/")
    assert set(client.objects) == {"project/existing"}


def test_s3_preflight_rejects_unbounded_read_limit() -> None:
    with pytest.raises(ValueError, match="read limit"):
        S3StorageBackend(_object_root(), client=object()).preflight(max_read_bytes=0)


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


def test_bronze_orphan_reconciliation_preserves_unknown_without_deleting(tmp_path, monkeypatch):
    from dataris.storage_lifecycle import reconcile_bronze_outputs

    operation_id, execution_id, storage_id = uuid4(), uuid4(), uuid4()
    root = StorageRootRecord(
        storage_id,
        "local_filesystem",
        "derived_outputs",
        {"root": {"uri": tmp_path.as_uri()}, "access": {"read": "allowed"}},
    )
    output = tmp_path / "bronze" / f"{execution_id}.json"
    output.parent.mkdir()
    output.write_bytes(b"orphan bytes")
    stage_root = tmp_path / ".dataris-staging"
    stage_root.mkdir()
    (stage_root / str(execution_id)).write_bytes(b"orphan bytes")
    operation = {
        "id": operation_id,
        "execution_id": execution_id,
        "output_storage_id": storage_id,
        "kind": "bronze",
        "attempt": 1,
        "status": "running",
        "owner_host": None,
        "owner_boot_id": None,
        "owner_pid": None,
        "owner_started_at": None,
        "output_asset_ids": [],
    }
    execution = {
        "id": execution_id,
        "status": "running",
        "application_operation_id": operation_id,
        "application_attempt": 1,
    }

    class FakeRegistry:
        def get_storage_root(self, connection, identity):
            assert identity == storage_id
            return root

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def execute(self, query):
            class Result:
                def mappings(self):
                    return self

                def all(self):
                    if "application_operations" in str(query):
                        return [operation]
                    if "asset_locations" in str(query):
                        return []
                    return [execution]

            return Result()

    connection = FakeConnection
    result = reconcile_bronze_outputs(
        FakeRegistry(), connection, storage_id=storage_id, dry_run=True
    )
    assert {item["state"] for item in result["outputs"]} == {"unknown"}
    assert output.exists() and (stage_root / str(execution_id)).exists()
    monkeypatch.setattr(
        "dataris.execution_owner.classify_process_owner", lambda owner: "terminated"
    )
    operation.update(
        status="failed",
        owner_host="local-host",
        owner_boot_id="boot-id",
        owner_pid=98765,
        owner_started_at=1.0,
    )
    execution["status"] = "failed"
    cleanup = reconcile_bronze_outputs(
        FakeRegistry(), connection, storage_id=storage_id, dry_run=False
    )
    assert len(cleanup["outputs"]) == 2
    assert all(item["decision"] == "removed" for item in cleanup["outputs"])
    assert not output.exists() and not (stage_root / str(execution_id)).exists()
    repeated = reconcile_bronze_outputs(
        FakeRegistry(), connection, storage_id=storage_id, dry_run=False
    )
    assert repeated["outputs"] == []
