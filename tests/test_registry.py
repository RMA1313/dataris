from __future__ import annotations

import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from dataris.registry import (
    IdentityConflictError,
    Registry,
    RegistryError,
    RegistryValidationError,
    external_identifiers,
    registry_metadata_for_schema,
    source_datasets,
)

pytestmark = pytest.mark.postgres

if TYPE_CHECKING:
    from pathlib import Path

    from sqlalchemy.engine import Connection


def _postgres_engine(tmp_path: Path):
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    engine = create_engine(dsn, pool_size=5, max_overflow=5)
    schema = f"registry_test_{uuid4().hex}"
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
    command = [sys.executable, "-m", "alembic", "-c", "src/dataris/migrations/alembic.ini"]
    result = subprocess.run(
        command + ["upgrade", "head"], env=environment, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return engine.execution_options(schema_translate_map={None: schema}), engine, schema


def _dataset(
    identity: str, name: str | None = None, external_ids: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    result: dict[str, Any] = {"contract_version": "1.0", "id": identity, "kind": "dataset"}
    if name is not None:
        result["aliases"] = [name]
    if external_ids:
        result["external_ids"] = external_ids
    return result


def _collector(identity: str) -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "id": identity,
        "kind": "collector",
        "name": "FAOSTAT API",
        "version": "git:synthetic-1",
        "acquisition_methods": ["api"],
        "entry_point": "dataris.synthetic:collect",
        "config_schema": "urn:synthetic:faostat-config",
        "input_boundary": "request scope",
        "output_boundary": "source artifacts",
        "preservation": {"source_artifacts": True, "acquisition_evidence": True},
    }


def _source(
    identity: str, collector_id: str, dataset_ids: list[str], *, name: str = "FAOSTAT synthetic"
) -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "id": identity,
        "kind": "source",
        "name": name,
        "access_locations": ["https://example.test/faostat"],
        "access_method": "api",
        "datasets": [{"id": dataset_id} for dataset_id in dataset_ids],
        "collector": {"id": collector_id, "version": "git:synthetic-1"},
        "refresh": {"policy": "manual"},
        "acquisition_strategy": "full",
        "enabled": True,
    }


def _clean_registry(connection: Connection) -> None:
    for table in reversed(registry_metadata_for_schema().sorted_tables):
        connection.execute(table.delete())


def test_register_retrieve_external_lookup_pagination_update_and_idempotency(
    tmp_path: Path,
) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    publisher_id = "550e8400-e29b-41d4-a716-446655440010"
    dataset_id = "550e8400-e29b-41d4-a716-446655440011"
    collector_id = "550e8400-e29b-41d4-a716-446655440012"
    source_id = "550e8400-e29b-41d4-a716-446655440013"
    external = {"scheme": "https://registry.example.org/datasets", "value": "eurostat:demo"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            publisher = {"contract_version": "1.0", "id": publisher_id, "kind": "publisher"}
            registry.register(connection, "publisher", publisher)
            registry.register(
                connection,
                "dataset",
                _dataset(dataset_id, "Eurostat synthetic", [external]),
                verified_external_ids=[external],
            )
            registry.register(connection, "collector", _collector(collector_id))
            source = _source(source_id, collector_id, [dataset_id])
            first = registry.register(connection, "source", source)
            second = registry.register(connection, "source", source)
            assert first.id == second.id == UUID(source_id)
            assert registry.get(connection, "source", UUID(source_id)) == first
            assert registry.by_verified_external_id(
                connection, "dataset", external["scheme"], external["value"]
            ).id == UUID(dataset_id)
            assert (
                registry.by_verified_external_id(
                    connection, "dataset", "https://unverified.example", "x"
                )
                is None
            )
            assert [record.id for record in registry.list(connection, "dataset", limit=1)] == [
                UUID(dataset_id)
            ]
            updated = registry.update_descriptive_metadata(
                connection,
                "source",
                UUID(source_id),
                name="FAOSTAT (reviewed)",
                description="Synthetic test record",
            )
            assert updated.name == "FAOSTAT (reviewed)"
            assert updated.id == UUID(source_id)
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_external_identifier_conflict_and_invalid_reference_are_explicit(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    identifier = {"scheme": "https://authority.example/records", "value": "same-record"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(
                connection,
                "dataset",
                _dataset("550e8400-e29b-41d4-a716-446655440021"),
                verified_external_ids=[identifier],
            )
        with pytest.raises(IdentityConflictError), engine.begin() as connection:
            registry.register(
                connection,
                "dataset",
                _dataset("550e8400-e29b-41d4-a716-446655440022"),
                verified_external_ids=[identifier],
            )
        with (
            pytest.raises(RegistryError, match="Unknown dataset reference"),
            engine.begin() as connection,
        ):
            registry.register(
                connection,
                "collector",
                _collector("550e8400-e29b-41d4-a716-446655440024"),
            )
            registry.register(
                connection,
                "source",
                _source(
                    "550e8400-e29b-41d4-a716-446655440023",
                    "550e8400-e29b-41d4-a716-446655440024",
                    ["550e8400-e29b-41d4-a716-446655440025"],
                ),
            )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_conflict_rolls_back_registration_and_secret_values_are_rejected(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    identity = "550e8400-e29b-41d4-a716-446655440031"
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(connection, "dataset", _dataset(identity))
            registry.register(
                connection,
                "collector",
                _collector("550e8400-e29b-41d4-a716-446655440032"),
            )
        with pytest.raises(IdentityConflictError), engine.begin() as connection:
            registry.register(
                connection,
                "source",
                _source(identity, "550e8400-e29b-41d4-a716-446655440032", []),
            )
        with engine.connect() as connection:
            assert registry.get(connection, "source", UUID(identity)) is None
        with (
            pytest.raises(RegistryValidationError, match="Secret-bearing"),
            engine.begin() as connection,
        ):
            registry.register(
                connection,
                "source",
                {
                    **_source(
                        "550e8400-e29b-41d4-a716-446655440033",
                        "550e8400-e29b-41d4-a716-446655440034",
                        [],
                    ),
                    "collector_config": {"api_token": "synthetic-secret"},
                },
            )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_concurrent_verified_registration_creates_one_entity(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    barrier = threading.Barrier(2)
    identity = "550e8400-e29b-41d4-a716-446655440041"
    identifier = {"scheme": "https://authority.example/records", "value": "shared"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)

        def register() -> UUID:
            barrier.wait(timeout=10)
            with engine.begin() as connection:
                return registry.register(
                    connection, "dataset", _dataset(identity), verified_external_ids=[identifier]
                ).id

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: register(), range(2)))
        assert results == [UUID(identity), UUID(identity)]
        with engine.connect() as connection:
            assert registry.get(connection, "dataset", UUID(identity)) is not None
            count = connection.execute(
                external_identifiers.select()
                .with_only_columns(external_identifiers.c.scheme)
                .where(
                    external_identifiers.c.scheme == identifier["scheme"],
                    external_identifiers.c.value == identifier["value"],
                )
            ).scalar_one_or_none()
            assert count == identifier["scheme"]
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_foreign_keys_and_pagination_bounds_are_enforced(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    try:
        with engine.connect() as connection:
            assert source_datasets.name in inspect(connection).get_table_names(schema=schema)
        with pytest.raises(ValueError, match="Pagination"), engine.connect() as connection:
            registry.list(connection, "dataset", limit=201)
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                source_datasets.insert().values(
                    source_id=UUID("550e8400-e29b-41d4-a716-446655440051"),
                    dataset_id=UUID("550e8400-e29b-41d4-a716-446655440052"),
                )
            )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()
