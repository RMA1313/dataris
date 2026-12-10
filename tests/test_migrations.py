from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import create_engine, inspect, text

from dataris.database import (
    DatabaseConnectionError,
    DatabaseSettings,
    check_connection,
    create_postgres_engine,
    dispose_engine,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.postgres
@pytest.mark.skipif(not os.environ.get("DATARIS_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_migrations_against_postgres(tmp_path: Path) -> None:
    dsn = os.environ["DATARIS_TEST_DSN"]
    engine = create_engine(dsn)
    try:
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS dataris_alembic_version"))
        configuration = tmp_path / "database.yml"
        configuration.write_text(
            "database:\n  host: 127.0.0.1\n  port: 55432\n  database: dataris_test\n"
            "  username: dataris_migrator\n  password_secret: DATARIS_TEST_PASSWORD\n"
            "  sslmode: disable\n",
            encoding="utf-8",
        )
        environment = os.environ.copy()
        environment["DATARIS_DATABASE_CONFIG"] = str(configuration)
        environment["DATARIS_TEST_PASSWORD"] = "synthetic-local-password"
        environment["DATARIS_DATABASE_SCHEMA"] = "public"
        command = [sys.executable, "-m", "alembic", "-c", "src/dataris/migrations/alembic.ini"]
        for arguments in (["upgrade", "head"], ["upgrade", "head"], ["current"], ["heads"]):
            result = subprocess.run(
                command + list(arguments), env=environment, capture_output=True, text=True
            )
            assert result.returncode == 0, result.stdout + result.stderr
        drift = subprocess.run(command + ["check"], env=environment, capture_output=True, text=True)
        assert drift.returncode == 0, drift.stdout + drift.stderr
        with engine.connect() as connection:
            inspector = inspect(connection)
            assert "dataris_alembic_version" in inspector.get_table_names()
            revision = connection.execute(
                text("SELECT version_num FROM dataris_alembic_version")
            ).scalar_one()
            assert revision == "0001_empty_baseline"
            rows = connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name <> 'dataris_alembic_version'"
                )
            ).scalar_one()
            assert rows == 0
        assert engine.pool.checkedout() == 0
    finally:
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
