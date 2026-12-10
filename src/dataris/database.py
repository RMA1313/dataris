"""Explicit PostgreSQL engine and transaction lifecycle helpers."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from dataris.configuration import ConfigurationError, resolve_secret

_LOGGER = logging.getLogger("dataris.database")
_ALLOWED_SETTINGS = {
    "host",
    "port",
    "database",
    "username",
    "password_secret",
    "connect_timeout",
    "pool_size",
    "max_overflow",
    "pool_timeout",
    "sslmode",
    "sslrootcert",
}


class DatabaseConfigurationError(ConfigurationError):
    """Database settings are invalid or incomplete."""


class DatabaseConnectionError(RuntimeError):
    """A PostgreSQL connection or health check failed with safe diagnostics."""


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    database: str
    username: str
    password_secret: str
    connect_timeout: int = 5
    pool_size: int = 5
    max_overflow: int = 5
    pool_timeout: int = 10
    sslmode: str = "verify-full"
    sslrootcert: str | None = None

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> DatabaseSettings:
        if not isinstance(values, Mapping):
            raise DatabaseConfigurationError("Database configuration must be a mapping")
        if set(values) - _ALLOWED_SETTINGS:
            raise DatabaseConfigurationError("Database configuration contains unknown settings")
        required = ("host", "database", "username", "password_secret")
        if any(not isinstance(values.get(key), str) or not values[key].strip() for key in required):
            raise DatabaseConfigurationError("Required database settings are missing or invalid")

        def integer(name: str, default: int, minimum: int, maximum: int) -> int:
            value = values.get(name, default)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not minimum <= value <= maximum
            ):
                raise DatabaseConfigurationError(
                    f"Database setting {name} is outside its allowed range"
                )
            return value

        sslmode = values.get("sslmode", "verify-full")
        if not isinstance(sslmode, str) or sslmode not in {
            "verify-full",
            "verify-ca",
            "require",
            "disable",
        }:
            raise DatabaseConfigurationError("Database sslmode is not supported")
        root = values.get("sslrootcert")
        if root is not None and (not isinstance(root, str) or not root.strip()):
            raise DatabaseConfigurationError("Database sslrootcert must be a non-empty path")
        if sslmode == "disable" and values["host"].lower() not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise DatabaseConfigurationError("Insecure SSL mode is limited to explicit local hosts")
        return cls(
            host=values["host"],
            port=integer("port", 5432, 1, 65535),
            database=values["database"],
            username=values["username"],
            password_secret=values["password_secret"],
            connect_timeout=integer("connect_timeout", 5, 1, 60),
            pool_size=integer("pool_size", 5, 1, 100),
            max_overflow=integer("max_overflow", 5, 0, 100),
            pool_timeout=integer("pool_timeout", 10, 1, 120),
            sslmode=sslmode,
            sslrootcert=root,
        )


def create_postgres_engine(
    settings: DatabaseSettings,
    *,
    environ: Mapping[str, str] | None = None,
    pool_size: int | None = None,
    max_overflow: int | None = None,
) -> Engine:
    """Create a pooled PostgreSQL engine without connecting until first use."""
    password = resolve_secret(settings.password_secret, environ=environ)
    query = {"sslmode": settings.sslmode}
    if settings.sslrootcert is not None:
        query["sslrootcert"] = settings.sslrootcert
    url = URL.create(
        "postgresql+psycopg",
        username=settings.username,
        password=password,
        host=settings.host,
        port=settings.port,
        database=settings.database,
        query=query,
    )
    return create_engine(
        url,
        connect_args={"connect_timeout": settings.connect_timeout},
        pool_size=settings.pool_size if pool_size is None else pool_size,
        max_overflow=settings.max_overflow if max_overflow is None else max_overflow,
        pool_timeout=settings.pool_timeout,
        pool_pre_ping=True,
    )


@contextmanager
def connection(engine: Engine) -> Iterator[Any]:
    """Yield a checked-out SQLAlchemy connection, returning it to the pool."""
    try:
        with engine.connect() as selected:
            yield selected
    except SQLAlchemyError:
        _LOGGER.warning("PostgreSQL connection operation failed")
        raise DatabaseConnectionError(
            "PostgreSQL connection failed; check endpoint and credentials"
        ) from None


@contextmanager
def transaction(engine: Engine) -> Iterator[Any]:
    """Run a SQLAlchemy transaction, committing on success and rolling back on error."""
    try:
        with engine.begin() as selected:
            yield selected
    except SQLAlchemyError:
        _LOGGER.warning("PostgreSQL transaction failed")
        raise DatabaseConnectionError(
            "PostgreSQL transaction failed; changes were rolled back"
        ) from None


def check_connection(engine: Engine) -> None:
    """Run a bounded SELECT 1 health check."""
    try:
        with engine.connect() as selected:
            selected.execute(text("SELECT 1"))
    except SQLAlchemyError:
        _LOGGER.warning("PostgreSQL health check failed")
        raise DatabaseConnectionError("PostgreSQL connectivity check failed") from None


def dispose_engine(engine: Engine) -> None:
    """Explicitly close pooled database resources."""
    engine.dispose()
