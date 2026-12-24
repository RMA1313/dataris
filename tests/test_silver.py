from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow.parquet as pq
import pyarrow as pa
import pytest
from sqlalchemy import create_engine, select, text, update

from dataris.acceptance import evaluate_silver_acceptance, get_acceptance_decision
from dataris.asset_registry import AssetRegistry
from dataris.local_storage import register_existing_file
from dataris.registry import (
    Registry,
    RegistryError,
    asset_locations,
    layer_acceptance_decisions,
    processing_executions,
)
from dataris.registry import (
    assets as registry_assets,
)
from dataris.silver import align_reference, execute_silver, transform_csv
from dataris.silver_quality import assess_registered_silver


def _postgres_engine(tmp_path: Path):
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    engine = create_engine(dsn)
    schema = f"silver_test_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    configuration = tmp_path / "database.yml"
    configuration.write_text(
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
    environment["DATARIS_DATABASE_CONFIG"] = str(configuration)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if engine.url.password:
        environment["DATARIS_TEST_PASSWORD"] = engine.url.password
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
    return engine.execution_options(schema_translate_map={None: schema}), engine, schema


def _registered_input(tmp_path: Path, engine):
    dataset_id, source_storage_id, output_storage_id = uuid4(), uuid4(), uuid4()
    source_root, output_root = tmp_path / "source", tmp_path / "derived"
    source_root.mkdir()
    output_root.mkdir()
    source = source_root / "input.csv"
    original = b"code\n00123\n"
    source.write_bytes(original)
    registry = Registry()
    assets = AssetRegistry()
    with engine.begin() as connection:
        registry.register(
            connection,
            "dataset",
            {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
        )
        for identity, path, role in (
            (source_storage_id, source_root, "preserved_data"),
            (output_storage_id, output_root, "derived_outputs"),
        ):
            assets.register_storage_root(
                connection,
                {
                    "contract_version": "1.0",
                    "storage_id": str(identity),
                    "type": "local_filesystem",
                    "role": role,
                    "root": {"uri": str(path)},
                    "access": {"read": "allowed", "write": "allowed"},
                    "capacity": {"minimum_free_bytes": 0},
                    "availability": "required",
                },
            )
    asset, _, _, _ = register_existing_file(
        assets,
        engine.connect,
        asset_id=uuid4(),
        dataset_id=dataset_id,
        storage_id=source_storage_id,
        source_path=source,
        relative_path=source.name,
        provenance_ref="source-record://synthetic-silver",
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_transformation",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
    }
    return assets, asset.id, source_storage_id, output_storage_id, source, original, configuration


@pytest.mark.postgres
def test_managed_silver_worker_executes_persisted_operation(tmp_path: Path, monkeypatch):
    from dataris.registry import (
        Registry,
        application_operations,
        assets as registry_assets,
        project_storage_locations,
        project_storage_policies,
        project_storage_quotas,
        project_storage_reservations,
        projects,
        registry_identities,
    )
    from dataris_api.identity import recipes

    db, base_engine, schema = _postgres_engine(tmp_path)
    monkeypatch.setenv("DATARIS_DATABASE_SCHEMA", schema)
    dataset_id, input_storage_id, output_storage_id = uuid4(), uuid4(), uuid4()
    project_id, workspace_id, actor_id, recipe_id, operation_id = (uuid4() for _ in range(5))
    source_root, output_root = tmp_path / "managed-input", tmp_path / "managed-output"
    source_root.mkdir()
    output_root.mkdir()
    source = source_root / "countries.csv"
    source.write_bytes(b"country,product,weight_kg\nIran,Wheat,2500\nGermany,Corn,3200\n")
    original, expected_hash = source.read_bytes(), hashlib.sha256(source.read_bytes()).hexdigest()
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_transformation",
        "columns": [
            {"source": "country", "name": "country", "type": "string"},
            {"source": "product", "name": "product", "type": "string"},
            {"source": "weight_kg", "name": "weight_kg", "type": "int64"},
        ],
    }
    assets = AssetRegistry()
    from dataris.local_storage import register_existing_file

    with db.begin() as connection:
        Registry().register(
            connection,
            "dataset",
            {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
        )
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(
            projects.insert().values(id=project_id, name="Silver execution", configuration={})
        )
        assets.register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(input_storage_id),
                "type": "local_filesystem",
                "role": "preserved_data",
                "root": {"uri": str(source_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        assets.register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(output_storage_id),
                "type": "local_filesystem",
                "role": "derived_outputs",
                "root": {"uri": str(output_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
    registered, _, _, _ = register_existing_file(
        assets,
        db.connect,
        asset_id=uuid4(),
        dataset_id=dataset_id,
        storage_id=input_storage_id,
        source_path=source,
        relative_path=source.name,
        provenance_ref="source-record://managed-silver",
    )
    recipe_fingerprint = hashlib.sha256(
        json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    with db.begin() as connection:
        connection.execute(
            project_storage_locations.insert().values(
                project_id=project_id, storage_id=output_storage_id
            )
        )
        connection.execute(
            project_storage_policies.insert().values(
                project_id=project_id, purpose="silver_outputs", storage_id=output_storage_id
            )
        )
        connection.execute(
            project_storage_quotas.insert().values(
                project_id=project_id,
                quota_bytes=10_000_000,
                operation_limit_bytes=1_000_000,
                temporary_limit_bytes=1_000_000,
            )
        )
        now = datetime.now(UTC)
        connection.execute(
            recipes.insert().values(
                id=recipe_id,
                workspace_id=workspace_id,
                project_id=project_id,
                name="Country weights",
                description="Synthetic test recipe",
                configuration=configuration,
                fingerprint=recipe_fingerprint,
                revision=1,
                created_by=actor_id,
                updated_by=actor_id,
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=actor_id,
                kind="silver",
                input_asset_id=registered.id,
                output_storage_id=output_storage_id,
                recipe_id=recipe_id,
                recipe_revision=1,
                request_configuration={
                    **configuration,
                    "input_asset_id": str(registered.id),
                    "input_sha256": registered.integrity["observed_sha256"],
                    "reference_asset_ids": [],
                },
                configuration_fingerprint=recipe_fingerprint,
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="queued",
                attempt=0,
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=uuid4(),
                project_id=project_id,
                operation_id=str(operation_id),
                purpose="silver_outputs",
                reserved_bytes=1_000_000,
                state="active",
            )
        )
    database_config = tmp_path / "database.yml"
    database_config.write_text(
        "database:\n"
        + f"  host: {base_engine.url.host}\n  port: {base_engine.url.port or 5432}\n  database: {base_engine.url.database}\n  username: {base_engine.url.username}\n  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("DATARIS_DATABASE_CONFIG", str(database_config))
    if base_engine.url.password:
        monkeypatch.setenv("DATARIS_TEST_PASSWORD", base_engine.url.password)
    from dataris.silver_worker import execute_managed_silver

    result = execute_managed_silver(db.connect, operation_id=operation_id, attempt=1)
    with db.connect() as connection:
        operation = (
            connection.execute(
                select(application_operations).where(application_operations.c.id == operation_id)
            )
            .mappings()
            .one()
        )
        execution = (
            connection.execute(
                select(processing_executions).where(
                    processing_executions.c.id == operation["execution_id"]
                )
            )
            .mappings()
            .one()
        )
        reservation = (
            connection.execute(
                select(project_storage_reservations).where(
                    project_storage_reservations.c.operation_id == str(operation_id)
                )
            )
            .mappings()
            .one()
        )
        output_ids = connection.execute(
            select(application_operations.c.output_asset_ids).where(
                application_operations.c.id == operation_id
            )
        ).scalar_one()
    assert result["status"] == operation["status"] == "succeeded"
    assert execution["status"] == "succeeded"
    assert output_ids == [str(result["output_asset_id"])]
    assert (
        reservation["state"] == "committed" and reservation["asset_id"] == result["output_asset_id"]
    )
    with db.connect() as connection:
        output_locations = assets.list_locations(connection, result["output_asset_id"])
        project_outputs = (
            connection.execute(
                select(registry_assets.c.id).where(
                    registry_assets.c.role == "derived",
                    registry_assets.c.provenance_refs.contains(
                        [f"processing:{operation['execution_id']}"]
                    ),
                )
            )
            .scalars()
            .all()
        )
    assert len(output_locations) == 1
    assert project_outputs == [result["output_asset_id"]]
    parquet = pq.read_table(output_root / output_locations[0].relative_path)
    assert parquet.schema == pa.schema(
        [
            pa.field("country", pa.string()),
            pa.field("product", pa.string()),
            pa.field("weight_kg", pa.int64()),
            pa.field("__dataris_source_record_ordinal", pa.int64(), nullable=False),
            pa.field("__dataris_source_line_start", pa.int64(), nullable=False),
            pa.field("__dataris_source_line_end", pa.int64(), nullable=False),
        ]
    )
    assert parquet.to_pylist() == [
        {
            "country": "Iran",
            "product": "Wheat",
            "weight_kg": 2500,
            "__dataris_source_record_ordinal": 1,
            "__dataris_source_line_start": 2,
            "__dataris_source_line_end": 2,
        },
        {
            "country": "Germany",
            "product": "Corn",
            "weight_kg": 3200,
            "__dataris_source_record_ordinal": 2,
            "__dataris_source_line_start": 3,
            "__dataris_source_line_end": 3,
        },
    ]
    assert parquet.num_rows == 2
    assert source.read_bytes() == original
    assert hashlib.sha256(source.read_bytes()).hexdigest() == expected_hash
    assert operation["recipe_id"] == recipe_id and operation["recipe_revision"] == 1
    assert execution["asset_id"] == registered.id
    assert execution["application_operation_id"] == operation_id
    assert execution["application_attempt"] == 1
    assert execution["result"]["input_asset_id"] == str(registered.id)
    assert execution["result"]["configuration"] == configuration
    output_count = len(list(output_root.glob("*.parquet")))
    with pytest.raises(RuntimeError, match="identity or ownership"):
        execute_managed_silver(db.connect, operation_id=operation_id, attempt=1)
    with pytest.raises(RuntimeError, match="identity or ownership"):
        execute_managed_silver(db.connect, operation_id=operation_id, attempt=2)
    with db.connect() as connection:
        assert (
            connection.execute(
                select(project_storage_reservations.c.state).where(
                    project_storage_reservations.c.operation_id == str(operation_id)
                )
            ).scalar_one()
            == "committed"
        )
        assert connection.execute(
            select(application_operations.c.output_asset_ids).where(
                application_operations.c.id == operation_id
            )
        ).scalar_one() == [str(result["output_asset_id"])]
    assert len(list(output_root.glob("*.parquet"))) == output_count


def config(**updates):
    value = {
        "contract_version": "1.0",
        "kind": "silver_transformation",
        "columns": [
            {"source": "code", "name": "identifier", "type": "string"},
            {
                "source": "amount",
                "name": "amount",
                "type": "decimal",
                "decimal_precision": 12,
                "decimal_scale": 2,
            },
            {"source": "date", "name": "observation_date", "type": "date", "format": "%Y-%m-%d"},
        ],
    }
    value.update(updates)
    return value


def test_silver_contract_and_explicit_conversion_preserve_identifiers(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    original = b"code,amount,date\n00123,123456789.12,2026-01-02\n00456,,2026-01-03\n"
    source.write_bytes(original)
    before = source.read_bytes()
    evidence = transform_csv(source, output, config())
    table = pq.read_table(output)
    assert table.column("identifier").to_pylist() == ["00123", "00456"]
    assert str(table.schema.field("amount").type) == "decimal128(12, 2)"
    assert [
        str(value) if value is not None else None for value in table.column("amount").to_pylist()
    ] == ["123456789.12", None]
    assert table.column("observation_date").to_pylist()[0].isoformat() == "2026-01-02"
    assert source.read_bytes() == before == original
    assert evidence["input_rows"] == evidence["output_rows"] == 2
    assert evidence["schema"][0]["name"] == "identifier"


def test_invalid_records_fail_without_finalizing_output(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text("code,amount,date\n00123,nope,2026-01-02\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid record"):
        transform_csv(source, output, config())
    assert not output.exists()
    assert not list(tmp_path.glob("*.tmp-*"))


def test_invalid_records_can_be_explicitly_rejected_and_exact_duplicates_dropped(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text(
        "code,amount,date\n00123,bad,2026-01-02\n00123,1.00,2026-01-02\n00123,1.00,2026-01-02\n",
        encoding="utf-8",
    )
    evidence = transform_csv(
        source, output, config(invalid_records="reject", duplicate_policy="drop_exact")
    )
    assert evidence["input_rows"] == 3
    assert evidence["output_rows"] == 1
    assert evidence["rejected_rows"] == 1
    assert evidence["duplicate_rows"] == 1
    assert evidence["altered_rows"] == 2
    assert pq.read_table(output).num_rows == 1


def test_decimal_precision_overflow_rejected(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text("code,amount,date\n00123,12345678901.12,2026-01-02\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid record"):
        transform_csv(source, output, config())
    assert not output.exists()


def test_semantic_mapping_unit_conversion_and_unmapped_preservation(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text(
        "code,amount,date\n001,1.50,2026-01-01\nunknown,2.00,2026-01-02\n",
        encoding="utf-8",
    )
    semantic_config = config(
        kind="silver_semantic_transformation",
        columns=[
            {
                "source": "code",
                "name": "concept",
                "type": "string",
                "semantic": {
                    "rule_id": "urn:rule:codes",
                    "rule_version": "1",
                    "authority": "urn:authority:test",
                    "provenance": "urn:reference:test",
                    "unmapped": "preserve",
                    "mappings": [
                        {
                            "source": "001",
                            "target": "canonical",
                            "concept_id": "urn:concept:1",
                            "match_type": "exact",
                        }
                    ],
                },
            },
            {
                "source": "amount",
                "name": "meters",
                "type": "decimal",
                "decimal_precision": 12,
                "decimal_scale": 2,
                "semantic": {
                    "rule_id": "urn:rule:units",
                    "rule_version": "1",
                    "authority": "urn:authority:test",
                    "provenance": "urn:units:test",
                    "source_unit": "kilometer",
                    "target_unit": "meter",
                },
            },
        ],
    )
    result = transform_csv(source, output, semantic_config)
    table = pq.read_table(output)
    assert table.column("concept").to_pylist() == ["urn:concept:1", "unknown"]
    assert [str(item) for item in table.column("meters").to_pylist()] == ["1500.00", "2000.00"]
    assert result["input_sha256"] == __import__("hashlib").sha256(source.read_bytes()).hexdigest()
    assert result["semantic_converted_values"] == 3


def test_duplicate_tracking_is_bounded_and_drop_counts_are_complete(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text(
        "code,amount,date\n001,1.00,2026-01-01\n001,1.00,2026-01-01\n",
        encoding="utf-8",
    )
    evidence = transform_csv(source, output, config(duplicate_policy="drop_exact"))
    assert (evidence["input_rows"], evidence["output_rows"], evidence["duplicate_rows"]) == (
        2,
        1,
        1,
    )
    limited = tmp_path / "limited.parquet"
    source.write_text(
        "code,amount,date\n001,1.00,2026-01-01\n002,2.00,2026-01-01\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="tracking limit"):
        transform_csv(
            source, limited, config(duplicate_policy="drop_exact", duplicate_tracking_limit=1)
        )


def test_semantic_ambiguity_unknown_and_approximate_values_are_explicit(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text(
        "code,amount,date\nambiguous,1,2026-01-01\napproximate,1,2026-01-01\n"
        "unknown,1,2026-01-01\n",
        encoding="utf-8",
    )
    semantic_config = config(
        kind="silver_semantic_transformation",
        invalid_records="reject",
        columns=[
            {
                "source": "code",
                "name": "concept",
                "type": "string",
                "semantic": {
                    "rule_id": "urn:rule:codes",
                    "rule_version": "1",
                    "authority": "urn:authority:test",
                    "provenance": "urn:reference:test",
                    "unmapped": "reject",
                    "mappings": [
                        {"source": "ambiguous", "target": "a", "match_type": "exact"},
                        {"source": "ambiguous", "target": "b", "match_type": "exact"},
                        {"source": "approximate", "target": "c", "match_type": "approximate"},
                    ],
                },
            },
            {"source": "amount", "name": "amount", "type": "int64"},
        ],
    )
    evidence = transform_csv(source, output, semantic_config)
    assert evidence["input_rows"] == 3
    assert evidence["output_rows"] == 0
    assert evidence["semantic_ambiguous_values"] == 1
    assert evidence["semantic_unmapped_values"] == 1
    assert evidence["semantic_approximate_values"] == 1
    assert evidence["semantic_rejected_values"] == 3


def test_incompatible_units_are_rejected_without_conversion(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text("code,amount,date\n001,1.50,2026-01-01\n", encoding="utf-8")
    semantic_config = config(
        kind="silver_semantic_transformation",
        invalid_records="reject",
        columns=[
            {
                "source": "amount",
                "name": "duration",
                "type": "decimal",
                "decimal_precision": 12,
                "decimal_scale": 2,
                "semantic": {
                    "rule_id": "urn:rule:incompatible-units",
                    "rule_version": "1",
                    "authority": "urn:authority:test",
                    "provenance": "urn:reference:test",
                    "source_unit": "meter",
                    "target_unit": "second",
                },
            }
        ],
    )
    evidence = transform_csv(source, output, semantic_config)
    assert evidence["rejected_rows"] == evidence["semantic_rejected_values"] == 1
    assert evidence["output_rows"] == 0


def test_boolean_mapping_and_configured_unicode_normalization(tmp_path: Path):
    source, output = tmp_path / "input.csv", tmp_path / "output.parquet"
    source.write_text("status\nＹｅｓ\n0\n", encoding="utf-8")
    semantic_config = {
        "contract_version": "1.0",
        "kind": "silver_semantic_transformation",
        "columns": [
            {
                "source": "status",
                "name": "active",
                "type": "boolean",
                "semantic": {
                    "rule_id": "urn:rule:boolean-codes",
                    "rule_version": "1",
                    "authority": "urn:authority:test",
                    "provenance": "urn:reference:test",
                    "unicode_normalization": "NFKC",
                    "mappings": [
                        {"source": "Yes", "target": "true", "match_type": "exact"},
                        {"source": "0", "target": "false", "match_type": "exact"},
                    ],
                },
            }
        ],
    }
    transform_csv(source, output, semantic_config)
    table = pq.read_table(output)
    assert table.column("active").to_pylist() == [True, False]


@pytest.mark.postgres
def test_registered_silver_execution_reuses_output_and_retrieves_lineage(tmp_path: Path):
    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        assets, input_id, _, output_storage_id, source, original, configuration = _registered_input(
            tmp_path, engine
        )
        first = execute_silver(
            assets,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=configuration,
        )
        repeated = execute_silver(
            assets,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=configuration,
        )
        assert first["status"] == repeated["status"] == "succeeded"
        assert repeated["reused"] is True
        assert repeated["execution_id"] == first["execution_id"]
        assert repeated["output_asset_id"] == first["output_asset_id"]
        assert source.read_bytes() == original
        with engine.connect() as connection:
            derived = assets.get_asset(connection, first["output_asset_id"])
            execution = assets.get_processing_execution(connection, first["execution_id"])
        assert derived is not None
        assert {item["asset_ref"] for item in derived.relationships} == {str(input_id)}
        assert execution is not None and execution["status"] == "succeeded"
        assert execution["stage_outcomes"]["quality"]["outcome"] == "not_assessed"
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.postgres
def test_registered_silver_quality_persists_assessment_evidence(tmp_path: Path):
    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        (
            assets,
            input_id,
            source_storage_id,
            output_storage_id,
            source,
            original,
            transformation,
        ) = _registered_input(tmp_path, engine)
        duplicate_source = source.with_name("duplicate-input.csv")
        duplicate_source.write_bytes(b"code\n00123\n00123\n")
        with engine.connect() as connection:
            original_asset = assets.get_asset(connection, input_id)
        assert original_asset is not None and original_asset.dataset_id is not None
        duplicate_asset, _, _, _ = register_existing_file(
            assets,
            engine.connect,
            asset_id=uuid4(),
            dataset_id=original_asset.dataset_id,
            storage_id=source_storage_id,
            source_path=duplicate_source,
            relative_path="duplicate-input.csv",
            provenance_ref="source-record://synthetic-silver-duplicate",
        )
        input_id = duplicate_asset.id
        transformed = execute_silver(
            assets,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=transformation,
        )
        quality = assess_registered_silver(
            assets,
            engine.connect,
            asset_id=transformed["output_asset_id"],
            evidence_storage_id=output_storage_id,
            configuration={
                "contract_version": "1.0",
                "kind": "silver_quality",
                "policy_ref": "synthetic-quality-policy",
                "policy_version": "1",
                "input_asset_id": str(input_id),
                "input_record_count": 2,
                "rules": [{"rule_ref": "unique-code", "kind": "unique", "target": "code"}],
            },
        )
        assert quality["result"] == "fail"
        assert quality["assessments"][0]["scope"]["evaluated_count"] == 2
        assert quality["assessments"][0]["scope"]["violation_count"] == 1
        with engine.connect() as connection:
            evidence = assets.get_asset(connection, quality["assessment_asset_id"])
            derived = assets.get_asset(connection, transformed["output_asset_id"])
        assert evidence is not None and evidence.state == "finalized"
        assert derived is not None
        assert duplicate_source.read_bytes() == b"code\n00123\n00123\n"
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.postgres
def test_registered_alignment_tracks_reference_lineage_and_invalidates_reuse(tmp_path: Path):
    import pyarrow as pa

    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        assets, input_id, _, output_storage_id, source, original, structural_configuration = (
            _registered_input(tmp_path, engine)
        )
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == input_id)
                .values(media_type="text/csv")
            )
        structural = execute_silver(
            assets,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=structural_configuration,
        )
        source_parquet = tmp_path / "source" / "input.parquet"
        pa.parquet.write_table(pa.Table.from_pylist([{"code": "00123"}]), source_parquet)
        source_parquet_id = uuid4()
        with engine.begin() as connection:
            input_asset = assets.get_asset(connection, input_id)
            assert input_asset is not None and input_asset.dataset_id is not None
            assets.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(source_parquet_id),
                    "dataset_ref": str(input_asset.dataset_id),
                    "role": "original",
                    "original_filename": source_parquet.name,
                    "media_type": "application/vnd.apache.parquet",
                    "byte_size": source_parquet.stat().st_size,
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": __import__("hashlib")
                        .sha256(source_parquet.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": source_parquet.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "verification_evidence_ref": "synthetic-source-verification",
                    },
                    "provenance_refs": ["source-record://synthetic-parquet-source"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            assets.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(uuid4()),
                    "asset_ref": str(source_parquet_id),
                    "storage_ref": str(assets.list_locations(connection, input_id)[0].storage_id),
                    "relative_path": "input.parquet",
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "observed_sha256": __import__("hashlib")
                        .sha256(source_parquet.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": source_parquet.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "evidence_ref": "synthetic-source-verification",
                    },
                },
            )
        reference_path = tmp_path / "reference.parquet"
        registered_reference_path = tmp_path / "derived" / "reference.parquet"
        pa.parquet.write_table(
            pa.Table.from_pylist([{"identifier": "00123", "label": "Alpha", "aliases": []}]),
            reference_path,
        )
        registered_reference_path.write_bytes(reference_path.read_bytes())
        reference_id = uuid4()
        with engine.begin() as connection:
            assets.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(reference_id),
                    "dataset_ref": str(assets.get_asset(connection, input_id).dataset_id),
                    "role": "original",
                    "original_filename": reference_path.name,
                    "media_type": "application/vnd.apache.parquet",
                    "byte_size": reference_path.stat().st_size,
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": __import__("hashlib")
                        .sha256(reference_path.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": reference_path.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "verification_evidence_ref": "synthetic-reference-verification",
                    },
                    "provenance_refs": ["source-record://synthetic-reference"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            assets.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(uuid4()),
                    "asset_ref": str(reference_id),
                    "storage_ref": str(output_storage_id),
                    "relative_path": "reference.parquet",
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "observed_sha256": __import__("hashlib")
                        .sha256(reference_path.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": reference_path.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "evidence_ref": "synthetic-reference-verification",
                    },
                },
            )
        reference_configuration = {
            "contract_version": "1.0",
            "kind": "silver_reference_alignment",
            "columns": [],
            "alignment": {
                "rule_id": "urn:rule:registered",
                "authority": "urn:authority:test",
                "provenance": "urn:reference:test",
                "structural_asset_id": str(structural["output_asset_id"]),
                "references": [
                    {
                        "asset_id": str(reference_id),
                        "version": "1",
                        "namespace": "urn:test",
                        "id_column": "identifier",
                        "label_column": "label",
                        "aliases_column": "aliases",
                    }
                ],
                "rules": [
                    {
                        "rule_id": "identifier",
                        "method": "identifier",
                        "source_columns": ["code"],
                        "reference_index": 0,
                        "output_column": "canonical",
                    }
                ],
            },
        }
        first = execute_silver(
            assets,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=reference_configuration,
        )
        repeated = execute_silver(
            assets,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=reference_configuration,
        )
        assert repeated["reused"] is True
        assert repeated["execution_id"] == first["execution_id"]
        changed_reference_path = tmp_path / "reference-v2.parquet"
        registered_changed_reference_path = tmp_path / "derived" / "reference-v2.parquet"
        pa.parquet.write_table(
            pa.Table.from_pylist(
                [{"identifier": "00123", "label": "Alpha revised", "aliases": []}]
            ),
            changed_reference_path,
        )
        registered_changed_reference_path.write_bytes(changed_reference_path.read_bytes())
        changed_reference_id = uuid4()
        with engine.begin() as connection:
            assets.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(changed_reference_id),
                    "dataset_ref": str(assets.get_asset(connection, input_id).dataset_id),
                    "role": "original",
                    "original_filename": changed_reference_path.name,
                    "media_type": "application/vnd.apache.parquet",
                    "byte_size": changed_reference_path.stat().st_size,
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": __import__("hashlib")
                        .sha256(changed_reference_path.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": changed_reference_path.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "verification_evidence_ref": "synthetic-reference-v2-verification",
                    },
                    "provenance_refs": ["source-record://synthetic-reference-v2"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            assets.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(uuid4()),
                    "asset_ref": str(changed_reference_id),
                    "storage_ref": str(output_storage_id),
                    "relative_path": "reference-v2.parquet",
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "observed_sha256": __import__("hashlib")
                        .sha256(changed_reference_path.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": changed_reference_path.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "evidence_ref": "synthetic-reference-v2-verification",
                    },
                },
            )
        changed_configuration = {
            **reference_configuration,
            "alignment": {
                **reference_configuration["alignment"],
                "references": [
                    {
                        **reference_configuration["alignment"]["references"][0],
                        "asset_id": str(changed_reference_id),
                        "version": "2",
                    }
                ],
            },
        }
        changed = execute_silver(
            assets,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=changed_configuration,
        )
        assert changed["execution_id"] != first["execution_id"]
        with engine.connect() as connection:
            lineage = assets.get_processing_execution(connection, changed["execution_id"])
        assert lineage is not None
        assert lineage["result"]["reference_assets"][0]["asset_id"] == str(changed_reference_id)
        assert (
            lineage["result"]["reference_assets"][0]["sha256"]
            == __import__("hashlib").sha256(changed_reference_path.read_bytes()).hexdigest()
        )
        assert source.read_bytes() == original
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.postgres
def test_registered_two_stage_alignment_validates_intermediate_and_reuses_it(tmp_path: Path):
    import pyarrow as pa

    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        assets, source_id, _, output_storage_id, source, original, structural_config = (
            _registered_input(tmp_path, engine)
        )
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == source_id)
                .values(media_type="text/csv")
            )
        structural = execute_silver(
            assets,
            engine.connect,
            asset_id=source_id,
            output_storage_id=output_storage_id,
            configuration=structural_config,
        )
        intermediate_id = structural["output_asset_id"]
        intermediate_path = (
            tmp_path / "derived" / "silver" / f"{structural['result']['fingerprint']}.parquet"
        )
        reference_path = tmp_path / "reference.parquet"
        registered_reference = tmp_path / "derived" / "reference.parquet"
        pa.parquet.write_table(
            pa.Table.from_pylist([{"identifier": "00123", "label": "Alpha", "aliases": []}]),
            reference_path,
        )
        registered_reference.write_bytes(reference_path.read_bytes())
        reference_id = uuid4()
        with engine.begin() as connection:
            assets.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(reference_id),
                    "dataset_ref": str(assets.get_asset(connection, source_id).dataset_id),
                    "role": "original",
                    "original_filename": reference_path.name,
                    "media_type": "application/vnd.apache.parquet",
                    "byte_size": reference_path.stat().st_size,
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": __import__("hashlib")
                        .sha256(reference_path.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": reference_path.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "verification_evidence_ref": "synthetic-reference-verification",
                    },
                    "provenance_refs": ["source-record://synthetic-reference"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            assets.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(uuid4()),
                    "asset_ref": str(reference_id),
                    "storage_ref": str(output_storage_id),
                    "relative_path": "reference.parquet",
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "observed_sha256": __import__("hashlib")
                        .sha256(reference_path.read_bytes())
                        .hexdigest(),
                        "observed_byte_size": reference_path.stat().st_size,
                        "verified_at": "2026-12-12T00:00:00Z",
                        "evidence_ref": "synthetic-reference-verification",
                    },
                },
            )
        alignment_configuration = {
            "contract_version": "1.0",
            "kind": "silver_reference_alignment",
            "columns": [],
            "alignment": {
                "rule_id": "urn:rule:two-stage",
                "authority": "urn:authority:test",
                "provenance": "urn:reference:test",
                "structural_asset_id": str(intermediate_id),
                "references": [
                    {
                        "asset_id": str(reference_id),
                        "version": "1",
                        "namespace": "urn:test",
                        "id_column": "identifier",
                        "label_column": "label",
                        "aliases_column": "aliases",
                    }
                ],
                "rules": [
                    {
                        "rule_id": "identifier",
                        "method": "identifier",
                        "source_columns": ["code"],
                        "reference_index": 0,
                        "output_column": "canonical",
                    }
                ],
            },
        }
        original_configuration = __import__("copy").deepcopy(alignment_configuration)
        first = execute_silver(
            assets,
            engine.connect,
            asset_id=source_id,
            output_storage_id=output_storage_id,
            configuration=alignment_configuration,
        )
        unknown_intermediate = __import__("copy").deepcopy(alignment_configuration)
        unknown_intermediate["alignment"]["structural_asset_id"] = str(uuid4())
        with pytest.raises(RegistryError, match="Structural Silver artifact"):
            execute_silver(
                assets,
                engine.connect,
                asset_id=source_id,
                output_storage_id=output_storage_id,
                configuration=unknown_intermediate,
            )
        with engine.begin() as connection:
            registered_intermediate = assets.get_asset(connection, intermediate_id)
            assert registered_intermediate is not None
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == intermediate_id)
                .values(relationships=[])
            )
        with pytest.raises(RegistryError, match="does not identify this source"):
            execute_silver(
                assets,
                engine.connect,
                asset_id=source_id,
                output_storage_id=output_storage_id,
                configuration=alignment_configuration,
            )
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == intermediate_id)
                .values(relationships=list(registered_intermediate.relationships))
            )
            stale_integrity = dict(registered_intermediate.integrity)
            stale_integrity["observed_sha256"] = "0" * 64
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == intermediate_id)
                .values(integrity=stale_integrity)
            )
        with pytest.raises(RegistryError, match="processing evidence is inconsistent"):
            execute_silver(
                assets,
                engine.connect,
                asset_id=source_id,
                output_storage_id=output_storage_id,
                configuration=alignment_configuration,
            )
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == intermediate_id)
                .values(integrity=dict(registered_intermediate.integrity))
            )
            other_dataset_id = uuid4()
            Registry().register(
                connection,
                "dataset",
                {
                    "contract_version": "1.0",
                    "id": str(other_dataset_id),
                    "kind": "dataset",
                },
            )
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == intermediate_id)
                .values(dataset_id=other_dataset_id)
            )
        with pytest.raises(RegistryError, match="same-dataset"):
            execute_silver(
                assets,
                engine.connect,
                asset_id=source_id,
                output_storage_id=output_storage_id,
                configuration=alignment_configuration,
            )
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == intermediate_id)
                .values(dataset_id=registered_intermediate.dataset_id)
            )
        repeated = execute_silver(
            assets,
            engine.connect,
            asset_id=source_id,
            output_storage_id=output_storage_id,
            configuration=alignment_configuration,
        )
        assert alignment_configuration == original_configuration
        assert first["asset_id"] == source_id
        assert repeated["asset_id"] == source_id
        assert repeated["reused"] is True
        assert repeated["execution_id"] == first["execution_id"]
        assert first["result"]["structural_asset"]["asset_id"] == str(intermediate_id)
        assert (
            first["result"]["structural_asset"]["sha256"] == structural["result"]["output_sha256"]
        )
        assert intermediate_path.exists()
        assert source.read_bytes() == original
        with engine.connect() as connection:
            output_asset = assets.get_asset(connection, first["output_asset_id"])
            processing = assets.get_processing_execution(connection, first["execution_id"])
        assert output_asset is not None
        assert {item["asset_ref"] for item in output_asset.relationships} == {
            str(source_id),
            str(intermediate_id),
        }
        assert processing is not None
        assert processing["asset_id"] == source_id
        assert (
            processing["result"]["input_sha256"]
            == __import__("hashlib").sha256(original).hexdigest()
        )
        assert processing["result"]["output_sha256"] == output_asset.integrity["observed_sha256"]
        assert (
            processing["result"]["structural_configuration_identity"]
            == structural["result"]["configuration_identity"]
        )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.postgres
