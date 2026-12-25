"""FastAPI application factory and the pre-identity safe API surface."""

from __future__ import annotations

import logging
import secrets
import traceback
import uuid
from collections.abc import Mapping
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select, update
from starlette.middleware.sessions import SessionMiddleware

from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine, dispose_engine

from .acquisition import router as acquisition_router
from .authorization import allowed, applicable_permissions
from .catalog import router as catalog_router
from .config import ApplicationSettings
from .gold import router as gold_router
from .identity import (
    OIDCClient,
    audit,
    create_session,
    current_session,
    digest,
    resolve_user,
    sessions,
    users,
)
from .lineage import router as lineage_router
from .models import HealthResponse, SystemStatusResponse
from .operations import router as operations_router
from .organizations import router as organizations_router
from .pipelines import router as pipelines_router
from .products import router as products_router
from .quality_evaluations import router as quality_evaluations_router
from .quality_rules import router as quality_rules_router
from .requirements import router as requirements_router
from .schedules import router as schedules_router
from .status import DatabaseReadiness, StatusService
from .storage import StorageCapabilitiesResponse
from .storage import router as storage_router
from .transformations import router as transformations_router
from .workspaces import router as workspace_router

if TYPE_CHECKING:
    from sqlalchemy import Engine

    from .status import ReadinessProbe

LOGGER = logging.getLogger("dataris.api")
api = APIRouter(prefix="/api/v1")


class IdentityResponse(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str
    email_verified: bool


class PermissionsResponse(BaseModel):
    permissions: list[str]


class AuthorizationProbeResponse(BaseModel):
    authorized: bool


class LogoutResponse(BaseModel):
    status: str


class StructuredError(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: StructuredError


def _load_database_engine(settings: ApplicationSettings) -> Engine | None:
    if settings.database_config is None:
        return None
    document = load_yaml(settings.database_config)
    if not isinstance(document, Mapping):
        raise ValueError("Application database configuration is invalid")
    database = document.get("database")
    if not isinstance(database, Mapping):
        raise ValueError("Application database configuration is invalid")
    db_settings = DatabaseSettings.from_mapping(database)
    return create_postgres_engine(db_settings)


def _correlation_id(value: str | None) -> str:
    if value is not None:
        try:
            return str(uuid.UUID(value))
        except (ValueError, AttributeError):
            pass
    return str(uuid.uuid4())


def _csrf_valid(request: Request, session: Mapping[str, Any]) -> bool:
    cookie_value = request.cookies.get("dataris_csrf", "")
    header_value = request.headers.get("X-CSRF-Token", "")
    return bool(
        cookie_value
        and header_value
        and secrets.compare_digest(digest(cookie_value), digest(header_value))
        and secrets.compare_digest(digest(cookie_value), session["csrf_hash"])
    )


@api.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse(status="available")


@api.get(
    "/ready",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "A required service is unavailable"}},
    tags=["system"],
)
def ready(request: Request) -> JSONResponse:
    service: StatusService = request.app.state.status_service
    ready_state = service.database_ready()
    status = 200 if ready_state else 503
    return JSONResponse(
        status_code=status,
        content={"status": "ready" if ready_state else "unavailable"},
    )


@api.get("/status", response_model=SystemStatusResponse, tags=["system"])
def status(request: Request) -> SystemStatusResponse:
    service: StatusService = request.app.state.status_service
    return SystemStatusResponse.model_validate(service.as_dict())


