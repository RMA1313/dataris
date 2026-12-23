"""Project-scoped catalog access over canonical registry records."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import String, cast, exists, func, literal, or_, select, union_all
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.dialects.postgresql import insert as pg_insert

from dataris.asset_registry import (
    AssetRegistry,
    StorageRootRecord,
    asset_locations,
    assets,
    storage_roots,
)
from dataris.configuration import materialization_settings
from dataris.discovery import discover_registered_asset
from dataris.local_storage import resolve_local_path
from dataris.registry import (
    Registry,
    collectors,
    dataset_releases,
    dataset_snapshots,
    datasets,
    distributions,
    external_identifiers,
    layer_acceptance_decisions,
    processing_executions,
    project_datasets,
    project_sources,
    project_storage_locations,
    publishers,
    registry_identities,
    source_collectors,
    source_datasets,
    sources,
)
from dataris.storage_backends import S3StorageBackend

from .authorization import allowed, scoped_permissions
from .identity import audit, workspace_projects, workspaces

router = APIRouter(prefix="/api/v1")
registry = Registry()
Entity = Literal[
    "datasets",
    "sources",
    "publishers",
    "collectors",
    "assets",
    "releases",
    "snapshots",
    "distributions",
]
PAGE_SIZE = 100
UUID = uuid.UUID


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document: dict[str, Any]

    @field_validator("document")
    @classmethod
    def validate_registry_document(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(value, dict) or not isinstance(value.get("id"), str):
            raise ValueError("A canonical registry identity is required")
        try:
            UUID(value["id"])
        except ValueError as error:
            raise ValueError("Canonical registry identity must be a UUID") from error
        if value.get("kind") not in {"dataset", "source", "publisher"}:
            raise ValueError("Catalog registration kind is unsupported")
        return value


class DescriptiveMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)


class CatalogSearchItem(BaseModel):
    kind: Literal["sources", "datasets", "assets"]
    id: UUID
    name: str
    description: str | None = None
    dataset_id: UUID | None = None
    format: str | None = None
    layer: str | None = None
    storage_id: UUID | None = None
    quality: str | None = None
    acceptance: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CatalogSearchResponse(BaseModel):
    items: list[CatalogSearchItem]
    total: int
    limit: int
    offset: int


class CatalogPageResponse(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class CatalogCapabilitiesResponse(BaseModel):
    can_associate: bool
    can_update: bool
    can_read_asset_content: bool


class MetadataCompletenessResponse(BaseModel):
    dataset_id: UUID
    profile: Literal["dataris-catalog/1.0"]
    completeness: Literal["complete", "incomplete"]
    known_fields: list[str]
    unknown_fields: list[str]
    unsupported_fields: list[str]


class ReleaseComparisonResponse(BaseModel):
    dataset_id: UUID
    profile: Literal["dataris-catalog/1.0"]
    outcome: Literal["comparable", "incomparable"]
    reason: Literal["release_not_found", "version_unknown", "profile_mismatch"] | None
    left_release_id: UUID
    right_release_id: UUID
    changes: list[dict[str, Any]]


class AssetProfileResponse(BaseModel):
    execution_id: UUID | None
    completed_at: str | None
    discovery: dict[str, Any] | None
    is_current: bool


class CatalogIdentityEntity(BaseModel):
    id: UUID
    name: str


class CatalogIdentityCandidate(CatalogIdentityEntity):
    reasons: list[str]


class CatalogIdentityResponse(BaseModel):
    outcome: Literal["none", "exact", "candidate", "conflict"]
    entity: CatalogIdentityEntity | None
    candidates: list[CatalogIdentityCandidate]
    conflicts: list[CatalogIdentityEntity] = Field(default_factory=list)
    automatic_merge: bool = False


class DescriptiveMetadataResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    metadata: dict[str, Any]


class Association(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: UUID
    entity_kind: Literal["dataset", "source"]


class IdentityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scheme: str = Field(min_length=1, max_length=255, pattern=r"^https?://[^\s]+$")
    value: str = Field(min_length=1, max_length=2048, pattern=r"^\S(?:.*\S)?$")


class AssociationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _authenticate(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(_authenticate))


def _authorized_project(
    connection,
    user_id: UUID,
    workspace_id: UUID,
    project_id: UUID,
    permission: str = "project:read",
) -> None:
    linked = connection.execute(
        select(workspace_projects.c.project_id)
        .join(workspaces, workspaces.c.id == workspace_projects.c.workspace_id)
        .where(
            workspace_projects.c.workspace_id == workspace_id,
            workspace_projects.c.project_id == project_id,
            workspace_projects.c.status == "active",
            workspaces.c.status == "active",
        )
    ).scalar_one_or_none()
    permissions = scoped_permissions(connection, user_id, "project", str(project_id))
    if permission == "project:associate":
        permissions.extend(scoped_permissions(connection, user_id, "workspace", str(workspace_id)))
    if permission == "project:update":
        permissions.extend(scoped_permissions(connection, user_id, "workspace", str(workspace_id)))
        permissions.extend(scoped_permissions(connection, user_id, "project", str(project_id)))
    if linked is None or (
        permission not in permissions and not allowed(connection, user_id, permission)
    ):
        raise HTTPException(404, "Resource not found")


def _project_entity(kind: str):
    if kind == "dataset":
        return datasets, project_datasets, project_datasets.c.dataset_id
    if kind == "source":
        return sources, project_sources, project_sources.c.source_id
    raise HTTPException(422, "Unsupported catalog entity")


def _shared_candidates(connection, user_id: UUID, destination_id: UUID, kind: str) -> set[UUID]:
    association = project_datasets if kind == "dataset" else project_sources
    key = association.c.dataset_id if kind == "dataset" else association.c.source_id
    projects = connection.execute(
        select(workspace_projects.c.project_id, workspace_projects.c.workspace_id)
        .join(workspaces, workspaces.c.id == workspace_projects.c.workspace_id)
        .where(workspaces.c.status == "active", workspace_projects.c.status == "active")
        .distinct()
    ).all()
    readable = [
        project_id
        for project_id, workspace_id in projects
        if project_id != destination_id
        and (
            "project:read" in scoped_permissions(connection, user_id, "project", str(project_id))
            or "project:read"
            in scoped_permissions(connection, user_id, "workspace", str(workspace_id))
            or allowed(connection, user_id, "project:read")
        )
    ]
    if not readable:
        return set()
    return set(
        connection.execute(
            select(key)
            .where(association.c.project_id.in_(readable), association.c.enabled.is_(True))
            .distinct()
        ).scalars()
    )


def _query(kind: Entity, project_id: UUID):
    visible_datasets = select(project_datasets.c.dataset_id).where(
        project_datasets.c.project_id == project_id, project_datasets.c.enabled.is_(True)
    )
    visible_sources = select(project_sources.c.source_id).where(
        project_sources.c.project_id == project_id, project_sources.c.enabled.is_(True)
    )
    if kind == "datasets":
        return select(datasets).where(datasets.c.id.in_(visible_datasets))
    if kind == "sources":
        return select(sources).where(sources.c.id.in_(visible_sources))
    if kind == "publishers":
        return select(publishers).where(
            publishers.c.id.in_(
                select(sources.c.publisher_id).where(
                    sources.c.id.in_(visible_sources), sources.c.publisher_id.is_not(None)
                )
            )
        )
    if kind == "collectors":
        return (
            select(collectors)
            .distinct()
            .join(source_collectors, source_collectors.c.collector_id == collectors.c.id)
            .where(source_collectors.c.source_id.in_(visible_sources))
        )
    if kind == "assets":
        return select(assets).where(assets.c.dataset_id.in_(visible_datasets))
    if kind == "releases":
        return select(dataset_releases).where(dataset_releases.c.dataset_id.in_(visible_datasets))
    if kind == "snapshots":
        return select(dataset_snapshots).where(dataset_snapshots.c.dataset_id.in_(visible_datasets))
    return select(distributions).where(distributions.c.dataset_id.in_(visible_datasets))


def _safe_row(row: dict[str, Any], kind: Entity) -> dict[str, Any]:
    if kind == "sources":
        row.pop("configuration", None)
    return row


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/capabilities",
    response_model=CatalogCapabilitiesResponse,
)
def catalog_capabilities(workspace_id: UUID, project_id: UUID, request: Request) -> dict[str, bool]:
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permissions = scoped_permissions(connection, actor, "project", str(project_id))
        permissions.extend(scoped_permissions(connection, actor, "workspace", str(workspace_id)))
        return {
            "can_associate": "project:associate" in permissions
            or allowed(connection, actor, "project:associate"),
            "can_update": "project:update" in permissions
            or allowed(connection, actor, "project:update"),
            "can_read_asset_content": "asset:content:read" in permissions
            or "project:update" in permissions
            or allowed(connection, actor, "asset:content:read"),
        }


_PROFILE_METADATA_FIELDS = (
    "license",
    "accessRights",
    "temporal",
    "spatial",
    "accrualPeriodicity",
    "language",
)
_UNSUPPORTED_PROFILE_FIELDS = ("data_service", "rdf_serialization", "external_validation")


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_id}/metadata-completeness",
    response_model=MetadataCompletenessResponse,
)
def metadata_completeness(
    workspace_id: UUID, project_id: UUID, dataset_id: UUID, request: Request
) -> dict[str, Any]:
    """Report recorded metadata coverage without inferring absent profile terms."""
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = (
            connection.execute(
                select(datasets.c.name, datasets.c.description, datasets.c.metadata).where(
                    datasets.c.id == dataset_id,
                    datasets.c.id.in_(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Resource not found")
    metadata = row["metadata"] if isinstance(row["metadata"], dict) else {}
    fields = {"title": row["name"], "description": row["description"], **metadata}
    known = [name for name, value in fields.items() if value is not None and value != ""]
    unknown = [
        name for name in ("title", "description", *_PROFILE_METADATA_FIELDS) if name not in known
    ]
    return {
        "dataset_id": dataset_id,
        "profile": "dataris-catalog/1.0",
        "completeness": "complete" if not unknown else "incomplete",
        "known_fields": sorted(known),
        "unknown_fields": unknown,
        "unsupported_fields": list(_UNSUPPORTED_PROFILE_FIELDS),
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_id}/release-comparison",
    response_model=ReleaseComparisonResponse,
)
def compare_releases(
    workspace_id: UUID,
    project_id: UUID,
    dataset_id: UUID,
    request: Request,
    left_release_id: UUID,
    right_release_id: UUID,
) -> dict[str, Any]:
    """Compare explicitly recorded profile metadata for two known releases."""
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        visible = connection.execute(
            select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.dataset_id == dataset_id,
                project_datasets.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if visible is None:
            raise HTTPException(404, "Resource not found")
        rows = (
            connection.execute(
                select(dataset_releases).where(
                    dataset_releases.c.dataset_id == dataset_id,
                    dataset_releases.c.id.in_([left_release_id, right_release_id]),
                )
            )
            .mappings()
            .all()
        )
    by_id = {row["id"]: row for row in rows}
    reason = None
    outcome: Literal["comparable", "incomparable"] = "comparable"
    changes: list[dict[str, Any]] = []
    if len(by_id) != 2:
        outcome, reason = "incomparable", "release_not_found"
    elif not all(
        by_id[release_id]["version_known"] for release_id in (left_release_id, right_release_id)
    ):
        outcome, reason = "incomparable", "version_unknown"
    else:
        left_meta = by_id[left_release_id]["metadata"] or {}
        right_meta = by_id[right_release_id]["metadata"] or {}
        if not isinstance(left_meta, dict) or not isinstance(right_meta, dict):
            outcome, reason = "incomparable", "profile_mismatch"
        for field in sorted(set(left_meta) | set(right_meta)) if outcome == "comparable" else []:
            left_value, right_value = left_meta.get(field), right_meta.get(field)
            if (
                field not in left_meta
                or field not in right_meta
                or left_value is None
                or right_value is None
            ):
                outcome, reason = "incomparable", "profile_mismatch"
                changes = []
                break
            if left_value != right_value:
                changes.append({"field": field, "left": left_value, "right": right_value})
    return {
        "dataset_id": dataset_id,
        "profile": "dataris-catalog/1.0",
        "outcome": outcome,
        "reason": reason,
        "left_release_id": left_release_id,
        "right_release_id": right_release_id,
        "changes": changes,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/search",
    response_model=CatalogSearchResponse,
)
def search_catalog(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    source_id: UUID | None = None,
    dataset_id: UUID | None = None,
    format: str | None = Query(default=None, max_length=255),
    layer: str | None = Query(default=None, max_length=64),
    storage_id: UUID | None = None,
    quality: str | None = Query(default=None, max_length=64),
    acceptance: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
):
    """Search the current project's canonical sources, datasets, and registered assets."""
    actor = request.state.session["user_id"]
    visible_datasets = select(project_datasets.c.dataset_id).where(
        project_datasets.c.project_id == project_id, project_datasets.c.enabled.is_(True)
    )
    visible_sources = select(project_sources.c.source_id).where(
        project_sources.c.project_id == project_id, project_sources.c.enabled.is_(True)
    )
    pattern = f"%{q}%" if q else None
    source_search = select(
        literal("sources").label("kind"),
        sources.c.id,
        sources.c.name,
        sources.c.description,
        literal(None, type_=PG_UUID(as_uuid=True)).label("dataset_id"),
        literal(None, type_=String).label("format"),
        literal(None, type_=String).label("layer"),
        literal(None, type_=PG_UUID(as_uuid=True)).label("storage_id"),
        literal(None, type_=String).label("quality"),
        literal(None, type_=String).label("acceptance"),
        sources.c.metadata.label("metadata"),
    ).where(sources.c.id.in_(visible_sources))
    if source_id:
        source_search = source_search.where(sources.c.id == source_id)
    dataset_search = select(
        literal("datasets").label("kind"),
        datasets.c.id,
        datasets.c.name,
        datasets.c.description,
        literal(None, type_=PG_UUID(as_uuid=True)).label("dataset_id"),
        literal(None, type_=String).label("format"),
        literal(None, type_=String).label("layer"),
        literal(None, type_=PG_UUID(as_uuid=True)).label("storage_id"),
        literal(None, type_=String).label("quality"),
        literal(None, type_=String).label("acceptance"),
        datasets.c.metadata.label("metadata"),
    ).where(datasets.c.id.in_(visible_datasets))
    source_dataset_link = (
        exists(
            select(1)
            .select_from(source_datasets)
            .where(
                source_datasets.c.dataset_id == datasets.c.id,
                source_datasets.c.source_id == source_id,
                sources.c.id.in_(visible_sources),
            )
        )
        if source_id
        else literal(True)
    )
    dataset_search = dataset_search.where(source_dataset_link)
    asset_query = (
        select(
            literal("assets").label("kind"),
            assets.c.id,
            func.coalesce(assets.c.original_filename, cast(assets.c.id, String)).label("name"),
            literal(None, type_=String).label("description"),
            assets.c.dataset_id,
            func.coalesce(assets.c.metadata["format"].astext, assets.c.media_type).label("format"),
            assets.c.metadata["layer"].astext.label("layer"),
            asset_locations.c.storage_id,
            literal(None, type_=String).label("quality"),
            literal(None, type_=String).label("acceptance"),
            assets.c.metadata.label("metadata"),
        )
        .select_from(assets.outerjoin(asset_locations, asset_locations.c.asset_id == assets.c.id))
        .where(assets.c.dataset_id.in_(visible_datasets), assets.c.state == "finalized")
    )
    if source_id:
        asset_query = asset_query.where(
            exists(
                select(1)
                .select_from(source_datasets)
                .where(
                    source_datasets.c.dataset_id == assets.c.dataset_id,
                    source_datasets.c.source_id == source_id,
                    source_datasets.c.source_id.in_(visible_sources),
                )
            )
        )
    if dataset_id:
        dataset_search = dataset_search.where(datasets.c.id == dataset_id)
        asset_query = asset_query.where(assets.c.dataset_id == dataset_id)
    if format:
        asset_query = asset_query.where(
            or_(assets.c.metadata["format"].astext.ilike(format), assets.c.media_type.ilike(format))
        )
        source_search = source_search.where(literal(False))
        dataset_search = dataset_search.where(literal(False))
    if layer:
        asset_query = asset_query.where(assets.c.metadata["layer"].astext.ilike(layer))
        source_search = source_search.where(literal(False))
        dataset_search = dataset_search.where(literal(False))
    if storage_id:
        asset_query = asset_query.where(asset_locations.c.storage_id == storage_id)
        source_search = source_search.where(literal(False))
        dataset_search = dataset_search.where(literal(False))
    if quality:
        asset_query = asset_query.where(
            exists(
                select(1)
                .select_from(processing_executions)
                .where(
                    processing_executions.c.asset_id == assets.c.id,
                    processing_executions.c.stage_outcomes["quality"]["outcome"].astext.ilike(
                        quality
                    ),
                )
            )
        )
        source_search = source_search.where(literal(False))
        dataset_search = dataset_search.where(literal(False))
    if acceptance:
        asset_query = asset_query.where(
            exists(
                select(1)
                .select_from(layer_acceptance_decisions)
                .where(
                    layer_acceptance_decisions.c.asset_id == assets.c.id,
                    layer_acceptance_decisions.c.decision["decision"].astext.ilike(acceptance),
                )
            )
        )
        source_search = source_search.where(literal(False))
        dataset_search = dataset_search.where(literal(False))
    if q:
        source_search = source_search.where(
            or_(
                sources.c.name.ilike(pattern),
                sources.c.description.ilike(pattern),
                cast(sources.c.id, String).ilike(pattern),
                cast(sources.c.metadata, String).ilike(pattern),
            )
        )
        dataset_search = dataset_search.where(
            or_(
                datasets.c.name.ilike(pattern),
                datasets.c.description.ilike(pattern),
                cast(datasets.c.id, String).ilike(pattern),
                cast(datasets.c.metadata, String).ilike(pattern),
            )
        )
        asset_query = asset_query.where(
            or_(
                assets.c.original_filename.ilike(pattern),
                assets.c.media_type.ilike(pattern),
                cast(assets.c.id, String).ilike(pattern),
                cast(assets.c.metadata, String).ilike(pattern),
            )
        )
    combined = union_all(source_search, dataset_search, asset_query).subquery("catalog_search")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        total = connection.execute(select(func.count()).select_from(combined)).scalar_one()
        rows = (
            connection.execute(
                select(combined)
                .order_by(combined.c.kind, combined.c.name, combined.c.id)
                .limit(limit)
                .offset(offset)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows], "total": total, "limit": limit, "offset": offset}


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/{kind}",
    response_model=CatalogPageResponse,
)
def list_entities(
    workspace_id: UUID,
    project_id: UUID,
    kind: Entity,
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    sort: str = Query(
        default="name",
        pattern="^(name|updated_at|created_at|registered_at|observed_at|byte_size|version|published_at|format|original_filename|media_type)$",
    ),
):
    user_id = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, user_id, workspace_id, project_id)
        query = _query(kind, project_id)
        table = {
            "datasets": datasets,
            "sources": sources,
            "publishers": publishers,
            "collectors": collectors,
            "assets": assets,
            "releases": dataset_releases,
            "snapshots": dataset_snapshots,
            "distributions": distributions,
        }[kind]
        if q:
            searchable = [
                column
                for column in (
                    "name",
                    "description",
                    "format",
                    "media_type",
                    "original_filename",
                    "version",
                )
                if column in table.c
            ]
            query = query.where(
                or_(
                    cast(table.c.id, String).ilike(f"%{q}%"),
                    *(table.c[name].ilike(f"%{q}%") for name in searchable),
                )
            )
        if kind == "assets":
            query = query.where(
                assets.c.dataset_id.in_(
                    select(project_datasets.c.dataset_id).where(
                        project_datasets.c.project_id == project_id,
                        project_datasets.c.enabled.is_(True),
                    )
                )
            )
        total = connection.execute(select(func.count()).select_from(query.subquery())).scalar_one()
        default_sort = {
            "assets": "original_filename",
            "releases": "version",
            "snapshots": "observed_at",
            "distributions": "format",
        }.get(kind, "name")
        order = table.c.get(sort)
        if order is None:
            order = table.c.get(default_sort)
        if order is None:
            order = table.c.id
        rows = (
            connection.execute(query.order_by(order, table.c.id).limit(limit).offset(offset))
            .mappings()
            .all()
        )
    return {
        "items": [_safe_row(dict(row), kind) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets")
def list_datasets_compat(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    sort: str = Query(default="name", pattern="^(name|updated_at)$"),
):
    return list_entities(workspace_id, project_id, "datasets", request, q, limit, offset, sort)


@router.get("/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_id}")
def get_dataset(workspace_id: UUID, project_id: UUID, dataset_id: UUID, request: Request):
    return get_entity(workspace_id, project_id, "datasets", dataset_id, request)


@router.get("/workspaces/{workspace_id}/projects/{project_id}/catalog/{kind}/{entity_id}")
def get_entity(
    workspace_id: UUID, project_id: UUID, kind: Entity, entity_id: UUID, request: Request
):
    user_id = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, user_id, workspace_id, project_id)
        row = (
            connection.execute(
                _query(kind, project_id).where(
                    {
                        "datasets": datasets,
                        "sources": sources,
                        "publishers": publishers,
                        "collectors": collectors,
                        "assets": assets,
                        "releases": dataset_releases,
                        "snapshots": dataset_snapshots,
                        "distributions": distributions,
                    }[kind].c.id
                    == entity_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Resource not found")
        result = _safe_row(dict(row), kind)
        if kind in {"datasets", "sources"}:
            result["external_ids"] = [
                dict(item)
                for item in connection.execute(
                    select(
                        external_identifiers.c.scheme,
                        external_identifiers.c.value,
                        external_identifiers.c.verified,
                    ).where(
                        external_identifiers.c.entity_kind
                        == ("dataset" if kind == "datasets" else "source"),
                        external_identifiers.c.entity_id == entity_id,
                    )
                ).mappings()
            ]
            result["sources"] = [
                dict(item)
                for item in connection.execute(
                    select(sources.c.id, sources.c.name, sources.c.description)
                    .join(source_datasets)
                    .where(
                        source_datasets.c.dataset_id == entity_id,
                        source_datasets.c.source_id.in_(
                            select(project_sources.c.source_id).where(
                                project_sources.c.project_id == project_id,
                                project_sources.c.enabled.is_(True),
                            )
                        ),
                        sources.c.id.in_(
                            select(project_sources.c.source_id).where(
                                project_sources.c.project_id == project_id,
                                project_sources.c.enabled.is_(True),
                            )
                        ),
                    )
                ).mappings()
            ]
            result["publishers"] = [
                dict(item)
                for item in connection.execute(
                    select(publishers)
                    .join(sources, sources.c.publisher_id == publishers.c.id)
                    .join(source_datasets)
                    .where(
                        source_datasets.c.dataset_id == entity_id,
                        source_datasets.c.source_id.in_(
                            select(project_sources.c.source_id).where(
                                project_sources.c.project_id == project_id,
                                project_sources.c.enabled.is_(True),
                            )
                        ),
                        sources.c.id.in_(
                            select(project_sources.c.source_id).where(
                                project_sources.c.project_id == project_id,
                                project_sources.c.enabled.is_(True),
                            )
                        ),
                    )
                ).mappings()
            ]
            visible_dataset = select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
            )
            result["releases"] = [
                dict(item)
                for item in connection.execute(
                    select(dataset_releases)
                    .where(
                        dataset_releases.c.dataset_id == entity_id,
                        dataset_releases.c.dataset_id.in_(visible_dataset),
                    )
                    .order_by(dataset_releases.c.registered_at)
                ).mappings()
            ]
            result["snapshots"] = [
                dict(item)
                for item in connection.execute(
                    select(dataset_snapshots)
                    .where(
                        dataset_snapshots.c.dataset_id == entity_id,
                        dataset_snapshots.c.dataset_id.in_(visible_dataset),
                    )
                    .order_by(dataset_snapshots.c.observed_at)
                ).mappings()
            ]
            result["distributions"] = [
                dict(item)
                for item in connection.execute(
                    select(distributions).where(
                        distributions.c.dataset_id == entity_id,
                        distributions.c.dataset_id.in_(visible_dataset),
                    )
                ).mappings()
            ]
            result["assets"] = [
                dict(item)
                for item in connection.execute(
                    select(assets)
                    .where(
                        assets.c.dataset_id == entity_id,
                        assets.c.dataset_id.in_(visible_dataset),
                    )
                    .order_by(assets.c.created_at)
                ).mappings()
            ]
            for release in result["releases"]:
                release["supersedes"] = (
                    str(release["supersedes_id"]) if release.get("supersedes_id") else None
                )
            version_history = []
            for snapshot in result["snapshots"]:
                snapshot["kind"] = "snapshots"
                snapshot["observed_at"] = snapshot["observed_at"].isoformat()
                version_history.append(snapshot)
            for release in result["releases"]:
                version_history.append({"kind": "releases", **release})
            result["version_history"] = sorted(
                version_history,
                key=lambda item: str(item.get("observed_at") or item.get("registered_at") or ""),
            )
            for relation, relation_kind in (
                ("sources", "sources"),
                ("publishers", "publishers"),
                ("releases", "releases"),
                ("snapshots", "snapshots"),
                ("distributions", "distributions"),
                ("assets", "assets"),
            ):
                result[relation] = [
                    {"kind": relation_kind, **related} for related in result[relation]
                ]
        if kind == "sources":
            collector_scope = select(project_sources.c.source_id).where(
                project_sources.c.project_id == project_id,
                project_sources.c.enabled.is_(True),
            )
            result["collectors"] = [
                {"kind": "collectors", **dict(item)}
                for item in connection.execute(
                    select(collectors.c.id, collectors.c.name, collectors.c.version)
                    .join(source_collectors, source_collectors.c.collector_id == collectors.c.id)
                    .where(
                        source_collectors.c.source_id == entity_id,
                        source_collectors.c.source_id.in_(collector_scope),
                    )
                ).mappings()
            ]
            visible_datasets = select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
            )
            result["datasets"] = [
                {"kind": "datasets", **dict(item)}
                for item in connection.execute(
                    select(datasets.c.id, datasets.c.name, datasets.c.description)
                    .join(source_datasets, source_datasets.c.dataset_id == datasets.c.id)
                    .where(
                        source_datasets.c.source_id == entity_id,
                        datasets.c.id.in_(visible_datasets),
                    )
                ).mappings()
            ]
            if result.get("publisher_id") is not None:
                publisher = (
                    connection.execute(
                        select(publishers.c.id, publishers.c.name, publishers.c.description).where(
                            publishers.c.id == result["publisher_id"]
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                result["publishers"] = (
                    [{"kind": "publishers", **dict(publisher)}] if publisher else []
                )
        if kind == "publishers":
            result["sources"] = [
                {"kind": "sources", **dict(item)}
                for item in connection.execute(
                    select(sources.c.id, sources.c.name, sources.c.description).where(
                        sources.c.publisher_id == entity_id,
                        sources.c.id.in_(
                            select(project_sources.c.source_id).where(
                                project_sources.c.project_id == project_id,
                                project_sources.c.enabled.is_(True),
                            )
                        ),
                    )
                ).mappings()
            ]
            publisher_dataset_ids = select(source_datasets.c.dataset_id).where(
                source_datasets.c.source_id.in_(
                    select(sources.c.id).where(
                        sources.c.publisher_id == entity_id,
                        sources.c.id.in_(
                            select(project_sources.c.source_id).where(
                                project_sources.c.project_id == project_id,
                                project_sources.c.enabled.is_(True),
                            )
                        ),
                    )
                )
            )
            result["datasets"] = [
                {"kind": "datasets", **dict(item)}
                for item in connection.execute(
                    select(datasets.c.id, datasets.c.name, datasets.c.description)
                    .where(
                        datasets.c.id.in_(publisher_dataset_ids),
                        datasets.c.id.in_(
                            select(project_datasets.c.dataset_id).where(
                                project_datasets.c.project_id == project_id,
                                project_datasets.c.enabled.is_(True),
                            )
                        ),
                    )
                    .distinct()
                ).mappings()
            ]
        if kind == "releases":
            result["supersedes"] = (
                str(result["supersedes_id"]) if result.get("supersedes_id") else None
            )
            visible_dataset = select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
            )
            result["snapshots"] = [
                {
                    "kind": "snapshots",
                    "id": str(item["id"]),
                    "observed_at": item["observed_at"].isoformat(),
                }
                for item in connection.execute(
                    select(dataset_snapshots.c.id, dataset_snapshots.c.observed_at).where(
                        dataset_snapshots.c.dataset_id == result["dataset_id"],
                        dataset_snapshots.c.release_id == entity_id,
                        dataset_snapshots.c.dataset_id.in_(visible_dataset),
                    )
                ).mappings()
            ]
        if kind == "distributions":
            if result.get("release_id"):
                release = (
                    connection.execute(
                        select(dataset_releases.c.id, dataset_releases.c.version).where(
                            dataset_releases.c.id == result["release_id"],
                            dataset_releases.c.dataset_id == result["dataset_id"],
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                result["releases"] = [{"kind": "releases", **dict(release)}] if release else []
            if result.get("source_id"):
                source_visible = (
                    connection.execute(
                        select(sources.c.id, sources.c.name, sources.c.description)
                        .join(project_sources, project_sources.c.source_id == sources.c.id)
                        .where(
                            project_sources.c.project_id == project_id,
                            sources.c.id == result["source_id"],
                            project_sources.c.enabled.is_(True),
                        )
                    )
                    .mappings()
                    .one_or_none()
                )
                result["sources"] = (
                    [{"kind": "sources", **dict(source_visible)}] if source_visible else []
                )
        if kind == "snapshots" and result.get("release_id"):
            release = (
                connection.execute(
                    select(dataset_releases.c.id, dataset_releases.c.version).where(
                        dataset_releases.c.id == result["release_id"],
                        dataset_releases.c.dataset_id == result["dataset_id"],
                        dataset_snapshots.c.dataset_id.in_(
                            select(project_datasets.c.dataset_id).where(
                                project_datasets.c.project_id == project_id,
                                project_datasets.c.enabled.is_(True),
                            )
                        ),
                    )
                )
                .mappings()
                .one_or_none()
            )
            result["releases"] = [{"kind": "releases", **dict(release)}] if release else []
        if kind in {"assets", "releases", "snapshots", "distributions"}:
            dataset_id = result.get("dataset_id")
            visible_dataset = connection.execute(
                select(project_datasets.c.dataset_id).where(
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.dataset_id == dataset_id,
                    project_datasets.c.enabled.is_(True),
                )
            ).scalar_one_or_none()
            if visible_dataset is None:
                raise HTTPException(404, "Resource not found")
            dataset = (
                connection.execute(
                    select(datasets.c.id, datasets.c.name, datasets.c.description).where(
                        datasets.c.id == dataset_id
                    )
                )
                .mappings()
                .one()
            )
            result["dataset"] = {"kind": "datasets", **dict(dataset)}
        if kind == "assets":
            result["locations"] = [
                {
                    key: item[key]
                    for key in (
                        "id",
                        "storage_id",
                        "availability",
                        "integrity_status",
                        "verification",
                        "created_at",
                        "updated_at",
                    )
                }
                for item in connection.execute(
                    select(asset_locations)
                    .where(asset_locations.c.asset_id == entity_id)
                    .order_by(asset_locations.c.created_at, asset_locations.c.id)
                ).mappings()
            ]
            visible_asset_ids = set(
                connection.execute(
                    select(assets.c.id).where(assets.c.dataset_id == result["dataset_id"])
                ).scalars()
            )
            result["relationships"] = [
                relation
                for relation in result.get("relationships", [])
                if not relation.get("asset_ref") or UUID(relation["asset_ref"]) in visible_asset_ids
            ]
    return result


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/assets/{asset_id}/profile",
    response_model=AssetProfileResponse,
)
def asset_profile(workspace_id: UUID, project_id: UUID, asset_id: UUID, request: Request):
    """Return the latest persisted discovery evidence for one visible asset."""
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        _require_asset_content(connection, actor, workspace_id, project_id)
        visible = (
            connection.execute(
                select(assets.c.id, assets.c.integrity).where(
                    assets.c.id == asset_id,
                    assets.c.state == "finalized",
                    assets.c.dataset_id.in_(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ),
                )
            )
            .mappings()
            .one_or_none()
        )
        if visible is None:
            raise HTTPException(404, "Resource not found")
        saved = (
            connection.execute(
                select(
                    processing_executions.c.id,
                    processing_executions.c.status,
                    processing_executions.c.completed_at,
                    processing_executions.c.result,
                    processing_executions.c.configuration_identity,
                    processing_executions.c.fingerprint,
                )
                .where(
                    processing_executions.c.asset_id == asset_id,
                    processing_executions.c.status == "succeeded",
                )
                .order_by(processing_executions.c.completed_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
    discovery = saved["result"].get("discovery") if saved else None
    if saved and isinstance(discovery, dict):
        provenance = discovery.get("provenance", {})
        valid = (
            provenance.get("asset_id") == str(asset_id)
            and provenance.get("checksum")
            == (
                visible["integrity"].get("observed_sha256")
                or visible["integrity"].get("expected_sha256")
            )
            and provenance.get("configuration_identity") == saved["configuration_identity"]
            and provenance.get("fingerprint") == saved["fingerprint"]
        )
        if not valid:
            discovery = None
    return {
        "execution_id": str(saved["id"]) if saved else None,
        "completed_at": saved["completed_at"].isoformat() if saved else None,
        "discovery": discovery,
        "is_current": discovery is not None,
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/catalog/assets/{asset_id}/profile")
def run_asset_profile(workspace_id: UUID, project_id: UUID, asset_id: UUID, request: Request):
    """Run bounded read-only discovery against an authorized registered location."""
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        _require_asset_content(connection, actor, workspace_id, project_id)
        storage_ids = set(
            connection.execute(
                select(project_storage_locations.c.storage_id).where(
                    project_storage_locations.c.project_id == project_id
                )
            ).scalars()
        )
        visible = (
            connection.execute(
                select(assets.c.id, assets.c.integrity).where(
                    assets.c.id == asset_id,
                    assets.c.state == "finalized",
                    assets.c.dataset_id.in_(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ),
                )
            )
            .mappings()
            .one_or_none()
        )
    if visible is None:
        raise HTTPException(404, "Resource not found")
    try:
        result = discover_registered_asset(
            AssetRegistry(),
            request.app.state.engine.connect,
            asset_id=asset_id,
            allowed_storage_ids=storage_ids,
            temporary_root=materialization_settings()[0],
        )
    except Exception as error:
        detail = str(error).strip() or type(error).__name__
        raise HTTPException(
            422, f"Registered asset could not be profiled: {detail[:300]}"
        ) from error
    now = datetime.now(UTC)
    config = {"kind": "asset_profile", "version": 1}
    config_digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    checksum = visible["integrity"].get("observed_sha256") or visible["integrity"].get(
        "expected_sha256"
    )
    if not isinstance(checksum, str):
        raise HTTPException(422, "Registered asset checksum is unavailable")
    fingerprint = hashlib.sha256(
        json.dumps(
            {"asset_id": str(asset_id), "checksum": checksum, "configuration": config_digest},
            sort_keys=True,
        ).encode()
    ).hexdigest()
    execution_id = uuid.uuid4()
    result["provenance"] = {
        "asset_id": str(asset_id),
        "checksum": checksum,
        "configuration": config,
        "configuration_identity": config_digest,
        "fingerprint": fingerprint,
        "completed_at": now.isoformat(),
        "coverage": [
            structure.get("profile", {}).get("scope") for structure in result.get("structures", [])
        ],
    }
    with request.app.state.engine.begin() as connection:
        connection.execute(
            pg_insert(registry_identities).values(id=execution_id, kind="processing_execution")
        )
        connection.execute(
            processing_executions.insert().values(
                id=execution_id,
                asset_id=asset_id,
                configuration_identity=config_digest,
                fingerprint=fingerprint,
                status="succeeded",
                application_operation_id=None,
                application_attempt=None,
                stage_outcomes={"profiling": {"outcome": result.get("outcome")}},
                evidence_refs=[],
                result={"discovery": result},
                started_at=now,
                completed_at=now,
            )
        )
    return result


def _require_asset_content(connection, actor: UUID, workspace_id: UUID, project_id: UUID) -> None:
    permissions = scoped_permissions(connection, actor, "project", str(project_id))
    permissions.extend(scoped_permissions(connection, actor, "workspace", str(workspace_id)))
    if (
        "asset:content:read" not in permissions
        and "project:update" not in permissions
        and not allowed(connection, actor, "asset:content:read")
    ):
        raise HTTPException(403, "Asset content access is not authorized")


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_id}/evidence"
)
def dataset_evidence(workspace_id: UUID, project_id: UUID, dataset_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        project_dataset = connection.execute(
            select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.dataset_id == dataset_id,
                project_datasets.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if project_dataset is None:
            raise HTTPException(404, "Resource not found")
        visible_asset_ids = select(assets.c.id).where(assets.c.dataset_id == dataset_id)
        execution_rows = (
            connection.execute(
                select(processing_executions)
                .where(processing_executions.c.asset_id.in_(visible_asset_ids))
                .order_by(processing_executions.c.completed_at.desc())
                .limit(100)
            )
            .mappings()
            .all()
        )
        acceptance_rows = (
            connection.execute(
                select(layer_acceptance_decisions)
                .where(layer_acceptance_decisions.c.asset_id.in_(visible_asset_ids))
                .order_by(layer_acceptance_decisions.c.created_at.desc())
                .limit(100)
            )
            .mappings()
            .all()
        )
    schema_items = []
    profile_items = []
    for row in execution_rows:
        schema = row["result"].get("schema")
        if isinstance(schema, list):
            schema_items.extend(
                [
                    {key: field.get(key) for key in ("name", "type", "nullable") if key in field}
                    for field in schema
                    if isinstance(field, dict)
                ]
            )
        discovery = row["result"].get("discovery")
        if isinstance(discovery, dict):
            for structure in discovery.get("structures", []):
                if not isinstance(structure, dict):
                    continue
                fields = []
                for field in structure.get("fields", []):
                    if not isinstance(field, dict):
                        continue
                    fields.append(
                        {
                            key: field[key]
                            for key in (
                                "name",
                                "position",
                                "authority",
                                "nullability",
                                "observed_types",
                                "missing",
                                "distinct",
                                "numeric",
                                "duplicate_observations",
                            )
                            if key in field
                        }
                    )
                profile_items.append(
                    {
                        "name": structure.get("name"),
                        "kind": structure.get("kind"),
                        "row_count": structure.get("row_count"),
                        "profile": structure.get("profile"),
                        "fields": fields,
                    }
                )
    quality_items = [
        row["stage_outcomes"].get("quality", {"outcome": "not_assessed"}) for row in execution_rows
    ]

    def evidence_state(items: list[Any]) -> str:
        if not execution_rows:
            return "missing"
        if all(row["status"] in {"failed", "error"} for row in execution_rows):
            return "failed"
        if any(row["status"] in {"running", "blocked"} for row in execution_rows):
            return "unknown"
        if not items:
            return "not_assessed"
        outcomes = [item.get("outcome") for item in items if isinstance(item, dict)]
        if outcomes and all(outcome in {"failed", "error"} for outcome in outcomes):
            return "failed"
        if any(outcome in {"unknown", "inconclusive"} for outcome in outcomes):
            return "unknown"
        if all(outcome in {None, "not_assessed", "unknown"} for outcome in outcomes):
            return "not_assessed"
        return "partial"

    return {
        "schema": {
            "state": "partial" if schema_items else evidence_state([]),
            "items": schema_items,
        },
        "profiling": {
            "state": "partial" if profile_items else evidence_state([]),
            "items": profile_items,
        },
        "quality": {
            "state": evidence_state(quality_items),
            "items": quality_items,
        },
        "processing": [
            {
                "id": row["id"],
                "status": row["status"],
                "stage_outcomes": row["stage_outcomes"],
                "evidence_refs": row["evidence_refs"],
                "started_at": row["started_at"],
                "completed_at": row["completed_at"],
            }
            for row in execution_rows
        ],
        "acceptance": {
            "state": (
                "missing"
                if not execution_rows and not acceptance_rows
                else "not_assessed"
                if not acceptance_rows
                or all(
                    row["decision"].get("decision") in {None, "unknown", "not_assessed"}
                    for row in acceptance_rows
                )
                else "assessed"
            ),
            "items": [
                {
                    "id": row["id"],
                    "asset_id": row["asset_id"],
                    "decision": row["decision"].get("decision", "unknown"),
                    "reason": row["decision"].get("reason"),
                    "layer": row["decision"].get("layer"),
                    "policy_ref": row["decision"].get("policy_ref"),
                    "policy_version": row["decision"].get("policy_version"),
                    "decided_at": row["decision"].get("decided_at"),
                }
                for row in acceptance_rows
            ],
        },
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/catalog/assets/{asset_id}/preview")
def preview_asset(
    workspace_id: UUID,
    project_id: UUID,
    asset_id: UUID,
    request: Request,
    location_id: UUID,
    rows: int = Query(default=25, ge=1, le=100),
    columns: int = Query(default=20, ge=1, le=50),
):
    if rows * columns > 4096:
        raise HTTPException(422, "Preview cell limit exceeded")
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permissions = scoped_permissions(connection, actor, "project", str(project_id))
        permissions.extend(scoped_permissions(connection, actor, "workspace", str(workspace_id)))
        if (
            "asset:content:read" not in permissions
            and "project:update" not in permissions
            and not allowed(connection, actor, "asset:content:read")
        ):
            return {"state": "unavailable", "reason": "Content access is not authorized."}
        context = (
            connection.execute(
                select(assets, asset_locations, storage_roots)
                .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
                .join(storage_roots, storage_roots.c.id == asset_locations.c.storage_id)
                .where(
                    assets.c.id == asset_id,
                    assets.c.state == "finalized",
                    assets.c.dataset_id.in_(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ),
                    asset_locations.c.id == location_id,
                    asset_locations.c.storage_id.in_(
                        select(project_storage_locations.c.storage_id).where(
                            project_storage_locations.c.project_id == project_id
                        )
                    ),
                    asset_locations.c.availability == "available",
                    asset_locations.c.integrity_status == "verified",
                )
            )
            .mappings()
            .one_or_none()
        )
    if context is None:
        return {"state": "unavailable", "reason": "A verified registered location is unavailable."}
    config = context["configuration"]
    if (
        config.get("type") not in {"local_filesystem", "network_filesystem", "object_storage"}
        or config.get("access", {}).get("read") != "allowed"
    ):
        return {"state": "unavailable", "reason": "The registered storage reader is unavailable."}
    media = (context["media_type"] or "").lower()
    filename = (context["original_filename"] or "").lower()
    byte_limit = 5 * 1024 * 1024
    deadline = time.monotonic() + 2.0
    expected = context["integrity"].get("observed_sha256")
    prefix_only = False
    try:
        if config["type"] == "object_storage":
            backend = S3StorageBackend(
                StorageRootRecord(
                    context["storage_id"], context["storage_type"], context["role"], config
                )
            )
            observed = backend.inspect(context["relative_path"])
            size = observed.observed_byte_size
            if not isinstance(size, int):
                return {"state": "unavailable", "reason": "Storage metadata is invalid."}
            if size != context["byte_size"]:
                return {"state": "unavailable", "reason": "The registered asset size changed."}
            if size > byte_limit:
                if not ("csv" in media or filename.endswith(".csv")):
                    return {
                        "state": "unavailable",
                        "reason": "A bounded verified preview is unavailable for this object.",
                    }
                prefix_limit = 1024 * 1024
                with backend.open(
                    context["relative_path"], byte_range=(0, prefix_limit - 1)
                ) as body:
                    payload = body.read(prefix_limit)
                prefix_only = True
            else:
                with backend.open(context["relative_path"]) as body:
                    payload = body.read(byte_limit + 1)
        else:
            root = StorageRootRecord(
                context["storage_id"], context["storage_type"], context["role"], config
            )
            target = resolve_local_path(root, context["relative_path"])
            if not target.is_file():
                return {"state": "unavailable", "reason": "The registered asset is unavailable."}
            size = target.stat().st_size
            if size > byte_limit:
                return {
                    "state": "unavailable",
                    "reason": "The asset exceeds preview integrity or size limits.",
                }
            from dataris.local_storage import inspect_file

            observed = inspect_file(target)
            if (
                observed.observed_sha256 != expected
                or observed.observed_byte_size != context["byte_size"]
            ):
                return {
                    "state": "unavailable",
                    "reason": "The asset failed its registered integrity check.",
                }
            payload = target.read_bytes()
        if size > byte_limit and not prefix_only:
            return {
                "state": "unavailable",
                "reason": "The asset exceeds preview integrity or size limits.",
            }
        if time.monotonic() > deadline:
            return {
                "state": "unavailable",
                "reason": "Preview processing exceeded its time limit.",
            }
        if (
            not prefix_only
            and config["type"] == "object_storage"
            and (
                observed.observed_sha256 != expected
                or observed.observed_byte_size != context["byte_size"]
            )
        ):
            return {
                "state": "unavailable",
                "reason": "The asset failed its registered integrity check.",
            }
        if "parquet" in media or filename.endswith(".parquet"):
            if prefix_only:
                return {
                    "state": "unavailable",
                    "reason": "Parquet preview requires bounded random-access staging.",
                }
            import pyarrow.parquet as parquet

            source = parquet.ParquetFile(io.BytesIO(payload))
            expanded_size = sum(
                source.metadata.row_group(index).total_byte_size
                for index in range(source.metadata.num_row_groups)
            )
            if expanded_size > 20 * 1024 * 1024:
                return {
                    "state": "unavailable",
                    "reason": "The expanded asset exceeds preview limits.",
                }
            names = source.schema.names[:columns]
            batch = next(source.iter_batches(batch_size=rows, columns=names), None)
            records = batch.to_pylist() if batch is not None else []
            if time.monotonic() > deadline:
                return {
                    "state": "unavailable",
                    "reason": "Preview processing exceeded its time limit.",
                }
        elif "csv" in media or filename.endswith(".csv"):
            if prefix_only and len(payload) == 1024 * 1024 and b"\n" not in payload[-4096:]:
                return {
                    "state": "unavailable",
                    "reason": "The first CSV record exceeds the preview range limit.",
                }
            reader = csv.reader(io.StringIO(payload.decode("utf-8-sig", errors="strict")))
            header = next(reader, [])
            selected = header[:columns]
            records = [
                dict(zip(selected, row[:columns], strict=False))
                for _, row in zip(range(rows), reader, strict=False)
            ]
            if time.monotonic() > deadline:
                return {
                    "state": "unavailable",
                    "reason": "Preview processing exceeded its time limit.",
                }
        else:
            return {"state": "unavailable", "reason": "The registered asset format is unsupported."}
        if any(
            len(str(value)) > 4096
            for record in records
            for value in record.values()
            if value is not None
        ):
            return {
                "state": "unavailable",
                "reason": "A preview cell exceeds the configured size limit.",
            }
        body = json.dumps(records, ensure_ascii=False, default=str)
        if len(body.encode("utf-8")) > 512 * 1024:
            return {
                "state": "unavailable",
                "reason": "The preview response exceeds its size limit.",
            }
        return {
            "state": "available",
            "columns": list(records[0]) if records else [],
            "rows": records,
            "truncated": len(records) == rows,
        }
    except Exception:
        return {
            "state": "unavailable",
            "reason": "The registered asset could not be safely previewed.",
        }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/catalog/discovery/{kind}/candidates")
def discover_entities(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources"],
    request: Request,
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=20, ge=1, le=50),
):
    """Explicit candidate discovery for project association; descriptions are suggestions only."""
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:associate")
        table = datasets if kind == "datasets" else sources
        visible = (
            project_datasets.c.dataset_id if kind == "datasets" else project_sources.c.source_id
        )
        association = project_datasets if kind == "datasets" else project_sources
        current = select(visible).where(association.c.project_id == project_id)
        shared_ids = _shared_candidates(
            connection, actor, project_id, "dataset" if kind == "datasets" else "source"
        )
        if not shared_ids:
            return {"items": [], "resolution": "none", "automatic_merge": False}
        rows = (
            connection.execute(
                select(table.c.id, table.c.name, table.c.description)
                .where(
                    table.c.id.in_(shared_ids),
                    table.c.id.not_in(current),
                    or_(table.c.name.ilike(f"%{q}%"), table.c.description.ilike(f"%{q}%")),
                )
                .order_by(table.c.name, table.c.id)
                .limit(limit)
            )
            .mappings()
            .all()
        )
    return {
        "items": [dict(row) for row in rows],
        "resolution": "candidate",
        "automatic_merge": False,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/identity/resolve/{kind}",
    response_model=CatalogIdentityResponse,
)
def resolve_catalog_reference(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources"],
    request: Request,
    name: str | None = Query(default=None, max_length=255),
    scheme: str | None = Query(default=None, max_length=255),
    value: str | None = Query(default=None, max_length=2048),
):
    actor = request.state.session["user_id"]
    if (scheme is None) != (value is None) or (name is None and scheme is None):
        raise HTTPException(422, "Provide a name or a complete external identifier")
    singular = "dataset" if kind == "datasets" else "source"
    _table, association, key = _project_entity(singular)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        visible = set(
            connection.execute(
                select(key).where(
                    association.c.project_id == project_id,
                    association.c.enabled.is_(True),
                )
            ).scalars()
        ) | _shared_candidates(connection, actor, project_id, singular)
        resolution = registry.resolve_identity(
            connection,
            singular,
            external_ids=([{"scheme": scheme, "value": value}] if scheme and value else []),
            name=name,
            limit=50,
        )
    exact = resolution.entity
    if exact is not None:
        if exact.id not in visible:
            return {"outcome": "none", "entity": None, "candidates": []}
        return {
            "outcome": resolution.outcome,
            "entity": {"id": str(exact.id), "name": exact.name},
            "candidates": [],
        }
    candidates = [
        {
            "id": str(candidate.entity.id),
            "name": candidate.entity.name,
            "reasons": candidate.reasons,
        }
        for candidate in resolution.candidates
        if candidate.entity.id in visible
    ]
    conflicts = [
        {"id": str(record.id), "name": record.name}
        for record in resolution.conflicting_entities
        if record.id in visible
    ]
    return {
        "outcome": ("conflict" if conflicts else "candidate" if candidates else "none"),
        "entity": None,
        "candidates": candidates,
        "conflicts": conflicts,
        "automatic_merge": False,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/identity/{kind}/{identity}",
    response_model=CatalogIdentityResponse,
)
def resolve_catalog_identity(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources"],
    identity: UUID,
    request: Request,
):
    actor = request.state.session["user_id"]
    singular = "dataset" if kind == "datasets" else "source"
    _table, association, key = _project_entity(singular)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        visible = set(
            connection.execute(
                select(key).where(
                    association.c.project_id == project_id, association.c.enabled.is_(True)
                )
            ).scalars()
        ) | _shared_candidates(connection, actor, project_id, singular)
        if identity not in visible:
            return {"outcome": "none", "entity": None, "candidates": []}
        record = registry.get(connection, singular, identity)
    if record is None:
        return {"outcome": "none", "entity": None, "candidates": []}
    return {"outcome": "exact", "entity": {"id": str(record.id), "name": record.name}}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/associations", status_code=201
)
def associate_entity(workspace_id: UUID, project_id: UUID, body: Association, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    _table, association, key = _project_entity(body.entity_kind)
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:associate")
        if body.entity_id not in _shared_candidates(
            connection, actor, project_id, body.entity_kind
        ):
            raise HTTPException(404, "Resource not found")
        existing = connection.execute(
            select(key).where(
                association.c.project_id == project_id,
                key == body.entity_id,
                association.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if existing is None:
            connection.execute(
                association.insert().values(
                    project_id=project_id, **{key.name: body.entity_id}, enabled=True
                )
            )
        else:
            registry.update_project_association(
                connection, project_id, body.entity_kind, body.entity_id, enabled=True
            )
        audit(
            connection,
            actor,
            "catalog.associate",
            "succeeded",
            now,
            resource_type=body.entity_kind,
            resource_id=str(body.entity_id),
            scope_id=str(project_id),
        )
    return {
        "entity_kind": body.entity_kind,
        "entity_id": str(body.entity_id),
        "status": "associated",
    }


@router.delete(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/associations/{kind}/{entity_id}"
)
def deactivate_association(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources"],
    entity_id: UUID,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    singular = "dataset" if kind == "datasets" else "source"
    association = project_datasets if kind == "datasets" else project_sources
    key = association.c.dataset_id if kind == "datasets" else association.c.source_id
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:associate")
        existing = connection.execute(
            select(key).where(
                association.c.project_id == project_id,
                key == entity_id,
                association.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if existing is None:
            raise HTTPException(404, "Resource not found")
        registry.update_project_association(
            connection, project_id, singular, entity_id, enabled=False
        )
        audit(
            connection,
            actor,
            "catalog.deactivate_association",
            "succeeded",
            datetime.now(UTC),
            resource_type=singular,
            resource_id=str(entity_id),
            scope_id=str(project_id),
        )
    return {"entity_kind": singular, "entity_id": str(entity_id), "status": "deactivated"}


@router.patch(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/associations/{kind}/{entity_id}"
)
def set_association_state(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources"],
    entity_id: UUID,
    body: AssociationUpdate,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    singular = "dataset" if kind == "datasets" else "source"
    association = project_datasets if kind == "datasets" else project_sources
    key = association.c.dataset_id if kind == "datasets" else association.c.source_id
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:associate")
        existing = connection.execute(
            select(key).where(association.c.project_id == project_id, key == entity_id)
        ).scalar_one_or_none()
        if existing is None:
            raise HTTPException(404, "Resource not found")
        registry.update_project_association(
            connection, project_id, singular, entity_id, enabled=body.enabled
        )
        audit(
            connection,
            actor,
            "catalog.association_update",
            "succeeded",
            now,
            resource_type=singular,
            resource_id=str(entity_id),
            scope_id=str(project_id),
        )
    return {
        "entity_kind": singular,
        "entity_id": str(entity_id),
        "status": "associated" if body.enabled else "deactivated",
    }


@router.patch(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/{kind}/{entity_id}",
    response_model=DescriptiveMetadataResponse,
)
def update_entity(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources", "publishers"],
    entity_id: UUID,
    body: DescriptiveMetadata,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        target_table = {
            "datasets": datasets,
            "sources": sources,
            "publishers": publishers,
        }[kind]
        if (
            connection.execute(
                _query(kind, project_id).where(target_table.c.id == entity_id)
            ).first()
            is None
        ):
            raise HTTPException(404, "Resource not found")
        values = body.model_dump()
        if kind == "datasets":
            registry_kind: Literal["dataset", "source", "publisher"] = "dataset"
        elif kind == "sources":
            registry_kind = "source"
        else:
            registry_kind = "publisher"
        try:
            record = registry.update_descriptive_metadata(
                connection, registry_kind, entity_id, **values
            )
        except ValueError as error:
            raise HTTPException(422, "Metadata update is invalid") from error
    return {
        "id": str(record.id),
        "name": record.name,
        "description": record.description,
        "metadata": record.metadata,
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/catalog/{kind}", status_code=201)
def register_entity(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources", "publishers"],
    body: Registration,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    if kind == "datasets":
        entity_kind: Literal["dataset", "source", "publisher"] = "dataset"
    elif kind == "sources":
        entity_kind = "source"
    else:
        entity_kind = "publisher"
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:associate")
        try:
            if entity_kind in {"dataset", "source"}:
                association = project_datasets if entity_kind == "dataset" else project_sources
                association_key = (
                    association.c.dataset_id
                    if entity_kind == "dataset"
                    else association.c.source_id
                )
                canonical_id = UUID(body.document["id"])
                already_associated = connection.execute(
                    select(association_key).where(
                        association.c.project_id == project_id,
                        association_key == canonical_id,
                        association.c.enabled.is_(True),
                    )
                ).scalar_one_or_none()
                if registry.get(connection, entity_kind, canonical_id) is not None and (
                    already_associated is None
                ):
                    raise HTTPException(404, "Resource not found")
            if entity_kind == "source":
                project_dataset_ids = set(
                    connection.execute(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ).scalars()
                ) | _shared_candidates(connection, actor, project_id, "dataset")
                for reference in body.document.get("datasets") or []:
                    referenced_id = reference.get("id")
                    if referenced_id and UUID(referenced_id) not in project_dataset_ids:
                        raise HTTPException(404, "Resource not found")
                visible_source_ids = set(
                    connection.execute(
                        select(project_sources.c.source_id).where(
                            project_sources.c.project_id == project_id,
                            project_sources.c.enabled.is_(True),
                        )
                    ).scalars()
                ) | _shared_candidates(connection, actor, project_id, "source")
                permitted_source_ids = visible_source_ids
                publisher_ids = set(
                    connection.execute(
                        select(sources.c.publisher_id).where(
                            sources.c.id.in_(permitted_source_ids),
                            sources.c.publisher_id.is_not(None),
                        )
                    ).scalars()
                )
                publisher_document = body.document.get("publisher") or {}
                publisher_ref = publisher_document.get("id")
                if publisher_ref and UUID(publisher_ref) not in publisher_ids:
                    existing_publisher = registry.get(connection, "publisher", UUID(publisher_ref))
                    if existing_publisher is not None:
                        raise HTTPException(404, "Resource not found")
                    registry.register(connection, "publisher", publisher_document)
                collector_ref = (body.document.get("collector") or {}).get("id")
                if collector_ref:
                    collector_ids = set(
                        connection.execute(
                            select(source_collectors.c.collector_id)
                            .join(sources, sources.c.id == source_collectors.c.source_id)
                            .where(sources.c.id.in_(permitted_source_ids))
                        ).scalars()
                    )
                    if UUID(collector_ref) not in collector_ids:
                        raise HTTPException(404, "Resource not found")
            record = registry.register(connection, entity_kind, body.document)
            if entity_kind in {"dataset", "source"}:
                association = project_datasets if entity_kind == "dataset" else project_sources
                key = (
                    association.c.dataset_id
                    if entity_kind == "dataset"
                    else association.c.source_id
                )
                if (
                    connection.execute(
                        select(key).where(association.c.project_id == project_id, key == record.id)
                    ).scalar_one_or_none()
                    is None
                ):
                    connection.execute(
                        association.insert().values(
                            project_id=project_id, **{key.name: record.id}, enabled=True
                        )
                    )
        except (ValueError, KeyError) as error:
            raise HTTPException(
                422, "Registry record failed validation or identity resolution"
            ) from error
        if entity_kind == "source":
            referenced_dataset_ids = {
                UUID(str(reference["id"]))
                for reference in body.document.get("datasets", [])
                if reference.get("id")
            }
            if referenced_dataset_ids:
                cross_project_ids = referenced_dataset_ids - set(
                    connection.execute(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ).scalars()
                )
                if cross_project_ids:
                    connection.execute(
                        pg_insert(project_datasets)
                        .values(
                            [
                                {
                                    "project_id": project_id,
                                    "dataset_id": dataset_id,
                                    "enabled": True,
                                }
                                for dataset_id in sorted(cross_project_ids, key=str)
                            ]
                        )
                        .on_conflict_do_nothing()
                    )
        audit(
            connection,
            actor,
            "catalog.register",
            "succeeded",
            now,
            resource_type=entity_kind,
            resource_id=str(record.id),
            scope_id=str(project_id),
        )
    return {
        "id": str(record.id),
        "kind": entity_kind,
        "name": record.name,
        "description": record.description,
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/catalog/identity/{kind}/{identity}",
    status_code=201,
)
def add_external_identity(
    workspace_id: UUID,
    project_id: UUID,
    kind: Literal["datasets", "sources"],
    identity: UUID,
    body: IdentityInput,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    _table, association, key = _project_entity("dataset" if kind == "datasets" else "source")
    entity_kind = "dataset" if kind == "datasets" else "source"
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        if (
            connection.execute(
                select(key).where(
                    association.c.project_id == project_id,
                    key == identity,
                    association.c.enabled.is_(True),
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Resource not found")
        try:
            values = {
                "scheme": body.scheme,
                "value": body.value,
                "entity_kind": entity_kind,
                "entity_id": identity,
                "verified": False,
            }
            connection.execute(
                pg_insert(external_identifiers).values(**values).on_conflict_do_nothing()
            )
            existing = (
                connection.execute(
                    select(external_identifiers).where(
                        external_identifiers.c.scheme == body.scheme,
                        external_identifiers.c.value == body.value,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if (
                existing is None
                or existing["entity_id"] != identity
                or existing["entity_kind"] != entity_kind
            ):
                raise HTTPException(409, "External identity is already assigned elsewhere")
        except ValueError as error:
            raise HTTPException(422, "External identity is invalid") from error
        audit(
            connection,
            actor,
            "catalog.identity_associate",
            "succeeded",
            now,
            resource_type=entity_kind,
            resource_id=str(identity),
            scope_id=str(project_id),
        )
    return {
        "entity_kind": entity_kind,
        "entity_id": str(identity),
        "verified": existing["verified"],
    }
