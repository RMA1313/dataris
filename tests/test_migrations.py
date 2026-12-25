from __future__ import annotations

import ipaddress
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from dataris.database import (
    DatabaseConnectionError,
    DatabaseSettings,
    check_connection,
    create_postgres_engine,
    dispose_engine,
)


def test_migration_revision_ids_fit_alembic_version_column_and_chain_is_intact() -> None:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    versions = Path(__file__).parents[1] / "src" / "dataris" / "migrations" / "versions"
    config = Config()
    config.set_main_option("script_location", str(versions.parent))
    scripts = ScriptDirectory.from_config(config)
    revisions = list(scripts.walk_revisions())
    assert revisions
    assert all(len(revision.revision) <= 32 for revision in revisions)
    assert scripts.get_heads() == ["0045_organizational_structure"]
    revision_by_id = {revision.revision: revision for revision in revisions}
    assert revision_by_id["0043_data_requirements"].down_revision == (
        "0042_managed_product_operations"
    )
    assert revision_by_id["0042_managed_product_operations"].down_revision == ("0041_data_products")


class _IsolatedPostgres(tuple):
    """Tuple-compatible fixture value that never prints its credential-bearing DSN."""

    def __new__(cls, dsn: str, password: str):
        return super().__new__(cls, (dsn, password))

    def __repr__(self) -> str:
        return "IsolatedPostgres(<credentials redacted>)"


_VERIFY_OWNER_LABEL = "org.dataris.verify.execution"


