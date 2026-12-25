"""Authenticated project-scoped application operations backed by Airflow."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import cast
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text, update

from dataris.execution_owner import ExecutionState, ProcessOwner, classify_execution
from dataris.registry import (
    application_operation_checkpoints,
    application_operations,
    asset_locations,
    assets,
    processing_executions,
    project_datasets,
    project_sources,
    project_storage_locations,
    project_storage_policies,
    project_storage_quotas,
    project_storage_reservations,
    projects,
    sources,
    storage_roots,
)

from .authorization import allowed, scoped_permissions
from .catalog import _authorized_project
from .identity import workspace_projects
from .quotas import reserve
from .transformations import _execution_configuration, _fingerprint, recipes

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger(__name__)


class BronzeSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID


class SilverSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID
    recipe_id: UUID
    recipe_revision: int


class GoldSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipe_id: UUID
    recipe_revision: int
    inputs: list[UUID]
    output_storage_id: UUID


class UrlSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    source_id: UUID
    url: str


class ApiSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    source_id: UUID
    endpoint: str
    params: dict[str, str | int | float | bool] = {}
    record_path: str | None = None
    pagination: dict = {"type": "none"}
    credential_reference: str | None = None
    credential_kind: str = "bearer"
    credential_header: str = "X-API-Key"
    max_pages: int = 100
    retries: int = 2
    max_bytes: int = 10_000_000
    timeout_seconds: int = 30
    provenance: dict = {}


class CrawlSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    seed_urls: list[str]
    allowed_domains: list[str]
    max_depth: int = 2
    max_requests: int = 20
    obey_robots_txt: bool = True


class CandidateSelection(BaseModel):
    candidate_ids: list[UUID]


class CandidateAcquisition(BaseModel):
    candidate_id: UUID
    dataset_id: UUID


class OperationItem(BaseModel):
    """Stable operation view; progress is null until verified checkpoint data exists."""

    operation_id: UUID
    project_id: UUID
    type: str
    status: str
    cancellation_requested: bool
    cancellation_requested_at: str | None
    status_label: str
    status_label_key: str
    attempt: int
    created_at: str
    updated_at: str
    dispatch_handed_off_at: str | None
    execution_started_at: str | None
    execution_completed_at: str | None
    airflow_run_id: str
    execution_id: UUID | None
    result: dict | None
    output_asset_ids: list[UUID]
    failure: dict
    current_checkpoint: dict | None
    attempt_history: list[dict]
    progress: dict | None
    progress_known: bool
    checkpoint_available: bool
    checkpoint_eligible: bool
    recovery_eligible: bool
    available_actions: list[str]
    quota_reservation_state: str | None
    resume_eligible: bool
    restart_reason: str | None


class OperationList(BaseModel):
    items: list[OperationItem]
    limit: int
    offset: int
    has_more: bool


class OperationSubmissionResponse(BaseModel):
    operation_id: UUID
    status: str
    attempt: int
    airflow_run_id: str


def authenticate_request(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(authenticate_request))


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/silver",
    status_code=202,
    response_model=OperationSubmissionResponse,
)
def submit_silver(workspace_id: UUID, project_id: UUID, body: SilverSubmission, request: Request):
    """Persist an immutable recipe-bound Silver operation and dispatch its dedicated DAG."""
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        recipe = (
            connection.execute(
                select(recipes).where(
                    recipes.c.id == body.recipe_id,
                    recipes.c.project_id == project_id,
                    recipes.c.workspace_id == workspace_id,
                    recipes.c.revision == body.recipe_revision,
                    recipes.c.archived_at.is_(None),
                )
            )
            .mappings()
            .one_or_none()
        )
        if recipe is None:
            raise HTTPException(404, "Recipe revision not found")
        asset = _input(connection, project_id, body.asset_id)
        if asset["media_type"] != "text/csv":
            raise HTTPException(422, "Silver submission requires a registered CSV asset")
        config = dict(recipe["configuration"])
        effective = _execution_configuration(config)
        references = [
            UUID(item["asset_id"]) for item in config.get("alignment", {}).get("references", [])
        ]
        reference_rows = []
        for reference_id in references:
            reference = connection.execute(
                select(assets.c.id, assets.c.dataset_id, assets.c.media_type)
                .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                .where(
                    assets.c.id == reference_id,
                    assets.c.state == "finalized",
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.enabled.is_(True),
                )
            ).one_or_none()
            if reference is None or reference.media_type != "application/vnd.apache.parquet":
                raise HTTPException(404, "Registered project reference not found")
            if (
                connection.execute(
                    select(asset_locations.c.id)
                    .join(
                        project_storage_locations,
                        project_storage_locations.c.storage_id == asset_locations.c.storage_id,
                    )
                    .where(
                        asset_locations.c.asset_id == reference_id,
                        project_storage_locations.c.project_id == project_id,
                        asset_locations.c.availability == "available",
                        asset_locations.c.integrity_status == "verified",
                    )
                    .limit(1)
                ).scalar_one_or_none()
                is None
            ):
                raise HTTPException(422, "Reference requires a verified project location")
            reference_rows.append(str(reference_id))
        policy = connection.execute(
            select(project_storage_policies.c.storage_id)
            .join(storage_roots, storage_roots.c.id == project_storage_policies.c.storage_id)
            .join(
                project_storage_locations,
                (project_storage_locations.c.project_id == project_id)
                & (project_storage_locations.c.storage_id == project_storage_policies.c.storage_id),
            )
            .where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == "silver_outputs",
                storage_roots.c.role == "derived_outputs",
                storage_roots.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if policy is None:
            raise HTTPException(409, "Project Silver output storage policy is not configured")
        quota = (
            connection.execute(
                select(project_storage_quotas).where(
                    project_storage_quotas.c.project_id == project_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if quota is None:
            raise HTTPException(409, "Project quota is not configured")
        operation_id = uuid4()
        attempt = 1
        run_id = _attempt_dag_run_id(operation_id, attempt)
        binding = {
            "input_asset_id": str(body.asset_id),
            "input_sha256": asset["integrity"].get("observed_sha256"),
            "reference_asset_ids": reference_rows,
        }
        fingerprint = _fingerprint({"configuration": effective, **binding})
        config["input_asset_id"] = str(body.asset_id)
        config["input_sha256"] = asset["integrity"].get("observed_sha256")
        config["reference_asset_ids"] = reference_rows
        reserve(
            connection,
            project_id,
            str(operation_id),
            "silver_outputs",
            quota["operation_limit_bytes"],
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=actor,
                kind="silver",
                input_asset_id=body.asset_id,
                output_storage_id=policy,
                recipe_id=recipe["id"],
                recipe_revision=recipe["revision"],
                request_configuration=config,
                configuration_fingerprint=fingerprint,
                reference_asset_ids=reference_rows,
                airflow_run_id=run_id,
                status="queued",
            )
        )
    try:
        with request.app.state.engine.begin() as connection:
            changed = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "queued",
                    application_operations.c.cancellation_requested_at.is_(None),
                )
                .values(dispatch_handed_off_at=datetime.now(UTC))
            )
            if changed.rowcount != 1:
                raise HTTPException(409, "Operation dispatch state changed")
        _airflow_submit(request, run_id, operation_id, attempt, kind="silver")
    except Exception as error:
        raise HTTPException(
            503, "Silver operation is queued; inspect or retry the same dispatch identity"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": run_id,
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/gold",
    status_code=202,
    response_model=OperationSubmissionResponse,
)
def submit_gold(workspace_id: UUID, project_id: UUID, body: GoldSubmission, request: Request):
    """Persist a recipe revision and verified accepted Silver input bindings."""
    from dataris.registry import gold_recipe_revisions, layer_acceptance_decisions

    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    if len(body.inputs) < 2 or len(set(body.inputs)) != len(body.inputs):
        raise HTTPException(422, "Gold inputs must be distinct and contain at least two assets")
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        revision = (
            connection.execute(
                select(gold_recipe_revisions).where(
                    gold_recipe_revisions.c.recipe_id == body.recipe_id,
                    gold_recipe_revisions.c.revision == body.recipe_revision,
                )
            )
            .mappings()
            .one_or_none()
        )
        recipe = connection.execute(
            select(recipes.c.id).where(
                recipes.c.id == body.recipe_id,
                recipes.c.project_id == project_id,
                recipes.c.workspace_id == workspace_id,
            )
        ).scalar_one_or_none()
        if revision is None or recipe is None:
            raise HTTPException(404, "Gold recipe revision not found")
        configuration = dict(revision["configuration"])
        configured = [UUID(item["asset_id"]) for item in configuration.get("inputs", [])]
        if configured != body.inputs:
            raise HTTPException(422, "Input bindings must match the immutable recipe order")
        bindings = []
        for asset_id in body.inputs:
            row = (
                connection.execute(
                    select(assets)
                    .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                    .where(
                        assets.c.id == asset_id,
                        assets.c.state == "finalized",
                        assets.c.role == "derived",
                        assets.c.media_type == "application/vnd.apache.parquet",
                        project_datasets.c.project_id == project_id,
                        project_datasets.c.enabled.is_(True),
                    )
                )
                .mappings()
                .one_or_none()
            )
            locations = (
                connection.execute(
                    select(asset_locations.c.id, asset_locations.c.storage_id)
                    .join(
                        project_storage_locations,
                        project_storage_locations.c.storage_id == asset_locations.c.storage_id,
                    )
                    .where(
                        asset_locations.c.asset_id == asset_id,
                        project_storage_locations.c.project_id == project_id,
                        asset_locations.c.availability == "available",
                        asset_locations.c.integrity_status == "verified",
                    )
                )
                .scalars()
                .all()
            )
            decisions = connection.execute(
                select(layer_acceptance_decisions.c.decision)
                .where(layer_acceptance_decisions.c.asset_id == asset_id)
                .order_by(layer_acceptance_decisions.c.created_at.desc())
            ).scalars()
            accepted = next(
                (
                    d
                    for d in decisions
                    if d.get("layer") == "Silver"
                    and (
                        d.get("scope") == "intrinsic"
                        or (
                            d.get("scope") == "project_fitness"
                            and d.get("project_ref") == str(project_id)
                        )
                    )
                ),
                None,
            )
            if (
                row is None
                or not locations
                or accepted is None
                or accepted.get("decision") != "accepted"
            ):
                raise HTTPException(
                    422, "Gold input must be an accepted Silver asset with verified project storage"
                )
            digest = row["integrity"].get("observed_sha256")
            if not digest:
                raise HTTPException(422, "Gold input has no verified checksum")
            bindings.append(
                {
                    "asset_id": str(asset_id),
                    "sha256": digest,
                    "acceptance": accepted,
                    "locations": [
                        {"location_id": str(item.id), "storage_id": str(item.storage_id)}
                        for item in locations
                    ],
                }
            )
        config_digest = revision["fingerprint"]
        authorized_storage = connection.execute(
            select(project_storage_policies.c.storage_id)
            .join(storage_roots, storage_roots.c.id == project_storage_policies.c.storage_id)
            .where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == "gold_outputs",
                storage_roots.c.role == "derived_outputs",
                storage_roots.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if authorized_storage is None:
            raise HTTPException(409, "Project Gold output storage policy is not configured")
        selected = connection.execute(
            select(storage_roots.c.id)
            .join(
                project_storage_locations,
                project_storage_locations.c.storage_id == storage_roots.c.id,
            )
            .where(
                storage_roots.c.id == body.output_storage_id,
                storage_roots.c.role == "derived_outputs",
                storage_roots.c.enabled.is_(True),
                storage_roots.c.configuration["access"]["write"].astext == "allowed",
                project_storage_locations.c.project_id == project_id,
            )
            .join(
                project_storage_policies,
                project_storage_policies.c.storage_id == storage_roots.c.id,
            )
            .where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == "gold_outputs",
                project_storage_policies.c.storage_id == body.output_storage_id,
            )
        ).scalar_one_or_none()
        if selected is None:
            raise HTTPException(422, "Output storage is not authorized by the project Gold policy")
        quota = (
            connection.execute(
                select(project_storage_quotas).where(
                    project_storage_quotas.c.project_id == project_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if quota is None:
            raise HTTPException(409, "Project quota is not configured")
        operation_id = uuid4()
        attempt = 1
        run_id = _attempt_dag_run_id(operation_id, attempt)
        from .quotas import reserve

        reserve(
            connection,
            project_id,
            str(operation_id),
            "gold_outputs",
            quota["operation_limit_bytes"],
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=actor,
                kind="gold",
                input_asset_id=body.inputs[0],
                output_storage_id=body.output_storage_id,
                recipe_id=body.recipe_id,
                recipe_revision=body.recipe_revision,
                request_configuration={"configuration": configuration, "bindings": bindings},
                configuration_fingerprint=config_digest,
                reference_asset_ids=[str(v) for v in body.inputs[1:]],
                airflow_run_id=run_id,
                status="queued",
            )
        )
    try:
        _airflow_submit(request, run_id, operation_id, attempt, kind="gold")
    except Exception as error:
        raise HTTPException(
            503, "Gold operation is queued; inspect or retry the same dispatch identity"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": run_id,
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/operations/crawls", status_code=503)
def submit_crawl(workspace_id: UUID, project_id: UUID, body: CrawlSubmission, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        visible_source = connection.execute(
            select(project_sources.c.source_id)
            .join(sources, sources.c.id == project_sources.c.source_id)
            .where(
                project_sources.c.project_id == project_id,
                project_sources.c.source_id == body.source_id,
                project_sources.c.enabled.is_(True),
                sources.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if visible_source is None:
            raise HTTPException(404, "Source not found")
    raise HTTPException(
        503,
        detail={
            "code": "crawl_security_gate_closed",
            "message": "Crawl dispatch is disabled until security acceptance passes.",
        },
    )


def submit_crawl_for_test(
    workspace_id: UUID, project_id: UUID, body: CrawlSubmission, request: Request
):
    """Test-only controlled dispatch entry point; never registered as an HTTP route."""
    enabled = __import__(
        "dataris.network_security", fromlist=["verifier_fixture_http_enabled"]
    ).verifier_fixture_http_enabled()
    if not getattr(request.app.state, "test_crawl_execution", False) and not enabled:
        raise HTTPException(503, "Controlled crawl execution is available only in isolated tests")
    from dataris.registry import web_crawl_configurations, web_crawl_runs

    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    operation_id, configuration_id, run_id = uuid4(), uuid4(), uuid4()
    airflow_run_id = _attempt_dag_run_id(operation_id, 1)
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        visible_source = connection.execute(
            select(project_sources.c.source_id).where(
                project_sources.c.project_id == project_id,
                project_sources.c.source_id == body.source_id,
                project_sources.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if visible_source is None:
            raise HTTPException(404, "Source not found")
        connection.execute(
            web_crawl_configurations.insert().values(
                id=configuration_id,
                project_id=project_id,
                source_id=body.source_id,
                name=f"crawl-{configuration_id.hex[:12]}",
                configuration=body.model_dump(mode="json"),
                created_by=actor,
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=actor,
                kind="crawl",
                request_configuration=body.model_dump(mode="json"),
                source_id=body.source_id,
                input_asset_id=None,
                output_storage_id=None,
                airflow_run_id=airflow_run_id,
                status="queued",
            )
        )
        connection.execute(
            web_crawl_runs.insert().values(
                id=run_id,
                configuration_id=configuration_id,
                operation_id=operation_id,
                status="queued",
            )
        )
    dispatcher = getattr(request.app.state, "test_crawl_dispatch", None)
    if dispatcher is None and enabled:

        def verifier_dispatcher(**values):
            del values
            _airflow_submit(request, airflow_run_id, operation_id, 1, kind="crawl")

        dispatcher = verifier_dispatcher
    if dispatcher is None:
        raise HTTPException(503, "Isolated crawl dispatcher is not configured")
    dispatcher(operation_id=operation_id, run_id=run_id, configuration=body.model_dump())
    return {"operation_id": str(operation_id), "run_id": str(run_id), "status": "queued"}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/crawls/candidates")
def list_crawl_candidates(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    search: str | None = None,
    status: str | None = None,
    resource_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    from dataris.registry import web_crawl_candidates, web_crawl_runs

    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        query = (
            select(
                web_crawl_candidates,
                web_crawl_runs.c.status.label("run_status"),
                web_crawl_runs.c.operation_id,
            )
            .join(web_crawl_runs, web_crawl_runs.c.id == web_crawl_candidates.c.run_id)
            .join(
                application_operations, application_operations.c.id == web_crawl_runs.c.operation_id
            )
            .where(application_operations.c.project_id == project_id)
        )
        if search:
            query = query.where(web_crawl_candidates.c.url.ilike(f"%{search[:200]}%"))
        if status:
            query = query.where(web_crawl_runs.c.status == status)
        if resource_type:
            query = query.where(web_crawl_candidates.c.resource_type == resource_type)
        rows = (
            connection.execute(
                query.order_by(web_crawl_candidates.c.created_at.desc(), web_crawl_candidates.c.id)
                .limit(limit + 1)
                .offset(offset)
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {
                **dict(row),
                "id": str(row["id"]),
                "run_id": str(row["run_id"]),
                "operation_id": str(row["operation_id"]),
                "selected": row["selected_at"] is not None,
            }
            for row in rows[:limit]
        ],
        "limit": limit,
        "offset": offset,
        "has_more": len(rows) > limit,
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/crawls/candidates/{candidate_id}")
def get_crawl_candidate(workspace_id: UUID, project_id: UUID, candidate_id: UUID, request: Request):
    from dataris.registry import web_crawl_candidates, web_crawl_runs

    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = (
            connection.execute(
                select(web_crawl_candidates, web_crawl_runs.c.operation_id)
                .join(web_crawl_runs, web_crawl_runs.c.id == web_crawl_candidates.c.run_id)
                .join(
                    application_operations,
                    application_operations.c.id == web_crawl_runs.c.operation_id,
                )
                .where(
                    application_operations.c.project_id == project_id,
                    web_crawl_candidates.c.id == candidate_id,
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        raise HTTPException(404, "Candidate not found")
    return {
        **dict(row),
        "id": str(row["id"]),
        "run_id": str(row["run_id"]),
        "operation_id": str(row["operation_id"]),
        "selected": row["selected_at"] is not None,
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/crawls/candidates/select")
def select_crawl_candidates(
    workspace_id: UUID, project_id: UUID, body: CandidateSelection, request: Request
):
    from dataris.registry import web_crawl_candidates, web_crawl_runs

    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        result = connection.execute(
            update(web_crawl_candidates)
            .where(
                web_crawl_candidates.c.id.in_(body.candidate_ids),
                web_crawl_candidates.c.run_id.in_(
                    select(web_crawl_runs.c.id)
                    .join(
                        application_operations,
                        application_operations.c.id == web_crawl_runs.c.operation_id,
                    )
                    .where(application_operations.c.project_id == project_id)
                ),
            )
            .values(selected_at=func.now())
        )
        if result.rowcount != len(set(body.candidate_ids)):
            raise HTTPException(404, "One or more candidates not found")
    return {"selected": len(set(body.candidate_ids))}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/crawls/candidates/acquire-url",
    status_code=202,
)
def acquire_crawl_candidate_url(
    workspace_id: UUID, project_id: UUID, body: CandidateAcquisition, request: Request
):
    from dataris.registry import web_crawl_candidates, web_crawl_runs

    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        row = connection.execute(
            select(web_crawl_candidates.c.url, application_operations.c.source_id)
            .join(web_crawl_runs, web_crawl_runs.c.id == web_crawl_candidates.c.run_id)
            .join(
                application_operations, application_operations.c.id == web_crawl_runs.c.operation_id
            )
            .where(
                application_operations.c.project_id == project_id,
                web_crawl_candidates.c.id == body.candidate_id,
                web_crawl_candidates.c.selected_at.is_not(None),
            )
        ).one_or_none()
    if row is None or row.source_id is None:
        raise HTTPException(404, "Selected candidate not found")
    return submit_url(
        workspace_id,
        project_id,
        UrlSubmission(dataset_id=body.dataset_id, source_id=row.source_id, url=row.url),
        request,
    )


def _attempt_dag_run_id(operation_id: UUID, attempt: int) -> str:
    if attempt < 1:
        raise ValueError("Airflow attempt must be positive")
    return f"dataris_{operation_id.hex}_attempt_{attempt}"


def _operation_dag_id(kind: str) -> str:
    dag_ids = {
        "bronze": "dataris_application_bronze",
        "silver": "dataris_application_silver",
        "gold": "dataris_application_gold",
        "package": "dataris_application_package",
        "url": "dataris_application_url",
        "api": "dataris_application_api",
        "crawl": "dataris_application_crawl",
    }
    try:
        return dag_ids[kind]
    except KeyError as error:
        raise ValueError(f"Unsupported application operation kind: {kind}") from error


def _airflow_submit_pipeline(request: Request, dag_run_id: str, run_id: UUID) -> None:
    """Submit a durable pipeline run to the fixed application pipeline DAG."""
    if dag_run_id != f"dataris_pipeline_{run_id.hex}":
        raise ValueError("Airflow pipeline identity does not match the application run")
    _airflow_submit_payload(
        request,
        dag_id="dataris_application_pipeline",
        dag_run_id=dag_run_id,
        conf={"pipeline_run_id": str(run_id)},
    )


def _acquisition_configuration_fingerprint(
    kind: str, endpoint: str, source_id: UUID, dataset_id: UUID, configuration: dict
) -> str:
    canonical = json.dumps(
        {
            "kind": kind,
            "endpoint": endpoint,
            "source_id": str(source_id),
            "dataset_id": str(dataset_id),
            "configuration": configuration,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def submit_acquisition_service(
    engine,
    actor: UUID,
    project_id: UUID,
    kind: str,
    configuration: dict,
    dispatch,
    *,
    operation_id: UUID | None = None,
) -> dict:
    """Validate, persist and hand off an authorized URL/API acquisition."""
    from dataris.network_security import (
        validate_public_url,
        verifier_fixture_http_enabled,
        verifier_fixture_url_validator,
    )

    operation_id = operation_id or uuid4()
    if kind not in {"url", "api"}:
        raise HTTPException(503, "Scheduled crawl execution is disabled")
    if kind == "url":
        body = UrlSubmission.model_validate(configuration)
        endpoint = body.url
        config = {
            "url": endpoint,
            "dataset_id": str(body.dataset_id),
            "source_id": str(body.source_id),
        }
    else:
        body = ApiSubmission.model_validate(configuration)
        endpoint = body.endpoint
        if body.credential_kind not in {"bearer", "api_key"}:
            raise HTTPException(422, "Credential type is invalid")
        if body.credential_reference is not None and not body.credential_reference.startswith(
            "env://"
        ):
            raise HTTPException(422, "Credentials must use an environment reference")
        if not (
            1 <= body.max_pages <= 1000
            and 0 <= body.retries <= 5
            and 1 <= body.max_bytes <= 100_000_000
            and 1 <= body.timeout_seconds <= 120
        ):
            raise HTTPException(422, "API request limits are outside supported bounds")
        config = {
            key: value
            for key, value in body.model_dump().items()
            if key not in {"dataset_id", "source_id"}
        }
        config.update(dataset_id=str(body.dataset_id), source_id=str(body.source_id))
    configuration_hash = _acquisition_configuration_fingerprint(
        kind, endpoint, body.source_id, body.dataset_id, config
    )
    try:
        validator = (
            verifier_fixture_url_validator
            if verifier_fixture_http_enabled()
            else validate_public_url
        )
        validator(endpoint)
    except ValueError as error:
        raise HTTPException(
            422, "Endpoint must resolve exclusively to public HTTP(S) addresses"
        ) from error
    run_id = _attempt_dag_run_id(operation_id, 1)
    with engine.begin() as connection:
        existing = (
            connection.execute(
                select(application_operations)
                .where(application_operations.c.id == operation_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if existing is not None:
            if (
                existing["project_id"] != project_id
                or existing["submitted_by"] != actor
                or existing["kind"] != kind
                or existing["airflow_run_id"] != run_id
                or existing["requested_url"] != endpoint
                or existing["source_id"] != body.source_id
                or existing["dataset_id"] != body.dataset_id
                or existing["request_fingerprint"] != configuration_hash
            ):
                raise HTTPException(
                    409, "Operation identity is already bound to another submission"
                )
            already_created = True
        else:
            already_created = False
        project = connection.execute(
            select(workspace_projects.c.workspace_id)
            .join(projects, projects.c.id == workspace_projects.c.project_id)
            .where(projects.c.id == project_id, workspace_projects.c.status == "active")
        ).scalar_one_or_none()
        if project is None:
            raise HTTPException(404, "Project not found")
        _edit(connection, actor, project, project_id)
        if (
            connection.execute(
                select(project_datasets.c.dataset_id).where(
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.dataset_id == body.dataset_id,
                    project_datasets.c.enabled.is_(True),
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Dataset not found")
        source = (
            connection.execute(
                select(sources.c.id, sources.c.configuration)
                .join(project_sources, project_sources.c.source_id == sources.c.id)
                .where(
                    project_sources.c.project_id == project_id,
                    project_sources.c.source_id == body.source_id,
                    project_sources.c.enabled.is_(True),
                )
            )
            .mappings()
            .one_or_none()
        )
        if source is None:
            raise HTTPException(404, "Source not found")
        locations = (
            source["configuration"].get("access_locations", [])
            if isinstance(source["configuration"], dict)
            else []
        )
        if kind == "url" and not any(
            (item.get("url") == endpoint if isinstance(item, dict) else item == endpoint)
            for item in locations
            if isinstance(item, (dict, str))
        ):
            raise HTTPException(422, "URL must match a declared source access location")
        asset_query = (
            select(assets.c.id)
            .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
            .where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.dataset_id == body.dataset_id,
                assets.c.state == "finalized",
                assets.c.role == "original",
            )
            .limit(1)
        )
        if kind == "url":
            asset_query = (
                asset_query.join(asset_locations, asset_locations.c.asset_id == assets.c.id)
                .join(
                    project_storage_locations,
                    (project_storage_locations.c.project_id == project_id)
                    & (project_storage_locations.c.storage_id == asset_locations.c.storage_id),
                )
                .where(
                    project_datasets.c.enabled.is_(True),
                    asset_locations.c.availability == "available",
                    asset_locations.c.integrity_status == "verified",
                )
            )
        input_asset_id = connection.execute(asset_query).scalar_one_or_none()
        if input_asset_id is None:
            raise HTTPException(409, "Dataset needs a verified original asset before acquisition")
        connection.execute(text("LOCK TABLE application_operations IN SHARE ROW EXCLUSIVE MODE"))
        active_query = (
            select(func.count())
            .select_from(application_operations)
            .where(
                application_operations.c.project_id == project_id,
                application_operations.c.status.in_(("queued", "running")),
            )
        )
        if already_created:
            active_query = active_query.where(application_operations.c.id != operation_id)
        if connection.execute(active_query).scalar_one() >= 4:
            raise HTTPException(429, "Operation capacity is full")
        storage_id = connection.execute(
            select(project_storage_policies.c.storage_id)
            .join(storage_roots, storage_roots.c.id == project_storage_policies.c.storage_id)
            .join(
                project_storage_locations,
                (project_storage_locations.c.project_id == project_storage_policies.c.project_id)
                & (project_storage_locations.c.storage_id == project_storage_policies.c.storage_id),
            )
            .where(
                project_storage_policies.c.project_id == project_id,
                project_storage_policies.c.purpose == "bronze_outputs",
                storage_roots.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        quota = connection.execute(
            select(project_storage_quotas.c.operation_limit_bytes).where(
                project_storage_quotas.c.project_id == project_id
            )
        ).scalar_one_or_none()
        if storage_id is None or quota is None:
            raise HTTPException(409, "Project acquisition storage or quota is not configured")
        if not already_created:
            reserve(connection, project_id, str(operation_id), "bronze_outputs", quota)
            connection.execute(
                application_operations.insert().values(
                    id=operation_id,
                    project_id=project_id,
                    submitted_by=actor,
                    kind=kind,
                    requested_url=endpoint,
                    source_id=body.source_id,
                    dataset_id=body.dataset_id,
                    input_asset_id=input_asset_id,
                    output_storage_id=storage_id,
                    request_configuration=config if kind == "api" else None,
                    request_fingerprint=configuration_hash,
                    airflow_run_id=run_id,
                    status="queued",
                )
            )
    with engine.begin() as connection:
        handed_off = connection.execute(
            update(application_operations)
            .where(
                application_operations.c.id == operation_id,
                application_operations.c.status == "queued",
                application_operations.c.cancellation_requested_at.is_(None),
            )
            .values(dispatch_handed_off_at=datetime.now(UTC))
        )
        if handed_off.rowcount != 1:
            raise HTTPException(409, "Operation dispatch state changed; retry dispatch")
    try:
        dispatch(run_id, operation_id, 1, kind)
    except Exception as error:
        raise HTTPException(
            503, "Operation is queued; retry dispatch from its operation record"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": run_id,
    }


def _edit(connection, actor: UUID, workspace_id: UUID, project_id: UUID) -> None:
    _authorized_project(connection, actor, workspace_id, project_id)
    if "project:execute" not in scoped_permissions(
        connection, actor, "project", str(project_id)
    ) and not allowed(connection, actor, "project:execute"):
        raise HTTPException(404, "Resource not found")


def _input(connection, project_id: UUID, asset_id: UUID):
    row = (
        connection.execute(
            select(assets, project_datasets.c.enabled)
            .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
            .where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
                assets.c.id == asset_id,
                assets.c.state == "finalized",
                assets.c.role == "original",
            )
        )
        .mappings()
        .one_or_none()
    )
    location = connection.execute(
        select(asset_locations.c.id)
        .join(
            project_storage_locations,
            (project_storage_locations.c.storage_id == asset_locations.c.storage_id)
            & (project_storage_locations.c.project_id == project_id),
        )
        .where(
            asset_locations.c.asset_id == asset_id,
            asset_locations.c.availability == "available",
            asset_locations.c.integrity_status == "verified",
        )
        .limit(1)
    ).scalar_one_or_none()
    if row is None or location is None:
        raise HTTPException(
            422, "Input must be a finalized, project registered asset with a verified location"
        )
    return row


def _reference_assets(connection, project_id: UUID, asset_ids: list[UUID]) -> None:
    for asset_id in asset_ids:
        row = connection.execute(
            select(assets.c.id, assets.c.media_type)
            .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
            .where(
                assets.c.id == asset_id,
                assets.c.state == "finalized",
                project_datasets.c.project_id == project_id,
                project_datasets.c.enabled.is_(True),
            )
        ).one_or_none()
        location = connection.execute(
            select(asset_locations.c.id)
            .join(
                project_storage_locations,
                project_storage_locations.c.storage_id == asset_locations.c.storage_id,
            )
            .where(
                asset_locations.c.asset_id == asset_id,
                project_storage_locations.c.project_id == project_id,
                asset_locations.c.availability == "available",
                asset_locations.c.integrity_status == "verified",
            )
            .limit(1)
        ).scalar_one_or_none()
        if row is None or row.media_type != "application/vnd.apache.parquet" or location is None:
            raise HTTPException(
                422, "Operation reference is not an authorized registered Parquet asset"
            )


def _authorized_worker(connection, operation):
    if operation["kind"] == "package":
        from dataris.registry import data_product_versions

        config = operation["request_configuration"] or {}
        version = (
            connection.execute(
                select(data_product_versions).where(
                    data_product_versions.c.id == operation["product_version_id"],
                    data_product_versions.c.project_id == operation["project_id"],
                )
            )
            .mappings()
            .one_or_none()
        )
        storage_id = connection.execute(
            select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == operation["project_id"],
                project_storage_policies.c.purpose == "packages",
                project_storage_policies.c.storage_id == operation["output_storage_id"],
            )
        ).scalar_one_or_none()
        if (
            version is None
            or version["version"] != config.get("version")
            or str(version["asset_id"]) != config.get("asset_id")
            or str(version["acceptance_id"]) != config.get("acceptance_id")
            or storage_id is None
        ):
            raise ValueError("Package version or storage binding changed")
        _input(connection, operation["project_id"], version["asset_id"])
        return
    if operation["kind"] == "publication":
        from dataris.registry import delivery_destinations, packages

        config = operation["request_configuration"] or {}
        package = (
            connection.execute(
                select(packages).where(
                    packages.c.id
                    == UUID(config.get("package_id", "00000000-0000-0000-0000-000000000000")),
                    packages.c.project_id == operation["project_id"],
                )
            )
            .mappings()
            .one_or_none()
        )
        destination = (
            connection.execute(
                select(delivery_destinations).where(
                    delivery_destinations.c.id == operation["delivery_destination_id"],
                    delivery_destinations.c.project_id == operation["project_id"],
                    delivery_destinations.c.destination_type == "local_archive",
                )
            )
            .mappings()
            .one_or_none()
        )
        if package is None or destination is None or package["subject"] != config.get("subject"):
            raise ValueError("Publication package or destination binding changed")
        return
    if operation["kind"] == "gold":
        from dataris.registry import gold_recipe_revisions

        bound = operation["request_configuration"] or {}
        revision = (
            connection.execute(
                select(gold_recipe_revisions).where(
                    gold_recipe_revisions.c.recipe_id == operation["recipe_id"],
                    gold_recipe_revisions.c.revision == operation["recipe_revision"],
                )
            )
            .mappings()
            .one_or_none()
        )
        if (
            revision is None
            or revision["fingerprint"] != operation["configuration_fingerprint"]
            or revision["configuration"] != bound.get("configuration")
        ):
            raise ValueError("Gold immutable recipe revision changed")
        output = connection.execute(
            select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == operation["project_id"],
                project_storage_policies.c.purpose == "gold_outputs",
                project_storage_policies.c.storage_id == operation["output_storage_id"],
            )
        ).scalar_one_or_none()
        if output is None:
            raise ValueError("Gold output storage policy changed")
        bindings = bound.get("bindings", [])
        if len(bindings) != len(bound.get("configuration", {}).get("inputs", [])):
            raise ValueError("Gold input binding set is incomplete")
        for binding in bindings:
            current = connection.execute(
                select(assets.c.integrity)
                .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                .where(
                    assets.c.id == UUID(binding["asset_id"]),
                    project_datasets.c.project_id == operation["project_id"],
                    project_datasets.c.enabled.is_(True),
                    assets.c.state == "finalized",
                )
            ).scalar_one_or_none()
            if current is None or current.get("observed_sha256") != binding["sha256"]:
                raise ValueError("Gold input content identity changed")
        return
    if operation["kind"] == "silver":
        if (
            not operation["recipe_id"]
            or operation["recipe_revision"] is None
            or not operation["request_configuration"]
        ):
            raise ValueError("Silver recipe identity is incomplete")
        recipe = connection.execute(
            select(recipes.c.fingerprint).where(
                recipes.c.id == operation["recipe_id"],
                recipes.c.project_id == operation["project_id"],
                recipes.c.revision == operation["recipe_revision"],
            )
        ).scalar_one_or_none()
        if (
            recipe is None
            or _fingerprint(
                _execution_configuration(
                    {
                        key: value
                        for key, value in operation["request_configuration"].items()
                        if key not in {"input_asset_id", "input_sha256", "reference_asset_ids"}
                    }
                )
            )
            != recipe
        ):
            raise ValueError("Silver recipe revision or fingerprint changed")
        input_asset = _input(connection, operation["project_id"], operation["input_asset_id"])
        if input_asset["integrity"].get("observed_sha256") != operation[
            "request_configuration"
        ].get("input_sha256"):
            raise ValueError("Silver input content identity changed")
        _reference_assets(
            connection,
            operation["project_id"],
            [UUID(value) for value in operation["reference_asset_ids"]],
        )
        output_id = connection.execute(
            select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == operation["project_id"],
                project_storage_policies.c.purpose == "silver_outputs",
            )
        ).scalar_one_or_none()
        if output_id != operation["output_storage_id"]:
            raise ValueError("Silver storage policy changed")
        return
    if operation["kind"] == "crawl":
        from dataris.registry import web_crawl_runs

        run = connection.execute(
            select(web_crawl_runs.c.id).where(web_crawl_runs.c.operation_id == operation["id"])
        ).scalar_one_or_none()
        if run is None or not operation["request_configuration"]:
            raise ValueError("crawl configuration is unavailable")
        return
    output_id = connection.execute(
        select(project_storage_policies.c.storage_id)
        .join(storage_roots, storage_roots.c.id == project_storage_policies.c.storage_id)
        .join(
            project_storage_locations,
            (project_storage_locations.c.project_id == project_storage_policies.c.project_id)
            & (project_storage_locations.c.storage_id == project_storage_policies.c.storage_id),
        )
        .where(
            project_storage_policies.c.project_id == operation["project_id"],
            project_storage_policies.c.purpose == "bronze_outputs",
            storage_roots.c.role == "derived_outputs",
            storage_roots.c.enabled.is_(True),
        )
    ).scalar_one_or_none()
    if output_id != operation["output_storage_id"]:
        raise ValueError("required storage policy changed")
    _input(connection, operation["project_id"], operation["input_asset_id"])


def _airflow_submit(
    request: Request, dag_run_id: str, operation_id: UUID, attempt: int, *, kind: str = "bronze"
) -> None:
    if dag_run_id != _attempt_dag_run_id(operation_id, attempt):
        raise ValueError("Airflow run identity does not match the application attempt")
    _airflow_submit_payload(
        request,
        dag_id=_operation_dag_id(kind),
        dag_run_id=dag_run_id,
        conf={"operation_id": str(operation_id), "attempt": attempt},
    )


def _airflow_submit_payload(request: Request, *, dag_id: str, dag_run_id: str, conf: dict) -> None:
    settings = request.app.state.settings
    if not (
        settings.airflow_api_origin and settings.airflow_username and settings.airflow_password_file
    ):
        raise RuntimeError("Airflow submission is not configured")
    origin = urlsplit(settings.airflow_api_origin)
    if origin.scheme != "http" or origin.hostname != "airflow-api-server" or origin.port != 8080:
        raise RuntimeError("Airflow API origin is invalid")
    password = json.loads(settings.airflow_password_file.read_text(encoding="utf-8"))[
        settings.airflow_username
    ]
    import urllib.error
    import urllib.request

    token_request = urllib.request.Request(  # noqa: S310 - fixed internal Airflow origin above
        f"{settings.airflow_api_origin.rstrip('/')}/auth/token",
        data=json.dumps({"username": settings.airflow_username, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(token_request, timeout=5) as response:  # noqa: S310
            bearer_token = json.loads(response.read()).get("access_token")
    except urllib.error.HTTPError as error:
        raise RuntimeError("Airflow authentication failed") from error
    if not isinstance(bearer_token, str) or not bearer_token:
        raise RuntimeError("Airflow did not issue an access token")
    body = json.dumps(
        {
            "dag_run_id": dag_run_id,
            "logical_date": datetime.now(UTC).isoformat(),
            "conf": conf,
        }
    ).encode()
    request_message = urllib.request.Request(  # noqa: S310 - fixed internal Airflow origin above
        f"{settings.airflow_api_origin.rstrip('/')}/api/v2/dags/{dag_id}/dagRuns",
        data=body,
        headers={"Authorization": f"Bearer {bearer_token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request_message, timeout=5) as response:  # noqa: S310
            if response.status not in (200, 201):
                raise RuntimeError("Airflow rejected operation submission")
    except urllib.error.HTTPError as error:
        if error.code == 409:  # Stable run already exists after an uncertain API response.
            run_request = urllib.request.Request(  # noqa: S310
                f"{settings.airflow_api_origin.rstrip('/')}/api/v2/dags/"
                f"{dag_id}/dagRuns/{dag_run_id}",
                headers={"Authorization": f"Bearer {bearer_token}"},
            )
            with urllib.request.urlopen(run_request, timeout=5) as response:  # noqa: S310
                existing_run = json.loads(response.read())
            if (
                existing_run.get("dag_run_id") == dag_run_id
                and existing_run.get("conf") == conf
                and existing_run.get("state") in {"queued", "running"}
            ):
                return
            raise RuntimeError("Attempt-specific Airflow run already exists") from error
        raise RuntimeError("Airflow rejected operation submission") from error


def _airflow_run(
    request: Request, dag_run_id: str, operation_id: UUID, attempt: int, *, kind: str = "bronze"
) -> dict:
    """Read the exact attempt's authoritative Airflow state; errors remain uncertain."""
    settings = request.app.state.settings
    dag_id = _operation_dag_id(kind)
    origin_parts = urlsplit(settings.airflow_api_origin)
    if (
        origin_parts.scheme != "http"
        or origin_parts.hostname != "airflow-api-server"
        or origin_parts.port != 8080
    ):
        raise RuntimeError("Airflow API origin is invalid")
    password = json.loads(settings.airflow_password_file.read_text(encoding="utf-8"))[
        settings.airflow_username
    ]
    import urllib.request

    origin = settings.airflow_api_origin.rstrip("/")
    token_request = urllib.request.Request(  # noqa: S310 - configured internal Airflow origin
        f"{origin}/auth/token",
        data=json.dumps({"username": settings.airflow_username, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(token_request, timeout=5) as response:  # noqa: S310
        token = json.loads(response.read()).get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Airflow did not issue an access token")
    run_request = urllib.request.Request(  # noqa: S310 - configured internal Airflow origin
        f"{origin}/api/v2/dags/{dag_id}/dagRuns/{dag_run_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(run_request, timeout=5) as response:  # noqa: S310
        run = json.loads(response.read())
    if run.get("dag_run_id") != dag_run_id or run.get("conf") != {
        "operation_id": str(operation_id),
        "attempt": attempt,
    }:
        raise RuntimeError("Airflow attempt identity could not be verified")
    return run


def _airflow_task_states(
    request: Request, dag_run_id: str, *, kind: str = "bronze"
) -> list[str] | None:
    """Return every exact run task state, preserving work if Airflow is uncertain."""
    settings = request.app.state.settings
    origin_parts = urlsplit(settings.airflow_api_origin)
    if (
        origin_parts.scheme != "http"
        or origin_parts.hostname != "airflow-api-server"
        or origin_parts.port != 8080
    ):
        raise RuntimeError("Airflow API origin is invalid")
    password = json.loads(settings.airflow_password_file.read_text(encoding="utf-8"))[
        settings.airflow_username
    ]
    import urllib.request

    origin = settings.airflow_api_origin.rstrip("/")
    token_request = urllib.request.Request(  # noqa: S310 - configured internal Airflow origin
        f"{origin}/auth/token",
        data=json.dumps({"username": settings.airflow_username, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(token_request, timeout=5) as response:  # noqa: S310
        token = json.loads(response.read()).get("access_token")
    if not isinstance(token, str) or not token:
        return None
    dag_id = _operation_dag_id(kind)
    task_request = urllib.request.Request(  # noqa: S310 - configured internal Airflow origin
        f"{origin}/api/v2/dags/{dag_id}/dagRuns/{dag_run_id}/taskInstances",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(task_request, timeout=5) as response:  # noqa: S310
        payload = json.loads(response.read())
    instances = payload.get("task_instances")
    if not isinstance(instances, list) or not instances:
        return None
    if any(
        not isinstance(item, dict) or not isinstance(item.get("state"), str) for item in instances
    ):
        return None
    return [str(item["state"]) for item in instances]


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/bronze",
    status_code=202,
    response_model=OperationSubmissionResponse,
)
def submit_bronze(workspace_id: UUID, project_id: UUID, body: BronzeSubmission, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    operation_id = uuid4()
    attempt = 1
    attempt_run_id = _attempt_dag_run_id(operation_id, attempt)
    engine = request.app.state.engine
    try:
        with engine.begin() as connection:
            _edit(connection, actor, workspace_id, project_id)
            handed_off = connection.execute(
                text("LOCK TABLE application_operations IN SHARE ROW EXCLUSIVE MODE")
            )
            in_flight = connection.execute(
                select(func.count())
                .select_from(application_operations)
                .where(application_operations.c.status.in_(("queued", "running")))
            ).scalar_one()
            if in_flight >= 4:
                raise HTTPException(
                    429, "Bronze operation capacity is full; retry when work completes"
                )
            _input(connection, project_id, body.asset_id)
            output_storage_id = connection.execute(
                select(project_storage_policies.c.storage_id)
                .join(storage_roots, storage_roots.c.id == project_storage_policies.c.storage_id)
                .join(
                    project_storage_locations,
                    (
                        project_storage_locations.c.project_id
                        == project_storage_policies.c.project_id
                    )
                    & (
                        project_storage_locations.c.storage_id
                        == project_storage_policies.c.storage_id
                    ),
                )
                .where(
                    project_storage_policies.c.project_id == project_id,
                    project_storage_policies.c.purpose == "bronze_outputs",
                    storage_roots.c.role == "derived_outputs",
                    storage_roots.c.enabled.is_(True),
                )
            ).scalar_one_or_none()
            if output_storage_id is None:
                raise HTTPException(409, "Project derived output storage policy is not configured")
            quota = connection.execute(
                select(project_storage_quotas.c.operation_limit_bytes).where(
                    project_storage_quotas.c.project_id == project_id
                )
            ).scalar_one_or_none()
            if quota is None:
                raise HTTPException(409, "Project quota is not configured")
            reserve(connection, project_id, str(operation_id), "bronze_outputs", quota)
            connection.execute(
                application_operations.insert().values(
                    id=operation_id,
                    project_id=project_id,
                    submitted_by=actor,
                    kind="bronze",
                    input_asset_id=body.asset_id,
                    output_storage_id=output_storage_id,
                    airflow_run_id=attempt_run_id,
                    status="queued",
                )
            )
    except HTTPException:
        raise
    try:
        with engine.begin() as connection:
            operation = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if operation["status"] == "cancelled" or operation["cancellation_requested_at"]:
                return {
                    "operation_id": str(operation_id),
                    "status": operation["status"],
                    "attempt": 0,
                    "airflow_run_id": attempt_run_id,
                }
            handed_off = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "queued",
                    application_operations.c.cancellation_requested_at.is_(None),
                )
                .values(dispatch_handed_off_at=datetime.now(UTC))
            )
            if handed_off.rowcount != 1:
                raise HTTPException(409, "Operation dispatch state changed; retry dispatch")
        _airflow_submit(request, attempt_run_id, operation_id, attempt)
    except Exception as error:
        with engine.begin() as connection:
            handed_off = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "queued",
                    application_operations.c.attempt == 0,
                    application_operations.c.airflow_run_id == attempt_run_id,
                )
                .values(
                    failure={"category": "orchestration_submission_uncertain"},
                    updated_at=datetime.now(UTC),
                )
            )
        raise HTTPException(
            503, "Operation is queued; inspect or retry the same dispatch identity"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": attempt_run_id,
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/url",
    status_code=202,
    response_model=OperationSubmissionResponse,
)
def submit_url(workspace_id: UUID, project_id: UUID, body: UrlSubmission, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
    return submit_acquisition_service(
        request.app.state.engine,
        actor,
        project_id,
        "url",
        body.model_dump(mode="json"),
        lambda run_id, operation_id, attempt, kind: _airflow_submit(
            request, run_id, operation_id, attempt, kind=kind
        ),
    )


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/api",
    status_code=202,
    response_model=OperationSubmissionResponse,
)
def submit_api(workspace_id: UUID, project_id: UUID, body: ApiSubmission, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
    return submit_acquisition_service(
        request.app.state.engine,
        actor,
        project_id,
        "api",
        body.model_dump(mode="json"),
        lambda run_id, operation_id, attempt, kind: _airflow_submit(
            request, run_id, operation_id, attempt, kind=kind
        ),
    )


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}",
    response_model=OperationItem,
)
def get_operation(workspace_id: UUID, project_id: UUID, operation_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = (
            connection.execute(
                select(application_operations).where(
                    application_operations.c.id == operation_id,
                    application_operations.c.project_id == project_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Resource not found")
        execution = None
        if row["execution_id"]:
            from dataris.registry import processing_executions

            execution = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.id == row["execution_id"]
                    )
                )
                .mappings()
                .one_or_none()
            )
        checkpoints = _operation_checkpoints(connection, operation_id)
        reservation = connection.execute(
            select(project_storage_reservations.c.state).where(
                project_storage_reservations.c.project_id == project_id,
                project_storage_reservations.c.operation_id == str(operation_id),
            )
        ).scalar_one_or_none()
    response = _operation_response(row, checkpoints, execution, reservation)
    return response


def _available_actions(row, checkpoint, reservation_state):
    status = row["status"]
    actions = []
    if status in {"queued", "running"} and row["cancellation_requested_at"] is None:
        actions.append("cancel")
    if status == "failed" and row["cancellation_requested_at"] is None:
        actions.append("retry")
    return actions


def _operation_response(row, checkpoints, execution, reservation_state):
    checkpoint = checkpoints[0] if checkpoints else None
    progress = dict(checkpoint["committed_progress"]) if checkpoint else None
    status_label = {
        "queued": "Queued",
        "running": "Running",
        "succeeded": "Succeeded",
        "failed": "Failed",
        "cancelled": "Cancelled",
    }.get(row["status"], "Unknown")
    recovery_eligible = (
        row["status"] == "failed"
        and row["failure"].get("category") == "airflow_attempt_terminated"
        and reservation_state == "active"
        and _stored_owner_is_confirmed_terminated(row)
    )
    return {
        "operation_id": str(row["id"]),
        "project_id": str(row["project_id"]),
        "type": row["kind"],
        "status": row["status"],
        "cancellation_requested": row["cancellation_requested_at"] is not None,
        "cancellation_requested_at": row["cancellation_requested_at"].isoformat()
        if row["cancellation_requested_at"]
        else None,
        "status_label": status_label,
        "status_label_key": f"operation.status.{row['status']}",
        "attempt": row["attempt"],
        "created_at": row["created_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "dispatch_handed_off_at": row["dispatch_handed_off_at"].isoformat()
        if row["dispatch_handed_off_at"]
        else None,
        "execution_started_at": execution["started_at"].isoformat() if execution else None,
        "execution_completed_at": execution["completed_at"].isoformat() if execution else None,
        "airflow_run_id": row["airflow_run_id"],
        "execution_id": str(row["execution_id"]) if row["execution_id"] else None,
        "result": (
            dict(execution["result"])
            if execution
            else {"requested_url": row["requested_url"]}
            if row["kind"] == "url"
            else None
        ),
        "output_asset_ids": [str(value) for value in row["output_asset_ids"]],
        "failure": dict(row["failure"]),
        "current_checkpoint": _checkpoint_response(checkpoint) if checkpoint else None,
        "attempt_history": _attempt_history(checkpoints, row["attempt"]),
        "progress": progress,
        "progress_known": progress is not None,
        "checkpoint_available": checkpoint is not None,
        "checkpoint_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
        "recovery_eligible": recovery_eligible,
        "available_actions": _available_actions(row, checkpoint, reservation_state),
        "quota_reservation_state": reservation_state,
        "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
        "restart_reason": None
        if checkpoint
        else (
            "No verified processing checkpoint; retry starts at Bronze processing."
            if row["status"] == "failed"
            else None
        ),
    }


def _stored_owner_is_confirmed_terminated(row) -> bool:
    values = (row["owner_host"], row["owner_boot_id"], row["owner_pid"], row["owner_started_at"])
    if any(value is None for value in values):
        return False
    owner = ProcessOwner(str(values[0]), str(values[1]), int(values[2]), float(values[3]))
    return (
        classify_execution(
            owner,
            authoritative_attempt=True,
            running=False,
            completed_evidence=False,
        )
        == "confirmed_terminated"
    )


@router.post("/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}/cancel")
def request_operation_cancellation(
    workspace_id: UUID, project_id: UUID, operation_id: UUID, request: Request
):
    """Record cancellation intent; confirm cancellation only for an unhanded queued run."""
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        operation = (
            connection.execute(
                select(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.project_id == project_id,
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if operation is None:
            raise HTTPException(404, "Resource not found")
        if operation["status"] == "cancelled":
            return {
                "operation_id": str(operation_id),
                "status": "cancelled",
                "cancellation_requested": True,
            }
        if operation["status"] in {"succeeded", "failed"}:
            raise HTTPException(409, "Terminal operation cannot be cancelled")
        if operation["cancellation_requested_at"] is not None:
            return {
                "operation_id": str(operation_id),
                "status": operation["status"],
                "cancellation_requested": True,
                "cancellation_pending": True,
            }
        if operation["cancellation_requested_at"] is None:
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation_id)
                .values(cancellation_requested_at=now, cancellation_requested_by=actor)
            )
        confirmed = operation["status"] == "queued" and operation["dispatch_handed_off_at"] is None
        if confirmed:
            changed = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "queued",
                    application_operations.c.dispatch_handed_off_at.is_(None),
                )
                .values(status="cancelled", updated_at=now)
            )
            if changed.rowcount != 1:
                raise HTTPException(409, "Operation dispatch state changed; retry cancellation")
            if operation["kind"] != "crawl":
                connection.execute(
                    update(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.project_id == project_id,
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.state == "active",
                    )
                    .values(state="released", updated_at=now)
                )
        return {
            "operation_id": str(operation_id),
            "status": "cancelled" if confirmed else operation["status"],
            "cancellation_requested": True,
        }


def _checkpoint_response(checkpoint):
    return {
        "attempt": checkpoint["attempt"],
        "stage": checkpoint["stage"],
        "execution_id": str(checkpoint["execution_id"]),
        "input_asset_id": str(checkpoint["input_asset_id"]),
        "input_sha256": checkpoint["input_sha256"],
        "configuration_identity": checkpoint["configuration_identity"],
        "fingerprint": checkpoint["fingerprint"],
        "committed_progress": dict(checkpoint["committed_progress"]),
        "verified_outputs": list(checkpoint["verified_outputs"]),
        "resume_eligible": checkpoint["resume_eligible"],
        "diagnostics": dict(checkpoint["diagnostics"]),
        "version": checkpoint["version"],
        "checkpointed_at": checkpoint["checkpointed_at"].isoformat(),
    }


def _attempt_history(checkpoints, current_attempt):
    return [
        {
            "attempt": item["attempt"],
            "stage": item["stage"],
            "execution_id": str(item["execution_id"]),
            "checkpointed_at": item["checkpointed_at"].isoformat(),
        }
        for item in checkpoints
    ] + [
        {"attempt": attempt, "checkpoint": None}
        for attempt in range(1, current_attempt + 1)
        if all(item["attempt"] != attempt for item in checkpoints)
    ]


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/operations",
    response_model=OperationList,
)
def list_operations(
    workspace_id: UUID,
    project_id: UUID,
    request: Request,
    asset_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = (
            connection.execute(
                select(application_operations)
                .where(
                    application_operations.c.project_id == project_id,
                    *([application_operations.c.input_asset_id == asset_id] if asset_id else []),
                )
                .order_by(
                    application_operations.c.created_at.desc(), application_operations.c.id.desc()
                )
                .limit(limit + 1)
                .offset(offset)
            )
            .mappings()
            .all()
        )
        has_more = len(rows) > limit
        items = [_operation_list_item(connection, row) for row in rows[:limit]]
    return {"items": items, "limit": limit, "offset": offset, "has_more": has_more}


def _operation_list_item(connection, row):
    checkpoints = _operation_checkpoints(connection, row["id"])
    reservation = connection.execute(
        select(project_storage_reservations.c.state).where(
            project_storage_reservations.c.project_id == row["project_id"],
            project_storage_reservations.c.operation_id == str(row["id"]),
        )
    ).scalar_one_or_none()
    return _operation_response(row, checkpoints, None, reservation)


def _operation_checkpoints(connection, operation_id):
    return (
        connection.execute(
            select(application_operation_checkpoints)
            .where(application_operation_checkpoints.c.operation_id == operation_id)
            .order_by(
                application_operation_checkpoints.c.attempt.desc(),
                application_operation_checkpoints.c.checkpointed_at.desc(),
            )
        )
        .mappings()
        .all()
    )


def _latest_checkpoint(connection, operation_id):
    checkpoints = _operation_checkpoints(connection, operation_id)
    return _checkpoint_response(checkpoints[0]) if checkpoints else None


def _process_owner_state(connection, operation: dict[str, object]) -> ExecutionState:
    values = (
        operation["owner_host"],
        operation["owner_boot_id"],
        operation["owner_pid"],
        operation["owner_started_at"],
    )
    owner = None
    if all(value is not None for value in values):
        owner = ProcessOwner(
            cast("str", values[0]),
            cast("str", values[1]),
            int(cast("int", values[2])),
            float(cast("float", values[3])),
        )
    completed_evidence = False
    execution_id = operation["execution_id"]
    if execution_id is not None:
        completed_evidence = (
            connection.execute(
                select(processing_executions.c.id).where(
                    processing_executions.c.id == execution_id,
                    processing_executions.c.status == "succeeded",
                )
            ).scalar_one_or_none()
            is not None
        )
    state = classify_execution(
        owner,
        authoritative_attempt=True,
        running=operation["status"] == "running",
        completed_evidence=completed_evidence,
    )
    # A succeeded processing execution is durable completion evidence. The DAG
    # may have died before its checkpoint write, so inspect it below when needed.
    return state


def _has_completed_processing(connection, operation_id: UUID) -> bool:
    return (
        connection.execute(
            select(processing_executions.c.id)
            .join(
                application_operation_checkpoints,
                application_operation_checkpoints.c.execution_id == processing_executions.c.id,
            )
            .where(
                application_operation_checkpoints.c.operation_id == operation_id,
                processing_executions.c.status == "succeeded",
            )
            .limit(1)
        ).scalar_one_or_none()
        is not None
    )


def _settle_completed_checkpoint(connection, operation, attempt: int) -> bool:
    """Settle a verified registered processing result left between checkpoint and commit."""
    from dataris.bronze_operations import settle_bronze_operation

    checkpoints = _operation_checkpoints(connection, operation["id"])
    for checkpoint in checkpoints:
        evidence = list(checkpoint["verified_outputs"])
        if not evidence or checkpoint["input_asset_id"] != operation["input_asset_id"]:
            continue
        execution = (
            connection.execute(
                select(processing_executions).where(
                    processing_executions.c.id == checkpoint["execution_id"],
                    processing_executions.c.status == "succeeded",
                    processing_executions.c.asset_id == operation["input_asset_id"],
                    processing_executions.c.fingerprint == checkpoint["fingerprint"],
                    processing_executions.c.configuration_identity
                    == checkpoint["configuration_identity"],
                )
            )
            .mappings()
            .one_or_none()
        )
        if execution is None or execution["evidence_refs"] != evidence:
            continue
        output_ids = [str(item["asset_id"]) for item in evidence]
        return settle_bronze_operation(
            connection,
            operation_id=operation["id"],
            attempt=attempt,
            execution_id=checkpoint["execution_id"],
            output_ids=output_ids,
            evidence=evidence,
        )
    return False


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}/dispatch",
    status_code=202,
)
def redispatch_operation(
    workspace_id: UUID, project_id: UUID, operation_id: UUID, request: Request
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    engine = request.app.state.engine
    with engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        operation = (
            connection.execute(
                select(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.project_id == project_id,
                    application_operations.c.status.in_(("failed", "queued")),
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if operation is None:
            raise HTTPException(409, "Operation is not eligible for dispatch")
        if operation["kind"] == "publication":
            raise HTTPException(
                503,
                detail={
                    "code": "managed_publication_not_operationally_accepted",
                    "message": (
                        "Managed publication dispatch is disabled until operational acceptance."
                    ),
                },
            )
        if operation["cancellation_requested_at"] is not None or operation["status"] == "cancelled":
            raise HTTPException(409, "Operation cancellation was requested")
        _authorized_worker(connection, operation)
        checkpoint = _latest_checkpoint(connection, operation_id)
        was_queued = operation["status"] == "queued"
        recovered_attempt = operation["failure"].get("category") == "airflow_attempt_terminated"
        attempt = max(
            int(operation["attempt"])
            if was_queued and recovered_attempt
            else int(operation["attempt"]) + (0 if was_queued else 1),
            1,
        )
        attempt_run_id = _attempt_dag_run_id(operation_id, attempt)
        if was_queued:
            if operation["airflow_run_id"] != attempt_run_id:
                raise HTTPException(409, "Queued operation dispatch identity is inconsistent")
            handed_off = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "queued",
                    application_operations.c.cancellation_requested_at.is_(None),
                )
                .values(dispatch_handed_off_at=datetime.now(UTC))
            )
            if handed_off.rowcount != 1:
                raise HTTPException(409, "Operation cancellation or dispatch already claimed it")
            _authorized_worker(connection, operation)
        else:
            reservation_purpose = {
                "bronze": "bronze_outputs",
                "url": "bronze_outputs",
                "api": "bronze_outputs",
                "silver": "silver_outputs",
                "gold": "gold_outputs",
            }.get(operation["kind"])
            if reservation_purpose is not None:
                operation_limit = connection.execute(
                    select(project_storage_quotas.c.operation_limit_bytes).where(
                        project_storage_quotas.c.project_id == project_id
                    )
                ).scalar_one_or_none()
                if operation_limit is None:
                    raise HTTPException(409, "Project storage quota is not configured")
                reserve(
                    connection,
                    project_id,
                    str(operation_id),
                    reservation_purpose,
                    operation_limit,
                )
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "failed",
                    application_operations.c.attempt == operation["attempt"],
                )
                .values(
                    status="queued",
                    airflow_run_id=attempt_run_id,
                    failure={},
                    updated_at=datetime.now(UTC),
                )
            )
    if was_queued:
        try:
            existing_run = _airflow_run(
                request,
                attempt_run_id,
                operation_id,
                attempt,
                **({"kind": "crawl"} if operation["kind"] == "crawl" else {}),
            )
        except Exception as error:
            from urllib.error import HTTPError

            if not isinstance(error, HTTPError) or error.code != 404:
                raise HTTPException(503, "Airflow dispatch state is uncertain") from error
            try:
                _airflow_submit(
                    request,
                    attempt_run_id,
                    operation_id,
                    attempt,
                    **({"kind": "crawl"} if operation["kind"] == "crawl" else {}),
                )
            except Exception as submit_error:
                raise HTTPException(
                    503, "Operation remains queued for the same dispatch identity"
                ) from submit_error
            return {
                "operation_id": str(operation_id),
                "status": "queued",
                "attempt": attempt,
                "airflow_run_id": attempt_run_id,
                "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
            }
        else:
            if existing_run.get("state") not in {"queued", "running"}:
                raise HTTPException(409, "Existing Airflow run is terminal; reconcile it first")
            return {
                "operation_id": str(operation_id),
                "status": "queued",
                "attempt": attempt,
                "airflow_run_id": attempt_run_id,
                "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
            }
    try:
        _airflow_submit(request, attempt_run_id, operation_id, attempt, kind=operation["kind"])
    except Exception as error:
        with engine.begin() as connection:
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "queued",
                    application_operations.c.attempt == int(operation["attempt"]),
                    application_operations.c.airflow_run_id == attempt_run_id,
                )
                .values(
                    failure={"category": "orchestration_submission_uncertain"},
                    updated_at=datetime.now(UTC),
                )
            )
        raise HTTPException(
            503, "Operation remains queued; retry checks the same Airflow dispatch identity"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": attempt,
        "airflow_run_id": attempt_run_id,
        "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
    }


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}/retry",
    status_code=202,
)
def retry_operation(workspace_id: UUID, project_id: UUID, operation_id: UUID, request: Request):
    """Explicit retry uses the established attempt-fenced dispatch implementation."""
    return redispatch_operation(workspace_id, project_id, operation_id, request)


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}/reconcile",
)
@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}/recover",
)
def reconcile_operation(workspace_id: UUID, project_id: UUID, operation_id: UUID, request: Request):
    """Recover only a persisted operation whose exact Airflow attempt terminated."""
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    engine = request.app.state.engine
    with engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        operation = (
            connection.execute(
                select(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.project_id == project_id,
                    application_operations.c.status.in_(("queued", "running", "failed")),
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if operation is None:
            raise HTTPException(409, "Operation is not awaiting reconciliation")
        if (
            operation["status"] == "failed"
            and operation["failure"].get("category") != "airflow_attempt_terminated"
        ):
            raise HTTPException(409, "Failed operation is not eligible for recovery")
        attempt = int(operation["attempt"]) + (1 if operation["status"] == "queued" else 0)
        attempt = max(attempt, 1)
        run_id = _attempt_dag_run_id(operation_id, attempt)
        if operation["airflow_run_id"] not in {run_id, f"dataris_{operation_id.hex}"}:
            raise HTTPException(409, "Persisted Airflow run identity is inconsistent")
    try:
        run = _airflow_run(
            request,
            run_id,
            operation_id,
            attempt,
            kind=operation["kind"],
        )
    except Exception as error:
        logger.warning(
            "Airflow attempt state unavailable during operation reconciliation "
            "operation_id=%s attempt=%s error_type=%s http_status=%s",
            operation_id,
            attempt,
            type(error).__name__,
            getattr(error, "code", None),
        )
        raise HTTPException(
            503, "Airflow attempt state is uncertain; operation preserved"
        ) from error
    state = run.get("state")
    if state not in {"failed", "success"}:
        return {"operation_id": str(operation_id), "state": "preserved", "airflow_state": state}
    try:
        task_states = _airflow_task_states(
            request,
            run_id,
            kind=operation["kind"],
        )
    except Exception as error:
        logger.warning(
            "Airflow task state unavailable during operation reconciliation "
            "operation_id=%s attempt=%s error_type=%s http_status=%s",
            operation_id,
            attempt,
            type(error).__name__,
            getattr(error, "code", None),
        )
        raise HTTPException(503, "Airflow task state is uncertain; operation preserved") from error
    terminal_task_states = {"failed", "success", "skipped", "removed"}
    if task_states is None or any(item not in terminal_task_states for item in task_states):
        return {
            "operation_id": str(operation_id),
            "state": "uncertain",
            "airflow_state": state,
            "task_states": task_states,
        }
    if state == "success":
        # A successful run must have settled PostgreSQL state.
        with engine.begin() as connection:
            current = connection.execute(
                select(application_operations.c.status).where(
                    application_operations.c.id == operation_id,
                    application_operations.c.project_id == project_id,
                )
            ).scalar_one_or_none()
        if current == "succeeded":
            return {"operation_id": str(operation_id), "state": "completed"}
        raise HTTPException(409, "Airflow succeeded but application settlement needs investigation")
    with engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        current = (
            connection.execute(
                select(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.project_id == project_id,
                    application_operations.c.status.in_(("queued", "running", "failed")),
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        expected_attempt = attempt - (1 if current and current["status"] == "queued" else 0)
        if current is None or int(current["attempt"]) != expected_attempt:
            raise HTTPException(409, "Operation ownership changed during reconciliation")
        process_state = _process_owner_state(connection, current)
        if current["status"] == "failed":
            if (
                current["failure"].get("category") != "airflow_attempt_terminated"
                or process_state != "confirmed_terminated"
            ):
                raise HTTPException(409, "Failed operation is not eligible for recovery")
            checkpoint = _latest_checkpoint(connection, operation_id)
            return {
                "operation_id": str(operation_id),
                "state": "recoverable",
                "terminated_attempt": attempt,
                "airflow_run_id": run_id,
                "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
            }
        if current["status"] == "running" and _has_completed_processing(connection, operation_id):
            process_state = "completed_unsettled"
        if current["cancellation_requested_at"] is not None and current["status"] == "running":
            if process_state != "confirmed_terminated":
                return {
                    "operation_id": str(operation_id),
                    "state": "preserved",
                    "airflow_state": state,
                    "owner_state": process_state,
                    "cancellation_pending": True,
                }
            if current["kind"] != "crawl":
                reservation = connection.execute(
                    select(project_storage_reservations.c.state).where(
                        project_storage_reservations.c.project_id == project_id,
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.purpose == "bronze_outputs",
                    )
                ).scalar_one_or_none()
                if reservation != "active":
                    raise HTTPException(
                        409, "Quota reservation is not active; cancellation preserved"
                    )
                connection.execute(
                    update(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.project_id == project_id,
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.purpose == "bronze_outputs",
                        project_storage_reservations.c.state == "active",
                    )
                    .values(
                        state="released",
                        actual_bytes=None,
                        asset_id=None,
                        updated_at=datetime.now(UTC),
                    )
                )
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == expected_attempt,
                    application_operations.c.cancellation_requested_at.is_not(None),
                )
                .values(status="cancelled", updated_at=datetime.now(UTC))
            )
            return {
                "operation_id": str(operation_id),
                "state": "cancelled",
                "owner_state": process_state,
                "quota_reservation": "not_applicable" if current["kind"] == "crawl" else "released",
            }
        if current["status"] == "running" and process_state != "confirmed_terminated":
            return {
                "operation_id": str(operation_id),
                "state": "preserved",
                "airflow_state": state,
                "owner_state": process_state,
            }
        if current["status"] == "queued":
            return {"operation_id": str(operation_id), "state": "preserved", "airflow_state": state}
        if state == "failed" and current["status"] == "running":
            try:
                if _settle_completed_checkpoint(connection, current, expected_attempt):
                    return {
                        "operation_id": str(operation_id),
                        "state": "completed",
                        "reconciled_completed_execution": True,
                    }
            except Exception as error:
                raise HTTPException(
                    409, "Completed Bronze evidence could not be safely settled"
                ) from error
        checkpoint = _latest_checkpoint(connection, operation_id)
        reservation = (
            None
            if current["kind"] == "crawl"
            else connection.execute(
                select(project_storage_reservations.c.state).where(
                    project_storage_reservations.c.project_id == project_id,
                    project_storage_reservations.c.operation_id == str(operation_id),
                    project_storage_reservations.c.purpose == "bronze_outputs",
                )
            ).scalar_one_or_none()
        )
        if current["kind"] != "crawl" and reservation != "active":
            raise HTTPException(409, "Quota reservation is not active; operation preserved")
        connection.execute(
            update(application_operations)
            .where(
                application_operations.c.id == operation_id,
                application_operations.c.status == "running",
                application_operations.c.attempt == expected_attempt,
                application_operations.c.airflow_run_id == run_id,
            )
            .values(
                status="failed",
                failure={"category": "airflow_attempt_terminated", "attempt": attempt},
                updated_at=datetime.now(UTC),
            )
        )
    return {
        "operation_id": str(operation_id),
        "state": "recoverable",
        "terminated_attempt": attempt,
        "airflow_run_id": run_id,
        "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
    }
