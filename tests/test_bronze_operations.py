from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select, text, update

from dataris import bronze_operations
from dataris.asset_registry import AssetRegistry
from dataris.bronze_operations import (
    execute_registered_asset,
    retrieve_processing_execution,
    settle_bronze_operation,
)
from dataris.local_storage import StorageAccessError
from dataris.registry import (
    application_operation_checkpoints,
    application_operations,
    asset_locations,
    processing_executions,
    project_storage_reservations,
)
from dataris.validation import InstanceValidationError, SchemaRegistry


def test_bronze_configuration_contract_is_packaged_and_validated() -> None:
    registry = SchemaRegistry()
    contract = "https://dataris.invalid/schemas/bronze-processing.schema.json"
    assert contract in registry.identifiers
    registry.validate(
        contract, {"contract_version": "1.0", "kind": "bronze_processing", "rules": []}
    )
    registry.validate(
        contract,
        {
            "contract_version": "1.0",
            "kind": "bronze_processing",
            "rules": [],
            "discovery": {"header": True},
        },
    )
    with pytest.raises(InstanceValidationError):
        registry.validate(
            contract, {"contract_version": "0", "kind": "bronze_processing", "rules": []}
        )


def test_bronze_cli_usage_exposes_execution_and_retrieval() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "dataris.cli", "bronze", "--help"],
        capture_output=True,
        check=False,
        text=True,
    )
    run_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "dataris.cli",
            "bronze",
            "--database-config",
            "unused.yml",
            "run",
            "--help",
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0
    assert "run" in result.stdout and "result" in result.stdout
    assert run_result.returncode == 0
    assert "--checkpoint-execution-id" in run_result.stdout


pytestmark = pytest.mark.postgres


