"""Authorized traversal over recorded project registry lineage."""

from __future__ import annotations

import uuid
from collections import deque
from typing import Any, Literal, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from dataris.asset_registry import assets
from dataris.registry import (
    acquisitions,
    application_operations,
    data_product_versions,
    data_products,
    datasets,
    processing_executions,
    project_datasets,
    project_sources,
    source_datasets,
    sources,
)

from .catalog import _authorized_project
from .transformations import _authenticate

router = APIRouter(prefix="/api/v1", dependencies=[Depends(_authenticate)])
UUID = uuid.UUID
NodeKind = Literal[
    "source",
    "dataset",
    "asset",
    "acquisition",
    "processing_execution",
    "data_product",
    "product_version",
]
EdgeKind = Literal[
    "source_dataset",
    "acquired_asset",
    "operation_input",
    "operation_output",
    "product_version_asset",
]


class LineageNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    kind: Literal[
        "source",
        "dataset",
        "asset",
        "acquisition",
        "processing_execution",
        "data_product",
        "product_version",
    ]
    layer: Literal["bronze", "silver", "gold"] | None = None
    attributes: dict[str, Any]


class LineageEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    source: str
    target: str
    kind: Literal[
        "source_dataset",
        "acquired_asset",
        "operation_input",
        "operation_output",
        "product_version_asset",
    ]
    evidence: dict[str, Any]


class LineageResponse(BaseModel):
    project_id: UUID
    direction: Literal["upstream", "downstream"]
    root: str
    nodes: list[LineageNode]
    edges: list[LineageEdge]
    truncated: bool
    limit: int


