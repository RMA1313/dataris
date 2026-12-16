"""Authenticated project-scoped application operations backed by Airflow."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text, update

from dataris.registry import (
    application_operation_checkpoints,
    application_operations,
    asset_locations,
    assets,
    project_datasets,
    project_storage_locations,
    project_storage_policies,
    project_storage_quotas,
    storage_roots,
)

from .authorization import allowed, scoped_permissions
from .catalog import _authorized_project
from .quotas import reserve

router = APIRouter(prefix="/api/v1")


class BronzeSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID


def authenticate_request(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(authenticate_request))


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


def _authorized_worker(connection, operation):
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


def _airflow_submit(request: Request, dag_run_id: str, operation_id: UUID) -> None:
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
            "conf": {"operation_id": str(operation_id)},
        }
    ).encode()
    request_message = urllib.request.Request(  # noqa: S310 - fixed internal Airflow origin above
        f"{settings.airflow_api_origin.rstrip('/')}/api/v2/dags/dataris_application_bronze/dagRuns",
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
                f"dataris_application_bronze/dagRuns/{dag_run_id}",
                headers={"Authorization": f"Bearer {bearer_token}"},
            )
            with urllib.request.urlopen(run_request, timeout=5) as response:  # noqa: S310
                run_state = json.loads(response.read()).get("state")
            if run_state in {"queued", "running"}:
                return
            if run_state == "failed":
                clear_request = urllib.request.Request(  # noqa: S310
                    f"{settings.airflow_api_origin.rstrip('/')}/api/v2/dags/"
                    f"dataris_application_bronze/dagRuns/{dag_run_id}/clear",
                    data=json.dumps(
                        {
                            "dry_run": False,
                            "only_failed": True,
                            "note": "Retry persisted Dataris Bronze operation",
                        }
                    ).encode(),
                    headers={
                        "Authorization": f"Bearer {bearer_token}",
                        "Content-Type": "application/json",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(clear_request, timeout=5) as response:  # noqa: S310
                    if response.status not in (200, 201):
                        raise RuntimeError(
                            "Airflow could not clear the failed deterministic run"
                        ) from error
                return
            raise RuntimeError("Deterministic Airflow run is already complete") from error
        raise RuntimeError("Airflow rejected operation submission") from error


@router.post("/workspaces/{workspace_id}/projects/{project_id}/operations/bronze", status_code=202)
def submit_bronze(workspace_id: UUID, project_id: UUID, body: BronzeSubmission, request: Request):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    operation_id = uuid4()
    run_id = f"dataris_{operation_id.hex}"
    engine = request.app.state.engine
    try:
        with engine.begin() as connection:
            _edit(connection, actor, workspace_id, project_id)
            connection.execute(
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
                    airflow_run_id=run_id,
                    status="queued",
                )
            )
    except HTTPException:
        raise
    try:
        _airflow_submit(request, run_id, operation_id)
    except Exception as error:
        with engine.begin() as connection:
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation_id)
                .values(
                    status="failed",
                    failure={"category": "orchestration_submission_failed"},
                    updated_at=datetime.now(UTC),
                )
            )
        raise HTTPException(
            503, "Operation was recorded but orchestration submission failed"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": run_id,
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}")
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
        checkpoints = (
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
    checkpoint = checkpoints[0] if checkpoints else None
    return {
        "operation_id": str(row["id"]),
        "status": row["status"],
        "attempt": row["attempt"],
        "airflow_run_id": row["airflow_run_id"],
        "execution_id": str(row["execution_id"]) if row["execution_id"] else None,
        "result": dict(execution["result"]) if execution else None,
        "output_asset_ids": [str(value) for value in row["output_asset_ids"]],
        "failure": dict(row["failure"]),
        "current_checkpoint": _checkpoint_response(checkpoint) if checkpoint else None,
        "previous_attempts": _attempt_history(checkpoints, row["attempt"]),
        "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
        "retry_available": row["status"] == "failed",
        "restart_reason": None
        if checkpoint
        else (
            "No verified processing checkpoint; retry starts at Bronze processing."
            if row["status"] == "failed"
            else None
        ),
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


@router.get("/workspaces/{workspace_id}/projects/{project_id}/operations")
def list_operations(workspace_id: UUID, project_id: UUID, request: Request, asset_id: UUID):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = (
            connection.execute(
                select(application_operations)
                .where(
                    application_operations.c.project_id == project_id,
                    application_operations.c.input_asset_id == asset_id,
                )
                .order_by(application_operations.c.created_at.desc())
                .limit(50)
            )
            .mappings()
            .all()
        )
        items = [_operation_list_item(connection, row) for row in rows]
    return {"items": items}


def _operation_list_item(connection, row):
    checkpoints = _operation_checkpoints(connection, row["id"])
    return {
        "operation_id": str(row["id"]),
        "status": row["status"],
        "attempt": row["attempt"],
        "execution_id": str(row["execution_id"]) if row["execution_id"] else None,
        "output_asset_ids": [str(value) for value in row["output_asset_ids"]],
        "failure": dict(row["failure"]),
        "checkpoint": _checkpoint_response(checkpoints[0]) if checkpoints else None,
        "previous_attempts": _attempt_history(checkpoints, row["attempt"]),
        "retry_available": row["status"] == "failed",
    }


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
                    application_operations.c.status == "failed",
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if operation is None:
            raise HTTPException(409, "Only failed operations can be retried")
        _authorized_worker(connection, operation)
        checkpoint = _latest_checkpoint(connection, operation_id)
        connection.execute(
            update(application_operations)
            .where(application_operations.c.id == operation_id)
            .values(status="queued", failure={}, updated_at=datetime.now(UTC))
        )
    try:
        _airflow_submit(request, operation["airflow_run_id"], operation_id)
    except Exception as error:
        with engine.begin() as connection:
            connection.execute(
                update(application_operations)
                .where(application_operations.c.id == operation_id)
                .values(
                    status="failed",
                    failure={"category": "orchestration_submission_failed"},
                    updated_at=datetime.now(UTC),
                )
            )
        raise HTTPException(
            503, "Operation remains recorded and can be dispatched again"
        ) from error
    return {
        "operation_id": str(operation_id),
        "status": "queued",
        "airflow_run_id": operation["airflow_run_id"],
        "resume_eligible": bool(checkpoint and checkpoint["resume_eligible"]),
    }