@pytest.mark.parametrize("failure", ["database", "publication"])
def test_registered_silver_failure_leaves_no_derived_asset_or_file(
    tmp_path: Path, monkeypatch, failure: str
):
    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        assets, input_id, _, output_storage_id, source, original, configuration = _registered_input(
            tmp_path, engine
        )
        if failure == "database":
            register_asset = AssetRegistry.register_asset

            def fail_derived(self, connection, document):
                if document["role"] == "derived":
                    raise RuntimeError("injected persistence failure")
                return register_asset(self, connection, document)

            monkeypatch.setattr(AssetRegistry, "register_asset", fail_derived)
        else:
            link = os.link
            calls = 0

            def fail_publication(source_path, destination_path, **options):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("injected output publication failure")
                return link(source_path, destination_path, **options)

            monkeypatch.setattr(os, "link", fail_publication)
        with pytest.raises((RuntimeError, OSError)):
            execute_silver(
                assets,
                engine.connect,
                asset_id=input_id,
                output_storage_id=output_storage_id,
                configuration=configuration,
            )
        assert source.read_bytes() == original
        assert not list((tmp_path / "derived" / "silver").glob("*"))
        with engine.connect() as connection:
            rows = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.asset_id == input_id
                    )
                )
                .mappings()
                .all()
            )
            derived_assets = connection.execute(
                select(registry_assets.c.id).where(registry_assets.c.role == "derived")
            ).all()
        assert len(rows) == 1 and rows[0]["status"] == "failed"
        assert derived_assets == []
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


