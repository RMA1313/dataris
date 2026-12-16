from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text

from dataris import bronze_operations
from dataris.asset_registry import AssetRegistry
from dataris.bronze_operations import execute_registered_asset, retrieve_processing_execution
from dataris.registry import processing_executions
from dataris.validation import InstanceValidationError, SchemaRegistry

if TYPE_CHECKING:
    from pathlib import Path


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
            assert (
                registry.get_processing_execution(connection, result["execution_id"])["status"]
                == "succeeded"
            )
            assert (
                registry.get_processing_execution(connection, repeated["execution_id"])["status"]
                == "succeeded"
            )
        with db.connect() as connection:
            location = registry.list_locations(connection, asset_id)[0]
        assert location.integrity_status == "corrupted"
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
