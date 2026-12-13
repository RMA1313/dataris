"""Safe service status information for unauthenticated application bootstrap."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from dataris.database import DatabaseConnectionError, check_connection

if TYPE_CHECKING:
    from sqlalchemy import Engine


class ReadinessProbe(Protocol):
    def check(self) -> None: ...


class DatabaseReadiness:
    """Readiness adapter over the engine's existing PostgreSQL health check."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def check(self) -> None:
        check_connection(self._engine)


class StatusService:
    def __init__(
        self,
        application_version: str,
        database: ReadinessProbe | None,
        identity_provider_configured: bool = False,
    ) -> None:
        self._application_version = application_version
        self._database = database
        self._identity_provider_configured = identity_provider_configured

    def database_ready(self) -> bool:
        if self._database is None:
            return False
        try:
            self._database.check()
        except DatabaseConnectionError:
            return False
        return True

    def as_dict(self) -> dict[str, object]:
        ready = self.database_ready()
        try:
            from importlib.metadata import version

            engine_version = version("dataris")
        except Exception:
            engine_version = "unknown"
        return {
            "application": {"status": "available", "version": self._application_version},
            "engine": {"version": engine_version, "runtime": "CPython >=3.12,<3.13"},
            "database": {"status": "ready" if ready else "unavailable"},
            "capabilities": {
                "identity_provider": "configured"
                if self._identity_provider_configured
                else "configuration_required",
                "project_data_api": False,
                "registry_api": False,
            },
        }