def test_silver_cli_is_exposed():
    from dataris.cli import create_parser

    parsed = create_parser().parse_args(
        [
            "silver",
            "--database-config",
            "db.yml",
            "run",
            "00000000-0000-4000-8000-000000000001",
            "--configuration",
            "silver.yml",
            "--output-storage-id",
            "00000000-0000-4000-8000-000000000002",
        ]
    )
    assert parsed.silver_command == "run"


@pytest.mark.postgres
def test_registered_silver_quality_enforces_storage_allowlist(tmp_path: Path):
    from test_silver import _postgres_engine, _registered_input

    from dataris.local_storage import StorageAccessError

    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        registry, asset_id, storage_id, output_id, _, _, _ = _registered_input(tmp_path, engine)
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == asset_id)
                .values(media_type="application/vnd.apache.parquet")
            )
        transformed = execute_silver(
            registry,
            engine.connect,
            asset_id=asset_id,
            output_storage_id=output_id,
            configuration={
                "contract_version": "1.0",
                "kind": "silver_transformation",
                "columns": [{"source": "code", "name": "code", "type": "string"}],
            },
        )
        parquet_id = transformed["output_asset_id"]
        with pytest.raises(StorageAccessError, match="not authorized"):
            assess_registered_silver(
                registry,
                engine.connect,
                asset_id=parquet_id,
                evidence_storage_id=output_id,
                configuration={
                    "contract_version": "1.0",
                    "kind": "silver_quality",
                    "policy_ref": "urn:test:allowlist",
                    "policy_version": "1",
                    "rules": [{"rule_ref": "required-code", "kind": "required", "target": "code"}],
                },
                allowed_storage_ids={uuid4()},
            )
        result = assess_registered_silver(
            registry,
            engine.connect,
            asset_id=parquet_id,
            evidence_storage_id=output_id,
            configuration={
                "contract_version": "1.0",
                "kind": "silver_quality",
                "policy_ref": "urn:test:allowlist",
                "policy_version": "1",
                "rules": [{"rule_ref": "required-code", "kind": "required", "target": "code"}],
            },
            allowed_storage_ids={output_id},
        )
        assert result["result"] == "pass"
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


