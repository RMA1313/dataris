from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import bagit
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from dataris.asset_registry import AssetRegistry
from dataris.packaging import PackageError, build_package, validate_package
from dataris.registry import Registry, delivery_publications

pytestmark = pytest.mark.postgres
PACKAGE_DATASET_ID = UUID("01890f3e-7b2c-7abc-8def-012345678910")


def _postgres_engine(tmp_path: Path):
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    base_engine = create_engine(dsn)
    schema = f"packaging_{uuid4().hex}"
    with base_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(dsn)
    config = tmp_path / "database.yml"
    config.write_text(
        "database:\n"
        f"  host: {url.host}\n  port: {url.port or 5432}\n"
        f"  database: {url.database}\n  username: {url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(config)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if url.password:
        environment["DATARIS_TEST_PASSWORD"] = url.password
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "src/dataris/migrations/alembic.ini",
            "upgrade",
            "head",
        ],
        env=environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return base_engine.execution_options(schema_translate_map={None: schema}), base_engine


@pytest.fixture
def package_assets(tmp_path: Path):
    engine, base_engine = _postgres_engine(tmp_path)
    registry = AssetRegistry()
    storage_id = UUID("01890f3e-7b2c-7abc-8def-012345678901")
    source_root = tmp_path / "source-root"
    source_root.mkdir()
    bodies = {"first.csv": b"id,value\r\n001,exact\r\n", "second.bin": b"\x00original\xff"}
    asset_ids = []
    now = datetime.now(UTC).isoformat()
    with engine.begin() as connection:
        Registry().register(
            connection,
            "dataset",
            {"contract_version": "1.0", "id": str(PACKAGE_DATASET_ID), "kind": "dataset"},
        )
        registry.register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(storage_id),
                "type": "local_filesystem",
                "role": "preserved_data",
                "root": {"uri": str(source_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        for filename, body in bodies.items():
            identity_index = len(asset_ids)
            asset_id = UUID(f"01890f3e-7b2c-7abc-8def-01234567890{identity_index + 2}")
            location_id = UUID(f"01890f3e-7b2c-7abc-8def-01234567890{identity_index + 4}")
            asset_ids.append(asset_id)
            local_path = filename
            (source_root / filename).write_bytes(body)
            digest = hashlib.sha256(body).hexdigest()
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "dataset_ref": str(PACKAGE_DATASET_ID),
                    "role": "original",
                    "original_filename": filename,
                    "media_type": "text/csv"
                    if filename.endswith(".csv")
                    else "application/octet-stream",
                    "byte_size": len(body),
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": digest,
                        "observed_byte_size": len(body),
                        "verified_at": now,
                        "verification_evidence_ref": f"test://{asset_id}/verification",
                    },
                    "provenance_refs": [
                        f"acquisition://01890f3e-7b2c-7abc-8def-01234567890{identity_index + 6}"
                    ],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(asset_id),
                    "storage_ref": str(storage_id),
                    "relative_path": local_path,
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "verified_at": now,
                        "evidence_ref": f"test://{location_id}/verification",
                        "observed_sha256": digest,
                        "observed_byte_size": len(body),
                    },
                },
            )
    yield engine, base_engine, registry, tuple(asset_ids), bodies, source_root
    schema_name = engine.get_execution_options()["schema_translate_map"][None]
    with base_engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
    base_engine.dispose()


def _build(package_assets, destination: Path, **kwargs):
    engine, _, registry, asset_ids, _, _ = package_assets
    return build_package(
        registry,
        engine.connect,
        asset_ids=asset_ids,
        destination_root=destination,
        **kwargs,
    )


