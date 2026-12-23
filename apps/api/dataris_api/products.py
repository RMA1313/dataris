"""Project-scoped data product, package and publication API."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, select, update

from dataris.asset_registry import AssetRegistry, assets, storage_roots
from dataris.packaging import PackageError, validate_package
from dataris.products import get_product_version, register_product_version
from dataris.registry import (
    application_operations,
    data_product_versions,
    data_products,
    delivery_attempts,
    delivery_destinations,
    delivery_publications,
    layer_acceptance_decisions,
    packages,
    project_datasets,
    project_storage_policies,
    project_storage_quotas,
)
from dataris.validation import InstanceValidationError, SchemaRegistry

from .catalog import _authorized_project
from .identity import audit
from .transformations import _authenticate

router = APIRouter(prefix="/api/v1", dependencies=[Depends(_authenticate)])


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    license: str | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProductUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    license: str | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] = Field(default_factory=dict)


class VersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    acceptance_id: UUID
    descriptor: dict[str, Any]


class PackageSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    package_id: UUID
    destination_id: UUID


class OperationSubmissionResponse(BaseModel):
    operation_id: UUID
    status: str
    attempt: int
    airflow_run_id: str


class PackageStatusResponse(BaseModel):
    id: UUID
    status: str
    manifest: dict[str, Any]
    integrity_verified: bool


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/products/capabilities",
    response_model=dict[str, Any],
)
def capabilities(workspace_id: UUID, project_id: UUID, request: Request) -> dict[str, Any]:
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
    return {
        "formats": ["bagit", "frictionless-data-package-v2"],
        "publication": ["local_archive"],
        "s3_publication": False,
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/products",
    status_code=201,
    response_model=dict[str, Any],
)
def create_product(workspace_id: UUID, project_id: UUID, body: ProductCreate, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    product_id = uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        connection.execute(
            insert(data_products).values(id=product_id, project_id=project_id, **body.model_dump())
        )
        audit(
            connection,
            actor,
            "product.create",
            "succeeded",
            datetime.now(UTC),
            resource_type="data_product",
            resource_id=str(product_id),
            scope_id=str(project_id),
        )
    return {
        "id": str(product_id),
        "project_id": str(project_id),
        **body.model_dump(),
        "status": "active",
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/products", response_model=dict[str, Any]
)
def list_products(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = (
            connection.execute(
                select(data_products)
                .where(data_products.c.project_id == project_id)
                .order_by(data_products.c.created_at)
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {
                **dict(row),
                "id": str(row["id"]),
                "project_id": str(row["project_id"]),
                "status": "archived" if row["archived_at"] else "active",
            }
            for row in rows
        ]
    }


@router.patch(
    "/workspaces/{workspace_id}/projects/{project_id}/products/{product_id}",
    response_model=dict[str, Any],
)
def update_product(
    workspace_id: UUID, project_id: UUID, product_id: UUID, body: ProductUpdate, request: Request
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        result = connection.execute(
            update(data_products)
            .where(
                data_products.c.id == product_id,
                data_products.c.project_id == project_id,
                data_products.c.archived_at.is_(None),
            )
            .values(**body.model_dump(), updated_at=datetime.now(UTC))
        )
        if not result.rowcount:
            raise HTTPException(404, "Active product not found")
    return {"id": str(product_id), **body.model_dump()}


@router.delete(
    "/workspaces/{workspace_id}/projects/{project_id}/products/{product_id}",
    response_model=dict[str, Any],
)
def archive_product(workspace_id: UUID, project_id: UUID, product_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        result = connection.execute(
            update(data_products)
            .where(
                data_products.c.id == product_id,
                data_products.c.project_id == project_id,
                data_products.c.archived_at.is_(None),
            )
            .values(archived_at=datetime.now(UTC), updated_at=datetime.now(UTC))
        )
        if not result.rowcount:
            raise HTTPException(404, "Active product not found")
    return {"id": str(product_id), "status": "archived"}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/products/{product_id}/versions",
    status_code=201,
    response_model=dict[str, Any],
)
def create_version(
    workspace_id: UUID, project_id: UUID, product_id: UUID, body: VersionCreate, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:execute")
        product = (
            connection.execute(
                select(data_products).where(
                    data_products.c.id == product_id,
                    data_products.c.project_id == project_id,
                    data_products.c.archived_at.is_(None),
                )
            )
            .mappings()
            .one_or_none()
        )
        if product is None:
            raise HTTPException(404, "Active product not found")
        descriptor = {
            "kind": "data_product",
            "contract_version": "1.0",
            "product_ref": str(product_id),
            "project_ref": str(project_id),
            **body.descriptor,
        }
    try:
        SchemaRegistry().validate(
            "https://dataris.invalid/schemas/data-product.schema.json", descriptor
        )
        result = register_product_version(
            AssetRegistry(),
            request.app.state.engine.connect,
            product=descriptor,
            asset_id=body.asset_id,
            acceptance_id=body.acceptance_id,
        )
    except (ValueError, InstanceValidationError) as error:
        raise HTTPException(422, str(error)) from error
    return result


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/products/{product_id}/versions",
    response_model=dict[str, Any],
)
def versions(workspace_id: UUID, project_id: UUID, product_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        exists = connection.execute(
            select(data_products.c.id).where(
                data_products.c.id == product_id, data_products.c.project_id == project_id
            )
        ).scalar_one_or_none()
        if exists is None:
            raise HTTPException(404, "Product not found")
        return {"items": get_product_version(connection, product_id)}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/packages",
    status_code=202,
    response_model=OperationSubmissionResponse,
)
def submit_package(workspace_id: UUID, project_id: UUID, body: PackageSubmit, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    operation_id = uuid.uuid4()
    run_id = f"dataris_{operation_id.hex}_attempt_1"
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:execute")
        version = (
            connection.execute(
                select(data_product_versions)
                .where(
                    data_product_versions.c.project_id == project_id,
                    data_product_versions.c.version == body.version,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        policy = connection.execute(
            select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == "packages",
            )
        ).scalar_one_or_none()
        root = (
            connection.execute(
                select(storage_roots).where(
                    storage_roots.c.id == policy, storage_roots.c.enabled.is_(True)
                )
            )
            .mappings()
            .one_or_none()
            if policy
            else None
        )
        if version is None or root is None:
            raise HTTPException(
                409, "Product version or authorized package storage policy is unavailable"
            )
        linked = connection.execute(
            select(project_datasets.c.project_id)
            .join(assets, assets.c.dataset_id == project_datasets.c.dataset_id)
            .where(
                assets.c.id == version["asset_id"],
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if linked is None:
            raise HTTPException(409, "Product asset is no longer linked to this project")
        root_config = root["configuration"]
        location = root_config.get("path") or root_config.get("root")
        if not location:
            raise HTTPException(
                409, "Configured package storage is not a supported local destination"
            )
        quota = connection.execute(
            select(project_storage_quotas.c.operation_limit_bytes).where(
                project_storage_quotas.c.project_id == project_id
            )
        ).scalar_one_or_none()
        if quota is None:
            raise HTTPException(409, "Project storage quota is not configured")
        from .quotas import reserve

        reserve(connection, project_id, str(operation_id), "packages", quota)
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=actor,
                kind="package",
                request_configuration={
                    "version_id": str(version["id"]),
                    "version": body.version,
                    "asset_id": str(version["asset_id"]),
                    "product_ref": str(version["product_ref"]),
                    "acceptance_id": str(version["acceptance_id"]),
                    "location": str(location),
                    "document": version["document"],
                },
                product_version_id=version["id"],
                output_storage_id=policy,
                airflow_run_id=run_id,
                status="queued",
            )
        )
    from .operations import _airflow_submit

    try:
        _airflow_submit(request, run_id, operation_id, 1, kind="package")
    except Exception as error:
        raise HTTPException(
            503, "Package operation is queued; retry dispatch from its operation record"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": run_id,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/packages/{package_id}",
    response_model=PackageStatusResponse,
)
def package_status(workspace_id: UUID, project_id: UUID, package_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = (
            connection.execute(
                select(packages).where(
                    packages.c.id == package_id, packages.c.project_id == project_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Package not found")
    try:
        verified = validate_package(Path(row["location"]), expected_fingerprint=row["fingerprint"])
    except (PackageError, OSError) as error:
        raise HTTPException(409, "Stored package integrity verification failed") from error
    if (
        hashlib.sha256((Path(row["location"]) / "manifest-sha256.txt").read_bytes()).hexdigest()
        != row["manifest_sha256"]
    ):
        raise HTTPException(409, "Stored package manifest changed")
    return {
        "id": str(package_id),
        "status": "complete",
        "manifest": verified,
        "integrity_verified": True,
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/publications",
    status_code=202,
    response_model=OperationSubmissionResponse,
)
def submit_publication(
    workspace_id: UUID, project_id: UUID, body: PublishRequest, request: Request
):
    raise HTTPException(
        503,
        detail={
            "code": "managed_publication_not_operationally_accepted",
            "message": "Managed publication is disabled until operational acceptance.",
        },
    )
    # Retained below as the implementation to restore after M24-04 acceptance.
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    operation_id = uuid.uuid4()
    run_id = f"dataris_{operation_id.hex}_attempt_1"
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:execute")
        package = (
            connection.execute(
                select(packages).where(
                    packages.c.id == body.package_id, packages.c.project_id == project_id
                )
            )
            .mappings()
            .one_or_none()
        )
        destination = (
            connection.execute(
                select(delivery_destinations).where(
                    delivery_destinations.c.id == body.destination_id,
                    delivery_destinations.c.project_id == project_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if package is None or destination is None:
            raise HTTPException(404, "Package or destination not found")
        try:
            validate_package(Path(package["location"]), expected_fingerprint=package["fingerprint"])
        except (PackageError, OSError) as error:
            raise HTTPException(409, "Stored package integrity verification failed") from error
        if (
            hashlib.sha256(
                (Path(package["location"]) / "manifest-sha256.txt").read_bytes()
            ).hexdigest()
            != package["manifest_sha256"]
        ):
            raise HTTPException(409, "Stored package manifest changed")
        if destination["destination_type"] != "local_archive":
            raise HTTPException(
                409, "S3 publication is gated pending a verified exclusive writer boundary"
            )
        subject = package["subject"]
        policy = destination["redistribution_policy"]
        document = connection.execute(
            select(data_product_versions.c.document).where(
                data_product_versions.c.project_id == project_id,
                data_product_versions.c.product_ref == UUID(subject["id"]),
                data_product_versions.c.version == subject["version"],
            )
        ).scalar_one_or_none()
        if document is None:
            raise HTTPException(409, "Publication subject version is unavailable")
        scope = policy.get("scope", {})
        version_row = connection.execute(
            select(data_product_versions.c.asset_id, data_product_versions.c.acceptance_id).where(
                data_product_versions.c.project_id == project_id,
                data_product_versions.c.product_ref == UUID(subject["id"]),
                data_product_versions.c.version == subject["version"],
            )
        ).one()
        asset_context = (
            connection.execute(
                select(
                    assets.c.integrity, assets.c.dataset_id, layer_acceptance_decisions.c.decision
                )
                .join(
                    layer_acceptance_decisions,
                    layer_acceptance_decisions.c.id == version_row.acceptance_id,
                )
                .where(assets.c.id == version_row.asset_id)
            )
            .mappings()
            .one_or_none()
        )
        if asset_context is None:
            raise HTTPException(409, "Accepted product asset is unavailable")
        dataset_ref = str(asset_context["dataset_id"]) if asset_context["dataset_id"] else None
        accepted = asset_context["decision"]
        if (
            policy.get("redistribution_decision") != "permitted"
            or policy.get("project_ref") != str(project_id)
            or policy.get("destination_ref") != str(body.destination_id)
            or dataset_ref not in scope.get("datasets", [])
            or "Gold" not in scope.get("layers", [])
            or (scope.get("versions") and subject["version"] not in scope["versions"])
            or accepted.get("decision") != "accepted"
            or accepted.get("acceptance_id") != str(version_row.acceptance_id)
            or accepted.get("subject", {}).get("version")
            != f"sha256:{asset_context['integrity'].get('observed_sha256')}"
        ):
            raise HTTPException(
                403, "Destination redistribution policy does not authorize publication"
            )
        authorization = {
            **policy,
            "policy_ref": policy.get("policy_id"),
            "acceptance_ref": document.get("acceptance_id"),
        }
        subject = {
            "kind": "data_product",
            "id": subject["id"],
            "version": subject["version"],
            "acceptance_ref": str(document.get("acceptance_id", "")),
            "layer": "Gold",
        }
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=actor,
                kind="publication",
                request_configuration={
                    "package_id": str(body.package_id),
                    "destination_id": str(body.destination_id),
                    "subject": subject,
                    "authorization": authorization,
                },
                delivery_destination_id=body.destination_id,
                airflow_run_id=run_id,
                status="queued",
            )
        )
    from .operations import _airflow_submit

    try:
        _airflow_submit(request, run_id, operation_id, 1, kind="publication")
    except Exception as error:
        raise HTTPException(
            503, "Publication operation is queued; retry dispatch from its operation record"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": run_id,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/publications", response_model=dict[str, Any]
)
def publication_history(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = (
            connection.execute(
                select(
                    delivery_publications,
                    delivery_attempts.c.id.label("attempt_id"),
                    delivery_attempts.c.outcome,
                )
                .join(
                    delivery_attempts,
                    delivery_attempts.c.publication_id == delivery_publications.c.id,
                )
                .where(delivery_publications.c.project_id == project_id)
                .order_by(delivery_publications.c.updated_at.desc())
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {**dict(row), "id": str(row["id"]), "attempt_id": str(row["attempt_id"])}
            for row in rows
        ]
    }
