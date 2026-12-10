from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from dataris.database import (
    DatabaseConnectionError,
    DatabaseSettings,
    check_connection,
    create_postgres_engine,
    dispose_engine,
)

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def isolated_postgres() -> Iterator[tuple[str, str, str, str]]:
    """Start an ephemeral PostgreSQL 17 container for isolated migration checks."""
    if not os.environ.get("DATARIS_RUN_POSTGRES_TESTS"):
        pytest.skip("set DATARIS_RUN_POSTGRES_TESTS=1 to start isolated PostgreSQL")
    docker = shutil.which("docker")
    if docker is None:
        pytest.skip("Docker is required for isolated PostgreSQL verification")
    password = secrets.token_urlsafe(32)
    certificate_volume: str | None = None
    container, port = _start_postgres(docker, password)
    dsn = f"postgresql+psycopg://dataris_test:{password}@127.0.0.1:{port}/dataris_test"
    for _ in range(60):
        result = subprocess.run(
            [docker, "exec", container, "pg_isready", "-U", "dataris_test", "-d", "dataris_test"],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            break
        time.sleep(1)
    else:
        pytest.fail("Isolated PostgreSQL did not become ready")
    try:
        yield dsn, password, container, docker
    finally:
        subprocess.run([docker, "stop", container], check=False, capture_output=True, text=True)
        if certificate_volume is not None:
            subprocess.run(
                [docker, "volume", "rm", certificate_volume],
                check=False,
                capture_output=True,
                text=True,
            )


def _migration_command() -> list[str]:
    return [sys.executable, "-m", "alembic", "-c", "src/dataris/migrations/alembic.ini"]


def _isolated_migration_command(script_directory: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "alembic",
        "-c",
        str(script_directory / "alembic.ini"),
    ]


def _migration_environment(tmp_path: Path, password: str, port: int) -> dict[str, str]:
    configuration = tmp_path / "database.yml"
    configuration.write_text(
        "database:\n  host: 127.0.0.1\n"
        f"  port: {port}\n  database: dataris_test\n"
        "  username: dataris_test\n  password_secret: DATARIS_TEST_PASSWORD\n"
        "  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(configuration)
    environment["DATARIS_TEST_PASSWORD"] = password
    environment["DATARIS_DATABASE_SCHEMA"] = "public"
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
    environment["DATARIS_TEST_PASSWORD"] = password
    return environment


def _start_postgres(
    docker: str,
    password: str,
    *,
    certificate_directory: Path | None = None,
) -> tuple[str, int]:
    command = [
        docker,
        "run",
        "--rm",
        "--detach",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_PASSWORD=" + password,
        "--env",
        "POSTGRES_USER=dataris_test",
        "--env",
        "POSTGRES_DB=dataris_test",
    ]
    certificate_volume: str | None = None
    if certificate_directory is None:
        command.append("postgres:17.12-bookworm")
    else:
        certificate_volume = f"dataris-test-certificates-{os.getpid()}"
        subprocess.run(
            [docker, "volume", "create", certificate_volume],
            check=True,
            capture_output=True,
            text=True,
        )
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
                    "chmod 600 /target/server.key && "
                    "chmod 644 /target/server.crt /target/ca.crt"
                ),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        command.extend(
            [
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
        )
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    container = result.stdout.strip()
    port_result = subprocess.run(
        [docker, "port", container, "5432/tcp"],
        check=True,
        capture_output=True,
        text=True,
    )
    port_match = re.search(r":(\d+)$", port_result.stdout.strip())
    assert port_match is not None
    return container, int(port_match.group(1))


@pytest.mark.postgres
@pytest.mark.skipif(not os.environ.get("DATARIS_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_migrations_against_postgres(tmp_path: Path) -> None:
    dsn = os.environ["DATARIS_TEST_DSN"]
    database_url = make_url(dsn)
    password = database_url.password
    if password is None:
        pytest.fail("DATARIS_TEST_DSN must include credentials for the isolated test database")
    engine = create_engine(dsn)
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
        command = [sys.executable, "-m", "alembic", "-c", "src/dataris/migrations/alembic.ini"]
        empty_schema = f"migration_empty_{uuid.uuid4().hex}"
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{empty_schema}"'))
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
                == "0004_projects"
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
                "distributions",
                "projects",
                "project_sources",
                "project_datasets",
            }
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{empty_schema}" CASCADE'))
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
            assert revision == "0004_projects"
            assert (  # noqa: S608 - generated test schema identifier
                connection.execute(
                    text(f'SELECT count(*) FROM "{schema}".datasets')  # noqa: S608
                ).scalar_one()
                == 1
            )
            inspector = inspect(connection)
            foreign_keys = {
                (table, item["name"])
                for table in inspector.get_table_names(schema=schema)
                for item in inspector.get_foreign_keys(table, schema=schema)
            }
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
            rows = connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = :schema AND table_name <> 'dataris_alembic_version'"
                ),
                {"schema": schema},
            ).scalar_one()
            assert rows == 14
        assert engine.pool.checkedout() == 0
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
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
    isolated_postgres: tuple[str, str, str, str], tmp_path: Path
) -> None:
    dsn, password, _, _ = isolated_postgres
    port_match = re.search(r":(\d+)/", dsn)
    assert port_match is not None
    port = int(port_match.group(1))
    environment = _migration_environment(tmp_path, password, port)
    engine = create_engine(dsn)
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
            tables = inspect(connection).get_table_names()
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
            assert "migration_recovery_probe" in inspect(connection).get_table_names()
            assert (
                connection.execute(
                    text("SELECT version_num FROM dataris_alembic_version")
                ).scalar_one()
                == "0002_recovery_probe"
            )
    finally:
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
    result = subprocess.run(
        [
            docker,
            "run",
            "--rm",
            "--volume",
            f"{certificate_directory.resolve()}:/tls",
            "python:3.12.13-slim-bookworm",
            "/bin/bash",
            "-c",
            (
                "apt-get update -qq && apt-get install -y -qq openssl >/dev/null && "
                "openssl req -x509 -newkey rsa:2048 -nodes -days 1 -keyout /tls/ca.key "
                "-out /tls/ca.crt -subj '/CN=Dataris Test CA' "
                "-addext 'basicConstraints=critical,CA:TRUE' && "
                "openssl req -newkey rsa:2048 -nodes -keyout /tls/server.key "
                "-out /tls/server.csr -subj '/CN=localhost' && "
                "printf 'subjectAltName=DNS:localhost\\n' >/tls/server.ext && "
                "openssl x509 -req -in /tls/server.csr -CA /tls/ca.crt "
                "-CAkey /tls/ca.key -CAcreateserial -days 1 "
                "-extfile /tls/server.ext -out /tls/server.crt && "
                "chmod 600 /tls/server.key"
            ),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        pytest.fail("Test certificate generation failed")
    password = "synthetic-isolated-postgres-password"
    certificate_volume = f"dataris-test-tls-{os.getpid()}"
    subprocess.run(
        [docker, "volume", "create", certificate_volume],
        check=True,
        capture_output=True,
        text=True,
    )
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
    command = [
        docker,
        "run",
        "--rm",
        "--detach",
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
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    container = result.stdout.strip()
    port_result = subprocess.run(
        [docker, "port", container, "5432/tcp"], check=True, capture_output=True, text=True
    )
    port_match = re.search(r":(\d+)$", port_result.stdout.strip())
    assert port_match is not None
    port = int(port_match.group(1))
    for _ in range(60):
        ready = subprocess.run(
            [docker, "exec", container, "pg_isready", "-U", "dataris_test", "-d", "dataris_test"],
            check=False,
            capture_output=True,
            text=True,
        )
        if ready.returncode == 0:
            break
        time.sleep(1)
    else:
        subprocess.run([docker, "stop", container], check=False, capture_output=True, text=True)
        subprocess.run(
            [docker, "volume", "rm", certificate_volume],
            check=False,
            capture_output=True,
            text=True,
        )
        pytest.fail("TLS PostgreSQL did not become ready")
    environment = _write_certificate_database_configuration(
        tmp_path, password, port, ca_certificate
    )
    trusted_settings = DatabaseSettings.from_mapping(
        {
            "host": "localhost",
            "port": port,
            "database": "dataris_test",
            "username": "dataris_test",
            "password_secret": "DATARIS_TEST_PASSWORD",
            "sslmode": "verify-full",
            "sslrootcert": str(ca_certificate),
            "connect_timeout": 1,
        }
    )
    wrong_hostname = DatabaseSettings.from_mapping(
        {
            "host": "127.0.0.1",
            "port": port,
            "database": "dataris_test",
            "username": "dataris_test",
            "password_secret": "DATARIS_TEST_PASSWORD",
            "sslmode": "verify-full",
            "sslrootcert": str(ca_certificate),
            "connect_timeout": 1,
        }
    )
    untrusted_settings = DatabaseSettings.from_mapping(
        {
            "host": "localhost",
            "port": port,
            "database": "dataris_test",
            "username": "dataris_test",
            "password_secret": "DATARIS_TEST_PASSWORD",
            "sslmode": "verify-full",
            "sslrootcert": str(server_certificate),
            "connect_timeout": 1,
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
        subprocess.run([docker, "stop", container], check=False, capture_output=True, text=True)
        subprocess.run(
            [docker, "volume", "rm", certificate_volume],
            check=False,
            capture_output=True,
            text=True,
        )
