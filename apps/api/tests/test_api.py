from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, cast

import pytest
from authlib.integrations.starlette_client.apps import StarletteOAuth2App
from dataris_api.config import ApplicationConfigurationError, ApplicationSettings
from dataris_api.identity import OIDCClient
from dataris_api.main import create_app
from dataris_api.status import StatusService
from fastapi.testclient import TestClient

from dataris.database import DatabaseConfigurationError

if TYPE_CHECKING:
    from pathlib import Path


class Probe:
    def __init__(self, available: bool = True) -> None:
        self.available = available

    def check(self) -> None:
        if not self.available:
            from dataris.database import DatabaseConnectionError

            raise DatabaseConnectionError("safe failure")


def test_system_endpoints_reflect_database_readiness_and_hide_catalog() -> None:
    settings = ApplicationSettings(None, "0.1.0")
    with TestClient(create_app(settings, readiness_probe=Probe())) as client:
        assert client.get("/api/v1/health").json() == {"status": "available"}
        assert client.get("/api/v1/ready").status_code == 200
        response = client.get("/api/v1/status")
        assert response.json() == {
            "application": {"status": "available", "version": "0.1.0"},
            "engine": {"version": "0.1.0", "runtime": "CPython >=3.12,<3.13"},
            "database": {"status": "ready"},
            "capabilities": {
                "identity_provider": "configuration_required",
                "project_data_api": False,
                "registry_api": False,
            },
        }
        assert client.get("/api/v1/projects").status_code == 404


def test_database_unavailable_is_not_reported_ready() -> None:
    with TestClient(create_app(ApplicationSettings(None), readiness_probe=Probe(False))) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/ready").status_code == 503
        assert client.get("/api/v1/status").json()["database"]["status"] == "unavailable"


def test_unknown_engine_version_when_distribution_metadata_is_missing(monkeypatch) -> None:
    from importlib import metadata

    def unavailable(distribution: str) -> str:
        raise metadata.PackageNotFoundError(distribution)

    monkeypatch.setattr(metadata, "version", unavailable)
    engine_info = cast("dict[str, str]", StatusService("0.1.0", Probe()).as_dict()["engine"])
    assert engine_info["version"] == "unknown"


def test_openapi_describes_named_system_status_properties_only() -> None:
    with TestClient(create_app(ApplicationSettings(None), readiness_probe=Probe())) as client:
        document = client.get("/openapi.json").json()

    status_schema = document["components"]["schemas"]["SystemStatusResponse"]
    assert set(status_schema["properties"]) == {
        "application",
        "engine",
        "database",
        "capabilities",
    }
    assert document["paths"]["/api/v1/ready"]["get"]["responses"]["503"]["description"]
    serialized = str(status_schema)
    assert "password" not in serialized
    assert "connection_string" not in serialized


def test_validation_error_runtime_matches_openapi_contract() -> None:
    with TestClient(create_app(ApplicationSettings(None), readiness_probe=Probe())) as client:
        client.get("/api/v1/auth/me")
        document = client.get("/openapi.json").json()

    response_schema = document["paths"]["/api/v1/auth/login"]["get"]["responses"]["422"]
    assert response_schema["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/ErrorResponse"
    }
    assert document["components"]["schemas"]["ErrorResponse"]["properties"]["error"]["$ref"] == (
        "#/components/schemas/StructuredError"
    )


def test_openapi_does_not_publish_empty_response_schemas() -> None:
    with TestClient(create_app(ApplicationSettings(None), readiness_probe=Probe())) as client:
        document = client.get("/openapi.json").json()

    for path in document["paths"].values():
        for operation in path.values():
            if not isinstance(operation, dict):
                continue
            for response in operation.get("responses", {}).values():
                for media in response.get("content", {}).values():
                    assert media.get("schema") != {}


