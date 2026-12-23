"""Project-scoped Gold composition contracts."""

from __future__ import annotations

import hashlib
import json
import tempfile
import uuid
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    insert,
    select,
    update,
)

from dataris.asset_registry import asset_locations, assets, storage_roots
from dataris.registry import (
    gold_recipe_revisions,
    layer_acceptance_decisions,
    project_datasets,
)
from dataris.storage_backends import open_registered_asset
from dataris.validation import InstanceValidationError, SchemaRegistry

from .authorization import scoped_permissions
from .catalog import _authorized_project
from .identity import recipes
from .transformations import _authenticate

router = APIRouter(prefix="/api/v1", dependencies=[Depends(_authenticate)])
gold_recipe_metadata = gold_recipe_revisions.metadata
CONTRACT = "https://dataris.invalid/schemas/gold-integration.schema.json"


def _gold_type(data_type) -> str:
    import pyarrow as pa

    if pa.types.is_string(data_type) or pa.types.is_large_string(data_type):
        return "string"
    if pa.types.is_boolean(data_type):
        return "boolean"
    if pa.types.is_integer(data_type):
        return "int64"
    if pa.types.is_floating(data_type):
        return "float64"
    if pa.types.is_decimal(data_type):
        return "decimal"
    if pa.types.is_date(data_type):
        return "date"
    if pa.types.is_timestamp(data_type):
        return "timestamp"
    raise ValueError(f"Unsupported registered input type: {data_type}")


class GoldValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    configuration: dict[str, Any]


class GoldValidationResponse(BaseModel):
    valid: bool
    errors: list[dict[str, Any]]


class GoldPreviewResponse(BaseModel):
    valid: bool
    errors: list[dict[str, Any]]
    schema_: list[dict[str, Any]] = Field(alias="schema")
    rows: list[dict[str, Any]]
    sample: dict[str, Any]
    diagnostics: dict[str, Any]

    model_config = ConfigDict(populate_by_name=True)


class GoldPreviewRequest(GoldValidationRequest):
    inputs: list[dict[str, UUID]] = Field(min_length=2, max_length=2)
    rows: int = Field(default=25, ge=1, le=100)


class GoldRecipeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    configuration: dict[str, Any]


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/capabilities",
    response_model=dict[str, Any],
)
def capabilities(
    workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request
) -> dict[str, Any]:
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
    return {
        "operations": ["join", "union"],
        "join_types": ["inner", "left"],
        "input_format": "parquet",
        "preview_max_rows": 100,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/inputs", response_model=dict[str, Any]
)
def inputs(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    request: Request,
    offset: int = 0,
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        permissions = scoped_permissions(
            connection, actor, "project", str(project_id)
        ) + scoped_permissions(connection, actor, "workspace", str(workspace_id))
        if "asset:content:read" not in permissions:
            raise HTTPException(403, "Asset content access is not authorized")
        query = (
            select(
                assets.c.id,
                assets.c.original_filename,
                assets.c.metadata,
                asset_locations.c.id.label("location_id"),
            )
            .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
            .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
            .join(storage_roots, storage_roots.c.id == asset_locations.c.storage_id)
            .where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
                assets.c.role == "derived",
                assets.c.state == "finalized",
                assets.c.media_type == "application/vnd.apache.parquet",
                asset_locations.c.availability == "available",
                asset_locations.c.integrity_status == "verified",
                storage_roots.c.configuration["access"]["read"].astext == "allowed",
            )
            .order_by(assets.c.id, asset_locations.c.id)
            .offset(offset)
            .limit(limit)
        )
        rows = connection.execute(query).mappings().all()
        eligible = []
        for row in rows:
            decisions = connection.execute(
                select(layer_acceptance_decisions.c.decision)
                .where(
                    layer_acceptance_decisions.c.asset_id == row.id,
                )
                .order_by(layer_acceptance_decisions.c.created_at.desc())
            ).scalars()
            applicable = [
                decision
                for decision in decisions
                if decision.get("layer") == "Silver"
                and (
                    decision.get("scope") == "intrinsic"
                    or (
                        decision.get("scope") == "project_fitness"
                        and decision.get("project_ref") == str(project_id)
                    )
                )
            ]
            if applicable and applicable[0].get("decision") == "accepted":
                eligible.append(
                    {
                        "asset_id": str(row.id),
                        "location_id": str(row.location_id),
                        "name": row.original_filename or str(row.id),
                        "schema": row.metadata.get("schema", {})
                        if isinstance(row.metadata, dict)
                        else {},
                    }
                )
    return {"items": eligible, "offset": offset, "limit": limit}


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/inputs/{asset_id}/schema",
    response_model=dict[str, Any],
)
def input_schema(
    workspace_id: uuid.UUID, project_id: uuid.UUID, asset_id: uuid.UUID, request: Request
) -> dict[str, Any]:
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = (
            connection.execute(
                select(assets.c.metadata)
                .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                .where(
                    assets.c.id == asset_id,
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.enabled.is_(True),
                    assets.c.state == "finalized",
                    assets.c.media_type == "application/vnd.apache.parquet",
                    assets.c.role == "derived",
                    project_datasets.c.enabled.is_(True),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Eligible project input not found")
        decisions = connection.execute(
            select(layer_acceptance_decisions.c.decision)
            .where(layer_acceptance_decisions.c.asset_id == asset_id)
            .order_by(layer_acceptance_decisions.c.created_at.desc())
        ).scalars()
        applicable = [
            decision
            for decision in decisions
            if decision.get("layer") == "Silver"
            and (
                decision.get("scope") == "intrinsic"
                or (
                    decision.get("scope") == "project_fitness"
                    and decision.get("project_ref") == str(project_id)
                )
            )
        ]
        if not applicable or applicable[0].get("decision") != "accepted":
            raise HTTPException(404, "Eligible project input not found")
        return {
            "asset_id": str(asset_id),
            "schema": row.metadata.get("schema", {}) if isinstance(row.metadata, dict) else {},
        }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/validate",
    response_model=GoldValidationResponse,
)
def validate(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: GoldValidationRequest, request: Request
) -> dict[str, Any]:
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:execute")
    try:
        SchemaRegistry().validate(CONTRACT, body.configuration)
        from dataris.gold import _validate_configuration

        _validate_configuration(body.configuration)
    except (InstanceValidationError, ValueError, RuntimeError) as error:
        return {
            "valid": False,
            "errors": [
                {
                    "path": list(getattr(getattr(error, "diagnostic", None), "instance_path", ())),
                    "message": str(error),
                }
            ],
        }
    return {"valid": True, "errors": []}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/preview",
    response_model=GoldPreviewResponse,
)
def preview(workspace_id: UUID, project_id: UUID, body: GoldPreviewRequest, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:execute")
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
        asset_ids = [item.get("asset_id") for item in body.inputs]
        if len(set(asset_ids)) != len(asset_ids):
            raise HTTPException(422, "Preview inputs must be distinct")
        contexts = []
        for item in body.inputs:
            context = (
                connection.execute(
                    select(
                        assets.c.id,
                        assets.c.metadata,
                        assets.c.byte_size,
                        assets.c.state,
                        assets.c.media_type,
                        asset_locations.c.id.label("location_id"),
                    )
                    .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
                    .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                    .where(
                        assets.c.id == item["asset_id"],
                        asset_locations.c.id == item["location_id"],
                        project_datasets.c.project_id == project_id,
                        project_datasets.c.enabled.is_(True),
                        assets.c.state == "finalized",
                        assets.c.media_type == "application/vnd.apache.parquet",
                        asset_locations.c.availability == "available",
                        asset_locations.c.integrity_status == "verified",
                    )
                )
                .mappings()
                .one_or_none()
            )
            if context is None:
                raise HTTPException(404, "Verified project input not found")
            contexts.append(context)
    configuration = json.loads(json.dumps(body.configuration))
    try:
        configured_ids = [UUID(item["asset_id"]) for item in configuration.get("inputs", [])]
        selected_ids = [item["asset_id"] for item in body.inputs]
        if configured_ids != selected_ids:
            raise ValueError("Preview inputs must match configured input order")
        for item, context in zip(configuration["inputs"], contexts, strict=True):
            item["acceptance_scope"] = {"scope": "project_fitness", "project_ref": str(project_id)}
            if not item.get("schema"):
                declared = (
                    context.metadata.get("schema", {}) if isinstance(context.metadata, dict) else {}
                )
                columns = declared.get("columns", []) if isinstance(declared, dict) else []
                item["schema"] = {
                    column["name"]: {"name": column["name"], "type": column["type"]}
                    for column in columns
                    if isinstance(column, dict) and isinstance(column.get("name"), str)
                }
        from dataris.gold import _build_query, _validate_configuration

        with ExitStack() as stack:
            resolved_inputs = []
            import pyarrow.parquet as pq

            from dataris.asset_registry import AssetRegistry
            from dataris.configuration import materialization_settings

            temp_root, max_bytes = materialization_settings()
            for spec, selected in zip(configuration["inputs"], body.inputs, strict=True):
                resolved = open_registered_asset(
                    AssetRegistry(),
                    request.app.state.engine.connect,
                    asset_id=selected["asset_id"],
                    location_id=selected["location_id"],
                    allowed_storage_ids=allowed,
                )
                path = stack.enter_context(
                    resolved.materialize(
                        temporary_root=temp_root, max_bytes=max_bytes, max_disk_bytes=max_bytes
                    )
                )
                physical_schema = pq.read_schema(path)
                input_spec = next(
                    item for item in configuration["inputs"] if item["alias"] == spec["alias"]
                )
                if not input_spec.get("schema"):
                    input_spec["schema"] = {
                        field.name: {"name": field.name, "type": _gold_type(field.type)}
                        for field in physical_schema
                    }
                if set(physical_schema.names) != set(input_spec["schema"]):
                    raise ValueError("Registered Parquet fields differ from declared input schema")
                for name, _field in input_spec["schema"].items():
                    index = physical_schema.get_field_index(name)
                    if index < 0:
                        raise ValueError("Declared input field is absent from registered Parquet")
                resolved_inputs.append({"alias": spec["alias"], "path": path})
            SchemaRegistry().validate(CONTRACT, configuration)
            _validate_configuration(configuration)
            with tempfile.TemporaryDirectory(
                prefix="dataris-gold-preview-", dir=temp_root
            ) as directory:
                import duckdb

                from dataris.gold import _ident, _literal

                connection = duckdb.connect(":memory:")
                try:
                    limits = configuration["limits"]
                    connection.execute(f"SET memory_limit = '{limits['memory_limit']}'")
                    connection.execute(f"SET threads = {min(limits['threads'], 4)}")
                    connection.execute(
                        f"SET max_temp_directory_size = '{limits['max_temp_bytes']}B'"
                    )
                    temp_directory = Path(directory) / "temp"
                    temp_directory.mkdir()
                    connection.execute(f"SET temp_directory = '{_literal(str(temp_directory))}'")
                    dirs = sorted(
                        {str(item["path"].parent.resolve()) for item in resolved_inputs}
                        | {str(temp_directory.resolve())}
                    )
                    connection.execute(
                        "SET allowed_directories = ["
                        + ",".join("'" + _literal(path) + "'" for path in dirs)
                        + "]"
                    )
                    allowed_paths = sorted(
                        {str(item["path"].resolve()) for item in resolved_inputs}
                        | {str(temp_directory.resolve())}
                    )
                    connection.execute(
                        "SET allowed_paths = ["
                        + ",".join("'" + _literal(path) + "'" for path in allowed_paths)
                        + "]"
                    )
                    for item in resolved_inputs:
                        connection.execute(
                            "CREATE VIEW "  # noqa: S608
                            + _ident(item["alias"])
                            + " AS SELECT * FROM read_parquet('"
                            + _literal(str(item["path"]))
                            + "')"
                        )
                    query = _build_query(configuration)
                    cursor = connection.execute(
                        "SELECT * FROM (" + query + ") LIMIT ?",  # noqa: S608
                        [body.rows + 1],
                    )
                    schema = [
                        {"name": item[0], "type": str(item[1])} for item in cursor.description
                    ]
                    rows = cursor.fetchmany(body.rows + 1)
                    if len(rows) > body.rows:
                        raise ValueError(
                            "Preview exceeds requested row bound; reduce the input or output limit"
                        )
                    result_rows = [
                        dict(zip([item["name"] for item in schema], row, strict=True))
                        for row in rows
                    ]
                    encoded = json.dumps(result_rows, default=str)
                    if len(encoded.encode()) > 256_000:
                        raise ValueError("Preview response exceeds 256 KB")
                    counts = {}
                    for item in resolved_inputs:
                        count_row = connection.execute(
                            "SELECT count(*) FROM " + _ident(item["alias"])  # noqa: S608
                        ).fetchone()
                        if count_row is None:
                            raise RuntimeError("DuckDB did not return an input row count")
                        counts[item["alias"]] = count_row[0]
                finally:
                    connection.close()
        return {
            "valid": True,
            "errors": [],
            "schema": schema,
            "rows": result_rows,
            "sample": {"rows": len(result_rows), "coverage": "all result rows"},
            "diagnostics": {
                "input_record_counts": counts,
                "output_sample_count": len(result_rows),
                "truncated": False,
                "engine": "duckdb",
            },
        }
    except Exception as error:
        diagnostic = getattr(getattr(error, "diagnostic", None), "instance_path", ())
        return {
            "valid": False,
            "errors": [{"path": list(diagnostic), "message": str(error)}],
            "schema": [],
            "rows": [],
            "sample": {"rows": 0, "coverage": "not sampled"},
            "diagnostics": {"engine": "duckdb", "executed": False},
        }


def _recipe(row) -> dict[str, Any]:
    return {
        key: (
            str(row[key])
            if key in {"id", "workspace_id", "project_id", "created_by", "updated_by"}
            else row[key]
        )
        for key in (
            "id",
            "workspace_id",
            "project_id",
            "name",
            "description",
            "configuration",
            "fingerprint",
            "revision",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
            "archived_at",
        )
    }


def _recipe_fingerprint(configuration: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _input_dependencies(configuration: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"asset_id": str(item["asset_id"]), "alias": item["alias"]}
        for item in configuration["inputs"]
    ]


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/recipes", response_model=dict[str, Any]
)
def list_recipes(workspace_id: UUID, project_id: UUID, request: Request):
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
    "/workspaces/{workspace_id}/projects/{project_id}/gold/recipes",
    status_code=201,
    response_model=dict[str, Any],
)
def create_recipe(workspace_id: UUID, project_id: UUID, body: GoldRecipeInput, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        try:
            SchemaRegistry().validate(CONTRACT, body.configuration)
            from dataris.gold import _validate_configuration

            _validate_configuration(body.configuration)
        except (InstanceValidationError, ValueError, RuntimeError) as error:
            raise HTTPException(422, detail=str(error)) from error
        now, identity = datetime.now(UTC), uuid4()
        row = (
            connection.execute(
                insert(recipes)
                .values(
                    id=identity,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    name=body.name,
                    description=body.description,
                    configuration=body.configuration,
                    fingerprint=_recipe_fingerprint(body.configuration),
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
        connection.execute(
            insert(gold_recipe_revisions).values(
                id=uuid4(),
                recipe_id=identity,
                revision=1,
                configuration=body.configuration,
                fingerprint=_recipe_fingerprint(body.configuration),
                input_dependencies=_input_dependencies(body.configuration),
                created_by=actor,
                created_at=now,
            )
        )
        return _recipe(row)


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/recipes/{recipe_id}",
    response_model=dict[str, Any],
)
def get_recipe(workspace_id: UUID, project_id: UUID, recipe_id: UUID, request: Request):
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
        revision = (
            connection.execute(
                select(gold_recipe_revisions).where(
                    gold_recipe_revisions.c.recipe_id == recipe_id,
                    gold_recipe_revisions.c.revision == row["revision"],
                )
            )
            .mappings()
            .one_or_none()
        )
        return {**_recipe(row), "revision_record": dict(revision) if revision else None}


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/recipes/{recipe_id}/revisions",
    response_model=dict[str, Any],
)
def list_recipe_revisions(workspace_id: UUID, project_id: UUID, recipe_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        exists = connection.execute(
            select(recipes.c.id).where(
                recipes.c.id == recipe_id,
                recipes.c.project_id == project_id,
                recipes.c.workspace_id == workspace_id,
            )
        ).scalar_one_or_none()
        if exists is None:
            raise HTTPException(404, "Recipe not found")
        rows = connection.execute(
            select(gold_recipe_revisions)
            .where(gold_recipe_revisions.c.recipe_id == recipe_id)
            .order_by(gold_recipe_revisions.c.revision)
        ).mappings()
        return {"items": [dict(row) for row in rows]}


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/recipes/{recipe_id}/revisions/{revision}",
    response_model=dict[str, Any],
)
def get_recipe_revision(
    workspace_id: UUID, project_id: UUID, recipe_id: UUID, revision: int, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = (
            connection.execute(
                select(gold_recipe_revisions)
                .join(recipes, recipes.c.id == gold_recipe_revisions.c.recipe_id)
                .where(
                    recipes.c.id == recipe_id,
                    recipes.c.project_id == project_id,
                    recipes.c.workspace_id == workspace_id,
                    gold_recipe_revisions.c.revision == revision,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Recipe revision not found")
        return dict(row)


@router.put(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/recipes/{recipe_id}",
    response_model=dict[str, Any],
)
def revise_recipe(
    workspace_id: UUID, project_id: UUID, recipe_id: UUID, body: GoldRecipeInput, request: Request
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
        try:
            SchemaRegistry().validate(CONTRACT, body.configuration)
            from dataris.gold import _validate_configuration

            _validate_configuration(body.configuration)
        except (InstanceValidationError, ValueError, RuntimeError) as error:
            raise HTTPException(422, detail=str(error)) from error
        row = (
            connection.execute(
                update(recipes)
                .where(recipes.c.id == recipe_id)
                .values(
                    name=body.name,
                    description=body.description,
                    configuration=body.configuration,
                    fingerprint=_recipe_fingerprint(body.configuration),
                    revision=current + 1,
                    updated_by=actor,
                    updated_at=datetime.now(UTC),
                )
                .returning(recipes)
            )
            .mappings()
            .one()
        )
        connection.execute(
            insert(gold_recipe_revisions).values(
                id=uuid4(),
                recipe_id=recipe_id,
                revision=current + 1,
                configuration=body.configuration,
                fingerprint=_recipe_fingerprint(body.configuration),
                input_dependencies=_input_dependencies(body.configuration),
                created_by=actor,
                created_at=datetime.now(UTC),
            )
        )
        return _recipe(row)


@router.delete(
    "/workspaces/{workspace_id}/projects/{project_id}/gold/recipes/{recipe_id}",
    status_code=204,
    response_model=None,
)
def archive_recipe(workspace_id: UUID, project_id: UUID, recipe_id: UUID, request: Request):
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
        if not result.rowcount:
            raise HTTPException(404, "Recipe not found")
