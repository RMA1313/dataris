"""Typed response contracts for unauthenticated system endpoints."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class SafeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthResponse(SafeResponse):
    status: Literal["available", "ready", "unavailable"]


class ApplicationStatus(SafeResponse):
    status: Literal["available"]
    version: str


class EngineStatus(SafeResponse):
    version: str
    runtime: str


class DatabaseStatus(SafeResponse):
    status: Literal["ready", "unavailable"]


class CapabilitiesStatus(SafeResponse):
    identity_provider: str
    project_data_api: bool
    registry_api: bool


class SystemStatusResponse(SafeResponse):
    application: ApplicationStatus
    engine: EngineStatus
    database: DatabaseStatus
    capabilities: CapabilitiesStatus