def test_silver_quality_checks_arrow_schema_nulls_uniqueness_and_ranges(tmp_path: Path):
    from dataris.quality import AssessmentContext, QualityRule
    from dataris.silver_quality import _assess_table, _parquet_rule

    table = __import__("pyarrow").table({"code": ["001", "001", None], "value": [1, 4, 12]})
    context = AssessmentContext("asset", "00000000-0000-4000-8000-000000000001", "1", "test", "1")
    unique = _assess_table(table, [QualityRule("unique-code", "unique", "code")], context, {})[0]
    required = _assess_table(
        table, [QualityRule("required-code", "required", "code")], context, {}
    )[0]
    bounded = _assess_table(
        table,
        [QualityRule("value-range", "numeric_range", "value", {"minimum": 0, "maximum": 10})],
        context,
        {},
    )[0]
    assert (unique["result"], unique["scope"]["violation_count"]) == ("fail", 1)
    assert (required["result"], required["scope"]["violation_count"]) == ("fail", 1)
    assert (bounded["result"], bounded["scope"]["violation_count"]) == ("fail", 1)

    parquet = tmp_path / "schema.parquet"
    pq.write_table(table, parquet)
    with pq.ParquetFile(parquet) as source:
        schema_rule = QualityRule("schema", "schema_conformity")
        result, examples = _parquet_rule(
            source,
            source.schema_arrow,
            schema_rule,
            context,
            3,
            {"output_schema": {"fields": [{"name": "code", "type": "string", "nullable": False}]}},
        )
    assert result["result"] == "fail"
    assert examples == [{"field": "code", "issue": "nullable_schema"}]


