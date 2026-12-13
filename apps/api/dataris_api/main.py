"""FastAPI application factory and the pre-identity safe API surface."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine, dispose_engine

from .config import ApplicationSettings
from .models import HealthResponse, SystemStatusResponse
from .status import DatabaseReadiness, StatusService

if TYPE_CHECKING:
    from sqlalchemy import Engine

    from .status import ReadinessProbe

LOGGER = logging.getLogger("dataris.api")
api = APIRouter(prefix="/api/v1")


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
        application.state.status_service = StatusService(
            selected_settings.application_version, probe
        )
        try:
            yield
        finally:
            if engine is not None:
                dispose_engine(engine)

    application = FastAPI(
        title="Dataris API",
        version=selected_settings.application_version,
        description="Safe application status endpoints. Identity integration is pending.",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    application.include_router(api)

    @application.middleware("http")
    async def correlation_and_access_log(request: Request, call_next: Any):
        correlation_id = _correlation_id(request.headers.get("X-Request-ID"))
        request.state.correlation_id = correlation_id
        try:
            response = await call_next(request)
        except Exception:
            route = request.scope.get("route")
            route_path = getattr(route, "path", "/unmatched")
            LOGGER.error("API request failed route=%s request_id=%s", route_path, correlation_id)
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
                "Request could not be completed",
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
