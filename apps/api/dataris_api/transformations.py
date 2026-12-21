"""Project-scoped Silver transformation preview and recipe contracts."""

from __future__ import annotations

import hashlib
import io
import json
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

import pyarrow as pa
import pyarrow.csv as pacsv
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, select, update

from dataris.asset_registry import (
    AssetRegistry,
    StorageRootRecord,
    asset_locations,
    assets,
    storage_roots,
)
from dataris.local_storage import inspect_file, resolve_local_path
from dataris.registry import project_datasets
from dataris.silver import _convert, align_reference, transform_csv
from dataris.storage_backends import S3StorageBackend, open_registered_asset
from dataris.validation import InstanceValidationError, SchemaRegistry

from .authorization import scoped_permissions
from .catalog import _authorized_project
from .identity import recipes

router = APIRouter(prefix="/api/v1")


def _authenticate(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(_authenticate))


class TransformationStep(BaseModel):
    model_config = ConfigDict(extra="allow")
    source: str = Field(min_length=1)
    name: str = Field(min_length=1)
    type: Literal["string", "boolean", "int64", "float64", "decimal", "date", "timestamp"]
    enabled: bool = True


class TransformationConfiguration(BaseModel):
    model_config = ConfigDict(extra="allow")
    contract_version: Literal["1.0"]
    kind: Literal[
        "silver_transformation", "silver_semantic_transformation", "silver_reference_alignment"
    ]
    columns: list[TransformationStep]


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: uuid.UUID
    location_id: uuid.UUID
    configuration: dict[str, Any]
    rows: int = Field(default=25, ge=1, le=100)


class ReferencePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: uuid.UUID
    location_id: uuid.UUID
    reference_asset_id: uuid.UUID
    reference_location_id: uuid.UUID
    structural_asset_id: uuid.UUID
    structural_location_id: uuid.UUID
    configuration: dict[str, Any]
    rows: int = Field(default=25, ge=1, le=100)


class MappingPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: uuid.UUID
    location_id: uuid.UUID
    reference_asset_id: uuid.UUID
    reference_location_id: uuid.UUID
    configuration: dict[str, Any]
    rows: int = Field(default=25, ge=1, le=100)


class RecipeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    configuration: dict[str, Any]


class ValidationIssue(BaseModel):
    step: int | None
    path: list[str | int]
    message: str


class ValidationResponse(BaseModel):
    valid: bool
    errors: list[ValidationIssue]


class PreviewTable(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]


class PreviewResponse(ValidationResponse):
    before: PreviewTable
    after: PreviewTable
    resulting_schema: list[dict[str, str]] = Field(alias="schema")
    changes: dict[str, Any] | None = None
    sample: dict[str, Any]


class RecipeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    workspace_id: str
    project_id: str
    name: str
    description: str
    configuration: dict[str, Any]
    fingerprint: str
    revision: int
    created_by: str
    updated_by: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class RecipeListResponse(BaseModel):
    items: list[RecipeResponse]


