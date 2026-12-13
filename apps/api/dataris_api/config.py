"""Validated API process configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


class ApplicationConfigurationError(ValueError):
    """Application configuration is invalid or unsafe."""


@dataclass(frozen=True)
class ApplicationSettings:
    database_config: Path | None
    application_version: str = "0.1.0"
    api_port: int = 8000

    @classmethod
    def from_environment(cls) -> ApplicationSettings:
        config_path = os.environ.get("DATARIS_DATABASE_CONFIG")
        if config_path is not None and not config_path.strip():
            raise ApplicationConfigurationError("DATARIS_DATABASE_CONFIG must not be empty")
        app_version = os.environ.get("DATARIS_APPLICATION_VERSION", "0.1.0")
        if not app_version.strip() or len(app_version) > 64:
            raise ApplicationConfigurationError("DATARIS_APPLICATION_VERSION is invalid")
        port_value = os.environ.get("DATARIS_API_PORT", "8000")
        try:
            api_port = int(port_value)
        except ValueError:
            raise ApplicationConfigurationError(
                "DATARIS_API_PORT must be a valid TCP port"
            ) from None
        if not 1 <= api_port <= 65535:
            raise ApplicationConfigurationError("DATARIS_API_PORT is outside its allowed range")
        return cls(Path(config_path).expanduser() if config_path else None, app_version, api_port)