def test_reference_alignment_preserves_identifiers_and_reports_duplicate_keys(tmp_path: Path):
    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(
        __import__("pyarrow").Table.from_pylist(
            [{"code": "0012", "name": "Alpha"}, {"code": "9999", "name": "Else"}]
        ),
        source,
    )
    reference = __import__("pyarrow").Table.from_pylist(
        [
            {"identifier": "0012", "label": "Alpha", "aliases": ["First"]},
            {"identifier": "0012", "label": "Alpha duplicate", "aliases": []},
        ]
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:codes:v1",
            "authority": "urn:authority:test",
            "provenance": "urn:provenance:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "identifier",
                    "method": "identifier",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical_id",
                }
            ],
        },
    }
    result = align_reference(source, output, configuration, [reference])
    table = pq.read_table(output)
    assert table.column("code").to_pylist() == ["0012", "9999"]
    assert table.column("canonical_id").to_pylist() == [None, None]
    assert table.column("canonical_id_outcome").to_pylist() == ["ambiguous match", "unmatched"]
    assert result["alignment_counts"] == {"ambiguous match": 1, "unmatched": 1}
    assert len(result["alignment_evidence"]) == 2


def test_alignment_indexes_are_order_independent_and_alias_collisions_are_ambiguous(tmp_path: Path):
    source = tmp_path / "input.parquet"
    pq.write_table(
        __import__("pyarrow").Table.from_pylist([{"code": "0012"}, {"code": "x"}]), source
    )
    rows = [
        {"identifier": "0012", "label": "Alpha", "aliases": ["x"]},
        {"identifier": "0013", "label": "Beta", "aliases": ["x"]},
    ]
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:source:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "alias",
                    "method": "alias",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical",
                    "candidate_limit": 10,
                }
            ],
        },
    }
    outcomes = []
    evidence_candidates = []
    for position, ordered in enumerate((rows, list(reversed(rows)))):
        target = tmp_path / f"aligned-{position}.parquet"
        result = align_reference(
            source, target, configuration, [__import__("pyarrow").Table.from_pylist(ordered)]
        )
        outcomes.append(result["alignment_counts"])
        evidence_candidates.append(result["alignment_evidence"][0]["candidate_ids"])
        table = pq.read_table(target)
        assert table.column("canonical").to_pylist() == [None, None]
        assert table.column("code").to_pylist() == ["0012", "x"]
        assert table.column("canonical_outcome").to_pylist() == ["unmatched", "ambiguous match"]
        assert result["alignment_evidence"][0]["record_ordinal"] == 1
    assert outcomes[0] == outcomes[1]
    assert evidence_candidates[0] == evidence_candidates[1]


