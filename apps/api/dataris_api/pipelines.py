"""Project-scoped pipeline definitions, graph validation, and pure planning."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select, update

from dataris.registry import (
    application_operations,
    asset_locations,
    assets,
    gold_recipe_revisions,
    layer_acceptance_decisions,
    project_datasets,
    project_storage_policies,
    project_storage_quotas,
)

from .catalog import _authorized_project
from .identity import pipeline_revisions, pipeline_run_nodes, pipeline_runs, pipelines, recipes
from .quotas import reserve
from .transformations import _execution_configuration, _fingerprint

router = APIRouter(prefix="/api/v1")


def authenticate_request(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(authenticate_request))


def _update_run_status(connection: Any, run_id: uuid.UUID, now: datetime) -> str:
    current = connection.execute(
        select(pipeline_runs.c.status).where(pipeline_runs.c.id == run_id).with_for_update()
    ).scalar_one_or_none()
    if current in {"succeeded", "failed", "cancelled"}:
        return current
    states = list(
        connection.execute(
            select(pipeline_run_nodes.c.status).where(pipeline_run_nodes.c.run_id == run_id)
        ).scalars()
    )
    status = (
        "failed"
        if "failed" in states or "blocked" in states
        else "cancelled"
        if states
        and all(item in {"cancelled", "succeeded", "blocked"} for item in states)
        and "cancelled" in states
        else "succeeded"
        if states and all(item == "succeeded" for item in states)
        else "running"
        if any(item in {"running", "queued", "succeeded"} for item in states)
        else "queued"
    )
    connection.execute(
        update(pipeline_runs)
        .where(pipeline_runs.c.id == run_id, pipeline_runs.c.status.in_(("queued", "running")))
        .values(status=status, updated_at=now)
    )
    return status


def refresh_readiness(connection_factory: Any, run_id: uuid.UUID) -> dict[str, Any]:
    """Promote dependency-satisfied nodes and block nodes with failed prerequisites."""
    now = datetime.now(UTC)
    with connection_factory() as connection, connection.begin():
        run = (
            connection.execute(
                select(pipeline_runs).where(pipeline_runs.c.id == run_id).with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if run is None:
            raise ValueError("Pipeline run not found")
        rows = (
            connection.execute(
                select(pipeline_run_nodes)
                .where(pipeline_run_nodes.c.run_id == run_id)
                .with_for_update()
            )
            .mappings()
            .all()
        )
        state = {row["node_id"]: row for row in rows}
        changed = []
        # Reconcile durable operation settlements before evaluating dependencies.
        for node_id, node in state.items():
            if node["status"] != "running" or node["operation_id"] is None:
                continue
            operation = (
                connection.execute(
                    select(application_operations).where(
                        application_operations.c.id == node["operation_id"]
                    )
                )
                .mappings()
                .one_or_none()
            )
            if operation is None or operation["status"] not in {"succeeded", "failed", "cancelled"}:
                continue
            values = {
                "status": operation["status"],
                "output_asset_ids": operation["output_asset_ids"],
                "failure": operation["failure"],
                "updated_at": now,
            }
            connection.execute(
                update(pipeline_run_nodes)
                .where(pipeline_run_nodes.c.id == node["id"])
                .values(**values)
            )
            node.update(values)
            changed.append((node_id, operation["status"]))
        for node_id, dependencies in run["plan"]["dependencies"].items():
            node = state[node_id]
            if node["status"] != "pending":
                continue
            deps = [state[item] for item in dependencies]
            if any(item["status"] in {"failed", "blocked", "cancelled"} for item in deps):
                connection.execute(
                    update(pipeline_run_nodes)
                    .where(pipeline_run_nodes.c.id == node["id"])
                    .values(
                        status="blocked", failure={"reason": "prerequisite_failed"}, updated_at=now
                    )
                )
                changed.append((node_id, "blocked"))
            elif all(item["status"] == "succeeded" for item in deps):
                connection.execute(
                    update(pipeline_run_nodes)
                    .where(pipeline_run_nodes.c.id == node["id"])
                    .values(status="queued", updated_at=now)
                )
                changed.append((node_id, "queued"))
        status = _update_run_status(connection, run_id, now)
        return {"status": status, "changed": changed}


def claim_node(connection_factory: Any, run_id: uuid.UUID, node_id: str) -> dict[str, Any] | None:
    """Atomically claim one queued node and return its immutable definition."""
    now = datetime.now(UTC)
    with connection_factory() as connection, connection.begin():
        run = (
            connection.execute(
                select(pipeline_runs).where(pipeline_runs.c.id == run_id).with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if run is None:
            raise ValueError("Pipeline run not found")
        row = (
            connection.execute(
                select(pipeline_run_nodes)
                .where(
                    pipeline_run_nodes.c.run_id == run_id, pipeline_run_nodes.c.node_id == node_id
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None or row["status"] != "queued":
            return None
        revision = connection.execute(
            select(pipeline_revisions.c.definition).where(
                pipeline_revisions.c.pipeline_id == run["pipeline_id"],
                pipeline_revisions.c.revision == run["revision"],
            )
        ).scalar_one()
        definition = next(node for node in revision["nodes"] if node["id"] == node_id)
        dependencies = run["plan"]["dependencies"].get(node_id, [])
        upstream = (
            connection.execute(
                select(pipeline_run_nodes)
                .where(
                    pipeline_run_nodes.c.run_id == run_id,
                    pipeline_run_nodes.c.node_id.in_(dependencies),
                )
                .with_for_update()
            )
            .mappings()
            .all()
            if dependencies
            else []
        )
        if len(upstream) != len(dependencies) or any(
            row["status"] != "succeeded" for row in upstream
        ):
            return None
        inputs = [asset for row in upstream for asset in row["output_asset_ids"]]
        if definition["type"] == "asset.input":
            inputs = [str(definition["asset_id"])]
        updated = connection.execute(
            update(pipeline_run_nodes)
            .where(pipeline_run_nodes.c.id == row["id"], pipeline_run_nodes.c.status == "queued")
            .values(status="running", updated_at=now)
        )
        if updated.rowcount != 1:
            return None
        connection.execute(
            update(pipeline_runs)
            .where(pipeline_runs.c.id == run_id)
            .values(status="running", updated_at=now)
        )
        project_id = connection.execute(
            select(pipelines.c.project_id).where(pipelines.c.id == run["pipeline_id"])
        ).scalar_one()
        return {
            "run_id": run_id,
            "node_id": node_id,
            "definition": definition,
            "input_asset_ids": inputs,
            "project_id": project_id,
            "submitted_by": run["submitted_by"],
        }


def _create_managed_operation(connection_factory: Any, claim: dict[str, Any]) -> uuid.UUID | None:
    node, inputs = claim["definition"], claim["input_asset_ids"]
    kind = {"bronze.process": "bronze", "silver.transform": "silver", "gold.integrate": "gold"}.get(
        node["type"]
    )
    if kind is None:
        return None
    config: dict[str, Any] = {}
    config_digest = ""
    bindings: list[dict[str, Any]] = []
    input_sha256: str | None = None
    operation_id = uuid.uuid4()
    project_id, actor = claim["project_id"], claim["submitted_by"]
    attempt_run_id = f"dataris_{operation_id.hex}_attempt_1"
    with connection_factory() as connection, connection.begin():
        pipeline_node = (
            connection.execute(
                select(pipeline_run_nodes)
                .where(
                    pipeline_run_nodes.c.run_id == claim["run_id"],
                    pipeline_run_nodes.c.node_id == claim["node_id"],
                )
                .with_for_update()
            )
            .mappings()
            .one()
        )
        if pipeline_node["status"] != "running":
            raise RuntimeError("Pipeline node claim is stale")
        recipe_id = node.get("recipe_id") or node.get("configuration", {}).get("recipe_id")
        recipe_revision = node.get("recipe_revision") or node.get("configuration", {}).get(
            "recipe_revision"
        )
        if kind == "bronze":
            if len(inputs) != 1:
                raise ValueError("Bronze node requires exactly one input asset")
            purpose = "bronze_outputs"
            policy_query = select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == purpose,
            )
        elif kind == "silver":
            if len(inputs) != 1 or recipe_id is None or recipe_revision is None:
                raise ValueError("Silver node requires one input and an immutable recipe revision")
            recipe = (
                connection.execute(
                    select(recipes).where(
                        recipes.c.id == uuid.UUID(str(recipe_id)),
                        recipes.c.project_id == project_id,
                        recipes.c.revision == int(recipe_revision),
                        recipes.c.archived_at.is_(None),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if recipe is None:
                raise ValueError("Silver recipe revision is unavailable")
            config = dict(recipe["configuration"])
            asset = (
                connection.execute(
                    select(assets.c.integrity, assets.c.media_type).where(
                        assets.c.id == uuid.UUID(inputs[0]), assets.c.state == "finalized"
                    )
                )
                .mappings()
                .one_or_none()
            )
            if asset is None or asset["media_type"] != "text/csv":
                raise ValueError("Silver input must be a registered CSV asset")
            input_sha256 = asset["integrity"].get("observed_sha256")
            effective = _execution_configuration(config)
            config_digest = _fingerprint(
                {
                    "configuration": effective,
                    "input_asset_id": inputs[0],
                    "input_sha256": input_sha256,
                    "reference_asset_ids": [],
                }
            )
            purpose = "silver_outputs"
            policy_query = select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == purpose,
            )
        else:
            if recipe_id is None or recipe_revision is None:
                raise ValueError("Gold node requires an immutable recipe revision")
            recipe = (
                connection.execute(
                    select(gold_recipe_revisions).where(
                        gold_recipe_revisions.c.recipe_id == uuid.UUID(str(recipe_id)),
                        gold_recipe_revisions.c.revision == int(recipe_revision),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if recipe is None:
                raise ValueError("Gold recipe revision is unavailable")
            config = recipe["configuration"]
            expected_inputs = len(config.get("inputs", []))
            if len(inputs) != expected_inputs or expected_inputs < 2:
                raise ValueError("Gold recipe inputs are not fully bound")
            # The managed worker enforces registration, checksums, storage, and Silver acceptance.
            bindings = []
            for asset_id in inputs:
                info = connection.execute(
                    select(assets.c.integrity)
                    .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                    .where(
                        assets.c.id == uuid.UUID(asset_id),
                        assets.c.state == "finalized",
                        project_datasets.c.project_id == project_id,
                        project_datasets.c.enabled.is_(True),
                    )
                ).scalar_one_or_none()
                if info is None or not info.get("observed_sha256"):
                    raise ValueError("Gold input asset registration or checksum is unavailable")
                decision = connection.execute(
                    select(layer_acceptance_decisions.c.decision)
                    .where(layer_acceptance_decisions.c.asset_id == uuid.UUID(asset_id))
                    .order_by(layer_acceptance_decisions.c.created_at.desc())
                ).scalars()
                accepted = next(
                    (
                        item
                        for item in decision
                        if item.get("decision") == "accepted" and item.get("layer") == "Silver"
                    ),
                    None,
                )
                if accepted is None:
                    raise ValueError("Gold input acceptance requirement is not satisfied")
                locations = (
                    connection.execute(
                        select(asset_locations.c.id, asset_locations.c.storage_id).where(
                            asset_locations.c.asset_id == uuid.UUID(asset_id),
                            asset_locations.c.availability == "available",
                            asset_locations.c.integrity_status == "verified",
                        )
                    )
                    .mappings()
                    .all()
                )
                bindings.append(
                    {
                        "asset_id": asset_id,
                        "sha256": info["observed_sha256"],
                        "acceptance": accepted,
                        "locations": [
                            {"location_id": str(v["id"]), "storage_id": str(v["storage_id"])}
                            for v in locations
                        ],
                    }
                )
            config_digest, purpose = recipe["fingerprint"], "gold_outputs"
            policy_query = select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == purpose,
            )
        output_storage_id = connection.execute(policy_query).scalar_one_or_none()
        quota = connection.execute(
            select(project_storage_quotas.c.operation_limit_bytes).where(
                project_storage_quotas.c.project_id == project_id
            )
        ).scalar_one_or_none()
        if output_storage_id is None or quota is None:
            raise ValueError("Managed output storage policy or project quota is unavailable")
        reserve(connection, project_id, str(operation_id), purpose, quota)
        values = {
            "id": operation_id,
            "project_id": project_id,
            "submitted_by": actor,
            "kind": kind,
            "input_asset_id": uuid.UUID(inputs[0]),
            "output_storage_id": output_storage_id,
            "airflow_run_id": attempt_run_id,
            "status": "queued",
        }
        if kind == "silver":
            values.update(
                recipe_id=uuid.UUID(str(recipe_id)),
                recipe_revision=int(recipe_revision),
                configuration_fingerprint=config_digest,
                request_configuration={
                    "configuration": config,
                    "input_sha256": input_sha256,
                    "reference_asset_ids": [],
                },
            )
        elif kind == "gold":
            values.update(
                recipe_id=uuid.UUID(str(recipe_id)),
                recipe_revision=int(recipe_revision),
                configuration_fingerprint=config_digest,
                request_configuration={"configuration": config, "bindings": bindings},
                reference_asset_ids=inputs[1:],
            )
        connection.execute(insert(application_operations).values(**values))
        connection.execute(
            update(pipeline_run_nodes)
            .where(pipeline_run_nodes.c.id == pipeline_node["id"])
            .values(operation_id=operation_id, updated_at=func.now())
        )
    return operation_id


def execute_node(connection_factory: Any, run_id: uuid.UUID, node_id: str) -> dict[str, Any] | None:
    """Claim and synchronously execute one ready managed node through its existing worker."""
    refresh_readiness(connection_factory, run_id)
    claim = claim_node(connection_factory, run_id, node_id)
    if claim is None:
        return None
    operation_id = None
    try:
        operation_id = _create_managed_operation(connection_factory, claim)
        node_type = claim["definition"]["type"]
        if node_type == "asset.input":
            output_ids = claim["input_asset_ids"]
        elif node_type == "acquisition":
            raise ValueError(
                "Acquisition pipeline node has no established managed operation binding"
            )
        else:
            if operation_id is None:
                raise ValueError("Pipeline node has no managed operation")
            if node_type == "bronze.process":
                from dataris.bronze_worker import execute_managed_bronze

                result = execute_managed_bronze(
                    connection_factory, operation_id=operation_id, attempt=1
                )
                output_ids = result["output_asset_ids"]
            elif node_type == "silver.transform":
                from dataris.silver_worker import execute_managed_silver

                result = execute_managed_silver(
                    connection_factory, operation_id=operation_id, attempt=1
                )
                output_ids = result.get("output_asset_ids", [result.get("output_asset_id")])
            else:
                from dataris.gold_worker import execute_managed_gold

                result = execute_managed_gold(
                    connection_factory, operation_id=operation_id, attempt=1
                )
                output_ids = result.get("output_asset_ids", [result.get("asset_id")])
            with connection_factory() as connection:
                operation = connection.execute(
                    select(
                        application_operations.c.status, application_operations.c.output_asset_ids
                    ).where(application_operations.c.id == operation_id)
                ).one_or_none()
                if operation is not None and operation.status == "succeeded":
                    output_ids = operation.output_asset_ids
                    registered = (
                        connection.execute(
                            select(assets.c.id)
                            .join(
                                project_datasets,
                                project_datasets.c.dataset_id == assets.c.dataset_id,
                            )
                            .where(
                                assets.c.id.in_([uuid.UUID(str(value)) for value in output_ids]),
                                assets.c.state == "finalized",
                                project_datasets.c.project_id == claim["project_id"],
                                project_datasets.c.enabled.is_(True),
                            )
                        )
                        .scalars()
                        .all()
                    )
                else:
                    registered = []
            if operation is None or operation.status != "succeeded":
                raise RuntimeError("Managed operation did not reach successful terminal state")
            if not output_ids or any(value is None for value in output_ids):
                raise RuntimeError("Managed operation returned no valid output assets")
            if len(registered) != len(set(output_ids)):
                raise RuntimeError("Managed operation outputs are not finalized in this project")
        output_ids = [str(value) for value in output_ids]
        with connection_factory() as connection, connection.begin():
            connection.execute(
                update(pipeline_run_nodes)
                .where(
                    pipeline_run_nodes.c.run_id == run_id,
                    pipeline_run_nodes.c.node_id == node_id,
                    pipeline_run_nodes.c.status == "running",
                )
                .values(
                    status="succeeded",
                    output_asset_ids=output_ids,
                    failure={},
                    updated_at=func.now(),
                )
            )
            _update_run_status(connection, run_id, datetime.now(UTC))
        refresh_readiness(connection_factory, run_id)
        return {"status": "succeeded", "operation_id": operation_id, "output_asset_ids": output_ids}
    except Exception as error:
        with connection_factory() as connection, connection.begin():
            connection.execute(
                update(pipeline_run_nodes)
                .where(
                    pipeline_run_nodes.c.run_id == run_id,
                    pipeline_run_nodes.c.node_id == node_id,
                    pipeline_run_nodes.c.status == "running",
                )
                .values(
                    status="failed",
                    failure={"category": "pipeline_node_failed", "reason": str(error)[:500]},
                    updated_at=func.now(),
                )
            )
            _update_run_status(connection, run_id, datetime.now(UTC))
        refresh_readiness(connection_factory, run_id)
        raise


class Port(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    schema_: dict[str, Any] = Field(default_factory=dict, alias="schema")


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128)
    type: str
    configuration: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    inputs: list[Port] = Field(default_factory=list)
    outputs: list[Port] = Field(default_factory=list)
    asset_id: uuid.UUID | None = None
    recipe_id: uuid.UUID | None = None
    recipe_revision: int | None = None
    presentation: dict[str, Any] | None = None


class Edge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=128)
    source_node: str
    source_port: str
    target_node: str
    target_port: str


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: list[Node] = Field(max_length=200)
    edges: list[Edge] = Field(max_length=500)


class PipelineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    definition: Definition


class RunSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int | None = Field(default=None, ge=1)
    submission_key: str | None = Field(default=None, min_length=1, max_length=128)


class PipelineRunNodeView(BaseModel):
    node_id: str
    node_type: str
    status: str
    operation_id: uuid.UUID | None
    output_asset_ids: list[str]
    failure: dict[str, Any]
    updated_at: datetime


class PipelineRunView(BaseModel):
    id: uuid.UUID
    pipeline_id: uuid.UUID
    revision: int
    status: str
    created_at: datetime
    updated_at: datetime


CAPABILITIES = {
    "asset.input": {"executable": True, "inputs": [], "outputs": ["data"], "configuration": {}},
    "acquisition": {
        "executable": True,
        "inputs": [],
        "outputs": ["data"],
        "configuration": {"kind": ["url", "api", "crawl"]},
    },
    "bronze.process": {
        "executable": True,
        "inputs": ["data"],
        "outputs": ["data"],
        "configuration": {"format": ["csv", "json", "parquet"]},
    },
    "silver.transform": {
        "executable": True,
        "inputs": ["data"],
        "outputs": ["data"],
        "configuration": {"recipe_id": "uuid", "recipe_revision": "integer"},
    },
    "gold.integrate": {
        "executable": True,
        "inputs": ["data"],
        "outputs": ["data"],
        "configuration": {"recipe_id": "uuid", "recipe_revision": "integer"},
    },
    "quality.assess": {
        "executable": False,
        "reason": "Quality pipeline node execution is not implemented.",
    },
    "publication.deliver": {
        "executable": False,
        "reason": "Pipeline publication node execution is not implemented.",
    },
}


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fingerprint(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def validate_graph(definition: dict[str, Any]) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    nodes = definition.get("nodes", [])
    seen: set[str] = set()
    for node in nodes:
        node_id = node.get("id")
        if node_id in seen:
            errors.append(
                {
                    "node_id": node_id,
                    "field": "id",
                    "code": "duplicate",
                    "message": "Node identifier is duplicated.",
                }
            )
        seen.add(node_id)
        capability = CAPABILITIES.get(node.get("type"))
        if capability is None:
            errors.append(
                {
                    "node_id": node_id,
                    "field": "type",
                    "code": "unsupported",
                    "message": "Node type is unavailable for execution.",
                }
            )
        elif capability.get("executable"):
            if [port["name"] for port in node.get("inputs", [])] != capability["inputs"]:
                errors.append(
                    {
                        "node_id": node_id,
                        "field": "inputs",
                        "code": "invalid_contract",
                        "message": "Node inputs do not match the registered contract.",
                    }
                )
            if [port["name"] for port in node.get("outputs", [])] != capability["outputs"]:
                errors.append(
                    {
                        "node_id": node_id,
                        "field": "outputs",
                        "code": "invalid_contract",
                        "message": "Node outputs do not match the registered contract.",
                    }
                )
        for field in ("asset_id", "recipe_id"):
            if node.get(field) and str(node[field]) == "":
                errors.append(
                    {
                        "node_id": node_id,
                        "field": field,
                        "code": "invalid_reference",
                        "message": "Reference is invalid.",
                    }
                )
    adjacency = {node_id: [] for node_id in seen}
    edge_ids: set[str] = set()
    for edge in definition.get("edges", []):
        if edge["id"] in edge_ids:
            errors.append(
                {
                    "edge_id": edge["id"],
                    "field": "id",
                    "code": "duplicate",
                    "message": "Edge identifier is duplicated.",
                }
            )
        edge_ids.add(edge["id"])
        src, dst = edge["source_node"], edge["target_node"]
        if src not in seen or dst not in seen:
            errors.append(
                {
                    "edge_id": edge["id"],
                    "field": "source_node",
                    "code": "invalid_reference",
                    "message": "Edge refers to a missing node.",
                }
            )
            continue
        if src == dst:
            errors.append(
                {
                    "edge_id": edge["id"],
                    "field": "target_node",
                    "code": "self_reference",
                    "message": "Self references are not allowed.",
                }
            )
        source = next(n for n in nodes if n["id"] == src)
        target = next(n for n in nodes if n["id"] == dst)
        if edge["source_port"] not in {p["name"] for p in source.get("outputs", [])}:
            errors.append(
                {
                    "edge_id": edge["id"],
                    "field": "source_port",
                    "code": "invalid_port",
                    "message": "Source port does not exist.",
                }
            )
        if edge["target_port"] not in {p["name"] for p in target.get("inputs", [])}:
            errors.append(
                {
                    "edge_id": edge["id"],
                    "field": "target_port",
                    "code": "invalid_port",
                    "message": "Target port does not exist.",
                }
            )
        else:
            source_schema = next(
                (
                    p.get("schema", {})
                    for p in source.get("outputs", [])
                    if p["name"] == edge["source_port"]
                ),
                {},
            )
            target_schema = next(
                (
                    p.get("schema", {})
                    for p in target.get("inputs", [])
                    if p["name"] == edge["target_port"]
                ),
                {},
            )
            if source_schema and target_schema and source_schema != target_schema:
                errors.append(
                    {
                        "edge_id": edge["id"],
                        "field": "target_port",
                        "code": "schema_incompatible",
                        "message": "Connected port schemas are incompatible.",
                    }
                )
        adjacency[src].append(dst)
    connected = {
        edge["target_node"] for edge in definition.get("edges", []) if edge["target_node"] in seen
    }
    for node in nodes:
        if node.get("type") not in {"asset.input", "acquisition"} and node["id"] not in connected:
            errors.append(
                {
                    "node_id": node["id"],
                    "field": "inputs",
                    "code": "missing_input",
                    "message": "Node requires an upstream input.",
                }
            )
    indegree = dict.fromkeys(seen, 0)
    for targets in adjacency.values():
        for target in targets:
            indegree[target] += 1
    ready = sorted(item for item, degree in indegree.items() if degree == 0)
    visited = 0
    while ready:
        current = ready.pop(0)
        visited += 1
        for target in sorted(adjacency[current]):
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
                ready.sort()
    if visited != len(seen):
        errors.append(
            {"field": "edges", "code": "cycle", "message": "Pipeline graph contains a cycle."}
        )
    return errors


def plan(definition: dict[str, Any]) -> dict[str, Any]:
    errors = validate_graph(definition)
    execution_definition = {
        "nodes": [
            {key: value for key, value in node.items() if key != "presentation"}
            for node in definition["nodes"]
        ],
        "edges": definition.get("edges", []),
    }
    by_id = {node["id"]: node for node in definition["nodes"]}
    deps = {node_id: set() for node_id in by_id}
    downstream = {node_id: set() for node_id in by_id}
    for edge in definition.get("edges", []):
        if edge["source_node"] in by_id and edge["target_node"] in by_id:
            deps[edge["target_node"]].add(edge["source_node"])
            downstream[edge["source_node"]].add(edge["target_node"])
    remaining = set(by_id)
    ordered: list[str] = []
    stages: list[list[str]] = []
    while remaining:
        layer = sorted(node_id for node_id in remaining if deps[node_id].issubset(ordered))
        if not layer:
            break
        stages.append(layer)
        ordered.extend(layer)
        remaining.difference_update(layer)
    body = {
        "stages": stages,
        "dependencies": {key: sorted(value) for key, value in sorted(deps.items())},
        "definition_fingerprint": fingerprint(execution_definition),
    }
    return {
        **body,
        "parallelizable_branches": stages,
        "required_external_inputs": sorted(node_id for node_id in by_id if not deps[node_id]),
        "expected_outputs": {node_id: by_id[node_id].get("outputs", []) for node_id in ordered},
        "unresolved_requirements": [],
        "blockers": errors,
        "fingerprint": fingerprint(body),
    }


def _record(row: Any) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "workspace_id": str(row.workspace_id),
        "project_id": str(row.project_id),
        "name": row.name,
        "description": row.description,
        "status": row.status,
        "revision": row.current_revision,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _scope(
    request: Request,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    permission: str = "project:read",
) -> str:
    actor_id = uuid.UUID(str(request.state.session["user_id"]))
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor_id, workspace_id, project_id, permission)
    return str(actor_id)


def _pipeline_airflow_run_id(run_id: uuid.UUID) -> str:
    return f"dataris_pipeline_{run_id.hex}"


def _dispatch_pipeline(request: Request, run_id: uuid.UUID) -> None:
    """Submit the persisted application run under its stable Airflow identity."""
    with request.app.state.engine.connect() as connection:
        run = connection.execute(
            select(pipeline_runs.c.status).where(pipeline_runs.c.id == run_id)
        ).scalar_one_or_none()
    if run is None:
        raise ValueError("Pipeline run not found")
    if run in {"succeeded", "failed", "cancelled"}:
        return
    dispatcher = getattr(request.app.state, "pipeline_dispatch", None)
    if dispatcher is not None:
        dispatcher(_pipeline_airflow_run_id(run_id), run_id)
        return
    from .operations import _airflow_submit_pipeline

    _airflow_submit_pipeline(request, _pipeline_airflow_run_id(run_id), run_id)


def _validate_references(
    connection: Any, project_id: uuid.UUID, definition: dict[str, Any]
) -> list[dict[str, Any]]:
    errors = []
    allowed_assets = set(
        connection.execute(
            select(assets.c.id)
            .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
            .where(
                project_datasets.c.project_id == project_id, project_datasets.c.enabled.is_(True)
            )
        ).scalars()
    )
    for node in definition["nodes"]:
        asset_id = node.get("asset_id")
        recipe_id = node.get("recipe_id")
        if asset_id and uuid.UUID(str(asset_id)) not in allowed_assets:
            errors.append(
                {
                    "node_id": node["id"],
                    "field": "asset_id",
                    "code": "invalid_reference",
                    "message": "Asset is not associated with this project.",
                }
            )
        if recipe_id:
            recipe = connection.execute(
                select(recipes.c.project_id, recipes.c.revision, recipes.c.archived_at).where(
                    recipes.c.id == recipe_id
                )
            ).one_or_none()
            if (
                recipe is None
                or recipe.project_id != project_id
                or recipe.archived_at is not None
                or (node.get("recipe_revision") and recipe.revision < node["recipe_revision"])
            ):
                errors.append(
                    {
                        "node_id": node["id"],
                        "field": "recipe_id",
                        "code": "invalid_reference",
                        "message": "Recipe revision is unavailable to this project.",
                    }
                )
    return errors


@router.get("/workspaces/{workspace_id}/projects/{project_id}/pipelines/capabilities")
def capabilities(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    _scope(request, workspace_id, project_id)
    return {
        "nodes": CAPABILITIES,
        "limits": {"nodes": 200, "edges": 500},
        "planning_side_effects": False,
    }


def _persist_revision(
    connection: Any,
    pipeline_id: uuid.UUID,
    revision: int,
    definition: dict[str, Any],
    actor: str,
    now: datetime,
) -> None:
    connection.execute(
        insert(pipeline_revisions).values(
            id=uuid.uuid4(),
            pipeline_id=pipeline_id,
            revision=revision,
            definition=definition,
            fingerprint=fingerprint(definition),
            created_by=uuid.UUID(actor),
            created_at=now,
        )
    )


@router.post("/workspaces/{workspace_id}/projects/{project_id}/pipelines", status_code=201)
def create(workspace_id: uuid.UUID, project_id: uuid.UUID, body: PipelineCreate, request: Request):
    actor = _scope(request, workspace_id, project_id, "project:update")
    definition = body.definition.model_dump(mode="json")
    errors = validate_graph(definition)
    if errors:
        raise HTTPException(422, {"errors": errors})
    now, pipeline_id = datetime.now(UTC), uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        errors = _validate_references(connection, project_id, definition)
        if errors:
            raise HTTPException(422, {"errors": errors})
        connection.execute(
            insert(pipelines).values(
                id=pipeline_id,
                workspace_id=workspace_id,
                project_id=project_id,
                name=body.name,
                description=body.description,
                status="draft",
                current_revision=1,
                created_by=uuid.UUID(actor),
                updated_by=uuid.UUID(actor),
                created_at=now,
                updated_at=now,
                archived_at=None,
            )
        )
        _persist_revision(connection, pipeline_id, 1, definition, actor, now)
        row = (
            connection.execute(select(pipelines).where(pipelines.c.id == pipeline_id))
            .mappings()
            .one()
        )
    return {
        **dict(row),
        "id": str(pipeline_id),
        "workspace_id": str(workspace_id),
        "project_id": str(project_id),
        "revision": 1,
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/pipelines")
def listing(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    _scope(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(pipelines)
                .where(pipelines.c.project_id == project_id, pipelines.c.archived_at.is_(None))
                .order_by(pipelines.c.name, pipelines.c.id)
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {
                **dict(row),
                "id": str(row["id"]),
                "workspace_id": str(row["workspace_id"]),
                "project_id": str(row["project_id"]),
                "revision": row["current_revision"],
            }
            for row in rows
        ]
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/pipelines/{pipeline_id}")
def retrieve(
    workspace_id: uuid.UUID, project_id: uuid.UUID, pipeline_id: uuid.UUID, request: Request
):
    _scope(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(pipelines).where(
                    pipelines.c.id == pipeline_id,
                    pipelines.c.project_id == project_id,
                    pipelines.c.archived_at.is_(None),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Pipeline not found")
        revision = (
            connection.execute(
                select(pipeline_revisions).where(
                    pipeline_revisions.c.pipeline_id == pipeline_id,
                    pipeline_revisions.c.revision == row["current_revision"],
                )
            )
            .mappings()
            .one()
        )
    return {
        "pipeline": dict(row),
        "definition": revision["definition"],
        "fingerprint": revision["fingerprint"],
    }


@router.put(
    "/workspaces/{workspace_id}/projects/{project_id}/pipelines/{pipeline_id}/revisions",
    status_code=201,
)
def revise(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    pipeline_id: uuid.UUID,
    body: PipelineCreate,
    request: Request,
):
    actor = _scope(request, workspace_id, project_id, "project:update")
    definition = body.definition.model_dump(mode="json")
    errors = validate_graph(definition)
    if errors:
        raise HTTPException(422, {"errors": errors})
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(pipelines)
                .where(
                    pipelines.c.id == pipeline_id,
                    pipelines.c.project_id == project_id,
                    pipelines.c.archived_at.is_(None),
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Pipeline not found")
        revision = row["current_revision"] + 1
        connection.execute(
            update(pipelines)
            .where(pipelines.c.id == pipeline_id)
            .values(
                name=body.name,
                description=body.description,
                current_revision=revision,
                updated_by=uuid.UUID(actor),
                updated_at=now,
            )
        )
        _persist_revision(connection, pipeline_id, revision, definition, actor, now)
    return {
        "pipeline_id": str(pipeline_id),
        "revision": revision,
        "fingerprint": fingerprint(definition),
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/pipelines/{pipeline_id}/revisions")
def history(
    workspace_id: uuid.UUID, project_id: uuid.UUID, pipeline_id: uuid.UUID, request: Request
):
    _scope(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        if (
            connection.execute(
                select(pipelines.c.id).where(
                    pipelines.c.id == pipeline_id, pipelines.c.project_id == project_id
                )
            ).first()
            is None
        ):
            raise HTTPException(404, "Pipeline not found")
        rows = (
            connection.execute(
                select(pipeline_revisions)
                .where(pipeline_revisions.c.pipeline_id == pipeline_id)
                .order_by(pipeline_revisions.c.revision.desc())
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {
                "revision": row["revision"],
                "fingerprint": row["fingerprint"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/pipelines/{pipeline_id}/archive")
def archive(
    workspace_id: uuid.UUID, project_id: uuid.UUID, pipeline_id: uuid.UUID, request: Request
):
    actor = _scope(request, workspace_id, project_id, "project:update")
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        result = connection.execute(
            update(pipelines)
            .where(
                pipelines.c.id == pipeline_id,
                pipelines.c.project_id == project_id,
                pipelines.c.archived_at.is_(None),
            )
            .values(status="archived", archived_at=now, updated_at=now, updated_by=uuid.UUID(actor))
        )
        if result.rowcount == 0:
            raise HTTPException(404, "Pipeline not found")
    return {"id": str(pipeline_id), "status": "archived"}


@router.post("/workspaces/{workspace_id}/projects/{project_id}/pipelines/validate")
def validate(workspace_id: uuid.UUID, project_id: uuid.UUID, body: Definition, request: Request):
    _scope(request, workspace_id, project_id)
    return {
        "valid": not validate_graph(body.model_dump(mode="json")),
        "errors": validate_graph(body.model_dump(mode="json")),
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/pipelines/plan")
def make_plan(workspace_id: uuid.UUID, project_id: uuid.UUID, body: Definition, request: Request):
    _scope(request, workspace_id, project_id)
    return plan(body.model_dump(mode="json"))


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/pipelines/{pipeline_id}/runs", status_code=202
)
def submit_run(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    pipeline_id: uuid.UUID,
    body: RunSubmission,
    request: Request,
):
    actor = _scope(request, workspace_id, project_id, "project:execute")
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    now, run_id = datetime.now(UTC), uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        pipeline = (
            connection.execute(
                select(pipelines).where(
                    pipelines.c.id == pipeline_id,
                    pipelines.c.project_id == project_id,
                    pipelines.c.workspace_id == workspace_id,
                    pipelines.c.archived_at.is_(None),
                )
            )
            .mappings()
            .one_or_none()
        )
        if pipeline is None:
            raise HTTPException(404, "Pipeline not found")
        revision = body.revision or pipeline["current_revision"]
        record = (
            connection.execute(
                select(pipeline_revisions).where(
                    pipeline_revisions.c.pipeline_id == pipeline_id,
                    pipeline_revisions.c.revision == revision,
                )
            )
            .mappings()
            .one_or_none()
        )
        if record is None:
            raise HTTPException(404, "Pipeline revision not found")
        definition = record["definition"]
        errors = validate_graph(definition) + _validate_references(
            connection, project_id, definition
        )
        execution_plan = plan(definition)
        if errors:
            execution_plan["blockers"] = errors
        if body.submission_key:
            existing = (
                connection.execute(
                    select(pipeline_runs).where(
                        pipeline_runs.c.pipeline_id == pipeline_id,
                        pipeline_runs.c.submission_key == body.submission_key,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                return {
                    "id": str(existing["id"]),
                    "pipeline_id": str(pipeline_id),
                    "revision": existing["revision"],
                    "status": existing["status"],
                    "duplicate": True,
                }
        connection.execute(
            insert(pipeline_runs).values(
                id=run_id,
                pipeline_id=pipeline_id,
                revision=revision,
                plan=execution_plan,
                status="queued",
                submitted_by=uuid.UUID(actor),
                submission_key=body.submission_key,
                created_at=now,
                updated_at=now,
            )
        )
        for node in definition["nodes"]:
            unavailable = next(
                (error for error in errors if error.get("node_id") == node["id"]), None
            )
            capability = CAPABILITIES.get(node["type"], {})
            unsupported = not capability.get("executable", False)
            connection.execute(
                insert(pipeline_run_nodes).values(
                    id=uuid.uuid4(),
                    run_id=run_id,
                    node_id=node["id"],
                    node_type=node["type"],
                    status="blocked" if unavailable or unsupported else "pending",
                    operation_id=None,
                    output_asset_ids=[],
                    failure=unavailable
                    or ({"reason": capability.get("reason")} if unsupported else {}),
                    updated_at=now,
                )
            )
    try:
        _dispatch_pipeline(request, run_id)
    except Exception as error:
        raise HTTPException(
            503, "Pipeline run is queued; retry dispatch using the same run identity"
        ) from error
    return {
        "id": str(run_id),
        "pipeline_id": str(pipeline_id),
        "revision": revision,
        "status": "queued",
        "dispatch": "submitted",
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/pipeline-runs")
def list_runs(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    _scope(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(pipeline_runs)
                .join(pipelines, pipelines.c.id == pipeline_runs.c.pipeline_id)
                .where(
                    pipelines.c.project_id == project_id,
                    pipelines.c.workspace_id == workspace_id,
                )
                .order_by(pipeline_runs.c.created_at.desc())
                .limit(100)
            )
            .mappings()
            .all()
        )
    return {"items": [PipelineRunView.model_validate(dict(row)) for row in rows]}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/pipeline-runs/{run_id}")
def get_run(workspace_id: uuid.UUID, project_id: uuid.UUID, run_id: uuid.UUID, request: Request):
    _scope(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(pipeline_runs)
                .join(pipelines, pipelines.c.id == pipeline_runs.c.pipeline_id)
                .where(
                    pipeline_runs.c.id == run_id,
                    pipelines.c.project_id == project_id,
                    pipelines.c.workspace_id == workspace_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Pipeline run not found")
        nodes = (
            connection.execute(
                select(pipeline_run_nodes)
                .where(pipeline_run_nodes.c.run_id == run_id)
                .order_by(pipeline_run_nodes.c.node_id)
            )
            .mappings()
            .all()
        )
    return {
        "run": PipelineRunView.model_validate(dict(row)),
        "nodes": [PipelineRunNodeView.model_validate(dict(node)) for node in nodes],
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/pipeline-runs/{run_id}/dispatch",
    status_code=202,
)
def redispatch_run(
    workspace_id: uuid.UUID, project_id: uuid.UUID, run_id: uuid.UUID, request: Request
):
    _scope(request, workspace_id, project_id, "project:execute")
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.connect() as connection:
        row = connection.execute(
            select(pipeline_runs.c.status)
            .join(pipelines, pipelines.c.id == pipeline_runs.c.pipeline_id)
            .where(
                pipeline_runs.c.id == run_id,
                pipelines.c.project_id == project_id,
                pipelines.c.workspace_id == workspace_id,
            )
        ).one_or_none()
    if row is None:
        raise HTTPException(404, "Pipeline run not found")
    if row.status not in {"queued", "running"}:
        raise HTTPException(409, "Only nonterminal pipeline runs can be redispatched")
    try:
        _dispatch_pipeline(request, run_id)
    except Exception as error:
        raise HTTPException(
            503, "Pipeline dispatch remains uncertain; retry the same run"
        ) from error
    return {"run_id": str(run_id), "status": row.status, "dispatch": "submitted"}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/pipeline-runs/{run_id}/history")
def run_history(
    workspace_id: uuid.UUID, project_id: uuid.UUID, run_id: uuid.UUID, request: Request
):
    _scope(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        run = (
            connection.execute(
                select(pipeline_runs)
                .join(pipelines, pipelines.c.id == pipeline_runs.c.pipeline_id)
                .where(
                    pipeline_runs.c.id == run_id,
                    pipelines.c.project_id == project_id,
                    pipelines.c.workspace_id == workspace_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if run is None:
            raise HTTPException(404, "Pipeline run not found")
        nodes = (
            connection.execute(
                select(pipeline_run_nodes)
                .where(pipeline_run_nodes.c.run_id == run_id)
                .order_by(pipeline_run_nodes.c.updated_at, pipeline_run_nodes.c.node_id)
            )
            .mappings()
            .all()
        )
    return {
        "run": PipelineRunView.model_validate(dict(run)),
        "events": [
            {
                "node_id": node["node_id"],
                "status": node["status"],
                "operation_id": node["operation_id"],
                "failure": node["failure"],
                "updated_at": node["updated_at"],
            }
            for node in nodes
        ],
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/pipeline-runs/{run_id}/cancel")
def cancel_run(workspace_id: uuid.UUID, project_id: uuid.UUID, run_id: uuid.UUID, request: Request):
    actor = _scope(request, workspace_id, project_id, "project:execute")
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    from .operations import request_operation_cancellation

    with request.app.state.engine.begin() as connection:
        run = (
            connection.execute(
                select(pipeline_runs)
                .join(pipelines, pipelines.c.id == pipeline_runs.c.pipeline_id)
                .where(
                    pipeline_runs.c.id == run_id,
                    pipelines.c.project_id == project_id,
                    pipelines.c.workspace_id == workspace_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if run is None:
            raise HTTPException(404, "Pipeline run not found")
        nodes = (
            connection.execute(
                select(pipeline_run_nodes)
                .where(pipeline_run_nodes.c.run_id == run_id)
                .with_for_update()
            )
            .mappings()
            .all()
        )
        for node in nodes:
            if node["status"] in {"pending", "queued"}:
                connection.execute(
                    update(pipeline_run_nodes)
                    .where(
                        pipeline_run_nodes.c.id == node["id"],
                        pipeline_run_nodes.c.status.in_(("pending", "queued")),
                    )
                    .values(status="cancelled", updated_at=datetime.now(UTC))
                )
    for node in nodes:
        if node["status"] == "running" and node["operation_id"]:
            request_operation_cancellation(workspace_id, project_id, node["operation_id"], request)
    refresh_readiness(request.app.state.engine.connect, run_id)
    with request.app.state.engine.begin() as connection:
        status = _update_run_status(connection, run_id, datetime.now(UTC))
    return {"run_id": str(run_id), "status": status, "requested_by": actor}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/pipeline-runs/{run_id}/retry", status_code=202
)
def retry_run(workspace_id: uuid.UUID, project_id: uuid.UUID, run_id: uuid.UUID, request: Request):
    _scope(request, workspace_id, project_id, "project:execute")
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        run = (
            connection.execute(
                select(pipeline_runs)
                .join(pipelines, pipelines.c.id == pipeline_runs.c.pipeline_id)
                .where(
                    pipeline_runs.c.id == run_id,
                    pipelines.c.project_id == project_id,
                    pipelines.c.workspace_id == workspace_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if run is None:
            raise HTTPException(404, "Pipeline run not found")
        if run["status"] not in {"failed", "cancelled"}:
            raise HTTPException(409, "Only failed or cancelled runs can be retried")
        connection.execute(
            update(pipeline_run_nodes)
            .where(
                pipeline_run_nodes.c.run_id == run_id,
                pipeline_run_nodes.c.status.in_(("failed", "blocked", "cancelled")),
            )
            .values(
                status="pending",
                operation_id=None,
                output_asset_ids=[],
                failure={},
                updated_at=datetime.now(UTC),
            )
        )
        connection.execute(
            update(pipeline_runs)
            .where(pipeline_runs.c.id == run_id)
            .values(status="queued", updated_at=datetime.now(UTC))
        )
    result = refresh_readiness(request.app.state.engine.connect, run_id)
    try:
        _dispatch_pipeline(request, run_id)
    except Exception as error:
        raise HTTPException(
            503, "Pipeline retry is persisted; dispatch remains recoverable"
        ) from error
    return {
        "run_id": str(run_id),
        "status": result["status"],
        "changed": result["changed"],
        "dispatch": "submitted",
    }