def create_app(
    settings: ApplicationSettings | None = None,
    *,
    readiness_probe: ReadinessProbe | None = None,
) -> FastAPI:
    selected_settings = settings or ApplicationSettings.from_environment()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        engine: Engine | None = None
        probe = readiness_probe
        if probe is None:
            engine = _load_database_engine(selected_settings)
            if engine is not None:
                probe = DatabaseReadiness(engine)
        application.state.engine = engine
        application.state.settings = selected_settings
        application.state.oidc = OIDCClient.from_settings(selected_settings)
        application.state.status_service = StatusService(
            selected_settings.application_version,
            probe,
            identity_provider_configured=bool(selected_settings.oidc_issuer),
        )
        try:
            yield
        finally:
            if engine is not None:
                dispose_engine(engine)

    application = FastAPI(
        title="Dataris API",
        version=selected_settings.application_version,
        description="Dataris project data and operational APIs.",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    application.openapi_schema = None
    application.add_middleware(
        SessionMiddleware,
        secret_key=selected_settings.session_secret or secrets.token_urlsafe(32),
        same_site="lax",
        https_only=selected_settings.cookie_secure,
    )
    application.include_router(api)
    application.include_router(workspace_router)
    application.include_router(organizations_router)
    application.include_router(catalog_router)
    application.include_router(acquisition_router)
    application.include_router(storage_router)
    application.include_router(operations_router)
    application.include_router(schedules_router)
    application.include_router(transformations_router)
    application.include_router(pipelines_router)
    application.include_router(quality_rules_router)
    application.include_router(requirements_router)
    application.include_router(quality_evaluations_router)
    application.include_router(gold_router)
    application.include_router(products_router)
    application.include_router(lineage_router)

    def custom_openapi() -> dict[str, Any]:
        if application.openapi_schema is not None:
            return application.openapi_schema
        schema = get_openapi(
            title=application.title,
            version=application.version,
            description=application.description,
            routes=application.routes,
        )
        schema["components"]["schemas"]["StructuredError"] = StructuredError.model_json_schema(
            ref_template="#/components/schemas/{model}"
        )
        schema["components"]["schemas"]["ErrorResponse"] = ErrorResponse.model_json_schema(
            ref_template="#/components/schemas/{model}"
        )
        schema["components"]["schemas"]["StorageCapabilities"] = (
            StorageCapabilitiesResponse.model_json_schema()
        )
        schema["info"]["x-dataris-metadata-profile"] = {
            "id": "dataris-catalog/1.0",
            "mapping": "docs/frontend-handoff/STANDARDS_MAPPING.md",
            "status": "semantic-mapping; standards conformance not claimed",
            "standards": {
                "dcat": "W3C DCAT 3",
                "dcterms": "DCMI Metadata Terms",
                "prov": "W3C PROV-O",
                "table_schema": "Frictionless Table Schema v1.0.0",
            },
        }
        for path, methods in schema["paths"].items():
            if path.endswith("/storage/registered") or path.endswith("/storage"):
                for operation in methods.values():
                    if not isinstance(operation, dict) or "responses" not in operation:
                        continue
                    for response in operation["responses"].values():
                        for media in response.get("content", {}).values():
                            response_schema = media.get("schema", {})
                            if response_schema.get("type") == "object":
                                response_schema.setdefault("properties", {})[
                                    "capabilities"
                                ] = {"$ref": "#/components/schemas/StorageCapabilities"}
        for path in schema["paths"].values():
            for operation in path.values():
                if isinstance(operation, dict) and "responses" in operation:
                    for response in operation["responses"].values():
                        for media in response.get("content", {}).values():
                            if media.get("schema") == {}:
                                media["schema"] = {
                                    "type": "object",
                                    "additionalProperties": True,
                                    "description": "Open-ended JSON object; fields are defined by the runtime domain record.",
                                }
                    operation["responses"]["422"] = {
                        "description": "Request validation failed",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                            }
                        },
                    }
        application.openapi_schema = schema
        return schema

    application.openapi = custom_openapi

    @application.get("/api/v1/auth/login", tags=["identity"])
    async def login(request: Request, next: str = "/overview", locale: str = "en"):
        if not selected_settings.oidc_issuer:
            raise HTTPException(503, detail="Identity provider is not configured")
        if not next.startswith("/") or next.startswith(("//", "/api/")) or "\\" in next:
            next = "/overview"
        request.session["login_next"] = next
        return await request.app.state.oidc.provider().authorize_redirect(
            request,
            selected_settings.oidc_redirect_uri,
            ui_locales=locale if locale in {"en", "fa"} else "en",
        )

    @application.get("/api/v1/auth/callback", tags=["identity"])
    async def callback(request: Request):
        if not selected_settings.oidc_issuer:
            raise HTTPException(503, detail="Identity provider is not configured")
        try:
            token = await request.app.state.oidc.provider().authorize_access_token(
                request, leeway=0
            )
            claims = token.get("userinfo")
            if claims is None:
                raise ValueError("Verified ID token is missing")
            if claims.get("iss") != selected_settings.oidc_issuer.rstrip("/") or not claims.get(
                "sub"
            ):
                raise ValueError("Issuer or subject is invalid")
            engine = request.app.state.engine
            if engine is None:
                raise RuntimeError("Identity persistence is unavailable")
            from datetime import UTC, datetime

            now = datetime.now(UTC)
            with engine.begin() as connection:
                user = resolve_user(connection, dict(claims), now)
                if not user["active"]:
                    audit(connection, user["id"], "authentication", "disabled", now)
                    raise HTTPException(403, detail="Account is disabled")
                raw, csrf, _session_id = create_session(
                    connection, user["id"], now, selected_settings.session_lifetime_seconds
                )
                audit(connection, user["id"], "authentication", "succeeded", now)
            destination = request.session.pop("login_next", "/overview")
            response = RedirectResponse(
                f"{selected_settings.web_origin}/auth/callback?next={quote(destination, safe='/')}",
                status_code=303,
            )
            response.set_cookie(
                "dataris_session",
                raw,
                httponly=True,
                secure=selected_settings.cookie_secure,
                samesite="lax",
                max_age=selected_settings.session_lifetime_seconds,
                path="/",
            )
            response.set_cookie(
                "dataris_csrf",
                csrf,
                httponly=False,
                secure=selected_settings.cookie_secure,
                samesite="lax",
                max_age=selected_settings.session_lifetime_seconds,
                path="/",
            )
            return response
        except HTTPException:
            raise
        except Exception:
            engine = request.app.state.engine
            if engine is not None:
                from datetime import UTC, datetime

                with engine.begin() as connection:
                    audit(connection, None, "authentication", "failed", datetime.now(UTC))
            return RedirectResponse(
                f"{selected_settings.web_origin}/sign-in?error=authentication_failed",
                status_code=303,
            )

    def _authenticated_session(request: Request):
        engine = request.app.state.engine
        if engine is None:
            raise HTTPException(503, detail="Identity service is unavailable")
        from datetime import UTC, datetime

        with engine.begin() as connection:
            session = current_session(
                connection, request.cookies.get("dataris_session"), datetime.now(UTC)
            )
            if session is None:
                raise HTTPException(401, detail="Authentication required")
        request.state.session = session
        return session

    authenticated = _authenticated_session

    def authenticate_session(request: Request):
        return _authenticated_session(request)

    application.state.authenticate_session = authenticate_session
    application.state.authenticate_session = authenticate_session
    application.state.csrf_valid = _csrf_valid

    @application.get("/api/v1/auth/me", response_model=IdentityResponse, tags=["identity"])
    async def me(request: Request):
        session = authenticated(request)
        return {
            "id": str(session["user_id"]),
            "display_name": session["display_name"],
            "email": session["email"],
            "email_verified": session["email_verified"],
        }

    @application.get("/api/v1/auth/permissions", response_model=PermissionsResponse, tags=["identity"])
    def get_permissions(request: Request):
        session = authenticated(request)
        with request.app.state.engine.begin() as connection:
            return {"permissions": applicable_permissions(connection, session["user_id"])}

    @application.get("/api/v1/auth/protected", response_model=AuthorizationProbeResponse, tags=["authorization"])
    def protected(request: Request):
        session = authenticated(request)
        with request.app.state.engine.begin() as connection:
            if not allowed(connection, session["user_id"], "authorization:probe"):
                raise HTTPException(403, detail="Permission denied")
        return {"authorized": True}

    @application.post("/api/v1/auth/logout", response_model=LogoutResponse, tags=["identity"])
    def logout(request: Request, response: Response):
        session = authenticated(request)
        if not _csrf_valid(request, session):
            raise HTTPException(403, detail="CSRF validation failed")
        from datetime import UTC, datetime

        with request.app.state.engine.begin() as connection:
            connection.execute(
                update(sessions)
                .where(sessions.c.id == session["session_id"])
                .values(revoked_at=datetime.now(UTC))
            )
            audit(connection, session["user_id"], "logout", "succeeded", datetime.now(UTC))
        response.delete_cookie("dataris_session", path="/")
        response.delete_cookie("dataris_csrf", path="/")
        return {"status": "signed_out"}

    @application.post("/api/v1/admin/users/{user_id}/roles", tags=["authorization"])
    def assign_platform_role(user_id: uuid.UUID, request: Request):
        actor = authenticated(request)
        if not _csrf_valid(request, actor):
            raise HTTPException(403, detail="CSRF validation failed")
        from datetime import UTC, datetime

        engine = request.app.state.engine
        with engine.begin() as connection:
            if not allowed(connection, actor["user_id"], "instance:admin"):
                raise HTTPException(403, detail="Permission denied")
            target = connection.execute(
                select(users.c.id).where(users.c.id == user_id, users.c.active.is_(True))
            ).scalar_one_or_none()
            if target is None:
                raise HTTPException(404, detail="Resource not found")
            from .authorization import bootstrap_admin

            bootstrap_admin(
                connection,
                target,
                datetime.now(UTC),
                audit_event="role_assignment",
                actor_user_id=actor["user_id"],
            )
        return {"status": "assigned"}

    @application.middleware("http")
    async def correlation_and_access_log(request: Request, call_next: Any):
        correlation_id = _correlation_id(request.headers.get("X-Request-ID"))
        request.state.correlation_id = correlation_id
        try:
            response = await call_next(request)
        except Exception as error:
            route = request.scope.get("route")
            route_path = getattr(route, "path", "/unmatched")
            frames = [
                (frame.filename, frame.name, frame.lineno)
                for frame in traceback.extract_tb(error.__traceback__)
            ]
            chain = []
            current: BaseException | None = error
            while current is not None:
                chain.append({"type": type(current).__name__})
                current = current.__cause__ or current.__context__
            LOGGER.error(
                "API request failed route=%s request_id=%s error_type=%s chain=%s frames=%s",
                route_path,
                correlation_id,
                type(error).__name__,
                chain,
                frames,
            )
            response = JSONResponse(
                status_code=500,
                content={"error": {"code": "internal_error", "message": "Request failed"}},
            )
        response.headers["X-Request-ID"] = correlation_id
        route = request.scope.get("route")
        route_path = getattr(route, "path", "/unmatched")
        LOGGER.info(
            "API request method=%s route=%s status=%d request_id=%s",
            request.method,
            route_path,
            response.status_code,
            correlation_id,
        )
        return response

    @application.exception_handler(Exception)
    async def structured_error(request: Request, error: Exception) -> JSONResponse:
        del error
        correlation_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "Request failed"}},
            headers={"X-Request-ID": correlation_id},
        )

    @application.exception_handler(404)
    async def not_found(request: Request, error: Exception) -> JSONResponse:
        del error
        correlation_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "not_found", "message": "Resource not found"}},
            headers={"X-Request-ID": correlation_id},
        )

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        correlation_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        code, message = (
            ("not_found", "Resource not found")
            if error.status_code == 404
            else (
                "request_error",
                error.detail if isinstance(error.detail, str) else "Request could not be completed",
            )
        )
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": code, "message": message}},
            headers={"X-Request-ID": correlation_id},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        del error
        correlation_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "invalid_request", "message": "Request validation failed"}},
            headers={"X-Request-ID": correlation_id},
        )

    return application


app = create_app()