def _graph(connection, project_id: UUID) -> tuple[dict[str, LineageNode], list[LineageEdge]]:
    nodes: dict[str, LineageNode] = {}
    edges: list[LineageEdge] = []

    def node(kind: NodeKind, identity: Any, layer=None, **attributes: Any) -> str:
        key = f"{kind}:{identity}"
        nodes[key] = LineageNode(
            id=key, kind=cast("NodeKind", kind), layer=layer, attributes=attributes
        )
        return key

    def edge(source: str, target: str, kind: EdgeKind, **evidence: Any) -> None:
        edges.append(
            LineageEdge(
                id=f"{kind}:{source}>{target}",
                source=source,
                target=target,
                kind=cast("EdgeKind", kind),
                evidence=evidence,
            )
        )

    source_rows = (
        connection.execute(
            select(sources)
            .join(project_sources, project_sources.c.source_id == sources.c.id)
            .where(project_sources.c.project_id == project_id, project_sources.c.enabled.is_(True))
        )
        .mappings()
        .all()
    )
    dataset_rows = (
        connection.execute(
            select(datasets)
            .join(project_datasets, project_datasets.c.dataset_id == datasets.c.id)
            .where(
                project_datasets.c.project_id == project_id, project_datasets.c.enabled.is_(True)
            )
        )
        .mappings()
        .all()
    )
    source_ids, dataset_ids = {r["id"] for r in source_rows}, {r["id"] for r in dataset_rows}
    for row in sorted(source_rows, key=lambda r: str(r["id"])):
        node("source", row["id"], name=row["name"])
    for row in sorted(dataset_rows, key=lambda r: str(r["id"])):
        node("dataset", row["id"], name=row["name"])
    for row in connection.execute(
        select(source_datasets.c.source_id, source_datasets.c.dataset_id)
    ).all():
        if row[0] in source_ids and row[1] in dataset_ids:
            edge(f"source:{row[0]}", f"dataset:{row[1]}", "source_dataset", recorded=True)

    asset_rows = (
        connection.execute(
            select(assets)
            .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
            .where(
                assets.c.dataset_id.in_(dataset_ids),
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
            )
        )
        .mappings()
        .all()
        if dataset_ids
        else []
    )
    asset_ids = {r["id"] for r in asset_rows}
    for row in sorted(asset_rows, key=lambda r: str(r["id"])):
        node(
            "asset",
            row["id"],
            layer=row["metadata"].get("layer") if isinstance(row["metadata"], dict) else None,
            role=row["role"],
            state=row["state"],
            provenance_refs=row["provenance_refs"],
        )
        if row["dataset_id"] in dataset_ids:
            edge(
                f"dataset:{row['dataset_id']}",
                f"asset:{row['id']}",
                "acquired_asset",
                recorded=True,
            )

    acquisitions_rows = (
        connection.execute(select(acquisitions).where(acquisitions.c.dataset_id.in_(dataset_ids)))
        .mappings()
        .all()
        if dataset_ids
        else []
    )
    for row in acquisitions_rows:
        if row["source_id"] not in source_ids:
            continue
        ak = node(
            "acquisition", row["id"], status=row["status"], started_at=row["started_at"].isoformat()
        )
        edge(f"source:{row['source_id']}", ak, "source_dataset", recorded=True)
        if row["asset_id"] in asset_ids:
            edge(
                ak,
                f"asset:{row['asset_id']}",
                "acquired_asset",
                sha256=row["sha256"],
                byte_size=row["byte_size"],
            )

    ops = (
        connection.execute(
            select(application_operations).where(application_operations.c.project_id == project_id)
        )
        .mappings()
        .all()
    )
    accessible_asset_ids = set(asset_ids)
    for operation in ops:
        accessible_asset_ids.update(UUID(str(value)) for value in operation["output_asset_ids"])
        if operation["input_asset_id"] is not None:
            accessible_asset_ids.add(operation["input_asset_id"])
        accessible_asset_ids.update(operation["reference_asset_ids"])
    for row in ops:
        ok = f"processing_execution:{row['execution_id']}" if row["execution_id"] else None
        if ok:
            execution = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.id == row["execution_id"]
                    )
                )
                .mappings()
                .one_or_none()
            )
            if execution:
                output_ids = {UUID(str(value)) for value in row["output_asset_ids"]}
                output_ids.add(UUID(str(execution["asset_id"])))
                node(
                    "processing_execution",
                    execution["id"],
                    status=execution["status"],
                    evidence_refs=execution["evidence_refs"],
                    result=execution["result"],
                )
                for output_id in output_ids:
                    node("asset", output_id, layer=None, role="derived", state="recorded")
                    edge(
                        ok,
                        f"asset:{output_id}",
                        "operation_output",
                        operation_kind=row["kind"],
                    )
                input_ids = [row["input_asset_id"], *row["reference_asset_ids"]]
                for input_id in input_ids:
                    if input_id in accessible_asset_ids:
                        edge(f"asset:{input_id}", ok, "operation_input", operation_kind=row["kind"])

    versions = (
        connection.execute(
            select(data_product_versions, data_products.c.name)
            .join(data_products, data_products.c.id == data_product_versions.c.product_ref)
            .where(data_product_versions.c.project_id == project_id)
        )
        .mappings()
        .all()
    )
    for row in versions:
        pk = node("data_product", row["product_ref"], name=row["name"])
        vk = node("product_version", row["id"], version=row["version"], document=row["document"])
        edge(pk, vk, "product_version_asset", recorded=True)
        if row["asset_id"] in accessible_asset_ids:
            edge(
                vk,
                f"asset:{row['asset_id']}",
                "product_version_asset",
                acceptance_id=str(row["acceptance_id"]),
            )
    # Acquisition and source-dataset edges are distinct recorded relationships.
    return nodes, sorted(edges, key=lambda e: (e.source, e.target, e.kind, e.id))


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/lineage/{node_kind}/{node_id}",
    response_model=LineageResponse,
)
def traverse_lineage(
    workspace_id: UUID,
    project_id: UUID,
    node_kind: NodeKind,
    node_id: UUID,
    request: Request,
    direction: Literal["upstream", "downstream"] = "upstream",
    limit: int = Query(default=100, ge=1, le=1000),
) -> LineageResponse:
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        nodes, edges = _graph(connection, project_id)
    root = f"{node_kind}:{node_id}"
    if root not in nodes:
        raise HTTPException(404, "Resource not found")
    adjacency: dict[str, list[str]] = {}
    for item in edges:
        adjacency.setdefault(item.target if direction == "upstream" else item.source, []).append(
            item.source if direction == "upstream" else item.target
        )
    seen = {root}
    queue = deque([root])
    truncated = False
    while queue:
        current = queue.popleft()
        for neighbor in sorted(adjacency.get(current, [])):
            if neighbor in seen:
                continue
            if len(seen) >= limit:
                truncated = True
                queue.clear()
                break
            seen.add(neighbor)
            queue.append(neighbor)
    result_edges = [edge for edge in edges if edge.source in seen and edge.target in seen]
    return LineageResponse(
        project_id=project_id,
        direction=direction,
        root=root,
        nodes=[nodes[k] for k in sorted(seen)],
        edges=result_edges,
        truncated=truncated,
        limit=limit,
    )
