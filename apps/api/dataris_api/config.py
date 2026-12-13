"""Validated API process configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


class ApplicationConfigurationError(ValueError):
    """Application configuration is invalid or unsafe."""


@dataclass(frozen=True)
class ApplicationSettings:
    database_config: Path | None
    application_version: str = "0.1.0"
    api_port: int = 8000
    oidc_issuer: str | None = None
    oidc_client_id: str = "dataris"
    oidc_client_secret: str | None = None
    oidc_redirect_uri: str = "http://127.0.0.1:8000/api/v1/auth/callback"
    web_origin: str = "http://127.0.0.1:5173"
    session_secret: str | None = None
    cookie_secure: bool = True
    session_lifetime_seconds: int = 28800
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:5173",)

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
        issuer = os.environ.get("DATARIS_OIDC_ISSUER")
        client_id = os.environ.get("DATARIS_OIDC_CLIENT_ID", "dataris")
        client_secret = os.environ.get("DATARIS_OIDC_CLIENT_SECRET")
        redirect_uri = os.environ.get(
            "DATARIS_OIDC_REDIRECT_URI", "http://127.0.0.1:8000/api/v1/auth/callback"
        )
        web_origin = os.environ.get("DATARIS_WEB_ORIGIN", "http://127.0.0.1:5173").rstrip("/")
        parsed_redirect = urlsplit(redirect_uri)
        redirect_loopback = parsed_redirect.hostname in {"127.0.0.1", "localhost", "::1"}
        if (
            parsed_redirect.path != "/api/v1/auth/callback"
            or not parsed_redirect.scheme
            or not parsed_redirect.netloc
            or parsed_redirect.query
            or parsed_redirect.fragment
        ):
            raise ApplicationConfigurationError(
                "DATARIS_OIDC_REDIRECT_URI must use the application callback path"
            )
        if parsed_redirect.scheme != "https" and not (
            parsed_redirect.scheme == "http" and redirect_loopback
        ):
            raise ApplicationConfigurationError(
                "DATARIS_OIDC_REDIRECT_URI must use HTTPS outside loopback development"
            )
        session_secret = os.environ.get("DATARIS_SESSION_SECRET")
        secure = os.environ.get("DATARIS_COOKIE_SECURE", "true").lower() != "false"
        lifetime = int(os.environ.get("DATARIS_SESSION_LIFETIME_SECONDS", "28800"))
        origins = tuple(
            value.strip()
            for value in os.environ.get("DATARIS_ALLOWED_ORIGINS", "http://127.0.0.1:5173").split(
                ","
            )
            if value.strip()
        )
        if issuer and (
            not session_secret
            or len(session_secret) < 32
            or not issuer.startswith(("https://", "http://127.0.0.1", "http://localhost"))
        ):
            raise ApplicationConfigurationError(
                "OIDC and session secrets must be configured safely"
            )
        parsed_origin = urlsplit(web_origin)
        loopback = parsed_origin.hostname in {"127.0.0.1", "localhost", "::1"}
        if (
            not parsed_origin.scheme
            or not parsed_origin.netloc
            or parsed_origin.path
            or parsed_origin.query
            or parsed_origin.fragment
        ):
            raise ApplicationConfigurationError(
                "DATARIS_WEB_ORIGIN must be an origin without a path"
            )
        if parsed_origin.scheme != "https" and not (parsed_origin.scheme == "http" and loopback):
            raise ApplicationConfigurationError(
                "DATARIS_WEB_ORIGIN must use HTTPS outside loopback development"
            )
        if (
            secure is False
            and issuer
            and not issuer.startswith(("http://127.0.0.1", "http://localhost"))
        ):
            raise ApplicationConfigurationError(
                "Insecure cookies are limited to loopback development"
            )
        if not 300 <= lifetime <= 86400:
            raise ApplicationConfigurationError(
                "DATARIS_SESSION_LIFETIME_SECONDS must be 300..86400"
            )
        return cls(
            Path(config_path).expanduser() if config_path else None,
            app_version,
            api_port,
            issuer,
            client_id,
            client_secret,
            redirect_uri,
            web_origin,
            session_secret,
            secure,
            lifetime,
            origins,
        )