def _write_test_tls_certificates(certificate_directory: Path) -> None:
    """Create temporary TLS files as the host user, avoiding Docker-owned bind files."""
    now = datetime.now(UTC)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Dataris Test CA")])
    ca_certificate = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(ca_key, hashes.SHA256())
    )
    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    server_certificate = (
        x509.CertificateBuilder()
        .subject_name(server_name)
        .issuer_name(ca_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    (certificate_directory / "ca.crt").write_bytes(
        ca_certificate.public_bytes(serialization.Encoding.PEM)
    )
    (certificate_directory / "server.crt").write_bytes(
        server_certificate.public_bytes(serialization.Encoding.PEM)
    )
    (certificate_directory / "server.key").write_bytes(
        server_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )


def _owns_docker_resource(docker: str, resource_type: str, identifier: str) -> bool:
    execution_id = os.environ.get("DATARIS_VERIFY_RUN_ID")
    if not execution_id:
        return False
    labels_path = ".Config.Labels" if resource_type == "container" else ".Labels"
    inspected = subprocess.run(
        [
            docker,
            resource_type,
            "inspect",
            "--format",
            f'{{{{ index {labels_path} "{_VERIFY_OWNER_LABEL}" }}}}',
            identifier,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    return inspected.returncode == 0 and inspected.stdout.strip() == execution_id


def _remove_owned_docker_resource(docker: str, resource_type: str, identifier: str) -> None:
    if not _owns_docker_resource(docker, resource_type, identifier):
        return
    removal_command = [docker, resource_type, "rm"]
    if resource_type == "container":
        removal_command.append("--force")
    removal_command.append(identifier)
    removed = subprocess.run(
        removal_command,
        check=False,
        capture_output=True,
        text=True,
    )
    if removed.returncode:
        pytest.fail(f"Could not clean up owned Docker {resource_type}")


def _remove_execution_docker_resources(docker: str, resource_type: str) -> None:
    execution_id = os.environ.get("DATARIS_VERIFY_RUN_ID")
    if not execution_id:
        return
    listing = "ps" if resource_type == "container" else "ls"
    command = [docker, resource_type, listing, "-q"]
    if resource_type == "container":
        command.insert(3, "-a")
    command.extend(["--filter", f"label={_VERIFY_OWNER_LABEL}={execution_id}"])
    result = subprocess.run(command, check=False, capture_output=True, text=True)
    if result.returncode:
        return
    for identifier in result.stdout.splitlines():
        _remove_owned_docker_resource(docker, resource_type, identifier)


@pytest.fixture
def isolated_postgres() -> tuple[str, str]:
    """Use the verification-owned database; direct pytest skips without its DSN."""
    configured_dsn = os.environ.get("DATARIS_TEST_DSN")
    if not configured_dsn:
        pytest.skip("requires DATARIS_TEST_DSN; use scripts/verify.py integration")
    database_url = make_url(configured_dsn)
    if (
        database_url.password is None
        or database_url.username is None
        or database_url.database is None
    ):
        pytest.fail("DATARIS_TEST_DSN must provide isolated database credentials")
    return _IsolatedPostgres(configured_dsn, database_url.password)


def _isolated_migration_command(script_directory: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "alembic",
        "-c",
        str(script_directory / "alembic.ini"),
    ]


def _schema_signature(connection: Any, schema: str) -> tuple[Any, ...]:
    inspector = inspect(connection)
    signature = []
    for table in sorted(inspector.get_table_names(schema=schema)):
        columns = tuple(
            (item["name"], str(item["type"]), item["nullable"], item["default"])
            for item in inspector.get_columns(table, schema=schema)
        )
        primary_key = inspector.get_pk_constraint(table, schema=schema).get("constrained_columns")
        foreign_keys = tuple(
            sorted(
                (
                    tuple(item["constrained_columns"]),
                    item["referred_table"],
                    tuple(item["referred_columns"]),
                    tuple(sorted((item.get("options") or {}).items())),
                )
                for item in inspector.get_foreign_keys(table, schema=schema)
            )
        )
        unique_constraints = tuple(
            sorted(
                tuple(item["column_names"])
                for item in inspector.get_unique_constraints(table, schema=schema)
            )
        )
        checks = tuple(
            sorted(
                item["sqltext"] for item in inspector.get_check_constraints(table, schema=schema)
            )
        )
        indexes = tuple(
            sorted(
                (tuple(item["column_names"]), item["unique"])
                for item in inspector.get_indexes(table, schema=schema)
            )
        )
        signature.append(
            (
                table,
                columns,
                tuple(primary_key or ()),
                foreign_keys,
                unique_constraints,
                checks,
                indexes,
            )
        )
    return tuple(signature)


def _migration_environment(tmp_path: Path, dsn: str, schema: str = "public") -> dict[str, str]:
    database_url = make_url(dsn)
    password = database_url.password
    if password is None or database_url.username is None or database_url.database is None:
        pytest.fail("DATARIS_TEST_DSN must provide isolated database credentials")
    configuration = tmp_path / "database.yml"
    configuration.write_text(
        "database:\n"
        f"  host: {database_url.host}\n"
        f"  port: {database_url.port or 5432}\n"
        f"  database: {database_url.database}\n"
        f"  username: {database_url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(configuration)
    environment["DATARIS_APPLICATION_ROOT"] = str(Path("apps/api").resolve())
    environment["DATARIS_TEST_PASSWORD"] = password
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    environment["PGOPTIONS"] = f"-c search_path={schema}"
    return environment


def _write_certificate_database_configuration(
    path: Path, password: str, port: int, ca_certificate: Path
) -> dict[str, str]:
    client_certificate = path / "trusted-ca.crt"
    shutil.copyfile(ca_certificate, client_certificate)
    configuration = path / "database-tls.yml"
    configuration.write_text(
        "database:\n  host: localhost\n"
        f"  port: {port}\n  database: dataris_test\n"
        "  username: dataris_test\n  password_secret: DATARIS_TEST_PASSWORD\n"
        "  sslmode: verify-full\n"
        f"  sslrootcert: {client_certificate}\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(configuration)
    environment["DATARIS_APPLICATION_ROOT"] = str(Path("apps/api").resolve())
    environment["DATARIS_TEST_PASSWORD"] = password
    return environment


@pytest.mark.postgres
@pytest.mark.skipif(not os.environ.get("DATARIS_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_migrations_against_postgres(tmp_path: Path) -> None:
    dsn = os.environ["DATARIS_TEST_DSN"]
    database_url = make_url(dsn)
    password = database_url.password
    if password is None:
        pytest.fail("DATARIS_TEST_DSN must include credentials for the isolated test database")
    engine = create_engine(dsn)
    schema: str | None = None
    empty_schema: str | None = None
    preserved_schema: str | None = None
    operations_schema: str | None = None
    try:
        schema = f"migration_test_{uuid.uuid4().hex}"
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        configuration = tmp_path / "database.yml"
        configuration.write_text(
            "database:\n"
            f"  host: {database_url.host}\n"
            f"  port: {database_url.port or 5432}\n"
            f"  database: {database_url.database}\n"
            f"  username: {database_url.username}\n"
            "  password_secret: DATARIS_TEST_PASSWORD\n"
            "  sslmode: disable\n",
            encoding="utf-8",
        )
        environment = os.environ.copy()
        environment["DATARIS_DATABASE_CONFIG"] = str(configuration)
        environment["DATARIS_TEST_PASSWORD"] = password
        environment["DATARIS_DATABASE_SCHEMA"] = schema
        environment["DATARIS_APPLICATION_ROOT"] = str(Path("apps/api").resolve())
        command = [sys.executable, "-m", "alembic", "-c", "src/dataris/migrations/alembic.ini"]
        empty_schema = f"migration_empty_{uuid.uuid4().hex}"
        preserved_schema = f"migration_0005_{uuid.uuid4().hex}"
        # S608 suppressions below interpolate only this UUID-generated isolated schema identifier.
        operations_schema = f"migration_operations_{uuid.uuid4().hex}"
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{empty_schema}"'))
            connection.execute(text(f'CREATE SCHEMA "{preserved_schema}"'))
            connection.execute(text(f'CREATE SCHEMA "{operations_schema}"'))
        environment["DATARIS_DATABASE_SCHEMA"] = preserved_schema
        environment["DATARIS_APPLICATION_ROOT"] = str(Path("apps/api").resolve())
        result = subprocess.run(
            command + ["upgrade", "0005_assets_storage"],
            env=environment,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        with engine.connect() as connection:
            connection.execute(text(f'SET search_path TO "{preserved_schema}"'))
            assert (
                connection.execute(
                    text("SELECT version_num FROM dataris_alembic_version")
                ).scalar_one()
                == "0005_assets_storage"
            )
            assert "acquisitions" not in inspect(connection).get_table_names()
        environment["DATARIS_DATABASE_SCHEMA"] = operations_schema
        for revision in ("0019_application_operations", "head"):
            result = subprocess.run(
                command + ["upgrade", revision], env=environment, capture_output=True, text=True
            )
            assert result.returncode == 0, result.stdout + result.stderr
        with engine.begin() as connection:
            connection.execute(
                text(
                    f'INSERT INTO "{operations_schema}".registry_identities (id, kind) '  # noqa: S608
                    "VALUES ('550e8400-e29b-41d4-a716-446655440088', 'project')"
                )
            )
            connection.execute(
                text(
                    f'INSERT INTO "{operations_schema}".projects (id, name, configuration) '  # noqa: S608
                    "VALUES ('550e8400-e29b-41d4-a716-446655440088', 'Synthetic', '{}')"
                )
            )
            connection.execute(
                text(
                    f'INSERT INTO "{operations_schema}".registry_identities (id, kind) '  # noqa: S608
                    "VALUES ('550e8400-e29b-41d4-a716-446655440089', 'storage')"
                )
            )
            connection.execute(
                text(
                    f'INSERT INTO "{operations_schema}".storage_roots '  # noqa: S608
                    "(id, storage_type, role, configuration) "
                    "VALUES ('550e8400-e29b-41d4-a716-446655440089', "
                    "'local_filesystem', 'derived_outputs', '{}')"
                )
            )
            connection.execute(
                text(
                    f'INSERT INTO "{operations_schema}".project_storage_policies '  # noqa: S608
                    "(project_id, purpose, storage_id) VALUES "
                    "('550e8400-e29b-41d4-a716-446655440088', 'preserved_data', "
                    "'550e8400-e29b-41d4-a716-446655440089')"
                )
            )
        result = subprocess.run(
            command + ["upgrade", "head"], env=environment, capture_output=True, text=True
        )
        assert result.returncode == 0, result.stdout + result.stderr
        result = subprocess.run(
            command + ["upgrade", "head"], env=environment, capture_output=True, text=True
        )
        assert result.returncode == 0, result.stdout + result.stderr
        with engine.begin() as connection:
            existing = connection.execute(
                text(
                    f'SELECT purpose, storage_id FROM "{operations_schema}".project_storage_policies '  # noqa: S608, E501
                    "WHERE project_id = '550e8400-e29b-41d4-a716-446655440088'"
                )
            ).one()
            assert existing.purpose == "preserved_data"
            assert str(existing.storage_id) == "550e8400-e29b-41d4-a716-446655440089"
            assert (
                connection.execute(
                    text(f'SELECT version_num FROM "{operations_schema}".dataris_alembic_version')  # noqa: S608
                ).scalar_one()
                == "0045_organizational_structure"
            )
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM information_schema.tables "
                        "WHERE table_schema = :schema "
                        "AND table_name IN ('organizations', 'people', 'organization_memberships')"
                    ),
                    {"schema": operations_schema},
                ).scalar_one()
                == 3
            )
            for purpose in (
                "derived_outputs",
                "temporary_workspace",
                "archive",
                "bronze_outputs",
                "silver_outputs",
                "gold_outputs",
                "supporting_evidence",
                "packages",
                "delivery",
            ):
                connection.execute(
                    text(
                        f'INSERT INTO "{operations_schema}".project_storage_policies '  # noqa: S608
                        "(project_id, purpose, storage_id) VALUES "
                        "('550e8400-e29b-41d4-a716-446655440088', :purpose, "
                        "'550e8400-e29b-41d4-a716-446655440089')"
                    ),
                    {"purpose": purpose},
                )
            with pytest.raises(Exception, match="check constraint"):
                nested = connection.begin_nested()
                connection.execute(
                    text(
                        f'INSERT INTO "{operations_schema}".project_storage_policies '  # noqa: S608
                        "(project_id, purpose, storage_id) VALUES "
                        "('550e8400-e29b-41d4-a716-446655440088', 'invalid', "
                        "'550e8400-e29b-41d4-a716-446655440089')"
                    )
                )
                nested.rollback()
        environment["DATARIS_DATABASE_SCHEMA"] = operations_schema
        operation_drift = subprocess.run(
            command + ["check"], env=environment, capture_output=True, text=True
        )
        assert operation_drift.returncode == 0, operation_drift.stdout + operation_drift.stderr
        environment["DATARIS_DATABASE_SCHEMA"] = empty_schema
        for arguments in (["upgrade", "head"], ["upgrade", "head"]):
            result = subprocess.run(
                command + list(arguments), env=environment, capture_output=True, text=True
            )
            assert result.returncode == 0, result.stdout + result.stderr
        heads = subprocess.run(command + ["heads"], env=environment, capture_output=True, text=True)
        assert heads.returncode == 0, heads.stdout + heads.stderr
        assert heads.stdout.count("head") == 1
        drift = subprocess.run(command + ["check"], env=environment, capture_output=True, text=True)
        assert drift.returncode == 0, drift.stdout + drift.stderr
        with engine.connect() as connection:
            connection.execute(text(f'SET search_path TO "{empty_schema}"'))
            assert (
                connection.execute(
                    text("SELECT version_num FROM dataris_alembic_version")
                ).scalar_one()
                == "0045_organizational_structure"
            )
            assert set(inspect(connection).get_table_names()) == {
                "dataris_alembic_version",
                "registry_identities",
                "publishers",
                "sources",
                "collectors",
                "datasets",
                "source_collectors",
                "source_datasets",
                "external_identifiers",
                "dataset_releases",
                "dataset_snapshots",
                "acquisitions",
                "api_checkpoints",
                "distributions",
                "projects",
                "project_sources",
                "project_datasets",
                "storage_roots",
                "assets",
                "asset_distributions",
                "asset_locations",
                "processing_executions",
                "packages",
                "delivery_destinations",
                "delivery_publications",
                "delivery_attempts",
                "layer_acceptance_decisions",
                "data_product_versions",
                "application_users",
                "application_sessions",
                "application_security_audit",
                "application_roles",
                "application_permissions",
                "application_role_permissions",
                "application_role_assignments",
                "application_workspaces",
                "application_workspace_projects",
                "organizations",
                "people",
                "organization_memberships",
                "organizational_units",
                "organizational_unit_memberships",
                "teams",
                "team_memberships",
                "application_operations",
                "application_operation_checkpoints",
                "web_crawl_configurations",
                "web_crawl_runs",
                "web_crawl_candidates",
                "acquisition_schedules",
                "acquisition_schedule_runs",
                "transformation_recipes",
                "pipelines",
                "pipeline_revisions",
                "gold_recipe_revisions",
                "pipeline_runs",
                "pipeline_run_nodes",
                "quality_rules",
                "quality_rule_revisions",
                "quality_rule_sets",
                "quality_rule_set_revisions",
                "quality_rule_set_assignments",
                "quality_evaluations",
                "quality_evaluation_results",
                "quality_acceptance_decisions",
                "data_products",
                "application_upload_sessions",
                "project_storage_policies",
                "project_storage_locations",
                "project_storage_quotas",
                "project_storage_reservations",
                "storage_transfers",
                "data_requirements",
                "requirement_dataset_mappings",
                "requirement_source_mappings",
                "requirement_coverage_reviews",
                "source_candidates",
                "requirement_source_candidates",
            }
            assert any(
                item["name"] == "ix_data_product_product"
                for item in inspect(connection).get_indexes(
                    "data_product_versions", schema=empty_schema
                )
            )
        environment["DATARIS_DATABASE_SCHEMA"] = schema
        for arguments in (
            ["upgrade", "0002_core_registry"],
            ["upgrade", "0002_core_registry"],
            ["current"],
        ):
            result = subprocess.run(
                command + list(arguments), env=environment, capture_output=True, text=True
            )
            assert result.returncode == 0, result.stdout + result.stderr
        with engine.begin() as connection:
            connection.execute(text(f'SET search_path TO "{schema}"'))
            names_at_revision = set(inspect(connection).get_table_names())
            assert names_at_revision == {
                "dataris_alembic_version",
                "registry_identities",
                "publishers",
                "sources",
                "collectors",
                "datasets",
                "source_collectors",
                "source_datasets",
                "external_identifiers",
            }
            connection.execute(
                text(  # noqa: S608
                    f'INSERT INTO "{schema}".registry_identities (id, kind) '  # noqa: S608
                    "VALUES (CAST(:identity AS uuid), 'dataset')"
                ),
                {"identity": "550e8400-e29b-41d4-a716-446655440099"},
            )  # noqa: S608 - generated isolated schema identifier
            connection.execute(
                text(
                    f'INSERT INTO "{schema}".datasets (id) VALUES (CAST(:identity AS uuid))'  # noqa: S608
                ),
                {"identity": "550e8400-e29b-41d4-a716-446655440099"},
            )  # noqa: S608 - generated isolated schema identifier
        result = subprocess.run(
            command + ["upgrade", "0003_dataset_versions"],
            env=environment,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        for arguments in (
            ["upgrade", "head"],
            ["upgrade", "head"],
            ["current"],
            ["heads"],
        ):
            result = subprocess.run(
                command + list(arguments), env=environment, capture_output=True, text=True
            )
            assert result.returncode == 0, result.stdout + result.stderr
        drift = subprocess.run(command + ["check"], env=environment, capture_output=True, text=True)
        assert drift.returncode == 0, drift.stdout + drift.stderr
        with engine.connect() as connection:
            connection.execute(text(f'SET search_path TO "{schema}"'))
            inspector = inspect(connection)
            assert "dataris_alembic_version" in inspector.get_table_names()
            revision = connection.execute(
                text("SELECT version_num FROM dataris_alembic_version")
            ).scalar_one()
            assert revision == "0045_organizational_structure"
            assert "layer_acceptance_decisions" in inspector.get_table_names(schema=schema)
            assert "data_product_versions" in inspector.get_table_names(schema=schema)
            assert {"application_workspaces", "application_workspace_projects"} <= set(
                inspector.get_table_names(schema=schema)
            )
            assert {"organizations", "people", "organization_memberships"} <= set(
                inspector.get_table_names(schema=schema)
            )
            assert {"project_storage_policies", "project_storage_locations"} <= set(
                inspector.get_table_names(schema=schema)
            )
            assert {"project_storage_quotas", "project_storage_reservations"} <= set(
                inspector.get_table_names(schema=schema)
            )
            assert "storage_transfers" in inspector.get_table_names(schema=schema)
            assert "application_operation_checkpoints" in inspector.get_table_names(schema=schema)
            assert "enabled" in {
                column["name"] for column in inspector.get_columns("storage_roots", schema=schema)
            }
            assert any(
                item["name"] == "ix_data_product_product"
                for item in inspector.get_indexes("data_product_versions", schema=schema)
            )
            assert any(
                item["name"] == "uq_layer_acceptance_fingerprint"
                for item in inspector.get_unique_constraints(
                    "layer_acceptance_decisions", schema=schema
                )
            )
            assert (  # noqa: S608 - generated test schema identifier
                connection.execute(
                    text(f'SELECT count(*) FROM "{schema}".datasets')  # noqa: S608
                ).scalar_one()
                == 1
            )
            inspector = inspect(connection)
            assert "layer_acceptance_decisions" in inspector.get_table_names(schema=schema)
            assert any(
                item["name"] == "uq_layer_acceptance_fingerprint"
                for item in inspector.get_unique_constraints(
                    "layer_acceptance_decisions", schema=schema
                )
            )
            foreign_keys = {
                (table, item["name"])
                for table in inspector.get_table_names(schema=schema)
                for item in inspector.get_foreign_keys(table, schema=schema)
            }
            assert (
                "application_upload_sessions",
                "application_upload_sessions_asset_id_fkey",
            ) not in foreign_keys
            assert ("distributions", "fk_distributions_source_dataset") in foreign_keys
            assert (
                "dataset_snapshots",
                "fk_dataset_snapshots_release_same_dataset",
            ) in foreign_keys
            assert (
                "dataset_releases",
                "fk_dataset_releases_supersedes_same_dataset",
            ) in foreign_keys
            assert any(
                item["name"] == "uq_source_datasets_pair"
                for item in inspector.get_unique_constraints("source_datasets", schema=schema)
            )
            project_foreign_keys = {
                table: {
                    (item["referred_table"], tuple(item["constrained_columns"]))
                    for item in inspector.get_foreign_keys(table, schema=schema)
                }
                for table in ("projects", "project_sources", "project_datasets")
            }
            assert ("registry_identities", ("id",)) in project_foreign_keys["projects"]
            assert ("projects", ("project_id",)) in project_foreign_keys["project_sources"]
            assert ("sources", ("source_id",)) in project_foreign_keys["project_sources"]
            assert ("projects", ("project_id",)) in project_foreign_keys["project_datasets"]
            assert ("datasets", ("dataset_id",)) in project_foreign_keys["project_datasets"]
            assert any(
                item["name"] == "ck_project_sources_scope"
                for item in inspector.get_check_constraints("project_sources", schema=schema)
            )
            assert any(
                item["name"] == "ck_project_datasets_scope"
                for item in inspector.get_check_constraints("project_datasets", schema=schema)
            )
            assert {
                "organizations",
                "people",
                "organization_memberships",
                "organizational_units",
                "organizational_unit_memberships",
                "teams",
                "team_memberships",
            } <= set(inspector.get_table_names(schema=schema))
        with engine.connect() as connection:
            assert _schema_signature(connection, empty_schema) == _schema_signature(
                connection, schema
            )
        assert engine.pool.checkedout() == 0
    finally:
        with engine.begin() as connection:
            for owned_schema in (schema, empty_schema, preserved_schema):
                if owned_schema is not None:
                    connection.execute(text(f'DROP SCHEMA IF EXISTS "{owned_schema}" CASCADE'))
        engine.dispose()


@pytest.mark.postgres
@pytest.mark.skipif(not os.environ.get("DATARIS_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_postgres_authentication_failure_is_sanitized_and_disposed() -> None:
    settings = DatabaseSettings.from_mapping(
        {
            "host": "127.0.0.1",
            "port": 55432,
            "database": "dataris_test",
            "username": "dataris_migrator",
            "password_secret": "DATARIS_TEST_PASSWORD",
            "sslmode": "disable",
        }
    )
    engine = create_postgres_engine(
        settings, environ={"DATARIS_TEST_PASSWORD": "synthetic-wrong-password"}
    )
    try:
        with pytest.raises(DatabaseConnectionError) as error:
            check_connection(engine)
        assert "synthetic-wrong-password" not in str(error.value)
        assert engine.pool.checkedout() == 0
    finally:
        dispose_engine(engine)
    assert engine.pool.checkedout() == 0


@pytest.mark.postgres
@pytest.mark.skipif(not os.environ.get("DATARIS_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_postgres_unreachable_endpoint_obeys_connect_timeout() -> None:
    settings = DatabaseSettings.from_mapping(
        {
            "host": "127.0.0.1",
            "port": 55433,
            "database": "dataris_test",
            "username": "dataris_migrator",
            "password_secret": "DATARIS_TEST_PASSWORD",
            "connect_timeout": 1,
            "sslmode": "disable",
        }
    )
    engine = create_postgres_engine(
        settings, environ={"DATARIS_TEST_PASSWORD": "synthetic-local-password"}
    )
    try:
        with pytest.raises(DatabaseConnectionError):
            check_connection(engine)
        assert engine.pool.checkedout() == 0
    finally:
        dispose_engine(engine)


@pytest.mark.postgres
def test_postgres_failed_migration_rolls_back_and_recovers(
    isolated_postgres: tuple[str, str], tmp_path: Path
) -> None:
    dsn, _ = isolated_postgres
    schema = f"migration_failure_{uuid.uuid4().hex}"
    environment = _migration_environment(tmp_path, dsn, schema)
    engine = create_engine(dsn)
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    versions = tmp_path / "versions"
    versions.mkdir()
    (versions / "0001_failure_probe.py").write_text(
        "from alembic import op\n"
        "from sqlalchemy import text\n"
        "revision = '0001_failure_probe'\n"
        "down_revision = None\nbranch_labels = None\ndepends_on = None\n"
        "def upgrade():\n"
        "    op.execute('CREATE TABLE migration_rollback_probe (value integer)')\n"
        "    raise RuntimeError('synthetic migration failure')\n"
        "def downgrade():\n    pass\n",
        encoding="utf-8",
    )
    (versions / "0002_recovery_probe.py").write_text(
        "from alembic import op\n"
        "revision = '0002_recovery_probe'\n"
        "down_revision = None\nbranch_labels = None\ndepends_on = None\n"
        "def upgrade():\n"
        "    op.execute('CREATE TABLE migration_recovery_probe (value integer)')\n"
        "def downgrade():\n"
        "    op.execute('DROP TABLE migration_recovery_probe')\n",
        encoding="utf-8",
    )
    environment_script = tmp_path / "alembic"
    environment_script.mkdir()
    shutil.copy2("src/dataris/migrations/env.py", environment_script / "env.py")
    shutil.copy2("src/dataris/migrations/alembic.ini", environment_script / "alembic.ini")
    shutil.copytree(versions, environment_script / "versions")
    configuration = environment_script / "alembic.ini"
    config_contents = configuration.read_text(encoding="utf-8")
    config_contents = config_contents.replace(
        "script_location = %(here)s", f"script_location = {environment_script.as_posix()}"
    )
    configuration.write_text(config_contents, encoding="utf-8")
    try:
        failed = subprocess.run(
            _isolated_migration_command(environment_script) + ["upgrade", "head"],
            env=environment,
            capture_output=True,
            text=True,
        )
        assert failed.returncode != 0
        with engine.connect() as connection:
            tables = inspect(connection).get_table_names(schema=schema)
            assert "migration_rollback_probe" not in tables
            assert "dataris_alembic_version" not in tables
        (environment_script / "versions" / "0001_failure_probe.py").unlink()
        (environment_script / "versions" / "0001_failure_probe.pyc").unlink(missing_ok=True)
        recovered = subprocess.run(
            _isolated_migration_command(environment_script) + ["upgrade", "head"],
            env=environment,
            capture_output=True,
            text=True,
        )
        assert recovered.returncode == 0, recovered.stdout + recovered.stderr
        with engine.connect() as connection:
            assert "migration_recovery_probe" in inspect(connection).get_table_names(schema=schema)
            assert (
                connection.execute(
                    text(f'SELECT version_num FROM "{schema}".dataris_alembic_version')  # noqa: S608
                ).scalar_one()
                == "0002_recovery_probe"
            )
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


@pytest.mark.postgres
def test_postgres_tls_verify_full_accepts_trusted_and_rejects_invalid(
    tmp_path: Path,
) -> None:
    docker = shutil.which("docker")
    if not os.environ.get("DATARIS_RUN_POSTGRES_TESTS"):
        pytest.skip("set DATARIS_RUN_POSTGRES_TESTS=1 to start isolated PostgreSQL")
    if docker is None:
        pytest.skip("Docker is required for isolated TLS verification")
    certificate_directory = tmp_path / "certificates"
    certificate_directory.mkdir()
    ca_certificate = certificate_directory / "ca.crt"
    server_certificate = certificate_directory / "server.crt"
    _write_test_tls_certificates(certificate_directory)
    password = secrets.token_urlsafe(32)
    execution_id = os.environ.get("DATARIS_VERIFY_RUN_ID") or uuid.uuid4().hex
    os.environ.setdefault("DATARIS_VERIFY_RUN_ID", execution_id)
    certificate_volume = f"dataris-test-tls-{execution_id}"
    try:
        subprocess.run(
            [
                docker,
                "volume",
                "create",
                "--label",
                f"{_VERIFY_OWNER_LABEL}={execution_id}",
                certificate_volume,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception:
        _remove_execution_docker_resources(docker, "volume")
        raise
    if not _owns_docker_resource(docker, "volume", certificate_volume):
        pytest.fail("The TLS certificate volume is not owned by this verification execution")
    try:
        subprocess.run(
            [
                docker,
                "run",
                "--rm",
                "--volume",
                f"{certificate_directory.resolve()}:/source:ro",
                "--volume",
                f"{certificate_volume}:/target",
                "python:3.12.13-slim-bookworm",
                "/bin/bash",
                "-c",
                (
                    "cp /source/ca.crt /source/server.crt /source/server.key /target/ && "
                    "chown 999:999 /target/server.crt /target/server.key && "
                    "chmod 600 /target/server.key && chmod 644 /target/server.crt"
                ),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    except Exception:
        _remove_owned_docker_resource(docker, "volume", certificate_volume)
        raise
    try:
        _verify_postgres_tls_connection(
            docker,
            certificate_volume,
            certificate_directory,
            ca_certificate,
            server_certificate,
            password,
            tmp_path,
        )
    except Exception:
        _remove_execution_docker_resources(docker, "container")
        raise
    finally:
        _remove_owned_docker_resource(docker, "volume", certificate_volume)


def _verify_postgres_tls_connection(
    docker: str,
    certificate_volume: str,
    certificate_directory: Path,
    ca_certificate: Path,
    server_certificate: Path,
    password: str,
    tmp_path: Path,
) -> None:
    (certificate_directory / "server.key").unlink(missing_ok=True)
    command = [
        docker,
        "run",
        "--rm",
        "--detach",
        "--label",
        f"{_VERIFY_OWNER_LABEL}={os.environ['DATARIS_VERIFY_RUN_ID']}",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_PASSWORD=" + password,
        "--env",
        "POSTGRES_USER=dataris_test",
        "--env",
        "POSTGRES_DB=dataris_test",
        "--volume",
        f"{certificate_volume}:/tls:ro",
        "postgres:17.12-bookworm",
        "-c",
        "ssl=on",
        "-c",
        "ssl_cert_file=/tls/server.crt",
        "-c",
        "ssl_key_file=/tls/server.key",
    ]
    container: str | None = None
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        container = result.stdout.strip()
        port_result = subprocess.run(
            [docker, "port", container, "5432/tcp"], check=True, capture_output=True, text=True
        )
        port_match = re.search(r":(\d+)$", port_result.stdout.strip())
        if port_match is None:
            raise RuntimeError("TLS PostgreSQL container did not publish a port")
        port = int(port_match.group(1))
        for _ in range(60):
            ready = subprocess.run(
                [
                    docker,
                    "exec",
                    container,
                    "pg_isready",
                    "-U",
                    "dataris_test",
                    "-d",
                    "dataris_test",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("TLS PostgreSQL did not become ready")
        environment = _write_certificate_database_configuration(
            tmp_path, password, port, ca_certificate
        )
        trusted_settings = DatabaseSettings.from_mapping(
            {
                "host": "127.0.0.1",
                "port": port,
                "database": "dataris_test",
                "username": "dataris_test",
                "password_secret": "DATARIS_TEST_PASSWORD",
                "sslmode": "verify-full",
                "sslrootcert": str(ca_certificate),
                "connect_timeout": 5,
            }
        )
        wrong_hostname = DatabaseSettings.from_mapping(
            {
                "host": "localhost",
                "port": port,
                "database": "dataris_test",
                "username": "dataris_test",
                "password_secret": "DATARIS_TEST_PASSWORD",
                "sslmode": "verify-full",
                "sslrootcert": str(ca_certificate),
                "connect_timeout": 5,
            }
        )
        untrusted_settings = DatabaseSettings.from_mapping(
            {
                "host": "127.0.0.1",
                "port": port,
                "database": "dataris_test",
                "username": "dataris_test",
                "password_secret": "DATARIS_TEST_PASSWORD",
                "sslmode": "verify-full",
                "sslrootcert": str(server_certificate),
                "connect_timeout": 5,
            }
        )
        engines = [
            create_postgres_engine(trusted_settings, environ=environment),
            create_postgres_engine(wrong_hostname, environ=environment),
            create_postgres_engine(untrusted_settings, environ=environment),
        ]
        try:
            try:
                check_connection(engines[0])
            except DatabaseConnectionError:
                pytest.fail("Trusted verify-full connection failed")
            with pytest.raises(DatabaseConnectionError):
                check_connection(engines[1])
            with pytest.raises(DatabaseConnectionError):
                check_connection(engines[2])
        finally:
            for engine in engines:
                dispose_engine(engine)
    finally:
        if container:
            _remove_owned_docker_resource(docker, "container", container)