@pytest.mark.parametrize(
    (
        "method",
        "source_values",
        "reference_rows",
        "reference_fields",
        "expected_id",
        "expected_status",
    ),
    [
        (
            "identifier",
            ["0012"],
            [{"identifier": "0012", "label": "Alpha", "aliases": []}],
            {},
            "0012",
            "exact match",
        ),
        (
            "label",
            ["alpha"],
            [{"identifier": "0012", "label": "Alpha", "aliases": []}],
            {},
            None,
            "candidate match",
        ),
        (
            "alias",
            ["a"],
            [{"identifier": "0012", "label": "Alpha", "aliases": ["a"]}],
            {},
            None,
            "candidate match",
        ),
        (
            "crosswalk",
            ["external"],
            [
                {
                    "identifier": "0012",
                    "label": "Alpha",
                    "external": "external",
                    "predicate": "exact",
                    "aliases": [],
                }
            ],
            {"key_columns": ["external"], "mapping_predicate_column": "predicate"},
            "0012",
            "exact match",
        ),
        (
            "composite",
            ["SE", "0012"],
            [
                {
                    "identifier": "0012",
                    "label": "Alpha",
                    "country": "SE",
                    "local_code": "0012",
                    "aliases": [],
                }
            ],
            {"key_columns": ["country", "local_code"]},
            "0012",
            "exact match",
        ),
    ],
)
def test_alignment_methods_have_distinct_supported_semantics(
    tmp_path: Path,
    method,
    source_values,
    reference_rows,
    reference_fields,
    expected_id,
    expected_status,
):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "left": source_values[0],
                    **({"right": source_values[1]} if len(source_values) > 1 else {}),
                }
            ]
        ),
        source,
    )
    reference = pa.Table.from_pylist(reference_rows)
    reference_columns = ["left", "right"] if len(source_values) > 1 else ["left"]
    rule = {
        "rule_id": method,
        "method": method,
        "source_columns": reference_columns,
        "reference_index": 0,
        "output_column": "canonical",
    }
    if method == "composite":
        rule["reference_key_columns"] = reference_fields["key_columns"]
    specification = {
        "asset_id": "00000000-0000-4000-8000-000000000001",
        "version": "2026",
        "namespace": "urn:scb:regions",
        "id_column": "identifier",
        "label_column": "label",
        "aliases_column": "aliases",
        **reference_fields,
    }
    result = align_reference(
        source,
        output,
        {
            "contract_version": "1.0",
            "kind": "silver_reference_alignment",
            "columns": [{"source": "left", "name": "left", "type": "string"}],
            "alignment": {
                "rule_id": "urn:rule:test",
                "authority": "urn:scb",
                "provenance": "urn:scb:2026",
                "references": [specification],
                "rules": [rule],
                "max_evidence_rows": 0,
            },
        },
        [reference],
    )
    table = pq.read_table(output)
    assert table.column("canonical").to_pylist() == [expected_id]
    assert table.column("canonical_outcome").to_pylist() == [expected_status]
    assert result["alignment_counts"] == {expected_status: 1}
    assert result["alignment_evidence"] == []


def test_alignment_conflicts_are_never_hidden_by_candidate_limit(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "source-x"}]), source)
    reference = pa.Table.from_pylist(
        [
            {"identifier": "7", "label": "A", "predicate": "exact", "aliases": []},
            {"identifier": "8", "label": "B", "predicate": "exact", "aliases": []},
        ]
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                    "key_columns": ["lookup"],
                    "mapping_predicate_column": "predicate",
                }
            ],
            "rules": [
                {
                    "rule_id": "xwalk",
                    "method": "crosswalk",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "reference_key_columns": ["lookup"],
                    "output_column": "canonical",
                    "candidate_limit": 1,
                }
            ],
        },
    }
    reference = pa.Table.from_pylist(
        [{**row, "lookup": "source-x"} for row in reference.to_pylist()]
    )
    result = align_reference(source, output, configuration, [reference])
    table = pq.read_table(output)
    assert table.column("canonical").to_pylist() == [None]
    assert table.column("canonical_outcome").to_pylist() == ["ambiguous match"]
    assert result["alignment_counts"] == {"ambiguous match": 1}