def test_builds_stable_datapackage_bagit_and_preserves_source_bytes(package_assets, tmp_path):
    _, _, _, asset_ids, bodies, source_root = package_assets
    result = _build(
        package_assets,
        tmp_path / "packages",
        package_metadata={"name": "synthetic-package"},
    )
    assert result.path.name == result.fingerprint == result.package_id
    assert validate_package(result.path, expected_fingerprint=result.fingerprint) == {
        "valid": True,
        "fingerprint": result.fingerprint,
        "resources": 2,
    }
    descriptor = json.loads((result.path / "datapackage.json").read_text(encoding="utf-8"))
    assert descriptor["$schema"] == "https://datapackage.org/profiles/2.0/datapackage.json"
    assert descriptor["name"] == "synthetic-package"
    assert [resource["dataris:asset_id"] for resource in descriptor["resources"]] == [
        str(identity) for identity in sorted(asset_ids, key=str)
    ]
    for resource in descriptor["resources"]:
        payload = result.path / resource["path"]
        expected = bodies[Path(resource["path"]).name]
        assert payload.read_bytes() == expected
        assert resource["dataris:byte_size"] == len(expected)
        assert resource["dataris:sha256"] == hashlib.sha256(expected).hexdigest()
    bag = bagit.Bag(str(result.path))
    assert bag.validate(processes=1) is True
    independent_bagit = subprocess.run(
        [sys.executable, "-m", "bagit", "--validate", str(result.path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert independent_bagit.returncode == 0, independent_bagit.stdout + independent_bagit.stderr
    assert "data/datapackage.json" not in bag.entries  # descriptor is a tag, not payload
    assert (result.path / "manifest-sha256.txt").is_file()
    assert (result.path / "tagmanifest-sha256.txt").is_file()
    assert (result.path / "datapackage.json").relative_to(result.path).as_posix() in bag.entries
    assert all((source_root / name).read_bytes() == body for name, body in bodies.items())

    repeated = build_package(
        package_assets[2],
        package_assets[0].connect,
        asset_ids=tuple(reversed(asset_ids)),
        destination_root=tmp_path / "packages",
        package_metadata={"name": "synthetic-package"},
    )
    assert repeated.reused is True
    assert repeated.fingerprint == result.fingerprint


def test_raw_package_preserves_values_that_fail_inferred_resource_schema(package_assets, tmp_path):
    engine, _, registry, _, _, source_root = package_assets
    asset_id = uuid4()
    location_id = uuid4()
    original = (
        b"Year,Jan,Dec\r\n"
        + b"".join(f"{year},1.08,1.20\r\n".encode() for year in range(2000, 2020))
        + b"2026,1.08,***\r\n"
    )
    source_path = source_root / "monthly.csv"
    source_path.write_bytes(original)
    digest = hashlib.sha256(original).hexdigest()
    now = datetime.now(UTC).isoformat()
    with engine.begin() as connection:
        registry.register_asset(
            connection,
            {
                "contract_version": "1.0",
                "asset_id": str(asset_id),
                "dataset_ref": str(PACKAGE_DATASET_ID),
                "role": "original",
                "original_filename": source_path.name,
                "media_type": "text/csv",
                "byte_size": len(original),
                "integrity": {
                    "status": "verified",
                    "verification_scope": "full_content",
                    "observed_sha256": digest,
                    "observed_byte_size": len(original),
                    "verified_at": now,
                    "verification_evidence_ref": f"test://{asset_id}/verification",
                },
                "provenance_refs": [f"acquisition://{asset_id}"],
                "relationships": [],
                "state": "finalized",
            },
        )
        registry.register_location(
            connection,
            {
                "contract_version": "1.0",
                "location_id": str(location_id),
                "asset_ref": str(asset_id),
                "storage_ref": "01890f3e-7b2c-7abc-8def-012345678901",
                "relative_path": source_path.name,
                "availability": "available",
                "integrity_status": "verified",
                "verification": {
                    "verified_at": now,
                    "evidence_ref": f"test://{location_id}/verification",
                    "observed_sha256": digest,
                    "observed_byte_size": len(original),
                },
            },
        )

    result = build_package(
        registry,
        engine.connect,
        asset_ids=[asset_id],
        destination_root=tmp_path / "raw-packages",
    )

    descriptor = json.loads((result.path / "datapackage.json").read_text(encoding="utf-8"))
    payload = result.path / descriptor["resources"][0]["path"]
    assert payload.read_bytes() == original
    assert source_path.read_bytes() == original
    assert validate_package(result.path, expected_fingerprint=result.fingerprint)["valid"] is True
    from frictionless import Package

    assert Package(str(result.path / "datapackage.json")).validate().valid is False


def test_rejects_missing_source_asset(package_assets, tmp_path):
    engine, _, registry, asset_ids, _, source_root = package_assets
    with pytest.raises(PackageError, match="source integrity"):
        (source_root / "first.csv").unlink()
        build_package(
            registry, engine.connect, asset_ids=[asset_ids[0]], destination_root=tmp_path / "out"
        )


def test_managed_package_worker_persists_result_and_fences_duplicate(package_assets, tmp_path):
    from dataris.product_worker import execute_managed_package
    from dataris.registry import (
        application_operations,
        data_product_versions,
        data_products,
        layer_acceptance_decisions,
        packages,
        project_storage_policies,
        project_storage_reservations,
    )

    engine, _, _, asset_ids, _, _ = package_assets
    project_id, product_id, version_id = uuid4(), uuid4(), uuid4()
    storage_id, operation_id = uuid4(), uuid4()
    package_root = tmp_path / "managed-packages"
    with engine.begin() as connection:
        Registry().register_project(
            connection,
            {
                "contract_version": "1.0",
                "id": str(project_id),
                "kind": "project",
                "name": "Managed packaging",
                "processing_target": "Gold",
                "enabled": True,
            },
        )
        connection.execute(
            data_products.insert().values(
                id=product_id, project_id=project_id, name="p", metadata={}
            )
        )
        AssetRegistry().register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(storage_id),
                "type": "local_filesystem",
                "role": "archive",
                "root": {"uri": str(package_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        connection.execute(
            project_storage_policies.insert().values(
                project_id=project_id, storage_id=storage_id, purpose="packages"
            )
        )
        acceptance_id = uuid4()
        connection.execute(
            layer_acceptance_decisions.insert().values(
                id=acceptance_id,
                asset_id=asset_ids[0],
                fingerprint="a" * 64,
                decision={"decision": "accepted"},
            )
        )
        document = {"purpose": "managed-test", "acceptance_id": str(acceptance_id)}
        connection.execute(
            data_product_versions.insert().values(
                id=version_id,
                product_ref=product_id,
                project_id=project_id,
                version="v1",
                asset_id=asset_ids[0],
                acceptance_id=acceptance_id,
                document=document,
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=uuid4(),
                kind="package",
                product_version_id=version_id,
                output_storage_id=storage_id,
                request_configuration={
                    "version_id": str(version_id),
                    "version": "v1",
                    "asset_id": str(asset_ids[0]),
                    "product_ref": str(product_id),
                    "acceptance_id": str(acceptance_id),
                    "location": str(package_root),
                    "document": document,
                },
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="queued",
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=uuid4(),
                project_id=project_id,
                operation_id=str(operation_id),
                purpose="packages",
                reserved_bytes=100000,
                state="active",
            )
        )
    result = execute_managed_package(engine.connect, operation_id=operation_id, attempt=1)
    assert result["integrity_verified"] is True
    with engine.begin() as connection:
        row = (
            connection.execute(
                select(application_operations).where(application_operations.c.id == operation_id)
            )
            .mappings()
            .one()
        )
        assert row["status"] == "succeeded"
        assert row["request_configuration"]["result"]["package_id"] == result["package_id"]
        assert connection.execute(
            select(packages.c.id).where(packages.c.id == UUID(result["package_id"]))
        ).scalar_one()
        reservation = (
            connection.execute(
                select(project_storage_reservations).where(
                    project_storage_reservations.c.operation_id == str(operation_id)
                )
            )
            .mappings()
            .one()
        )
        assert reservation["state"] == "released" and reservation["actual_bytes"] is None
    with pytest.raises(RuntimeError, match="identity or ownership"):
        execute_managed_package(engine.connect, operation_id=operation_id, attempt=1)

    failed_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            application_operations.insert().values(
                id=failed_id,
                project_id=project_id,
                submitted_by=uuid4(),
                kind="package",
                product_version_id=version_id,
                output_storage_id=storage_id,
                request_configuration={
                    "version_id": str(version_id),
                    "version": "v1",
                    "asset_id": str(asset_ids[0]),
                    "product_ref": str(product_id),
                    "acceptance_id": str(acceptance_id),
                    "location": str(package_root / "missing-parent"),
                    "document": document,
                },
                airflow_run_id=f"dataris_{failed_id.hex}_attempt_1",
                status="queued",
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=uuid4(),
                project_id=project_id,
                operation_id=str(failed_id),
                purpose="packages",
                reserved_bytes=100000,
                state="active",
            )
        )
    with pytest.raises((OSError, RuntimeError), match="source integrity|Package"):
        execute_managed_package(engine.connect, operation_id=failed_id, attempt=1)
    with engine.begin() as connection:
        failed_status = connection.execute(
            select(application_operations.c.status).where(application_operations.c.id == failed_id)
        ).scalar_one()
        failed_reservation = connection.execute(
            select(project_storage_reservations.c.state).where(
                project_storage_reservations.c.operation_id == str(failed_id)
            )
        ).scalar_one()
    assert failed_status == "failed" and failed_reservation == "released"


def test_managed_publication_worker_completes_and_fences_attempts(package_assets, tmp_path):
    from dataris.product_worker import execute_managed_package, execute_managed_publication
    from dataris.registry import (
        application_operations,
        data_product_versions,
        data_products,
        delivery_attempts,
        delivery_destinations,
        delivery_publications,
        layer_acceptance_decisions,
        packages,
        project_datasets,
    )

    engine, _, _, asset_ids, _, _ = package_assets
    project_id, product_id, version_id = uuid4(), uuid4(), uuid4()
    storage_id, package_operation_id, operation_id = uuid4(), uuid4(), uuid4()
    package_root = tmp_path / "managed-packages"
    destination_root = tmp_path / "authorized-local-destination"
    destination_id, acceptance_id = uuid4(), uuid4()
    source_digest = hashlib.sha256(b"id,value\r\n001,exact\r\n").hexdigest()
    with engine.begin() as connection:
        Registry().register_project(
            connection,
            {
                "contract_version": "1.0",
                "id": str(project_id),
                "kind": "project",
                "name": "Managed publication",
                "processing_target": "Gold",
                "enabled": True,
            },
        )
        connection.execute(
            project_datasets.insert().values(project_id=project_id, dataset_id=PACKAGE_DATASET_ID)
        )
        connection.execute(
            data_products.insert().values(
                id=product_id, project_id=project_id, name="p", metadata={}
            )
        )
        AssetRegistry().register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(storage_id),
                "type": "local_filesystem",
                "role": "archive",
                "root": {"uri": str(package_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        connection.execute(
            __import__("dataris.registry", fromlist=["project_storage_policies"])
            .project_storage_policies.insert()
            .values(project_id=project_id, storage_id=storage_id, purpose="packages")
        )
        connection.execute(
            layer_acceptance_decisions.insert().values(
                id=acceptance_id,
                asset_id=asset_ids[0],
                fingerprint="b" * 64,
                decision={
                    "decision": "accepted",
                    "subject": {"version": f"sha256:{source_digest}"},
                },
            )
        )
        document = {"purpose": "managed-publication", "acceptance_id": str(acceptance_id)}
        connection.execute(
            data_product_versions.insert().values(
                id=version_id,
                product_ref=product_id,
                project_id=project_id,
                version="v1",
                asset_id=asset_ids[0],
                acceptance_id=acceptance_id,
                document=document,
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=package_operation_id,
                project_id=project_id,
                submitted_by=uuid4(),
                kind="package",
                product_version_id=version_id,
                output_storage_id=storage_id,
                request_configuration={
                    "version_id": str(version_id),
                    "version": "v1",
                    "asset_id": str(asset_ids[0]),
                    "product_ref": str(product_id),
                    "acceptance_id": str(acceptance_id),
                    "location": str(package_root),
                    "document": document,
                },
                airflow_run_id=f"dataris_{package_operation_id.hex}_attempt_1",
                status="queued",
            )
        )
    package_result = execute_managed_package(
        engine.connect, operation_id=package_operation_id, attempt=1
    )
    package_id = UUID(package_result["package_id"])
    with engine.begin() as connection:
        package = (
            connection.execute(select(packages).where(packages.c.id == package_id)).mappings().one()
        )
        connection.execute(
            layer_acceptance_decisions.update()
            .where(layer_acceptance_decisions.c.id == acceptance_id)
            .values(
                decision={"decision": "accepted", "subject": {"version": f"sha256:{source_digest}"}}
            )
        )
        policy = {
            "redistribution_decision": "permitted",
            "project_ref": str(project_id),
            "destination_ref": str(destination_id),
            "scope": {
                "datasets": [str(PACKAGE_DATASET_ID)],
                "layers": ["Gold"],
                "versions": ["v1"],
            },
        }
        connection.execute(
            delivery_destinations.insert().values(
                id=destination_id,
                project_id=project_id,
                name="owned-local",
                destination_type="local_archive",
                configuration={"uri": destination_root.as_uri()},
                uri=destination_root.as_uri(),
                redistribution_policy=policy,
            )
        )
        subject = {
            "kind": "data_product",
            "id": str(product_id),
            "version": "v1",
            "layer": "Gold",
            "acceptance_ref": str(acceptance_id),
        }
        policy["policy_ref"] = str(uuid4())
        policy["authorization_ref"] = "urn:test:authorization"
        policy["redistribution_evidence_ref"] = "urn:test:redistribution"
        policy["acceptance_ref"] = str(acceptance_id)
        policy["scope"]["versions"] = [subject["version"]]
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=uuid4(),
                kind="publication",
                delivery_destination_id=destination_id,
                request_configuration={
                    "package_id": str(package_id),
                    "subject": subject,
                    "authorization": {**policy, "scope": policy["scope"]},
                },
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="queued",
            )
        )
    result = execute_managed_publication(engine.connect, operation_id=operation_id, attempt=1)
    assert result["integrity_verified"] is True
    published = destination_root / str(project_id) / str(destination_id) / result["publication_id"]
    assert (published / "COMPLETE.json").is_file()
    for source in (Path(package["location"]) / "manifest-sha256.txt",):
        assert (
            hashlib.sha256(source.read_bytes()).digest()
            == hashlib.sha256((published / "package" / source.name).read_bytes()).digest()
        )
    with engine.connect() as connection:
        assert (
            connection.execute(
                select(application_operations.c.status).where(
                    application_operations.c.id == operation_id
                )
            ).scalar_one()
            == "succeeded"
        )
        assert (
            connection.execute(
                select(delivery_publications.c.status).where(
                    delivery_publications.c.id == UUID(result["publication_id"])
                )
            ).scalar_one()
            == "complete"
        )
        assert (
            connection.execute(
                select(delivery_attempts.c.outcome).where(
                    delivery_attempts.c.publication_id == UUID(result["publication_id"])
                )
            ).scalar_one()
            == "succeeded"
        )
    with pytest.raises(RuntimeError, match="identity or ownership"):
        execute_managed_publication(engine.connect, operation_id=operation_id, attempt=1)
    stale_id = uuid4()
    with engine.begin() as connection:
        connection.execute(
            application_operations.insert().values(
                id=stale_id,
                project_id=project_id,
                submitted_by=uuid4(),
                kind="publication",
                delivery_destination_id=destination_id,
                request_configuration={
                    "package_id": str(package_id),
                    "subject": subject,
                    "authorization": {**policy, "scope": policy["scope"]},
                },
                airflow_run_id=f"dataris_{stale_id.hex}_attempt_1",
                status="queued",
                attempt=1,
            )
        )
    with pytest.raises(RuntimeError, match="identity or ownership"):
        execute_managed_publication(engine.connect, operation_id=stale_id, attempt=2)


def test_delivery_destination_persists_unknown_policy_as_denied(package_assets):
    engine, _, _, _, _, _ = package_assets
    project_id = uuid4()
    destination_id = uuid4()
    registry = Registry()
    project = {
        "contract_version": "1.0",
        "id": str(project_id),
        "kind": "project",
        "name": "Synthetic delivery project",
        "processing_target": "Bronze",
        "enabled": True,
        "delivery_destinations": [
            {
                "id": str(destination_id),
                "type": "local_archive",
                "uri": "file:///tmp/dataris-test-delivery",
            }
        ],
    }
    with engine.begin() as connection:
        registry.register_project(connection, project)
        destination = registry.register_delivery_destination(
            connection,
            {
                "id": str(destination_id),
                "project_id": str(project_id),
                "name": "local-test",
                "type": "local_archive",
                "uri": "file:///tmp/dataris-test-delivery",
                "redistribution_policy": {
                    "contract_version": "1.0",
                    "kind": "delivery_policy",
                    "policy_id": str(uuid4()),
                    "project_ref": str(project_id),
                    "destination_ref": str(destination_id),
                    "authorization_ref": "urn:test:authorization",
                    "scope": {
                        "datasets": [str(uuid4())],
                        "layers": ["Bronze"],
                        "resources": [],
                    },
                    "acceptance_policy_ref": "urn:test:acceptance",
                    "redistribution_evidence_ref": "urn:test:unverified-rights",
                    "redistribution_decision": "unknown",
                    "refresh": "manual",
                    "integrity": "full_sha256",
                    "retention": {
                        "policy_ref": "urn:test:retention",
                        "replacement": "immutable_versions",
                    },
                    "conflict_policy": "verify_existing",
                },
            },
        )
    assert destination["redistribution_policy"]["redistribution_evidence_ref"] == (
        "urn:test:unverified-rights"
    )
    assert destination["redistribution_policy"]["redistribution_decision"] == "unknown"


def test_delivery_attempt_recovery_preserves_publication_identity(package_assets, tmp_path):
    engine, _, registry, asset_ids, _, _ = package_assets
    project_id, dataset_id, destination_id = uuid4(), uuid4(), uuid4()
    acceptance_id = uuid4()
    subject = {
        "kind": "dataset",
        "id": str(dataset_id),
        "version": "synthetic-v1",
        "layer": "Bronze",
        "acceptance_ref": str(acceptance_id),
    }
    project = {
        "contract_version": "1.0",
        "id": str(project_id),
        "kind": "project",
        "name": "Synthetic delivery project",
        "processing_target": "Bronze",
        "enabled": True,
        "delivery_destinations": [
            {
                "id": str(destination_id),
                "type": "local_archive",
                "uri": (tmp_path / "archive").as_uri(),
            }
        ],
    }
    result = build_package(
        registry,
        engine.connect,
        asset_ids=asset_ids,
        destination_root=tmp_path / "packages",
        package_metadata={"dataris:project_ref": str(project_id), "dataris:subject": subject},
    )
    manifest_hash = hashlib.sha256((result.path / "manifest-sha256.txt").read_bytes()).hexdigest()
    package_id = uuid5(NAMESPACE_URL, f"dataris:package:{result.fingerprint}")
    typed_registry = Registry()
    with engine.begin() as connection:
        typed_registry.register_project(connection, project)
        typed_registry.register_package(
            connection,
            identity=package_id,
            project_id=project_id,
            subject=subject,
            asset_ids=asset_ids,
            location=str(result.path),
            fingerprint=result.fingerprint,
            manifest_sha256=manifest_hash,
            validation=validate_package(result.path),
        )
        publication_id, failed_attempt = typed_registry.start_delivery(
            connection,
            package_id=package_id,
            project_id=project_id,
            destination_id=destination_id,
            subject=subject,
            destination=(tmp_path / "archive").as_uri(),
            destination_configuration={},
        )
        typed_registry.finish_delivery(
            connection,
            publication_id=publication_id,
            attempt_id=failed_attempt,
            outcome="failed",
            evidence={},
            failure="TransferError",
        )
        recovered_publication, retry_attempt = typed_registry.start_delivery(
            connection,
            package_id=package_id,
            project_id=project_id,
            destination_id=destination_id,
            subject=subject,
            destination=(tmp_path / "archive").as_uri(),
            destination_configuration={},
        )
        assert recovered_publication == publication_id
        assert retry_attempt != failed_attempt
        typed_registry.finish_delivery(
            connection,
            publication_id=publication_id,
            attempt_id=retry_attempt,
            outcome="no_change",
            evidence={"integrity_verified": True},
        )
        stored = typed_registry.get_delivery(connection, publication_id)
    assert stored["publication"]["status"] == "complete"
    assert [attempt["outcome"] for attempt in stored["attempts"]] == ["failed", "no_change"]
    assert stored["publication"]["acknowledgment"] == "not_requested"


def test_operational_cli_delivery_pilot_with_native_rclone(package_assets, tmp_path):
    rclone = os.environ.get("DATARIS_RCLONE")
    if not rclone:
        pytest.skip("DATARIS_RCLONE must name the approved rclone binary")
    engine, base_engine, asset_registry, asset_ids, bodies, _ = package_assets
    schema = engine.get_execution_options()["schema_translate_map"][None]
    database_url = base_engine.url
    assert database_url.password is not None
    database_config = tmp_path / "database.yml"
    database_config.write_text(
        "database:\n"
        f"  host: {database_url.host}\n"
        f"  port: {database_url.port or 5432}\n"
        f"  database: {database_url.database}\n"
        f"  username: {database_url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_TEST_PASSWORD"] = database_url.password
    environment["DATARIS_RCLONE"] = rclone
    environment["PGOPTIONS"] = f"-c search_path={schema}"

    def cli(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "dataris.cli", *arguments],
            cwd=Path.cwd(),
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    project_id, destination_id, denied_destination_id = (uuid4() for _ in range(3))
    dataset_id = PACKAGE_DATASET_ID
    acceptance_id = uuid4()
    subject = {
        "kind": "dataset",
        "id": str(dataset_id),
        "version": "synthetic-v1",
        "layer": "Bronze",
        "acceptance_ref": str(acceptance_id),
    }
    archive = tmp_path / "owned archive"
    denied_archive = tmp_path / "denied archive"
    destinations = [
        {"id": str(destination_id), "type": "local_archive", "uri": archive.as_uri()},
        {
            "id": str(denied_destination_id),
            "type": "local_archive",
            "uri": denied_archive.as_uri(),
        },
    ]
    registry = Registry()
    with engine.begin() as connection:
        registry.register(
            connection,
            "dataset",
            {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
        )
        registry.register_project(
            connection,
            {
                "contract_version": "1.0",
                "id": str(project_id),
                "kind": "project",
                "name": "Synthetic operational delivery pilot",
                "datasets": [{"id": str(dataset_id)}],
                "processing_target": "Bronze",
                "enabled": True,
                "delivery_destinations": destinations,
            },
        )
    for destination, decision in zip(destinations, ("permitted", "unknown"), strict=True):
        policy = {
            "contract_version": "1.0",
            "kind": "delivery_policy",
            "policy_id": str(uuid4()),
            "project_ref": str(project_id),
            "destination_ref": destination["id"],
            "authorization_ref": "urn:synthetic:authorization",
            "scope": {
                "datasets": [str(dataset_id)],
                "versions": [subject["version"]],
                "layers": [subject["layer"]],
                "resources": [str(item) for item in asset_ids],
            },
            "acceptance_policy_ref": "urn:synthetic:acceptance-policy",
            "redistribution_evidence_ref": "urn:synthetic:redistribution-evidence",
            "redistribution_decision": decision,
            "refresh": "manual",
            "integrity": "full_sha256",
            "retention": {
                "policy_ref": "urn:synthetic:retention",
                "replacement": "immutable_versions",
            },
            "conflict_policy": "verify_existing",
        }
        with engine.begin() as connection:
            registry.register_delivery_destination(
                connection,
                {
                    **destination,
                    "project_id": str(project_id),
                    "name": f"owned-{decision}",
                    "redistribution_policy": policy,
                },
            )

    package = build_package(
        asset_registry,
        engine.connect,
        asset_ids=asset_ids,
        destination_root=tmp_path / "packages",
        package_metadata={"dataris:project_ref": str(project_id), "dataris:subject": subject},
    )
    manifest_hash = hashlib.sha256((package.path / "manifest-sha256.txt").read_bytes()).hexdigest()
    package_id = uuid5(NAMESPACE_URL, f"dataris:package:{package.fingerprint}")
    with engine.begin() as connection:
        registry.register_package(
            connection,
            identity=package_id,
            project_id=project_id,
            subject=subject,
            asset_ids=asset_ids,
            location=str(package.path),
            fingerprint=package.fingerprint,
            manifest_sha256=manifest_hash,
            validation=validate_package(package.path),
        )

    subject_path = tmp_path / "subject.json"
    subject_path.write_text(json.dumps(subject), encoding="utf-8")
    prefix = ("delivery", "--database-config", str(database_config))
    denied = cli(
        *prefix,
        "publish",
        str(package_id),
        str(denied_destination_id),
        "--subject",
        str(subject_path),
    )
    assert denied.returncode == 1
    assert not denied_archive.exists()
    failed_rclone = environment["DATARIS_RCLONE"]
    environment["DATARIS_RCLONE"] = str(tmp_path / "missing-rclone.exe")
    failed = cli(
        *prefix, "publish", str(package_id), str(destination_id), "--subject", str(subject_path)
    )
    assert failed.returncode == 1
    environment["DATARIS_RCLONE"] = failed_rclone
    delivered = cli(
        *prefix, "publish", str(package_id), str(destination_id), "--subject", str(subject_path)
    )
    assert delivered.returncode == 0, delivered.stderr
    reused = cli(
        *prefix, "publish", str(package_id), str(destination_id), "--subject", str(subject_path)
    )
    assert reused.returncode == 0, reused.stderr

    result = json.loads(delivered.stdout)
    reused_result = json.loads(reused.stdout)
    publication_id = UUID(result["publication_id"])
    with engine.connect() as connection:
        retrieved = registry.get_delivery(connection, publication_id)
        denied_rows = (
            connection.execute(
                select(delivery_publications.c.id).where(
                    delivery_publications.c.destination_id == denied_destination_id
                )
            )
            .scalars()
            .all()
        )
        denied_record = registry.get_delivery(connection, denied_rows[0])
    assert result["integrity_verified"] is True
    assert reused_result["outcome"] == "no_change"
    assert retrieved["publication"]["status"] == "complete"
    assert [attempt["outcome"] for attempt in retrieved["attempts"]] == [
        "failed",
        "succeeded",
        "no_change",
    ]
    assert [attempt["outcome"] for attempt in denied_record["attempts"]] == ["blocked"]
    assert retrieved["publication"]["acknowledgment"] == "not_requested"
    assert len(denied_rows) == 1

    descriptor = json.loads((package.path / "datapackage.json").read_text(encoding="utf-8"))
    pilot = {
        "project_id": str(project_id),
        "dataset_id": str(dataset_id),
        "asset_ids": [str(item) for item in asset_ids],
        "package_id": str(package_id),
        "package_fingerprint": package.fingerprint,
        "publication_id": str(publication_id),
        "denied_publication_id": str(denied_rows[0]),
        "denied_attempt_ids": [str(item["id"]) for item in denied_record["attempts"]],
        "attempt_ids": [str(item["id"]) for item in retrieved["attempts"]],
        "artifact_sizes": {name: len(body) for name, body in bodies.items()},
        "artifact_sha256": {
            name: hashlib.sha256(body).hexdigest() for name, body in bodies.items()
        },
        "manifest_sha256": manifest_hash,
        "rclone_version": result["rclone_version"],
        "status": retrieved["publication"]["status"],
        "retrieval_attempts": [item["outcome"] for item in retrieved["attempts"]],
        "repeated_outcome": reused_result["outcome"],
        "resource_count": len(descriptor["resources"]),
        "records_and_files_remain": False,
    }
    print("M06_PILOT=" + json.dumps(pilot, sort_keys=True))


def test_rejects_corrupted_source_bytes(package_assets, tmp_path):
    engine, _, registry, asset_ids, _, source_root = package_assets
    source = source_root / "first.csv"
    source.write_bytes(b"changed source bytes")
    with pytest.raises(PackageError, match="does not match registry evidence"):
        build_package(
            registry, engine.connect, asset_ids=[asset_ids[0]], destination_root=tmp_path / "out"
        )


def test_independent_validator_detects_corrupted_package_payload(package_assets, tmp_path):
    result = _build(package_assets, tmp_path / "out")
    descriptor = json.loads((result.path / "datapackage.json").read_text(encoding="utf-8"))
    payload = result.path / descriptor["resources"][0]["path"]
    payload.write_bytes(payload.read_bytes() + b"changed")
    with pytest.raises(PackageError, match="BagIt validation failed"):
        validate_package(result.path)


def test_package_fingerprint_detects_rewritten_descriptor(package_assets, tmp_path):
    result = _build(package_assets, tmp_path / "out")
    descriptor = result.path / "datapackage.json"
    document = json.loads(descriptor.read_text(encoding="utf-8"))
    document["name"] = "changed metadata"
    descriptor.write_text(json.dumps(document), encoding="utf-8")
    bagit.Bag(str(result.path)).save(processes=1, manifests=True)
    with pytest.raises(PackageError, match="stable package identity"):
        validate_package(result.path)


def test_rejects_unsafe_duplicate_paths_and_destination_conflicts(package_assets, tmp_path):
    engine, _, registry, asset_ids, _, _ = package_assets
    with pytest.raises(PackageError, match="safe portable"):
        build_package(
            registry,
            engine.connect,
            asset_ids=[asset_ids[0]],
            destination_root=tmp_path / "out",
            payload_paths={asset_ids[0]: "data/../escape"},
        )
    duplicate_paths = dict.fromkeys(asset_ids, "data/shared.bin")
    with pytest.raises(PackageError, match="duplicate payload"):
        build_package(
            registry,
            engine.connect,
            asset_ids=asset_ids,
            destination_root=tmp_path / "out",
            payload_paths=duplicate_paths,
        )
    result = _build(package_assets, tmp_path / "out")
    descriptor = result.path / "datapackage.json"
    document = json.loads(descriptor.read_text(encoding="utf-8"))
    document["dataris:package_fingerprint"] = "0" * 64
    descriptor.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PackageError):
        _build(package_assets, tmp_path / "out")


def test_interrupted_build_removes_only_its_owned_staging(package_assets, tmp_path, monkeypatch):
    import dataris.packaging as packaging

    engine, _, registry, asset_ids, _, _ = package_assets
    destination = tmp_path / "packages"
    destination.mkdir()

    def interrupt(*_args, **_kwargs):
        raise OSError("synthetic interrupted copy")

    monkeypatch.setattr(packaging, "_copy_verified", interrupt)
    with pytest.raises(PackageError, match="construction failed"):
        build_package(registry, engine.connect, asset_ids=asset_ids, destination_root=destination)
    assert list(destination.iterdir()) == []