def test_registered_asset_bronze_execution_persists_retrievable_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    engine = create_engine(dsn)
    schema = f"bronze_test_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    database_config = tmp_path / "database.yml"
    database_config.write_text(
        "database:\n"
        f"  host: {engine.url.host}\n"
        f"  port: {engine.url.port or 5432}\n"
        f"  database: {engine.url.database}\n"
        f"  username: {engine.url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n"
        "  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(database_config)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if engine.url.password is not None:
        environment["DATARIS_TEST_PASSWORD"] = engine.url.password
    migration = subprocess.run(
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
        check=False,
    )
    assert migration.returncode == 0, migration.stdout + migration.stderr
    db = engine.execution_options(schema_translate_map={None: schema})
    try:
        dataset_id, asset_id, input_root_id, evidence_root_id = (uuid4() for _ in range(4))
        project_id, actor_id, operation_id, reservation_id = (uuid4() for _ in range(4))
        input_dir, evidence_dir = tmp_path / "input", tmp_path / "evidence"
        input_dir.mkdir()
        evidence_dir.mkdir()
        source = input_dir / "observations.csv"
        source.write_text(
            '"Region","BE0101N1 2024 1"\n"0114",25395\n"0115",17778\n',
            encoding="utf-8",
        )
        original_bytes = source.read_bytes()
        expected_hash = hashlib.sha256(original_bytes).hexdigest()
        registry = AssetRegistry()
        from dataris.local_storage import register_existing_file
        from dataris.registry import Registry

        with db.begin() as connection:
            Registry().register(
                connection,
                "dataset",
                {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
            )
            registry.register_storage_root(
                connection, _root(input_root_id, input_dir, "preserved_data", "denied")
            )
            registry.register_storage_root(
                connection, _root(evidence_root_id, evidence_dir, "derived_outputs", "allowed")
            )
        register_existing_file(
            registry,
            db.connect,
            asset_id=asset_id,
            dataset_id=dataset_id,
            storage_id=input_root_id,
            source_path=source,
            relative_path="observations.csv",
            provenance_ref="source-record://synthetic-public-pilot",
        )
        configuration = {
            "contract_version": "1.0",
            "kind": "bronze_processing",
            "policy_ref": "dataris:bronze-test",
            "policy_version": "1",
            "rules": [{"rule_ref": "region-required", "kind": "required", "target": "Region"}],
            "discovery": {"header": True},
            "limits": {"max_scan_rows": 100, "max_scan_bytes": 10000},
        }
        result = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
        )
        assert result["asset_id"] == asset_id
        assert result["integrity"] == {"outcome": "pass", "sha256": expected_hash}
        assert result["evidence_artifacts"][0]["integrity_status"] == "verified"
        assert result["status"] == "succeeded"
        assert result["measurement_scope"][0]["population"] == "full"
        assert result["result"]["discovery"]["structures"][0]["header"] is True
        assert result["result"]["quality_assessments"][0]["result"] == "pass"
        assert result["result"]["quality_assessments"][0]["scope"]["evaluated_count"] == 2
        retrieved = retrieve_processing_execution(registry, db.connect, result["execution_id"])
        assert retrieved["status"] == result["status"]
        assert retrieved["evidence_refs"] == result["evidence_artifacts"]
        assert source.read_bytes() == original_bytes
        assert (evidence_dir / result["evidence_artifacts"][0]["relative_path"]).is_file()
        real_processor = bronze_operations.process_bronze

        def fail_processing(*args, **kwargs):
            raise RuntimeError("synthetic processing failure")

        monkeypatch.setattr(bronze_operations, "process_bronze", fail_processing)
        checkpoint_reuse = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
            checkpoint_execution_id=result["execution_id"],
        )
        assert checkpoint_reuse["reused"] is True
        assert checkpoint_reuse["execution_id"] == result["execution_id"]
        assert checkpoint_reuse["evidence_artifacts"] == result["evidence_artifacts"]
        with pytest.raises(RuntimeError, match="synthetic processing failure"):
            execute_registered_asset(
                registry,
                db.connect,
                asset_id=asset_id,
                evidence_storage_id=evidence_root_id,
                configuration=configuration,
            )
        monkeypatch.setattr(bronze_operations, "process_bronze", real_processor)
        with db.connect() as connection:
            failed_id = connection.execute(
                select(processing_executions.c.id).where(processing_executions.c.status == "failed")
            ).scalar_one()
            failed = registry.get_processing_execution(connection, failed_id)
        assert failed is not None
        assert failed["stage_outcomes"] == {"processing": {"outcome": "failed"}}
        assert failed["evidence_refs"] == []
        repeated = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
        )
        assert repeated["execution_id"] != result["execution_id"]
        assert repeated.get("reused", False) is False
        changed_configuration = {**configuration, "policy_version": "2"}
        changed_configuration_result = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=changed_configuration,
            checkpoint_execution_id=result["execution_id"],
        )
        assert changed_configuration_result["execution_id"] != result["execution_id"]
        assert changed_configuration_result.get("reused", False) is False

        changed_source = input_dir / "changed-observations.csv"
        changed_source.write_text('"Region","BE0101N1 2024 1"\n"0116",17779\n', encoding="utf-8")
        changed_asset_id = uuid4()
        register_existing_file(
            registry,
            db.connect,
            asset_id=changed_asset_id,
            dataset_id=dataset_id,
            storage_id=input_root_id,
            source_path=changed_source,
            relative_path="changed-observations.csv",
            provenance_ref="source-record://synthetic-changed-pilot",
        )
        changed_input_result = execute_registered_asset(
            registry,
            db.connect,
            asset_id=changed_asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
            checkpoint_execution_id=result["execution_id"],
        )
        assert changed_input_result["execution_id"] != result["execution_id"]
        assert changed_input_result.get("reused", False) is False

        evidence_path = evidence_dir / result["evidence_artifacts"][0]["relative_path"]
        original_evidence = evidence_path.read_bytes()
        evidence_path.unlink()
        unavailable_result = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
            checkpoint_execution_id=result["execution_id"],
        )
        assert unavailable_result["execution_id"] != result["execution_id"]
        assert unavailable_result.get("reused", False) is False
        evidence_path.write_bytes(original_evidence)
        evidence_path.write_bytes(b"corrupted checkpoint evidence")
        corrupted_result = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
            checkpoint_execution_id=result["execution_id"],
        )
        assert corrupted_result["execution_id"] != result["execution_id"]
        assert corrupted_result.get("reused", False) is False
        evidence_path.write_bytes(original_evidence)

        sampled_configuration = {
            **configuration,
            "limits": {"max_scan_rows": 1, "max_scan_bytes": 10000},
        }
        sampled = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=sampled_configuration,
        )
        assert sampled["status"] == "succeeded"
        assert sampled["measurement_scope"][0]["population"] == "sampled"
        assert sampled["result"]["quality_assessments"][0]["result"] == "unknown"
        source.write_bytes(b"id,value\n1,999\n")
        with pytest.raises(OSError, match="source location|integrity"):
            execute_registered_asset(
                registry,
                db.connect,
                asset_id=asset_id,
                evidence_storage_id=evidence_root_id,
                configuration=configuration,
            )
        with db.connect() as connection:
            persisted_result = registry.get_processing_execution(connection, result["execution_id"])
            persisted_repeat = registry.get_processing_execution(
                connection, repeated["execution_id"]
            )
            assert persisted_result is not None and persisted_result["status"] == "succeeded"
            assert persisted_repeat is not None and persisted_repeat["status"] == "succeeded"
        with db.connect() as connection:
            location = registry.list_locations(connection, asset_id)[0]
        assert location.integrity_status == "corrupted"
    finally:
        db.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_superseded_bronze_attempt_cannot_commit_output_or_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    engine = create_engine(dsn)
    schema = f"bronze_fence_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    database_config = tmp_path / "database.yml"
    database_config.write_text(
        "database:\n"
        f"  host: {engine.url.host}\n"
        f"  port: {engine.url.port or 5432}\n"
        f"  database: {engine.url.database}\n"
        f"  username: {engine.url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n"
        "  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(database_config)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if engine.url.password is not None:
        environment["DATARIS_TEST_PASSWORD"] = engine.url.password
    migration = subprocess.run(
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
        check=False,
    )
    assert migration.returncode == 0, migration.stdout + migration.stderr
    db = engine.execution_options(schema_translate_map={None: schema})
    entered_boundary = threading.Event()
    release_attempt = threading.Event()
    ownership_transferred = threading.Event()
    attempt_errors: list[BaseException] = []
    remote_bucket: str | None = None
    s3_client = None
    s3_backend = None
    try:
        dataset_id, asset_id, input_root_id, evidence_root_id = (uuid4() for _ in range(4))
        project_id, actor_id, operation_id, reservation_id = (uuid4() for _ in range(4))
        input_dir, evidence_dir = tmp_path / "input", tmp_path / "evidence"
        input_dir.mkdir()
        evidence_dir.mkdir()
        s3_endpoint = os.environ.get("DATARIS_TEST_S3_ENDPOINT")
        remote_bucket = f"dataris-c1a04-{uuid4().hex[:16]}" if s3_endpoint else None
        if remote_bucket:
            import boto3

            monkeypatch.setenv(
                "DATARIS_TEST_S3_ACCESS",
                os.environ.get("DATARIS_TEST_S3_ACCESS", "dataris-test-access"),
            )
            monkeypatch.setenv(
                "DATARIS_TEST_S3_SECRET",
                os.environ.get("DATARIS_TEST_S3_SECRET", "dataris-test-secret"),
            )

            s3_client = boto3.client(
                "s3",
                endpoint_url=s3_endpoint,
                region_name="us-east-1",
                aws_access_key_id=os.environ.get("DATARIS_TEST_S3_ACCESS", "dataris-test-access"),
                aws_secret_access_key=os.environ.get(
                    "DATARIS_TEST_S3_SECRET", "dataris-test-secret"
                ),
                config=__import__("botocore.config", fromlist=["Config"]).Config(
                    s3={"addressing_style": "path"}
                ),
            )
            s3_client.create_bucket(Bucket=remote_bucket)
        source = input_dir / "observations.csv"
        source.write_text('"Region","Value"\n"0114",25395\n"0115",17778\n', encoding="utf-8")
        expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        registry = AssetRegistry()
        from dataris.local_storage import register_existing_file
        from dataris.registry import Registry, projects, registry_identities

        with db.begin() as connection:
            Registry().register(
                connection,
                "dataset",
                {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
            )
            connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
            connection.execute(
                projects.insert().values(
                    id=project_id, name="Synthetic Bronze fencing project", configuration={}
                )
            )
            registry.register_storage_root(
                connection, _root(input_root_id, input_dir, "preserved_data", "denied")
            )
            evidence_root = (
                {
                    "contract_version": "1.0",
                    "storage_id": str(evidence_root_id),
                    "type": "object_storage",
                    "role": "derived_outputs",
                    "root": {
                        "uri": f"s3://{remote_bucket}/evidence",
                        "bucket": remote_bucket,
                        "prefix": "evidence",
                        "region": "us-east-1",
                        "endpoint_url": s3_endpoint,
                        "access_key_environment_variable": "DATARIS_TEST_S3_ACCESS",
                        "secret_key_environment_variable": "DATARIS_TEST_S3_SECRET",
                    },
                    "access": {"read": "allowed", "write": "allowed"},
                    "capacity": {"minimum_free_bytes": 0},
                    "availability": "required",
                }
                if remote_bucket
                else _root(evidence_root_id, evidence_dir, "derived_outputs", "allowed")
            )
            registry.register_storage_root(connection, evidence_root)
        register_existing_file(
            registry,
            db.connect,
            asset_id=asset_id,
            dataset_id=dataset_id,
            storage_id=input_root_id,
            source_path=source,
            relative_path="observations.csv",
            provenance_ref="source-record://synthetic-fencing-test",
        )
        with db.begin() as connection:
            connection.execute(
                application_operations.insert().values(
                    id=operation_id,
                    project_id=project_id,
                    submitted_by=actor_id,
                    kind="bronze",
                    input_asset_id=asset_id,
                    output_storage_id=evidence_root_id,
                    airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                    status="running",
                    attempt=1,
                )
            )
            connection.execute(
                project_storage_reservations.insert().values(
                    id=reservation_id,
                    project_id=project_id,
                    operation_id=str(operation_id),
                    purpose="bronze_outputs",
                    reserved_bytes=100_000,
                    state="active",
                )
            )
        configuration = {
            "contract_version": "1.0",
            "kind": "bronze_processing",
            "policy_ref": "dataris:bronze-fencing-test",
            "policy_version": "1",
            "rules": [{"rule_ref": "region-required", "kind": "required", "target": "Region"}],
            "discovery": {"header": True},
            "limits": {"max_scan_rows": 100, "max_scan_bytes": 10000},
        }

        def pause_before_output() -> None:
            entered_boundary.set()
            if not release_attempt.wait(timeout=30):
                raise TimeoutError("test did not release stale Bronze attempt")

        real_write_staged = bronze_operations.S3StorageBackend.write_staged
        if remote_bucket:

            def delayed_remote_write(self, *args, **kwargs):
                entered_boundary.set()
                if not ownership_transferred.wait(timeout=30):
                    raise TimeoutError("test did not release delayed S3 write")
                return real_write_staged(self, *args, **kwargs)

            monkeypatch.setattr(
                bronze_operations.S3StorageBackend, "write_staged", delayed_remote_write
            )

        def run_stale_attempt() -> None:
            try:
                execute_registered_asset(
                    registry,
                    db.connect,
                    asset_id=asset_id,
                    evidence_storage_id=evidence_root_id,
                    configuration=configuration,
                    operation_id=operation_id,
                    operation_attempt=1,
                    before_output_persistence=None if remote_bucket else pause_before_output,
                )
            except BaseException as error:
                attempt_errors.append(error)

        attempt_thread = threading.Thread(target=run_stale_attempt, daemon=True)
        attempt_thread.start()
        if not entered_boundary.wait(timeout=30):
            if attempt_errors:
                raise attempt_errors[0]
            pytest.fail("Attempt 1 did not reach output boundary")
        # Ownership transfers while the actual S3 upload is deliberately held.
        with db.begin() as connection:
            owner = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            assert (owner["status"], owner["attempt"]) == ("running", 1)
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == 1,
                )
                .values(attempt=2, airflow_run_id=f"dataris_{operation_id.hex}_attempt_2")
            )
        ownership_transferred.set()
        release_attempt.set()
        attempt_thread.join(timeout=30)
        assert not attempt_thread.is_alive(), "stale Attempt 1 did not terminate"
        assert len(attempt_errors) == 1
        assert isinstance(attempt_errors[0], Exception)
        assert "no longer owns Bronze execution" in str(attempt_errors[0])
        with db.connect() as connection:
            stale_executions = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.asset_id == asset_id
                    )
                )
                .mappings()
                .all()
            )
            assert len(stale_executions) == 1
            assert stale_executions[0]["status"] == "running"
            assert stale_executions[0]["evidence_refs"] == []
            assert (
                connection.execute(
                    select(application_operation_checkpoints.c.id).where(
                        application_operation_checkpoints.c.operation_id == operation_id
                    )
                ).first()
                is None
            )
            reservation = (
                connection.execute(
                    select(project_storage_reservations).where(
                        project_storage_reservations.c.id == reservation_id
                    )
                )
                .mappings()
                .one()
            )
            assert (reservation["state"], reservation["actual_bytes"]) == ("active", None)
            assert connection.execute(
                select(application_operations.c.attempt, application_operations.c.status).where(
                    application_operations.c.id == operation_id
                )
            ).one() == (2, "running")
            from dataris.registry import assets

            assert (
                connection.execute(
                    select(assets.c.id).where(assets.c.role == "supporting_evidence")
                ).first()
                is None
            )
        if remote_bucket:
            from dataris.storage_backends import S3StorageBackend
            from dataris.storage_lifecycle import reconcile_bronze_outputs

            with db.connect() as connection:
                configured_root = registry.get_storage_root(connection, evidence_root_id)
            assert configured_root is not None
            s3_backend = S3StorageBackend(configured_root)
            stale_key = f"bronze/{operation_id}/attempt-1/{stale_executions[0]['id']}.json"
            assert s3_client is not None
            stale_remote = s3_backend.inspect(stale_key)
            assert stale_remote.observed_byte_size > 0
            assert (
                stale_remote.observed_sha256
                == hashlib.sha256(
                    s3_client.get_object(Bucket=remote_bucket, Key=s3_backend.key(stale_key))[
                        "Body"
                    ].read()
                ).hexdigest()
            )
            assert (
                s3_client.head_object(Bucket=remote_bucket, Key=s3_backend.key(stale_key))[
                    "ContentLength"
                ]
                == stale_remote.observed_byte_size
            )
            planned_orphans = reconcile_bronze_outputs(
                registry,
                db.connect,
                storage_id=evidence_root_id,
                operation_id=operation_id,
                dry_run=True,
            )
            planned_stale = next(
                item for item in planned_orphans["outputs"] if item["identity"] == stale_key
            )
            assert planned_stale["state"] == "unknown"
            assert planned_stale["decision"] == "preserved"
            retained_remote = s3_backend.inspect(stale_key)
            assert retained_remote.observed_sha256 == stale_remote.observed_sha256
            assert retained_remote.observed_byte_size == stale_remote.observed_byte_size
        else:
            assert list((evidence_dir / "bronze").glob("*.json")) == []
            staged = evidence_dir / ".dataris-staging"
            assert not staged.exists() or list(staged.iterdir()) == []

        if remote_bucket:

            def interrupted_after_remote_commit(self, *args, **kwargs):
                real_write_staged(self, *args, **kwargs)
                raise StorageAccessError("simulated ambiguous response after remote commit")

            monkeypatch.setattr(
                bronze_operations.S3StorageBackend,
                "write_staged",
                interrupted_after_remote_commit,
            )
            with pytest.raises(StorageAccessError, match="ambiguous response"):
                execute_registered_asset(
                    registry,
                    db.connect,
                    asset_id=asset_id,
                    evidence_storage_id=evidence_root_id,
                    configuration=configuration,
                    operation_id=operation_id,
                    operation_attempt=2,
                )
            with db.connect() as connection:
                ambiguous_execution = (
                    connection.execute(
                        select(processing_executions)
                        .where(processing_executions.c.asset_id == asset_id)
                        .order_by(processing_executions.c.started_at.desc())
                    )
                    .mappings()
                    .first()
                )
                unsettled_reservation = connection.execute(
                    select(project_storage_reservations.c.state).where(
                        project_storage_reservations.c.id == reservation_id
                    )
                ).scalar_one()
            assert ambiguous_execution is not None
            assert ambiguous_execution["status"] == "failed"
            assert ambiguous_execution["evidence_refs"] == []
            assert unsettled_reservation == "active"
            ambiguous_key = f"bronze/{operation_id}/attempt-2/{ambiguous_execution['id']}.json"
            assert s3_backend is not None
            ambiguous_object = s3_backend.inspect(ambiguous_key)
            assert ambiguous_object.observed_byte_size > 0
            from dataris.execution_owner import current_process_owner
            from dataris.storage_lifecycle import reconcile_bronze_outputs

            recorded_owner = current_process_owner()
            monkeypatch.setattr(
                "dataris.execution_owner.classify_process_owner",
                lambda owner: "terminated",
            )
            with db.begin() as connection:
                connection.execute(
                    update(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .values(
                        owner_host=recorded_owner.host_id,
                        owner_boot_id=recorded_owner.boot_id,
                        owner_pid=recorded_owner.pid,
                        owner_started_at=recorded_owner.process_started_at,
                        status="failed",
                    )
                )
            dry_run_orphans = reconcile_bronze_outputs(
                registry,
                db.connect,
                storage_id=evidence_root_id,
                operation_id=operation_id,
                dry_run=True,
            )
            ambiguous_record = next(
                item for item in dry_run_orphans["outputs"] if item["identity"] == ambiguous_key
            )
            assert ambiguous_record["state"] == "unregistered_attempt_owned"
            assert ambiguous_record["sha256"] == ambiguous_object.observed_sha256
            assert ambiguous_record["byte_size"] == ambiguous_object.observed_byte_size
            preserved = s3_backend.inspect(ambiguous_key)
            assert preserved.observed_sha256 == ambiguous_object.observed_sha256
            assert preserved.observed_byte_size == ambiguous_object.observed_byte_size
            cleaned = reconcile_bronze_outputs(
                registry,
                db.connect,
                storage_id=evidence_root_id,
                operation_id=operation_id,
                dry_run=False,
            )
            assert (
                next(item for item in cleaned["outputs"] if item["identity"] == ambiguous_key)[
                    "decision"
                ]
                == "removed"
            )
            assert not s3_backend.exists(ambiguous_key)
            repeated_cleanup = reconcile_bronze_outputs(
                registry,
                db.connect,
                storage_id=evidence_root_id,
                operation_id=operation_id,
                dry_run=False,
            )
            assert all(item["identity"] != ambiguous_key for item in repeated_cleanup["outputs"])
            with db.begin() as connection:
                connection.execute(
                    update(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .values(status="running")
                )
            monkeypatch.setattr(
                bronze_operations.S3StorageBackend, "write_staged", real_write_staged
            )

        accepted = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
            operation_id=operation_id,
            operation_attempt=2,
        )
        assert accepted["status"] == "succeeded"
        assert accepted["integrity"]["sha256"] == expected_hash
        output = accepted["evidence_artifacts"][0]
        persisted_accepted = retrieve_processing_execution(
            registry, db.connect, accepted["execution_id"]
        )
        if remote_bucket:
            assert s3_client is not None
            assert s3_backend is not None
            if ambiguous_execution is not None:
                assert not s3_backend.exists(ambiguous_key)
            accepted_remote = s3_backend.inspect(output["relative_path"])
            assert accepted_remote.observed_sha256 == output["sha256"]
            assert accepted_remote.observed_byte_size == len(
                s3_client.get_object(
                    Bucket=remote_bucket, Key=s3_backend.key(output["relative_path"])
                )["Body"].read()
            )
            stored = s3_client.get_object(
                Bucket=remote_bucket, Key=s3_backend.key(output["relative_path"])
            )["Body"].read()
            assert hashlib.sha256(stored).hexdigest() == output["sha256"]
            assert len(stored) == accepted_remote.observed_byte_size
            with (
                pytest.raises(StorageAccessError, match="non-overwriting") as overwrite,
                io.BytesIO(b"obsolete overwrite") as changed,
            ):
                s3_backend.write_staged(
                    output["relative_path"],
                    changed,
                    max_bytes=100,
                    expected_sha256=hashlib.sha256(b"obsolete overwrite").hexdigest(),
                )
            assert overwrite.value.__cause__ is not None
            assert s3_backend.inspect(output["relative_path"]).observed_sha256 == output["sha256"]
        else:
            output_path = evidence_dir / output["relative_path"]
            stored = output_path.read_bytes()
            assert hashlib.sha256(stored).hexdigest() == output["sha256"]
            assert output_path.name == f"{accepted['execution_id']}.json"
        with (
            pytest.raises(
                bronze_operations.RegistryError,
                match="Application attempt ownership was transferred",
            ),
            db.begin() as connection,
        ):
            settle_bronze_operation(
                connection,
                operation_id=operation_id,
                attempt=1,
                execution_id=accepted["execution_id"],
                output_ids=[output["asset_id"]],
                evidence=[output],
            )
        with db.connect() as connection:
            assert (
                connection.execute(
                    select(project_storage_reservations.c.state).where(
                        project_storage_reservations.c.id == reservation_id
                    )
                ).scalar_one()
                == "active"
            )
        with db.begin() as connection:
            connection.execute(
                application_operation_checkpoints.insert().values(
                    id=uuid4(),
                    operation_id=operation_id,
                    attempt=2,
                    execution_id=accepted["execution_id"],
                    stage="verified_processing_execution",
                    input_asset_id=asset_id,
                    input_sha256=expected_hash,
                    configuration_identity=persisted_accepted["configuration_identity"],
                    fingerprint=persisted_accepted["fingerprint"],
                    committed_progress={"status": "succeeded"},
                    verified_outputs=[output],
                    resume_eligible=True,
                    diagnostics={},
                    version=1,
                )
            )
        with (
            pytest.raises(RuntimeError, match="injected settlement response loss"),
            db.begin() as connection,
        ):
            assert settle_bronze_operation(
                connection,
                operation_id=operation_id,
                attempt=2,
                execution_id=accepted["execution_id"],
                output_ids=[output["asset_id"]],
                evidence=[output],
            )
            raise RuntimeError("injected settlement response loss")
        with db.connect() as connection:
            assert (
                connection.execute(
                    select(project_storage_reservations.c.state).where(
                        project_storage_reservations.c.id == reservation_id
                    )
                ).scalar_one()
                == "active"
            )
            assert (
                connection.execute(
                    select(application_operations.c.status).where(
                        application_operations.c.id == operation_id
                    )
                ).scalar_one()
                == "running"
            )

        settle_barrier = threading.Barrier(2)
        settlement_results: list[bool] = []

        def settle_concurrently() -> None:
            settle_barrier.wait(timeout=10)
            with db.begin() as connection:
                settlement_results.append(
                    settle_bronze_operation(
                        connection,
                        operation_id=operation_id,
                        attempt=2,
                        execution_id=accepted["execution_id"],
                        output_ids=[output["asset_id"]],
                        evidence=[output],
                    )
                )

        settlement_threads = [
            threading.Thread(target=settle_concurrently, daemon=True) for _ in range(2)
        ]
        for thread in settlement_threads:
            thread.start()
        for thread in settlement_threads:
            thread.join(timeout=30)
        assert all(not thread.is_alive() for thread in settlement_threads)
        assert sorted(settlement_results) == [False, True]
        with db.connect() as connection:
            executions = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.asset_id == asset_id
                    )
                )
                .mappings()
                .all()
            )
            assert len(executions) == (3 if remote_bucket else 2)
            assert [item["status"] for item in executions].count("succeeded") == 1
            assert [item["status"] for item in executions].count("running") == 1
            if remote_bucket:
                assert [item["status"] for item in executions].count("failed") == 1
            assert executions[-1]["evidence_refs"] == [output]
            checkpoints = (
                connection.execute(
                    select(application_operation_checkpoints).where(
                        application_operation_checkpoints.c.operation_id == operation_id
                    )
                )
                .mappings()
                .all()
            )
            assert len(checkpoints) == 1 and checkpoints[0]["attempt"] == 2
            operation = (
                connection.execute(
                    select(application_operations).where(
                        application_operations.c.id == operation_id
                    )
                )
                .mappings()
                .one()
            )
            reservation = (
                connection.execute(
                    select(project_storage_reservations).where(
                        project_storage_reservations.c.id == reservation_id
                    )
                )
                .mappings()
                .one()
            )
            registered_outputs = (
                connection.execute(select(assets).where(assets.c.role == "supporting_evidence"))
                .mappings()
                .all()
            )
            registered_locations = (
                connection.execute(
                    select(asset_locations).where(
                        asset_locations.c.asset_id == UUID(output["asset_id"])
                    )
                )
                .mappings()
                .all()
            )
        assert operation["status"] == "succeeded" and operation["attempt"] == 2
        assert operation["execution_id"] == accepted["execution_id"]
        assert operation["output_asset_ids"] == [output["asset_id"]]
        assert reservation["state"] == "committed"
        assert reservation["actual_bytes"] == len(stored)
        assert reservation["asset_id"] == UUID(output["asset_id"])
        assert len(registered_outputs) == 1
        assert registered_outputs[0]["id"] == UUID(output["asset_id"])
        assert registered_outputs[0]["byte_size"] == len(stored)
        assert registered_outputs[0]["integrity"]["observed_sha256"] == output["sha256"]
        assert len(registered_locations) == 1
        assert registered_locations[0]["id"] == UUID(output["location_id"])
        assert registered_locations[0]["verification"]["observed_byte_size"] == len(stored)
        assert registered_locations[0]["verification"]["observed_sha256"] == output["sha256"]
    finally:
        release_attempt.set()
        if remote_bucket:
            assert s3_client is not None
            try:
                for page in s3_client.get_paginator("list_objects_v2").paginate(
                    Bucket=remote_bucket
                ):
                    keys = [{"Key": item["Key"]} for item in page.get("Contents", [])]
                    if keys:
                        s3_client.delete_objects(Bucket=remote_bucket, Delete={"Objects": keys})
                s3_client.delete_bucket(Bucket=remote_bucket)
            except Exception as error:
                pytest.fail(f"Could not clean up execution-owned S3 bucket: {error}")
        db.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_slow_bronze_publication_lock_contention_is_scoped_to_operation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    engine = create_engine(dsn, pool_size=8, max_overflow=0)
    schema = f"bronze_contention_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    database_config = tmp_path / "database.yml"
    database_config.write_text(
        "database:\n"
        f"  host: {engine.url.host}\n"
        f"  port: {engine.url.port or 5432}\n"
        f"  database: {engine.url.database}\n"
        f"  username: {engine.url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n"
        "  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(database_config)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if engine.url.password is not None:
        environment["DATARIS_TEST_PASSWORD"] = engine.url.password
    migration = subprocess.run(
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
        check=False,
    )
    assert migration.returncode == 0, migration.stdout + migration.stderr
    db = engine.execution_options(schema_translate_map={None: schema})
    publication_entered = threading.Event()
    release_publication = threading.Event()
    publication_errors: list[BaseException] = []
    publication_results: list[dict[str, Any]] = []
    original_open = Path.open
    measurements: dict[str, object] = {}
    try:
        dataset_id, asset_id, input_root_id, evidence_root_id = (uuid4() for _ in range(4))
        project_id, actor_id, operation_id, reservation_id = (uuid4() for _ in range(4))
        input_dir, evidence_dir = tmp_path / "input", tmp_path / "evidence"
        input_dir.mkdir()
        evidence_dir.mkdir()
        source = input_dir / "observations.csv"
        source.write_text('"Region","Value"\n"0114",25395\n', encoding="utf-8")
        expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        registry = AssetRegistry()
        from dataris.local_storage import register_existing_file
        from dataris.registry import Registry, assets, projects, registry_identities

        with db.begin() as connection:
            Registry().register(
                connection,
                "dataset",
                {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
            )
            connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
            connection.execute(
                projects.insert().values(
                    id=project_id, name="Synthetic contention project", configuration={}
                )
            )
            registry.register_storage_root(
                connection, _root(input_root_id, input_dir, "preserved_data", "denied")
            )
            registry.register_storage_root(
                connection, _root(evidence_root_id, evidence_dir, "derived_outputs", "allowed")
            )
        register_existing_file(
            registry,
            db.connect,
            asset_id=asset_id,
            dataset_id=dataset_id,
            storage_id=input_root_id,
            source_path=source,
            relative_path="observations.csv",
            provenance_ref="source-record://synthetic-contention-test",
        )
        with db.begin() as connection:
            for identity in (operation_id, uuid4()):
                connection.execute(
                    application_operations.insert().values(
                        id=identity,
                        project_id=project_id,
                        submitted_by=actor_id,
                        kind="bronze",
                        input_asset_id=asset_id,
                        output_storage_id=evidence_root_id,
                        airflow_run_id=f"dataris_{identity.hex}_attempt_1",
                        status="running",
                        attempt=1,
                    )
                )
            connection.execute(
                project_storage_reservations.insert().values(
                    id=reservation_id,
                    project_id=project_id,
                    operation_id=str(operation_id),
                    purpose="bronze_outputs",
                    reserved_bytes=100_000,
                    state="active",
                )
            )
        configuration = {
            "contract_version": "1.0",
            "kind": "bronze_processing",
            "policy_ref": "dataris:bronze-contention-test",
            "policy_version": "1",
            "rules": [{"rule_ref": "region-required", "kind": "required", "target": "Region"}],
            "discovery": {"header": True},
            "limits": {"max_scan_rows": 100, "max_scan_bytes": 10000},
        }

        class DelayedWriter:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                self.stream.__enter__()
                return self

            def __exit__(self, *args):
                return self.stream.__exit__(*args)

            def write(self, data):
                pause_started = time.monotonic()
                publication_entered.set()
                if not release_publication.wait(timeout=20):
                    raise TimeoutError("test did not release delayed output preparation")
                measurements["delayed_storage_pause_ms"] = 1000 * (time.monotonic() - pause_started)
                return self.stream.write(data)

            def __getattr__(self, name):
                return getattr(self.stream, name)

        def delayed_open(path, mode="r", *args, **kwargs):
            stream = original_open(path, mode, *args, **kwargs)
            if Path(path).parent.name == ".dataris-staging" and mode == "wb":
                return DelayedWriter(stream)
            return stream

        monkeypatch.setattr(Path, "open", delayed_open)

        def publish() -> None:
            try:
                publication_results.append(
                    execute_registered_asset(
                        registry,
                        db.connect,
                        asset_id=asset_id,
                        evidence_storage_id=evidence_root_id,
                        configuration=configuration,
                        operation_id=operation_id,
                        operation_attempt=1,
                    )
                )
            except BaseException as error:
                publication_errors.append(error)

        publisher = threading.Thread(target=publish, daemon=True)
        publisher.start()
        assert publication_entered.wait(timeout=30), (
            "publication did not reach delayed storage call"
        )

        transfer_started = threading.Event()
        transfer_done = threading.Event()
        transfer_result: list[str] = []

        def transfer_owner() -> None:
            try:
                with db.begin() as connection:
                    connection.execute(
                        text("SET LOCAL application_name = 'bronze_contention_owner_transfer'")
                    )
                    connection.execute(text("SET LOCAL lock_timeout = '2s'"))
                    connection.execute(text("SET LOCAL statement_timeout = '3s'"))
                    timeout_settings = connection.execute(
                        text(
                            "SELECT current_setting('lock_timeout'), "
                            "current_setting('statement_timeout')"
                        )
                    ).one()
                    measurements["probe_timeouts"] = timeout_settings
                    transfer_started.set()
                    connection.execute(
                        update(application_operations)
                        .where(application_operations.c.id == operation_id)
                        .values(attempt=2)
                    )
                transfer_result.append("completed")
            except Exception as error:
                transfer_result.append(type(error).__name__)
            finally:
                transfer_done.set()

        transfer = threading.Thread(target=transfer_owner, daemon=True)
        transfer_clock = time.monotonic()
        transfer.start()
        assert transfer_started.wait(timeout=5)
        with db.connect() as probe:
            probe.execute(text("SET application_name = 'bronze_contention_probe'"))
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not transfer_done.is_set():
                time.sleep(0.01)
            assert transfer_done.is_set(), "ownership transfer waited during slow output write"
            blocked_observed_at = time.monotonic()
            assert measurements["probe_timeouts"] == ("2s", "3s")
            measurements["ownership_wait"] = "none during preparation"
            measurements["blockers"] = []
            unrelated_id = probe.execute(
                select(application_operations.c.id)
                .where(application_operations.c.id != operation_id)
                .limit(1)
            ).scalar_one()
            unrelated_clock = time.monotonic()
            with db.begin() as unrelated:
                unrelated.execute(
                    update(application_operations)
                    .where(application_operations.c.id == unrelated_id)
                    .values(status="failed")
                )
            with db.begin() as quota:
                quota.execute(
                    update(project_storage_reservations)
                    .where(project_storage_reservations.c.id == reservation_id)
                    .values(reserved_bytes=99_999)
                )
            status_read_started = time.monotonic()
            status_read = probe.execute(
                select(application_operations.c.status, application_operations.c.attempt).where(
                    application_operations.c.id == operation_id
                )
            ).one()
            measurements["status_read_latency_ms"] = 1000 * (time.monotonic() - status_read_started)
            measurements["unrelated_operation_and_quota_latency_ms"] = 1000 * (
                time.monotonic() - unrelated_clock
            )
            measurements["status_read"] = status_read
        release_publication.set()
        publisher.join(timeout=20)
        transfer.join(timeout=20)
        assert not publisher.is_alive() and not transfer.is_alive()
        assert len(publication_errors) == 1
        assert "no longer owns Bronze execution" in str(publication_errors[0])
        assert publication_results == []
        assert transfer_result == ["completed"]
        measurements["observed_owner_lock_wait_ms"] = 1000 * (
            time.monotonic() - blocked_observed_at
        )
        measurements["transfer_total_ms"] = 1000 * (time.monotonic() - transfer_clock)
        monkeypatch.setattr(Path, "open", original_open)
        accepted = execute_registered_asset(
            registry,
            db.connect,
            asset_id=asset_id,
            evidence_storage_id=evidence_root_id,
            configuration=configuration,
            operation_id=operation_id,
            operation_attempt=2,
        )
        with db.connect() as connection:
            measurements["published_asset_count"] = len(
                connection.execute(
                    select(assets.c.id).where(assets.c.role == "supporting_evidence")
                ).all()
            )
        assert measurements["published_asset_count"] == 1
        assert accepted["integrity"]["sha256"] == expected_hash
        output = accepted["evidence_artifacts"][0]
        stored = (evidence_dir / output["relative_path"]).read_bytes()
        assert hashlib.sha256(stored).hexdigest() == output["sha256"]
        persisted = retrieve_processing_execution(registry, db.connect, accepted["execution_id"])
        assert persisted["evidence_refs"] == [output]
        assert json.loads(stored) == persisted["result"]
        with db.begin() as connection:
            connection.execute(
                update(project_storage_reservations)
                .where(
                    project_storage_reservations.c.id == reservation_id,
                    project_storage_reservations.c.state == "active",
                )
                .values(
                    actual_bytes=len(stored), asset_id=UUID(output["asset_id"]), state="committed"
                )
            )
            reservation = (
                connection.execute(
                    select(project_storage_reservations).where(
                        project_storage_reservations.c.id == reservation_id
                    )
                )
                .mappings()
                .one()
            )
        assert reservation["state"] == "committed"
        assert reservation["actual_bytes"] == len(stored)
        assert reservation["asset_id"] == UUID(output["asset_id"])
        print(f"C1-A02 lock measurements: {measurements}")
    finally:
        release_publication.set()
        db.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_local_publication_database_failure_leaves_reconcilable_orphan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    engine = create_engine(dsn)
    schema = f"bronze_orphan_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    database_config = tmp_path / "database.yml"
    database_config.write_text(
        "database:\n"
        f"  host: {engine.url.host}\n"
        f"  port: {engine.url.port or 5432}\n"
        f"  database: {engine.url.database}\n"
        f"  username: {engine.url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n"
        "  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(database_config)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if engine.url.password is not None:
        environment["DATARIS_TEST_PASSWORD"] = engine.url.password
    migration = subprocess.run(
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
        check=False,
    )
    assert migration.returncode == 0, migration.stdout + migration.stderr
    db = engine.execution_options(schema_translate_map={None: schema})
    try:
        dataset_id, asset_id, input_root_id, evidence_root_id = (uuid4() for _ in range(4))
        project_id, actor_id, operation_id, reservation_id = (uuid4() for _ in range(4))
        input_dir, evidence_dir = tmp_path / "input", tmp_path / "evidence"
        input_dir.mkdir()
        evidence_dir.mkdir()
        source = input_dir / "observations.csv"
        source.write_text('"Region","Value"\n"0114",25395\n', encoding="utf-8")
        expected_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        registry = AssetRegistry()
        from dataris.local_storage import register_existing_file
        from dataris.registry import Registry, assets, projects, registry_identities

        with db.begin() as connection:
            Registry().register(
                connection,
                "dataset",
                {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
            )
            connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
            connection.execute(
                projects.insert().values(
                    id=project_id, name="Orphan reconciliation project", configuration={}
                )
            )
            registry.register_storage_root(
                connection, _root(input_root_id, input_dir, "preserved_data", "denied")
            )
            registry.register_storage_root(
                connection, _root(evidence_root_id, evidence_dir, "derived_outputs", "allowed")
            )
        register_existing_file(
            registry,
            db.connect,
            asset_id=asset_id,
            dataset_id=dataset_id,
            storage_id=input_root_id,
            source_path=source,
            relative_path="observations.csv",
            provenance_ref="source-record://orphan-test",
        )
        with db.begin() as connection:
            connection.execute(
                application_operations.insert().values(
                    id=operation_id,
                    project_id=project_id,
                    submitted_by=actor_id,
                    kind="bronze",
                    input_asset_id=asset_id,
                    output_storage_id=evidence_root_id,
                    airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                    status="running",
                    attempt=1,
                )
            )
            connection.execute(
                project_storage_reservations.insert().values(
                    id=reservation_id,
                    project_id=project_id,
                    operation_id=str(operation_id),
                    purpose="bronze_outputs",
                    reserved_bytes=100_000,
                    state="active",
                )
            )
        configuration = {
            "contract_version": "1.0",
            "kind": "bronze_processing",
            "policy_ref": "dataris:bronze-orphan-test",
            "policy_version": "1",
            "rules": [{"rule_ref": "region-required", "kind": "required", "target": "Region"}],
            "discovery": {"header": True},
            "limits": {"max_scan_rows": 100, "max_scan_bytes": 10000},
        }

        def fail_registration(*args, **kwargs):
            if args[1]["role"] == "supporting_evidence":
                raise RuntimeError("injected registry interruption")
            return original_register_asset(*args, **kwargs)

        original_register_asset = registry.register_asset
        monkeypatch.setattr(registry, "register_asset", fail_registration)
        with pytest.raises(RuntimeError, match="injected registry interruption"):
            execute_registered_asset(
                registry,
                db.connect,
                asset_id=asset_id,
                evidence_storage_id=evidence_root_id,
                configuration=configuration,
                operation_id=operation_id,
                operation_attempt=1,
            )
        outputs = list((evidence_dir / "bronze").glob("*.json"))
        assert len(outputs) == 1
        assert hashlib.sha256(outputs[0].read_bytes()).hexdigest() != expected_hash
        processing_id = outputs[0].stem
        stage = evidence_dir / ".dataris-staging" / processing_id
        assert stage.exists() and stage.read_bytes() == outputs[0].read_bytes()
        with db.connect() as connection:
            assert (
                connection.execute(
                    select(assets.c.id).where(assets.c.role == "supporting_evidence")
                ).first()
                is None
            )
            execution = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.id == UUID(processing_id)
                    )
                )
                .mappings()
                .one()
            )
            operation = (
                connection.execute(
                    select(application_operations).where(
                        application_operations.c.execution_id == UUID(processing_id)
                    )
                )
                .mappings()
                .one()
            )
        assert execution["status"] == "running"
        assert execution["evidence_refs"] == []
        assert operation["execution_id"] == UUID(processing_id)
        assert (
            hashlib.sha256(stage.read_bytes()).hexdigest()
            == hashlib.sha256(outputs[0].read_bytes()).hexdigest()
        )
        from dataris.storage_lifecycle import reconcile_bronze_outputs

        monkeypatch.setattr(
            "dataris.execution_owner.classify_process_owner", lambda owner: "terminated"
        )
        from dataris.execution_owner import current_process_owner

        owner = current_process_owner()
        with db.begin() as connection:
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation["id"])
                .values(
                    owner_host=owner.host_id,
                    owner_boot_id=owner.boot_id,
                    owner_pid=owner.pid,
                    owner_started_at=owner.process_started_at,
                )
            )
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation_id)
                .values(attempt=2, airflow_run_id=f"dataris_{operation_id.hex}_attempt_2")
            )
        # A terminated process is not enough to prove an operation attempt ended.
        # The operation still says running, so dry-run must preserve both hard links.
        planned = reconcile_bronze_outputs(
            registry,
            db.connect,
            storage_id=evidence_root_id,
            operation_id=operation["id"],
            dry_run=True,
        )
        assert {item["state"] for item in planned["outputs"]} == {"superseded"}
        assert all(item["decision"] == "preserved" for item in planned["outputs"])
        assert outputs[0].exists() and stage.exists()
    finally:
        db.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def _root(identity, path: Path, role: str, write: str) -> dict:
    return {
        "contract_version": "1.0",
        "storage_id": str(identity),
        "type": "local_filesystem",
        "role": role,
        "root": {"uri": path.as_uri()},
        "access": {"read": "allowed", "write": write},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
