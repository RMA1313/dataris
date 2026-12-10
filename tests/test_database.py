"""Runtime checks for explicit PostgreSQL configuration and lifecycle."""

import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from dataris.database import (
    DatabaseConfigurationError,
    DatabaseConnectionError,
    DatabaseSettings,
    check_connection,
    connection,
    create_postgres_engine,
    dispose_engine,
    transaction,
)


def settings(**overrides: object) -> DatabaseSettings:
    values: dict[str, object] = {
        "host": "127.0.0.1",
        "database": "dataris",
        "username": "dataris",
        "password_secret": "DATARIS_TEST_PASSWORD",
        "sslmode": "disable",
    }
    values.update(overrides)
    return DatabaseSettings.from_mapping(values)


def test_database_configuration_checks_ranges_and_remote_tls() -> None:
    with pytest.raises(DatabaseConfigurationError):
        DatabaseSettings.from_mapping(
            {
                "host": "remote.example",
                "database": "x",
                "username": "u",
                "password_secret": "P",
                "sslmode": "disable",
            }
        )
    with pytest.raises(DatabaseConfigurationError):
        DatabaseSettings.from_mapping(
            {
                "host": "localhost",
                "database": "x",
                "username": "u",
                "password_secret": "P",
                "pool_size": 0,
            }
        )


def test_connection_failure_is_sanitized(caplog: pytest.LogCaptureFixture) -> None:
    engine = create_postgres_engine(
        settings(port=1, connect_timeout=1), environ={"DATARIS_TEST_PASSWORD": "distinct-secret"}
    )
    try:
        with caplog.at_level(logging.WARNING), pytest.raises(DatabaseConnectionError) as error:
            check_connection(engine)
        assert "distinct-secret" not in str(error.value)
        assert "distinct-secret" not in caplog.text
    finally:
        dispose_engine(engine)


def test_missing_credentials_fail_before_connection() -> None:
    from dataris.configuration import ConfigurationError

    with pytest.raises(ConfigurationError, match="DATARIS_TEST_PASSWORD"):
        create_postgres_engine(settings(), environ={})


@pytest.mark.postgres
def test_postgres_connection_transactions_pooling_and_cleanup() -> None:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("set DATARIS_TEST_DSN to run PostgreSQL integration tests")
    from sqlalchemy import create_engine

    engine = create_engine(dsn, pool_size=2, max_overflow=0, pool_pre_ping=True)
    try:
        for _ in range(2):
            check_connection(engine)
        with connection(engine) as selected:
            assert selected.execute(text("SELECT :value"), {"value": 17}).scalar_one() == 17
        with transaction(engine) as selected:
            selected.execute(
                text(
                    "CREATE TEMP TABLE dataris_transaction_probe (value integer) "
                    "ON COMMIT PRESERVE ROWS"
                )
            )
            selected.execute(
                text("INSERT INTO dataris_transaction_probe VALUES (:value)"), {"value": 5}
            )

        def fail_transaction() -> None:
            with transaction(engine) as selected:
                selected.execute(text("INSERT INTO dataris_transaction_probe VALUES (6)"))
                raise RuntimeError("rollback probe")

        with pytest.raises(RuntimeError):
            fail_transaction()
        with connection(engine) as selected:
            assert selected.execute(
                text("SELECT array_agg(value) FROM dataris_transaction_probe")
            ).scalar_one() == [5]
        assert engine.pool.checkedout() == 0
        dispose_engine(engine)
        assert engine.pool.checkedout() == 0
    finally:
        dispose_engine(engine)


def test_cli_database_check_sanitizes_failed_result(tmp_path: Path) -> None:
    config = tmp_path / "database.yml"
    config.write_text(
        "\n".join(
            (
                "database:",
                "  host: 127.0.0.1",
                "  port: 1",
                "  database: dataris",
                "  username: dataris",
                "  password_secret: DATARIS_TEST_PASSWORD",
                "  sslmode: disable",
                "",
            )
        ),
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_TEST_PASSWORD"] = "synthetic-test-value"
    result = subprocess.run(
        [sys.executable, "-m", "dataris.cli", "db", "check", "--config", str(config)],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
    )
    assert result.returncode == 1
    assert "synthetic-test-value" not in result.stdout + result.stderr