def _fingerprint(configuration: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _execution_configuration(configuration: dict[str, Any]) -> dict[str, Any]:
    result = dict(configuration)
    result["columns"] = [
        {key: value for key, value in column.items() if key != "enabled"}
        for column in configuration.get("columns", [])
        if column.get("enabled", True)
    ]
    return result


def _validate(configuration: dict[str, Any]) -> list[dict[str, Any]]:
    execution_configuration = dict(configuration)
    execution_configuration["columns"] = [
        {key: value for key, value in column.items() if key != "enabled"}
        for column in configuration.get("columns", [])
    ]
    try:
        SchemaRegistry().validate(
            "https://dataris.invalid/schemas/silver-transformation.schema.json",
            execution_configuration,
        )
    except (InstanceValidationError, ValueError) as error:
        diagnostic = getattr(error, "diagnostic", None)
        return [
            {
                "step": diagnostic.instance_path[1]
                if diagnostic
                and len(diagnostic.instance_path) > 1
                and diagnostic.instance_path[0] == "columns"
                else None,
                "path": list(diagnostic.instance_path) if diagnostic else [],
                "message": str(error),
            }
        ]
    semantic_errors = []
    for index, column in enumerate(execution_configuration["columns"]):
        if "semantic" not in column:
            continue
        semantic = column["semantic"]
        identity_fields = ("rule_id", "rule_version", "authority", "provenance")
        if not all(semantic.get(key) for key in identity_fields):
            semantic_errors.append(
                {
                    "step": index,
                    "path": ["columns", index, "semantic"],
                    "message": (
                        "Semantic rules require identity, version, authority, and provenance."
                    ),
                }
            )
        if "source_unit" in semantic and not semantic.get("target_unit"):
            semantic_errors.append(
                {
                    "step": index,
                    "path": ["columns", index, "semantic", "target_unit"],
                    "message": "Unit conversion requires a target unit.",
                }
            )
    if semantic_errors:
        return semantic_errors
    return []


@router.get("/workspaces/{workspace_id}/projects/{project_id}/transformations/capabilities")
def capabilities(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
    return {
        "formats": ["csv"],
        "operations": [
            "column selection",
            "rename",
            "type conversion",
            "trim whitespace",
            "null handling",
        ],
        "semantic_operations": [
            "exact code mapping",
            "canonical concept identifiers",
            "unit conversion",
        ],
        "reference_alignment": ["identifier", "label", "alias", "crosswalk", "composite keys"],
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/transformations/assets")
def reference_assets(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permissions = scoped_permissions(connection, actor, "project", str(project_id))
        permissions += scoped_permissions(connection, actor, "workspace", str(workspace_id))
        if "asset:content:read" not in permissions:
            raise HTTPException(403, "Asset content access is not authorized")
        rows = (
            connection.execute(
                select(
                    assets.c.id,
                    assets.c.original_filename,
                    assets.c.byte_size,
                    assets.c.media_type,
                    asset_locations.c.id.label("location_id"),
                    assets.c.metadata,
                )
                .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
                .join(storage_roots, storage_roots.c.id == asset_locations.c.storage_id)
                .where(
                    assets.c.state == "finalized",
                    asset_locations.c.availability == "available",
                    asset_locations.c.integrity_status == "verified",
                    storage_roots.c.configuration["access"]["read"].astext == "allowed",
                    assets.c.dataset_id.in_(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ),
                )
                .order_by(assets.c.original_filename, assets.c.id)
                .limit(100)
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {
                "asset_id": str(row.id),
                "location_id": str(row.location_id),
                "name": row.original_filename,
                "byte_size": row.byte_size,
                "media_type": row.media_type,
                "columns": row.metadata.get("schema", {}).get("columns", [])
                if isinstance(row.metadata, dict)
                else [],
            }
            for row in rows
        ]
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/transformations/alignment-preview",
)
def alignment_preview_legacy(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: MappingPreviewRequest, request: Request
):
    """Build a bounded structural sample from registered CSV input for mapping preview."""
    actor = request.state.session["user_id"]
    if body.configuration.get("kind") != "silver_reference_alignment":
        raise HTTPException(422, "Alignment preview requires silver_reference_alignment")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permissions = scoped_permissions(connection, actor, "project", str(project_id))
        permissions += scoped_permissions(connection, actor, "workspace", str(workspace_id))
        if "asset:content:read" not in permissions:
            raise HTTPException(403, "Asset content access is not authorized")
        allowed = set(
            connection.execute(
                select(asset_locations.c.storage_id)
                .join(assets, assets.c.id == asset_locations.c.asset_id)
                .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                .where(
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.enabled.is_(True),
                )
            ).scalars()
        )
        contexts = []
        for asset_id, location_id in (
            (body.asset_id, body.location_id),
            (body.reference_asset_id, body.reference_location_id),
        ):
            context = (
                connection.execute(
                    select(assets, asset_locations, storage_roots)
                    .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
                    .join(storage_roots, storage_roots.c.id == asset_locations.c.storage_id)
                    .where(
                        assets.c.id == asset_id,
                        asset_locations.c.id == location_id,
                        assets.c.state == "finalized",
                        asset_locations.c.availability == "available",
                        asset_locations.c.integrity_status == "verified",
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
            if context is None:
                raise HTTPException(404, "Verified project asset not found")
            contexts.append(context)
    alignment = body.configuration.get("alignment", {})
    if not alignment.get("references") or alignment["references"][0].get("asset_id") != str(
        body.reference_asset_id
    ):
        raise HTTPException(422, "Reference identity does not match configuration")
    try:
        source_resolved = open_registered_asset(
            AssetRegistry(),
            request.app.state.engine.connect,
            asset_id=body.asset_id,
            location_id=body.location_id,
            allowed_storage_ids=allowed,
        )
        reference_resolved = open_registered_asset(
            AssetRegistry(),
            request.app.state.engine.connect,
            asset_id=body.reference_asset_id,
            location_id=body.reference_location_id,
            allowed_storage_ids=allowed,
        )
        from dataris.configuration import materialization_settings

        temporary_root, max_bytes = materialization_settings()
        with (
            source_resolved.materialize(
                temporary_root=temporary_root, max_bytes=max_bytes, max_disk_bytes=max_bytes
            ) as source_path,
            reference_resolved.materialize(
                temporary_root=temporary_root, max_bytes=max_bytes, max_disk_bytes=max_bytes
            ) as reference_path,
        ):
            import tempfile
            from pathlib import Path

            import pyarrow.csv as pacsv
            import pyarrow.parquet as pq

            source_table = pacsv.read_csv(source_path).slice(0, body.rows)
            reference_table = pq.read_table(reference_path)
            with tempfile.TemporaryDirectory(prefix="dataris-alignment-preview-") as temporary:
                sampled = Path(temporary) / "source.parquet"
                output_path = Path(temporary) / "output.parquet"
                pq.write_table(source_table, sampled)
                transform_csv(
                    source_path,
                    Path(temporary) / "structural.parquet",
                    {
                        "contract_version": "1.0",
                        "kind": "silver_transformation",
                        "columns": [
                            {"source": name, "name": name, "type": "string"}
                            for name in source_table.column_names
                        ],
                    },
                )
                output_path = Path(temporary) / "structural.parquet"
                result = align_reference(
                    output_path,
                    Path(temporary) / "aligned.parquet",
                    body.configuration,
                    [reference_table],
                )
                output = pq.read_table(Path(temporary) / "aligned.parquet")
        return {
            "valid": True,
            "sample": {"rows": source_table.num_rows, "coverage": "bounded first-row CSV sample"},
            "alignment_counts": result["alignment_counts"],
            "before": {"columns": source_table.column_names, "rows": source_table.to_pylist()},
            "after": {"columns": output.column_names, "rows": output.to_pylist()},
            "errors": [],
        }
    except Exception as error:
        return {
            "valid": False,
            "sample": {"rows": 0, "coverage": "not sampled"},
            "alignment_counts": {},
            "before": {"columns": [], "rows": []},
            "after": {"columns": [], "rows": []},
            "errors": [
                {
                    "step": None,
                    "path": [],
                    "message": f"Preview unavailable: {type(error).__name__}",
                }
            ],
        }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/transformations/alignment-preview-legacy",
)
def alignment_preview(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: ReferencePreviewRequest, request: Request
):
    actor = request.state.session["user_id"]
    if body.configuration.get("kind") != "silver_reference_alignment":
        raise HTTPException(422, "Alignment preview requires silver_reference_alignment")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permissions = scoped_permissions(connection, actor, "project", str(project_id))
        permissions += scoped_permissions(connection, actor, "workspace", str(workspace_id))
        if "asset:content:read" not in permissions:
            raise HTTPException(403, "Asset content access is not authorized")
        for asset_id, location_id in (
            (body.asset_id, body.location_id),
            (body.reference_asset_id, body.reference_location_id),
            (body.structural_asset_id, body.structural_location_id),
        ):
            found = connection.execute(
                select(assets.c.id)
                .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
                .where(
                    assets.c.id == asset_id,
                    asset_locations.c.id == location_id,
                    assets.c.state == "finalized",
                    asset_locations.c.availability == "available",
                    asset_locations.c.integrity_status == "verified",
                    assets.c.dataset_id.in_(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ),
                )
            ).scalar_one_or_none()
            if found is None:
                raise HTTPException(404, "Verified project asset not found")
        reference = body.configuration.get("alignment", {}).get("references", [{}])[0]
        if reference.get("asset_id") != str(body.reference_asset_id):
            raise HTTPException(422, "Reference identity does not match configuration")
        if body.configuration.get("alignment", {}).get("structural_asset_id") != str(
            body.structural_asset_id
        ):
            raise HTTPException(422, "Structural identity does not match configuration")
        allowed = set(
            connection.execute(
                select(asset_locations.c.storage_id)
                .join(assets, assets.c.id == asset_locations.c.asset_id)
                .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                .where(
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.enabled.is_(True),
                )
            ).scalars()
        )
    alignment = body.configuration["alignment"]
    alignment["structural_asset_id"] = str(body.structural_asset_id)
    registry = AssetRegistry()
    try:
        open_registered_asset(
            registry,
            request.app.state.engine.connect,
            asset_id=body.asset_id,
            location_id=body.location_id,
            allowed_storage_ids=allowed,
        )
        resolved_structural = open_registered_asset(
            registry,
            request.app.state.engine.connect,
            asset_id=body.structural_asset_id,
            location_id=body.structural_location_id,
            allowed_storage_ids=allowed,
        )
        resolved_reference = open_registered_asset(
            registry,
            request.app.state.engine.connect,
            asset_id=body.reference_asset_id,
            location_id=body.reference_location_id,
            allowed_storage_ids=allowed,
        )
        from dataris.configuration import materialization_settings

        temporary_root, max_bytes = materialization_settings()
        with (
            resolved_structural.materialize(
                temporary_root=temporary_root, max_bytes=max_bytes, max_disk_bytes=max_bytes
            ) as structural_path,
            resolved_reference.materialize(
                temporary_root=temporary_root, max_bytes=max_bytes, max_disk_bytes=max_bytes
            ) as ref_path,
        ):
            import pyarrow.parquet as pq

            reference_table = pq.read_table(ref_path)
            # Preserve engine semantics while limiting the sampled source rows.
            structural_table = pq.read_table(structural_path)
            rows = min(body.rows, structural_table.num_rows)
            source_table = structural_table.slice(0, rows)
            import tempfile
            from pathlib import Path

            with tempfile.TemporaryDirectory(prefix="dataris-alignment-preview-") as temporary:
                sampled_source_path = Path(temporary) / "source.parquet"
                output_path = Path(temporary) / "output.parquet"
                pq.write_table(source_table, sampled_source_path)
                result = align_reference(
                    sampled_source_path, output_path, body.configuration, [reference_table]
                )
                output = pq.read_table(output_path)
        return {
            "valid": True,
            "sample": {"rows": rows, "coverage": "bounded first-row sample"},
            "alignment_counts": result["alignment_counts"],
            "before": {"columns": source_table.column_names, "rows": source_table.to_pylist()},
            "after": {"columns": output.column_names, "rows": output.to_pylist()},
            "errors": [],
        }
    except Exception as error:
        return {
            "valid": False,
            "sample": {"rows": 0, "coverage": "not sampled"},
            "alignment_counts": {},
            "before": {"columns": [], "rows": []},
            "after": {"columns": [], "rows": []},
            "errors": [
                {
                    "step": None,
                    "path": [],
                    "message": f"Preview unavailable: {type(error).__name__}",
                }
            ],
        }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/transformations/validate",
    response_model=ValidationResponse,
)
def validate_configuration(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    body: TransformationConfiguration,
    request: Request,
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
    errors = _validate(body.model_dump(exclude_unset=True))
    return {"valid": not errors, "errors": errors}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/transformations/preview",
    response_model=PreviewResponse,
)
def preview(workspace_id: uuid.UUID, project_id: uuid.UUID, body: PreviewRequest, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permission = scoped_permissions(connection, actor, "project", str(project_id))
        permission += scoped_permissions(connection, actor, "workspace", str(workspace_id))
        if "asset:content:read" not in permission:
            raise HTTPException(403, "Asset content access is not authorized")
        context = (
            connection.execute(
                select(assets, asset_locations, storage_roots)
                .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
                .join(storage_roots, storage_roots.c.id == asset_locations.c.storage_id)
                .where(
                    assets.c.id == body.asset_id,
                    asset_locations.c.id == body.location_id,
                    assets.c.state == "finalized",
                    asset_locations.c.availability == "available",
                    asset_locations.c.integrity_status == "verified",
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
    if context is None:
        raise HTTPException(404, "Verified project asset not found")
    errors = _validate(body.configuration)
    if errors:
        return {
            "valid": False,
            "errors": errors,
            "before": {"columns": [], "rows": []},
            "after": {"columns": [], "rows": []},
            "schema": [],
            "sample": {
                "rows": 0,
                "coverage": "bounded preview sample; total row count not computed",
            },
        }
    if body.configuration.get("format", "parquet") != "parquet":
        return {
            "valid": False,
            "errors": [
                {
                    "step": None,
                    "path": ["format"],
                    "message": "Only CSV source preview is supported.",
                }
            ],
            "before": {"columns": [], "rows": []},
            "after": {"columns": [], "rows": []},
            "schema": [],
            "sample": {"rows": 0, "coverage": "not sampled"},
        }
    config = context["configuration"]
    try:
        if config["type"] == "object_storage":
            backend = S3StorageBackend(
                StorageRootRecord(
                    context["storage_id"], context["storage_type"], context["role"], config
                )
            )
            observed = backend.inspect(context["relative_path"])
            if (
                observed.observed_sha256 != context["integrity"].get("observed_sha256")
                or observed.observed_byte_size != context["byte_size"]
            ):
                raise ValueError("Registered source integrity changed")
            with backend.open(
                context["relative_path"], byte_range=(0, 5 * 1024 * 1024 - 1)
            ) as source:
                payload = source.read(5 * 1024 * 1024 + 1)
        else:
            target = resolve_local_path(
                StorageRootRecord(
                    context["storage_id"], context["storage_type"], context["role"], config
                ),
                context["relative_path"],
            )
            observed = inspect_file(target)
            if (
                observed.observed_sha256 != context["integrity"].get("observed_sha256")
                or observed.observed_byte_size != context["byte_size"]
            ):
                raise ValueError("Registered source integrity changed")
            if target.stat().st_size > 5 * 1024 * 1024:
                raise ValueError("Source exceeds preview byte limit")
            payload = target.read_bytes()
        if len(payload) > 5 * 1024 * 1024:
            raise ValueError("Source exceeds preview byte limit")
        table = pacsv.read_csv(
            io.BytesIO(payload),
            read_options=pacsv.ReadOptions(
                skip_rows=body.configuration.get("skip_rows", 0),
                encoding=(
                    "utf-8"
                    if body.configuration.get("encoding", "utf-8") == "preserve"
                    else body.configuration.get("encoding", "utf-8")
                ),
            ),
        )
        before_columns = table.column_names
        sample = table.slice(0, body.rows)
        output = []
        step_errors = []
        enabled = [step for step in body.configuration["columns"] if step.get("enabled", True)]
        preview_configuration = dict(body.configuration)
        preview_configuration["columns"] = [
            {key: value for key, value in rule.items() if key != "enabled"} for rule in enabled
        ]
        preview_configuration["kind"] = "silver_transformation"
        preview_configuration.pop("alignment", None)
        preview_configuration.pop("batch_size", None)
        preview_configuration.pop("invalid_records", None)
        preview_configuration.pop("duplicate_policy", None)
        preview_configuration.pop("duplicate_tracking_limit", None)
        for index, rule in enumerate(enabled):
            if rule["source"] not in before_columns:
                step_errors.append(
                    {
                        "step": index,
                        "path": ["columns", index, "source"],
                        "message": f"Source column {rule['source']} is absent.",
                    }
                )
                continue
            vals = []
            for value in sample[rule["source"]].to_pylist():
                try:
                    vals.append(_convert(None if value is None else str(value), rule))
                except Exception as error:
                    step_errors.append(
                        {
                            "step": index,
                            "path": ["columns", index],
                            "message": f"Conversion failed: {type(error).__name__}",
                        }
                    )
                    vals.append(None)
            output.append(
                pa.array(
                    vals,
                    type={
                        "string": pa.string(),
                        "boolean": pa.bool_(),
                        "int64": pa.int64(),
                        "float64": pa.float64(),
                        "decimal": pa.decimal128(
                            rule.get("decimal_precision", 38), rule.get("decimal_scale", 0)
                        ),
                        "date": pa.date32(),
                        "timestamp": pa.timestamp("us", tz="UTC"),
                    }[rule["type"]],
                )
            )
        after = pa.Table.from_arrays(
            output, names=[rule["name"] for rule in enabled if rule["source"] in before_columns]
        )

        def records(value):
            return [
                {
                    name: (
                        cell.isoformat()
                        if hasattr(cell, "isoformat")
                        else str(cell)
                        if isinstance(cell, decimal.Decimal)
                        else cell
                    )
                    for name, cell in row.items()
                }
                for row in value.to_pylist()
            ]

        import decimal

        return {
            "valid": not step_errors,
            "errors": step_errors,
            "before": {"columns": before_columns, "rows": records(sample)},
            "after": {"columns": after.column_names, "rows": records(after)},
            "schema": [{"name": field.name, "type": str(field.type)} for field in after.schema],
            "changes": {
                "added": [r["name"] for r in enabled if r["name"] not in before_columns],
                "removed": [
                    name for name in before_columns if name not in {r["source"] for r in enabled}
                ],
                "renamed": [
                    {"from": r["source"], "to": r["name"]}
                    for r in enabled
                    if r["source"] != r["name"]
                ],
            },
            "sample": {
                "rows": sample.num_rows,
                "coverage": "bounded first-row sample; total row count not computed",
            },
        }
    except Exception as error:
        return {
            "valid": False,
            "errors": [
                {
                    "step": None,
                    "path": [],
                    "message": f"Preview unavailable: {type(error).__name__}",
                }
            ],
            "before": {"columns": [], "rows": []},
            "after": {"columns": [], "rows": []},
            "schema": [],
            "sample": {"rows": 0, "coverage": "not sampled"},
        }


def _recipe(row) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "project_id": str(row["project_id"]),
        "name": row["name"],
        "description": row["description"],
        "configuration": row["configuration"],
        "fingerprint": row["fingerprint"],
        "revision": row["revision"],
        "created_by": str(row["created_by"]),
        "updated_by": str(row["updated_by"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "archived_at": row["archived_at"],
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/transformation-recipes",
    response_model=RecipeListResponse,
)
def list_recipes(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = connection.execute(
            select(recipes)
            .where(
                recipes.c.project_id == project_id,
                recipes.c.workspace_id == workspace_id,
                recipes.c.archived_at.is_(None),
            )
            .order_by(recipes.c.name)
        ).mappings()
        return {"items": [_recipe(row) for row in rows]}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/transformation-recipes",
    status_code=201,
    response_model=RecipeResponse,
)
def create_recipe(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: RecipeInput, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        configuration = _execution_configuration(body.configuration)
        errors = _validate(configuration)
        if errors:
            raise HTTPException(422, detail=errors)
        now = datetime.now(UTC)
        identity = uuid.uuid4()
        row = (
            connection.execute(
                insert(recipes)
                .values(
                    id=identity,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    name=body.name,
                    description=body.description,
                    configuration=configuration,
                    fingerprint=_fingerprint(configuration),
                    revision=1,
                    created_by=actor,
                    updated_by=actor,
                    created_at=now,
                    updated_at=now,
                )
                .returning(recipes)
            )
            .mappings()
            .one()
        )
        return _recipe(row)


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/transformation-recipes/{recipe_id}",
    response_model=RecipeResponse,
)
def get_recipe(
    workspace_id: uuid.UUID, project_id: uuid.UUID, recipe_id: uuid.UUID, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = (
            connection.execute(
                select(recipes).where(
                    recipes.c.id == recipe_id,
                    recipes.c.project_id == project_id,
                    recipes.c.workspace_id == workspace_id,
                    recipes.c.archived_at.is_(None),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Recipe not found")
        return _recipe(row)


@router.put(
    "/workspaces/{workspace_id}/projects/{project_id}/transformation-recipes/{recipe_id}",
    response_model=RecipeResponse,
)
def update_recipe(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    recipe_id: uuid.UUID,
    body: RecipeInput,
    request: Request,
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        current = connection.execute(
            select(recipes.c.revision).where(
                recipes.c.id == recipe_id,
                recipes.c.project_id == project_id,
                recipes.c.workspace_id == workspace_id,
                recipes.c.archived_at.is_(None),
            )
        ).scalar_one_or_none()
        if current is None:
            raise HTTPException(404, "Recipe not found")
        configuration = _execution_configuration(body.configuration)
        errors = _validate(configuration)
        if errors:
            raise HTTPException(422, detail=errors)
        row = (
            connection.execute(
                update(recipes)
                .where(recipes.c.id == recipe_id)
                .values(
                    name=body.name,
                    description=body.description,
                    configuration=configuration,
                    fingerprint=_fingerprint(configuration),
                    revision=current + 1,
                    updated_by=actor,
                    updated_at=datetime.now(UTC),
                )
                .returning(recipes)
            )
            .mappings()
            .one()
        )
        return _recipe(row)


@router.delete(
    "/workspaces/{workspace_id}/projects/{project_id}/transformation-recipes/{recipe_id}",
    status_code=204,
)
def archive_recipe(
    workspace_id: uuid.UUID, project_id: uuid.UUID, recipe_id: uuid.UUID, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        result = connection.execute(
            update(recipes)
            .where(
                recipes.c.id == recipe_id,
                recipes.c.project_id == project_id,
                recipes.c.workspace_id == workspace_id,
                recipes.c.archived_at.is_(None),
            )
            .values(archived_at=datetime.now(UTC), updated_at=datetime.now(UTC), updated_by=actor)
        )
        if result.rowcount == 0:
            raise HTTPException(404, "Recipe not found")
