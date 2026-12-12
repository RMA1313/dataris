from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING
from uuid import uuid4

import pyarrow.parquet as pq
import pytest
from sqlalchemy import create_engine, select, text

from dataris.asset_registry import AssetRegistry
from dataris.local_storage import register_existing_file
from dataris.registry import Registry, processing_executions
from dataris.registry import assets as registry_assets
from dataris.silver import execute_silver, transform_csv

if TYPE_CHECKING:
    from pathlib import Path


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
    return assets, asset.id, output_storage_id, source, original, configuration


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
        assets, input_id, output_storage_id, source, original, configuration = _registered_input(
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
@pytest.mark.parametrize("failure", ["database", "publication"])
def test_registered_silver_failure_leaves_no_derived_asset_or_file(
    tmp_path: Path, monkeypatch, failure: str
):
    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        assets, input_id, output_storage_id, source, original, configuration = _registered_input(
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