def test_correlation_ids_are_normalized_and_unknown_routes_are_structured(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with TestClient(create_app(ApplicationSettings(None), readiness_probe=Probe())) as client:
        response = client.get("/nope?secret=must-not-be-logged", headers={"X-Request-ID": "bad id"})
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Resource not found"}}
    assert len(response.headers["X-Request-ID"]) == 36
    assert "secret=must-not-be-logged" not in caplog.text


def test_application_configuration_rejects_blank_values(monkeypatch) -> None:
    monkeypatch.setenv("DATARIS_APPLICATION_VERSION", " ")
    try:
        ApplicationSettings.from_environment()
    except ApplicationConfigurationError:
        pass
    else:
        raise AssertionError("blank application version accepted")


def test_containerized_development_issuer_uses_internal_discovery_and_loopback_login(
    monkeypatch,
) -> None:
    monkeypatch.setenv("DATARIS_OIDC_ISSUER", "http://127.0.0.1:9080/realms/dataris")
    monkeypatch.setenv(
        "DATARIS_OIDC_METADATA_URL",
        "http://keycloak:8080/realms/dataris/.well-known/openid-configuration",
    )
    monkeypatch.setenv("DATARIS_OIDC_INTERNAL_ORIGIN", "http://keycloak:8080")
    monkeypatch.setenv("DATARIS_SESSION_SECRET", "x" * 48)
    monkeypatch.setenv("DATARIS_COOKIE_SECURE", "false")
    settings = ApplicationSettings.from_environment()
    assert settings.oidc_issuer == "http://127.0.0.1:9080/realms/dataris"
    assert settings.oidc_metadata_url is not None
    assert settings.oidc_metadata_url.endswith("/.well-known/openid-configuration")
    assert not settings.cookie_secure


def test_oidc_internal_endpoint_override_is_fixed_to_compose_keycloak(monkeypatch) -> None:
    monkeypatch.setenv("DATARIS_OIDC_ISSUER", "http://127.0.0.1:9080/realms/dataris")
    monkeypatch.setenv("DATARIS_OIDC_METADATA_URL", "http://attacker/metadata")
    monkeypatch.setenv("DATARIS_OIDC_INTERNAL_ORIGIN", "http://attacker")
    monkeypatch.setenv("DATARIS_SESSION_SECRET", "x" * 48)
    monkeypatch.setenv("DATARIS_COOKIE_SECURE", "false")
    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings.from_environment()


def test_oidc_metadata_keeps_browser_login_public_and_backchannel_internal(monkeypatch) -> None:
    async def discovery(self):
        return {
            "issuer": "http://keycloak:8080/realms/dataris",
            "authorization_endpoint": "http://keycloak:8080/realms/dataris/protocol/openid-connect/auth",
            "token_endpoint": "http://keycloak:8080/realms/dataris/protocol/openid-connect/token",
            "jwks_uri": "http://keycloak:8080/realms/dataris/protocol/openid-connect/certs",
            "userinfo_endpoint": "http://keycloak:8080/realms/dataris/protocol/openid-connect/userinfo",
        }

    monkeypatch.setattr(StarletteOAuth2App, "load_server_metadata", discovery)
    client = OIDCClient.from_settings(
        ApplicationSettings(
            None,
            oidc_issuer="http://127.0.0.1:9080/realms/dataris",
            oidc_metadata_url=(
                "http://keycloak:8080/realms/dataris/.well-known/openid-configuration"
            ),
            oidc_internal_origin="http://keycloak:8080",
        )
    ).provider()
    metadata = asyncio.run(client.load_server_metadata())
    assert metadata["issuer"] == "http://127.0.0.1:9080/realms/dataris"
    assert metadata["authorization_endpoint"].startswith("http://127.0.0.1:9080/")
    assert metadata["token_endpoint"].startswith("http://keycloak:8080/")
    assert metadata["jwks_uri"].startswith("http://keycloak:8080/")
    assert metadata["userinfo_endpoint"].startswith("http://keycloak:8080/")


def test_development_issuer_rejects_non_loopback_http(monkeypatch) -> None:
    monkeypatch.setenv("DATARIS_OIDC_ISSUER", "http://identity.example/realms/dataris")
    monkeypatch.setenv("DATARIS_SESSION_SECRET", "x" * 48)
    monkeypatch.setenv("DATARIS_COOKIE_SECURE", "false")
    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings.from_environment()


def test_production_oidc_requires_https_callback_and_secure_cookie(monkeypatch) -> None:
    monkeypatch.setenv("DATARIS_OIDC_ISSUER", "https://identity.example/realms/dataris")
    monkeypatch.setenv("DATARIS_SESSION_SECRET", "s" * 48)
    monkeypatch.setenv("DATARIS_OIDC_REDIRECT_URI", "https://data.example/api/v1/auth/callback")
    monkeypatch.setenv("DATARIS_WEB_ORIGIN", "https://data.example")
    monkeypatch.setenv("DATARIS_COOKIE_SECURE", "true")
    assert ApplicationSettings.from_environment().cookie_secure

    monkeypatch.setenv("DATARIS_COOKIE_SECURE", "false")
    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings.from_environment()


@pytest.mark.parametrize("port", ["0", "65536", "not-a-port"])
def test_application_configuration_rejects_invalid_api_ports(port: str, monkeypatch) -> None:
    monkeypatch.setenv("DATARIS_API_PORT", port)
    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings.from_environment()


def test_malformed_database_configuration_fails_startup_without_echoing_values(
    tmp_path: Path,
) -> None:
    marker = "private-config-marker"
    config_file = tmp_path / "database.yml"
    config_file.write_text(
        "database:\n  host: localhost\n  database: test\n  username: test\n"
        f"  password_secret: {marker}\n  unsupported: {marker}\n",
        encoding="utf-8",
    )
    application = create_app(ApplicationSettings(config_file))
    with pytest.raises(DatabaseConfigurationError) as error, TestClient(application):
        pass
    assert marker not in str(error.value)


def test_unexpected_database_error_is_structured_and_redacted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class ExplodingProbe:
        def check(self) -> None:
            raise RuntimeError("private-database-diagnostic")

    with (
        caplog.at_level(logging.ERROR, logger="dataris.api"),
        TestClient(
            create_app(ApplicationSettings(None), readiness_probe=ExplodingProbe())
        ) as client,
    ):
        response = client.get("/api/v1/status?token=private-query-value")
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "internal_error", "message": "Request failed"}}
    assert "private-database-diagnostic" not in caplog.text
    assert "private-query-value" not in caplog.text