def test_scoped_label_match_remains_candidate_only(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"name": "Springfield"}]), source)
    reference = pa.Table.from_pylist(
        [
            {
                "identifier": "north-1",
                "label": "Springfield",
                "aliases": [],
                "region": "north",
            },
            {
                "identifier": "south-1",
                "label": "Springfield",
                "aliases": [],
                "region": "south",
            },
        ]
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "name", "name": "name", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:scoped-label",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                    "scope_column": "region",
                }
            ],
            "rules": [
                {
                    "rule_id": "springfield",
                    "method": "label",
                    "source_columns": ["name"],
                    "reference_index": 0,
                    "scope": "north",
                    "output_column": "canonical",
                }
            ],
        },
    }
    result = align_reference(source, output, configuration, [reference])
    table = pq.read_table(output)
    assert table.column("canonical").to_pylist() == [None]
    assert table.column("canonical_outcome").to_pylist() == ["candidate match"]
    assert result["alignment_counts"] == {"candidate match": 1}


def test_alignment_evidence_tracks_multiline_csv_records_after_rejects_and_duplicates(
    tmp_path: Path,
):
    import pyarrow as pa

    source = tmp_path / "multiline.csv"
    structural, aligned = tmp_path / "structural.parquet", tmp_path / "aligned.parquet"
    original = (
        b"preamble\ncode,score,label\n"
        b'A,1,first\nB,not-an-integer,rejected\nA,1,first\nC,2,third\nD,3,"multi\nline"\n'
    )
    source.write_bytes(original)
    structural_result = transform_csv(
        source,
        structural,
        {
            "contract_version": "1.0",
            "kind": "silver_transformation",
            "skip_rows": 1,
            "batch_size": 1,
            "invalid_records": "reject",
            "duplicate_policy": "drop_exact",
            "columns": [
                {"source": "code", "name": "code", "type": "string"},
                {"source": "score", "name": "score", "type": "int64"},
                {"source": "label", "name": "label", "type": "string"},
            ],
        },
    )
    assert structural_result["input_rows"] == 5
    assert structural_result["rejected_rows"] == 1
    assert structural_result["duplicate_rows"] == 1
    table = pq.read_table(structural)
    assert table.column("__dataris_source_record_ordinal").to_pylist() == [1, 4, 5]
    assert table.column("__dataris_source_line_start").to_pylist() == [3, 6, 7]
    assert table.column("__dataris_source_line_end").to_pylist() == [3, 6, 8]

    reference = pa.Table.from_pylist(
        [
            {"identifier": "A", "label": "Alpha", "aliases": []},
            {"identifier": "C", "label": "Charlie", "aliases": []},
        ]
    )
    result = align_reference(
        structural,
        aligned,
        {
            "contract_version": "1.0",
            "kind": "silver_reference_alignment",
            "columns": [],
            "alignment": {
                "rule_id": "urn:rule:multiline-evidence",
                "authority": "urn:authority:test",
                "provenance": "urn:reference:test",
                "references": [
                    {
                        "asset_id": "00000000-0000-4000-8000-000000000001",
                        "version": "1",
                        "namespace": "urn:test",
                        "id_column": "identifier",
                        "label_column": "label",
                        "aliases_column": "aliases",
                    }
                ],
                "rules": [
                    {
                        "rule_id": "identifier",
                        "method": "identifier",
                        "source_columns": ["code"],
                        "reference_index": 0,
                        "output_column": "canonical",
                    }
                ],
            },
        },
        [reference],
    )
    assert result["alignment_counts"] == {"exact match": 2, "unmatched": 1}
    assert result["alignment_evidence"] == [
        {
            "record_ordinal": 5,
            "source_record_kind": "csv_data_record",
            "source_line_start": 7,
            "source_line_end": 8,
            "rule_id": "identifier",
            "status": "unmatched",
            "source_values": ["D"],
            "candidate_ids": [],
        }
    ]
    assert source.read_bytes() == original


def test_reference_enrichment_requires_exact_identity(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "0012"}]), source)
    reference = pa.Table.from_pylist(
        [{"identifier": "0012", "label": "Alpha", "aliases": ["A"], "population": "100"}]
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "id",
                    "method": "identifier",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical",
                }
            ],
            "enrichment_columns": [
                {
                    "reference_index": 0,
                    "source_column": "population",
                    "output_column": "reference_population",
                }
            ],
        },
    }
    align_reference(source, output, configuration, [reference])
    assert pq.read_table(output).column("reference_population").to_pylist() == ["100"]
    configuration["alignment"]["rules"][0]["method"] = "label"
    source.unlink()
    pq.write_table(pa.Table.from_pylist([{"code": "alpha"}]), source)
    align_reference(source, output.with_name("candidate.parquet"), configuration, [reference])
    assert pq.read_table(output.with_name("candidate.parquet")).column(
        "reference_population"
    ).to_pylist() == [None]


def test_alignment_evidence_ordinals_cross_batches_and_duplicate_records(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "missing"}] * 3), source, row_group_size=1)
    reference = pa.Table.from_pylist([{"identifier": "0012", "label": "Alpha", "aliases": []}])
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "batch_size": 1,
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "id",
                    "method": "identifier",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical",
                }
            ],
        },
    }
    result = align_reference(source, output, configuration, [reference])
    assert [item["record_ordinal"] for item in result["alignment_evidence"]] == [1, 2, 3]
    assert all(item["source_record_kind"] == "parquet_row" for item in result["alignment_evidence"])
    assert result["alignment_counts"] == {"unmatched": 3}


def test_alignment_evidence_cap_preserves_aggregate_counts(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "missing"}] * 3), source)
    reference = pa.Table.from_pylist([{"identifier": "0012", "label": "Alpha", "aliases": []}])
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "max_evidence_rows": 1,
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "id",
                    "method": "identifier",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical",
                }
            ],
        },
    }
    result = align_reference(source, output, configuration, [reference])
    assert result["alignment_counts"] == {"unmatched": 3}
    assert len(result["alignment_evidence"]) == 1
    assert result["alignment_evidence_omitted"] == 2


def test_identical_reference_duplicates_are_one_fact_and_namespace_is_isolated(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "0012"}]), source)
    row = {"identifier": "0012", "label": "Alpha", "aliases": [], "namespace": "urn:test"}
    reference = pa.Table.from_pylist([row, row, {**row, "namespace": "urn:other"}])
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "id",
                    "method": "identifier",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical",
                }
            ],
        },
    }
    align_reference(source, output, configuration, [reference])
    table = pq.read_table(output)
    assert table.column("canonical").to_pylist() == ["0012"]
    assert table.column("code").to_pylist() == ["0012"]
    assert table.column("canonical_outcome").to_pylist() == ["exact match"]


def test_reference_namespace_mismatch_is_unmatched(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "0012"}]), source)
    reference = pa.Table.from_pylist(
        [{"identifier": "0012", "label": "Alpha", "aliases": [], "namespace": "urn:other"}]
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "id",
                    "method": "identifier",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical",
                }
            ],
        },
    }
    align_reference(source, output, configuration, [reference])
    table = pq.read_table(output)
    assert table.column("canonical").to_pylist() == [None]
    assert table.column("canonical_outcome").to_pylist() == ["unmatched"]


def test_reference_index_limit_fails_before_output_creation(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "0012"}]), source)
    reference = pa.Table.from_pylist([{"identifier": "0012", "label": "Alpha", "aliases": []}])
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "max_index_bytes": 1,
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                }
            ],
            "rules": [
                {
                    "rule_id": "id",
                    "method": "identifier",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "output_column": "canonical",
                }
            ],
        },
    }
    with pytest.raises(ValueError, match="capacity limit"):
        align_reference(source, output, configuration, [reference])
    assert not output.exists()


