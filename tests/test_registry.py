from __future__ import annotations

import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError

from dataris.registry import (
    IdentityConflictError,
    Registry,
    RegistryError,
    RegistryValidationError,
    dataset_releases,
    dataset_snapshots,
    distributions,
    external_identifiers,
    registry_identities,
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
    if engine.url.password is not None:
        environment["DATARIS_TEST_PASSWORD"] = engine.url.password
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


def test_identity_resolution_exact_candidates_conflicts_and_read_only(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    first_id = UUID("550e8400-e29b-41d4-a716-446655440091")
    second_id = UUID("550e8400-e29b-41d4-a716-446655440092")
    shared_title = "FAOSTAT: Cereal production"
    eurostat_id = {"scheme": "https://ec.europa.eu/eurostat/dataset", "value": "demo_a"}
    fao_id = {"scheme": "https://www.fao.org/faostat/identifier", "value": "demo_b"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(
                connection,
                "dataset",
                _dataset(str(first_id)),
                verified_external_ids=[eurostat_id, fao_id],
                original_metadata={
                    "publisher": "FAO",
                    "source": "FAOSTAT",
                    "endpoint": "https://example.test/a?lang=en",
                },
            )
            registry.update_descriptive_metadata(connection, "dataset", first_id, name=shared_title)
            registry.register(
                connection,
                "dataset",
                _dataset(str(second_id)),
                original_metadata={
                    "publisher": "Eurostat",
                    "source": "Eurostat",
                    "endpoint": "https://example.test/a?lang=fr",
                },
            )
            assert (
                registry.resolve_identity(connection, "dataset", identity=first_id).outcome
                == "exact"
            )
            by_ids = registry.resolve_identity(
                connection, "dataset", external_ids=[eurostat_id, fao_id]
            )
            assert by_ids.outcome == "exact" and by_ids.entity.id == first_id
            assert len(by_ids.matched_identifiers) == 2
            candidate = registry.resolve_identity(connection, "dataset", name=shared_title)
            assert candidate.outcome == "candidate" and candidate.entity is None
            assert candidate.candidates[0].reasons == ("name",)
            assert {item.entity.id for item in candidate.candidates} == {first_id}
            endpoint_candidate = registry.resolve_identity(
                connection, "dataset", endpoint="https://example.test/a?lang=en"
            )
            assert endpoint_candidate.outcome == "candidate"
            assert {item.entity.id for item in endpoint_candidate.candidates} == {first_id}
            assert registry.resolve_identity(connection, "dataset", name="absent").outcome == "none"
            assert (
                registry.resolve_identity(connection, "source", external_ids=[eurostat_id]).outcome
                == "none"
            )
            unverified_id = {
                "scheme": "https://unverified.example/records",
                "value": "demo_c",
            }
            registry.register(
                connection,
                "dataset",
                _dataset("550e8400-e29b-41d4-a716-446655440093", external_ids=[unverified_id]),
            )
            before = connection.execute(select(registry_identities.c.id)).all()
            assert (
                registry.resolve_identity(
                    connection, "dataset", external_ids=[unverified_id]
                ).outcome
                == "none"
            )
            assert (
                registry.resolve_identity(
                    connection, "dataset", external_ids=[eurostat_id], identity=second_id
                ).outcome
                == "conflict"
            )
            assert connection.execute(select(registry_identities.c.id)).all() == before
            with pytest.raises(IdentityConflictError):
                registry.register(
                    connection,
                    "dataset",
                    _dataset(str(second_id)),
                    verified_external_ids=[eurostat_id],
                )
            with pytest.raises(IdentityConflictError):
                registry.register(
                    connection,
                    "dataset",
                    _dataset("550e8400-e29b-41d4-a716-446655440094"),
                    verified_external_ids=[eurostat_id],
                )
            assert (
                registry.get(connection, "dataset", UUID("550e8400-e29b-41d4-a716-446655440094"))
                is None
            )
            with pytest.raises(ValueError, match="Candidate limit"):
                registry.resolve_identity(connection, "dataset", name=shared_title, limit=51)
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


@pytest.mark.parametrize("kind", ["release", "snapshot", "distribution"])
def test_concurrent_dataset_version_registration_is_idempotent(tmp_path: Path, kind: str) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    dataset_id = UUID("550e8400-e29b-41d4-a716-446655440081")
    identity = UUID("550e8400-e29b-41d4-a716-446655440082")
    collector_id = "550e8400-e29b-41d4-a716-446655440083"
    source_id = "550e8400-e29b-41d4-a716-446655440084"
    documents = {
        "release": {"id": identity, "dataset_id": dataset_id, "version": "synthetic-v1"},
        "snapshot": {
            "id": identity,
            "dataset_id": dataset_id,
            "observed_at": "2026-04-01T00:00:00Z",
        },
        "distribution": {
            "id": identity,
            "dataset_id": dataset_id,
            "access_url": "https://example.test/synthetic.csv",
        },
    }
    barrier = threading.Barrier(2)
    try:
        with engine.begin() as connection:
            registry.register(connection, "dataset", _dataset(str(dataset_id)))
            if kind == "distribution":
                registry.register(connection, "collector", _collector(collector_id))
                registry.register(
                    connection, "source", _source(source_id, collector_id, [str(dataset_id)])
                )
                documents[kind]["source_id"] = UUID(source_id)

        def register():
            barrier.wait(timeout=10)
            with engine.begin() as connection:
                method = {
                    "release": registry.register_release,
                    "snapshot": registry.register_snapshot,
                    "distribution": registry.register_distribution,
                }[kind]
                return method(connection, documents[kind]).id

        with ThreadPoolExecutor(max_workers=2) as executor:
            assert list(executor.map(lambda _: register(), range(2))) == [identity, identity]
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


def test_dataset_version_registry_preserves_releases_snapshots_and_distributions(
    tmp_path: Path,
) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    dataset_id = UUID("550e8400-e29b-41d4-a716-446655440061")
    source_id = UUID("550e8400-e29b-41d4-a716-446655440062")
    collector_id = UUID("550e8400-e29b-41d4-a716-446655440063")
    release_id = UUID("550e8400-e29b-41d4-a716-446655440064")
    next_release_id = UUID("550e8400-e29b-41d4-a716-446655440072")
    unknown_release_id = UUID("550e8400-e29b-41d4-a716-446655440065")
    snapshot_ids = [
        UUID("550e8400-e29b-41d4-a716-446655440066"),
        UUID("550e8400-e29b-41d4-a716-446655440067"),
    ]
    distribution_ids = [
        UUID("550e8400-e29b-41d4-a716-446655440068"),
        UUID("550e8400-e29b-41d4-a716-446655440069"),
    ]
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(connection, "dataset", _dataset(str(dataset_id)))
            registry.register(connection, "collector", _collector(str(collector_id)))
            registry.register(
                connection,
                "source",
                _source(str(source_id), str(collector_id), [str(dataset_id)]),
            )
            release = registry.register_release(
                connection,
                {"id": release_id, "dataset_id": dataset_id, "version": "2026.1"},
            )
            assert (
                registry.register_release(
                    connection,
                    {"id": release_id, "dataset_id": dataset_id, "version": "2026.1"},
                )
                == release
            )
            unknown_release = registry.register_release(
                connection,
                {"id": unknown_release_id, "dataset_id": dataset_id, "version": None},
            )
            assert unknown_release.version is None and unknown_release.version_known is False
            next_release = registry.register_release(
                connection,
                {
                    "id": next_release_id,
                    "dataset_id": dataset_id,
                    "version": "2026.2",
                    "supersedes_id": release_id,
                },
            )
            assert next_release.id == next_release_id
            with pytest.raises(IdentityConflictError):
                registry.register_release(
                    connection,
                    {
                        "id": UUID("550e8400-e29b-41d4-a716-446655440073"),
                        "dataset_id": dataset_id,
                        "version": "2026.1",
                    },
                )
            snapshots = [
                registry.register_snapshot(
                    connection,
                    {
                        "id": identity,
                        "dataset_id": dataset_id,
                        "observed_at": observed,
                        "release_id": release_id,
                    },
                )
                for identity, observed in zip(
                    snapshot_ids, ("2026-02-01T00:00:00Z", "2026-03-01T00:00:00Z"), strict=True
                )
            ]
            assert [
                record.id for record in registry.list_snapshots(connection, dataset_id)
            ] == snapshot_ids
            assert all(record.release_id == release_id for record in snapshots)
            first_distribution = registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[0],
                    "dataset_id": dataset_id,
                    "release_id": release_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/current",
                    "format": "CSV",
                },
            )
            repeated_distribution = registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[0],
                    "dataset_id": dataset_id,
                    "release_id": release_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/current",
                    "format": "CSV",
                },
            )
            assert first_distribution == repeated_distribution
            registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[1],
                    "dataset_id": dataset_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/archive",
                    "format": "JSON",
                },
            )
            assert len(registry.list_distributions(connection, dataset_id)) == 2
            mutable_endpoint = registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[1],
                    "dataset_id": dataset_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/archive-v2",
                    "format": "JSON",
                },
            )
            assert mutable_endpoint.access_url == "https://example.test/data/archive-v2"
            with pytest.raises(IdentityConflictError):
                registry.register_distribution(
                    connection,
                    {
                        "id": distribution_ids[0],
                        "dataset_id": dataset_id,
                        "access_url": "https://example.test/data/changed",
                        "format": "CSV",
                    },
                )
            assert (
                registry.register_distribution(
                    connection,
                    {
                        "id": distribution_ids[1],
                        "dataset_id": dataset_id,
                        "source_id": source_id,
                        "access_url": "https://example.test/data/archive",
                        "format": "JSON",
                    },
                ).id
                == distribution_ids[1]
            )
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(
                    dataset_snapshots.insert().values(
                        id=UUID("550e8400-e29b-41d4-a716-446655440070"),
                        dataset_id=UUID("550e8400-e29b-41d4-a716-446655440071"),
                        release_id=release_id,
                        observed_at="2026-04-01T00:00:00Z",
                    )
                )
            assert (
                len(
                    connection.execute(
                        select(dataset_releases.c.id).where(
                            dataset_releases.c.dataset_id == dataset_id
                        )
                    ).all()
                )
                == 3
            )
        with engine.connect() as connection:
            assert (
                len(
                    connection.execute(
                        select(registry_identities.c.id).where(
                            registry_identities.c.kind == "distribution"
                        )
                    ).all()
                )
                == 2
            )
        assert dataset_releases.name == "dataset_releases"
        assert distributions.name == "distributions"
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()