def test_identity_routes_require_the_identity_persistence_boundary() -> None:
    with TestClient(create_app(ApplicationSettings(None))) as client:
        for endpoint in ("/api/v1/auth/me", "/api/v1/auth/permissions", "/api/v1/auth/protected"):
            assert client.get(endpoint).status_code == 503
        assert client.get("/api/v1/auth/login").status_code == 503


def test_login_redirect_is_limited_to_local_application_paths(monkeypatch) -> None:
    authorization_parameters = []

    async def authorize_redirect(self, request, redirect_uri=None, **kwargs):
        authorization_parameters.append(kwargs)
        from starlette.responses import RedirectResponse

        return RedirectResponse("https://id.example/authorize")

    monkeypatch.setattr(StarletteOAuth2App, "authorize_redirect", authorize_redirect)
    settings = ApplicationSettings(
        None,
        oidc_issuer="http://127.0.0.1:9080/realms/dataris",
        oidc_client_secret="x" * 24,
        session_secret="x" * 40,
        cookie_secure=False,
    )
    with TestClient(create_app(settings), follow_redirects=False) as client:
        response = client.get("/api/v1/auth/login?next=https://attacker.example&locale=fa")
        login_state = client.get("/api/v1/auth/login?next=%2F%2Fevil.example")
    assert response.status_code == 307
    assert login_state.status_code == 307
    assert authorization_parameters == [{"ui_locales": "fa"}, {"ui_locales": "en"}]


def test_oidc_callback_rejects_missing_state_without_exchanging_code() -> None:
    settings = ApplicationSettings(
        None,
        oidc_issuer="http://127.0.0.1:9080/realms/dataris",
        session_secret="x" * 40,
        cookie_secure=False,
    )
    with TestClient(create_app(settings), follow_redirects=False) as client:
        response = client.get("/api/v1/auth/callback?code=untrusted-code&state=unissued-state")
    assert response.status_code == 303
    assert response.headers["location"].endswith("/sign-in?error=authentication_failed")