def test_approximate_crosswalk_is_not_confirmed_identity(tmp_path: Path):
    import pyarrow as pa

    source, output = tmp_path / "input.parquet", tmp_path / "aligned.parquet"
    pq.write_table(pa.Table.from_pylist([{"code": "external"}]), source)
    reference = pa.Table.from_pylist(
        [
            {
                "identifier": "0012",
                "label": "Alpha",
                "external": "external",
                "predicate": "approximate",
                "aliases": [],
            }
        ]
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [{"source": "code", "name": "code", "type": "string"}],
        "alignment": {
            "rule_id": "urn:rule:test",
            "authority": "urn:authority:test",
            "provenance": "urn:reference:test",
            "references": [
                {
                    "asset_id": "00000000-0000-4000-8000-000000000001",
                    "version": "1",
                    "namespace": "urn:test",
                    "id_column": "identifier",
                    "label_column": "label",
                    "aliases_column": "aliases",
                    "key_columns": ["external"],
                    "mapping_predicate_column": "predicate",
                }
            ],
            "rules": [
                {
                    "rule_id": "xwalk",
                    "method": "crosswalk",
                    "source_columns": ["code"],
                    "reference_index": 0,
                    "reference_key_columns": ["external"],
                    "output_column": "canonical",
                }
            ],
        },
    }
    align_reference(source, output, configuration, [reference])
    table = pq.read_table(output)
    assert table.column("canonical").to_pylist() == [None]
    assert table.column("canonical_outcome").to_pylist() == ["unmatched"]


@pytest.mark.postgres
def test_silver_acceptance_persists_only_complete_matching_evidence(tmp_path: Path):
    engine, raw_engine, schema = _postgres_engine(tmp_path)
    try:
        registry, asset_id, _, output_storage, _, _, configuration = _registered_input(
            tmp_path, engine
        )
        source_id = asset_id
        result = execute_silver(
            registry,
            engine.connect,
            asset_id=source_id,
            output_storage_id=output_storage,
            configuration=configuration,
        )
        accepted_id = result["output_asset_id"]
        quality = assess_registered_silver(
            registry,
            engine.connect,
            asset_id=accepted_id,
            evidence_storage_id=output_storage,
            configuration={
                "contract_version": "1.0",
                "kind": "silver_quality",
                "policy_ref": "urn:test:quality",
                "policy_version": "1",
                "input_asset_id": str(source_id),
                "rules": [
                    {
                        "rule_ref": "code-is-string",
                        "kind": "type",
                        "target": "code",
                        "parameters": {"type": "string"},
                    }
                ],
            },
        )
        evidence_id = UUID(quality["assessment_asset_id"])
        policy = {
            "layer": "Silver",
            "policy_ref": "urn:test:acceptance",
            "policy_version": "1",
            "scope": "project_fitness",
            "project_ref": "30000000-0000-4000-8000-000000000001",
            "required_quality_rules": ["code-is-string"],
        }
        decision = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=evidence_id,
            policy=policy,
        )
        assert decision["decision"] == "accepted", (
            decision["reason"],
            decision["evidence"]["quality_assessments"],
        )
        with engine.connect() as connection:
            retrieved = get_acceptance_decision(connection, UUID(decision["acceptance_id"]))
        assert retrieved == decision
        assert (
            evaluate_silver_acceptance(
                registry,
                engine.connect,
                asset_id=accepted_id,
                execution_id=result["execution_id"],
                quality_evidence_id=evidence_id,
                policy=policy,
            )
            == decision
        )
        blocked = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=evidence_id,
            policy={**policy, "policy_version": "2"},
        )
        assert blocked["decision"] == "accepted"
        assert blocked["acceptance_id"] != decision["acceptance_id"]
        moved = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=evidence_id,
            policy={**policy, "project_ref": "30000000-0000-4000-8000-000000000002"},
        )
        assert moved["decision"] == "accepted"
        assert moved["acceptance_id"] not in {decision["acceptance_id"], blocked["acceptance_id"]}
        assert moved["project_ref"] == "30000000-0000-4000-8000-000000000002"
        changed_reference = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=evidence_id,
            policy={
                **policy,
                "reference_dependencies": ["asset:30000000-0000-4000-8000-000000000004"],
            },
        )
        assert changed_reference["decision"] == "accepted"
        assert changed_reference["fingerprint"] != decision["fingerprint"]
        missing = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=None,
            policy=policy,
        )
        assert missing["decision"] == "not_assessed"
        mismatched_execution = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=UUID("30000000-0000-4000-8000-000000000003"),
            quality_evidence_id=evidence_id,
            policy=policy,
        )
        assert mismatched_execution["decision"] == "not_assessed"
        with pytest.raises(ValueError, match="distinct"):
            evaluate_silver_acceptance(
                registry,
                engine.connect,
                asset_id=accepted_id,
                execution_id=result["execution_id"],
                quality_evidence_id=evidence_id,
                policy={**policy, "required_quality_rules": ["code-is-string"] * 2},
            )
        with engine.connect() as connection:
            rows = (
                connection.execute(
                    select(layer_acceptance_decisions.c.decision).where(
                        layer_acceptance_decisions.c.asset_id == accepted_id
                    )
                )
                .scalars()
                .all()
            )
            assert len(rows) == 6
        path = tmp_path / "derived" / "silver-quality" / Path(quality["relative_path"]).name
        path.write_bytes(path.read_bytes() + b" ")
        failed = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=evidence_id,
            policy=policy,
        )
        assert failed["decision"] == "not_assessed"
        assert "quality_evidence_missing" in failed["reason"]

        quality_path = tmp_path / "derived" / "silver-quality" / Path(quality["relative_path"]).name
        evidence_document = json.loads(quality_path.read_text(encoding="utf-8"))
        evidence_document["assessments"][0]["result"] = "fail"
        quality_path.write_text(json.dumps(evidence_document), encoding="utf-8")
        fail_integrity = hashlib.sha256(quality_path.read_bytes()).hexdigest()
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == evidence_id)
                .values(
                    integrity={
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": fail_integrity,
                        "observed_byte_size": quality_path.stat().st_size,
                    },
                    byte_size=quality_path.stat().st_size,
                )
            )
            connection.execute(
                update(asset_locations)
                .where(asset_locations.c.asset_id == evidence_id)
                .values(
                    verification={
                        "observed_sha256": fail_integrity,
                        "observed_byte_size": quality_path.stat().st_size,
                    },
                    integrity_status="verified",
                )
            )
        rejected = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=evidence_id,
            policy=policy,
        )
        assert rejected["decision"] == "rejected"
        assert "quality_requirement_not_passing:code-is-string" in rejected["reason"]

        evidence_document["assessments"][0]["result"] = "unknown"
        evidence_document["assessments"][0]["execution"] = "skipped"
        evidence_document["assessments"][0]["applicability"] = "not_applicable"
        quality_path.write_text(json.dumps(evidence_document), encoding="utf-8")
        unknown_integrity = hashlib.sha256(quality_path.read_bytes()).hexdigest()
        with engine.begin() as connection:
            connection.execute(
                update(registry_assets)
                .where(registry_assets.c.id == evidence_id)
                .values(
                    integrity={
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": unknown_integrity,
                        "observed_byte_size": quality_path.stat().st_size,
                    },
                    byte_size=quality_path.stat().st_size,
                )
            )
            connection.execute(
                update(asset_locations)
                .where(asset_locations.c.asset_id == evidence_id)
                .values(
                    verification={
                        "observed_sha256": unknown_integrity,
                        "observed_byte_size": quality_path.stat().st_size,
                    },
                    integrity_status="verified",
                )
            )
        undecided = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=accepted_id,
            execution_id=result["execution_id"],
            quality_evidence_id=evidence_id,
            policy={**policy, "policy_version": "3"},
        )
        assert undecided["decision"] == "not_assessed"
        assert "quality_requirement_insufficient:code-is-string" in undecided["reason"]
    finally:
        engine.dispose()
        with raw_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        raw_engine.dispose()
