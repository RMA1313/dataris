"""Managed, project-scoped quality evaluation and immutable evidence APIs."""

from __future__ import annotations

import hashlib
import json
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, select

from dataris.asset_registry import AssetRegistry
from dataris.quality import AssessmentContext, QualityRule, assess_registered_asset
from dataris.registry import assets, project_datasets

from .authorization import scoped_permissions
from .catalog import _authorized_project
from .identity import (
    quality_acceptance_decisions,
    quality_evaluation_results,
    quality_evaluations,
    quality_rule_revisions,
    quality_rule_set_assignments,
    quality_rule_set_revisions,
    quality_rule_sets,
    quality_rules,
)

router = APIRouter(prefix="/api/v1")
EVALUATOR_VERSION = "managed-quality-v1"


class EvaluationSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: uuid.UUID
    rule_set_id: uuid.UUID
    rule_set_revision: int


class AcceptanceDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: uuid.UUID
    evaluation_id: uuid.UUID
    policy_ref: str = Field(min_length=1, max_length=255)
    policy_revision: str = Field(min_length=1, max_length=128)
    decision: str
    reason: str = Field(min_length=1, max_length=4000)

    @classmethod
    def model_validate(cls, obj, **kwargs):
        value = super().model_validate(obj, **kwargs)
        if value.decision not in {"accepted", "rejected", "review"}:
            raise ValueError("Unsupported acceptance decision")
        return value


class EvaluationSubmissionResponse(BaseModel):
    id: uuid.UUID
    status: str
    outcome: str


class EvaluationHistoryResponse(BaseModel):
    items: list[dict[str, Any]]
    limit: int
    offset: int


class EvaluationDetailResponse(BaseModel):
    evaluation: dict[str, Any]
    results: list[dict[str, Any]]


class ViolationPageResponse(BaseModel):
    items: list[dict[str, Any]]
    limit: int
    offset: int
    bounded: bool


class DatasetQualitySummaryResponse(BaseModel):
    items: list[dict[str, Any]]
    limit: int
    sampled: bool
    exact_dataset_statistics: bool


class EvaluationComparisonResponse(BaseModel):
    items: list[dict[str, Any]]


class SchemaDriftResponse(BaseModel):
    before_asset_id: uuid.UUID
    after_asset_id: uuid.UUID
    drift: dict[str, Any]


class AcceptanceEligibilityResponse(BaseModel):
    eligible: bool
    reasons: list[str]
    automatic_decision: bool


class AcceptanceDecisionResponse(BaseModel):
    id: uuid.UUID
    decision: str
    created_at: datetime


class AcceptanceHistoryResponse(BaseModel):
    items: list[dict[str, Any]]


def _asset_in_project(connection, project_id: uuid.UUID, asset_id: uuid.UUID):
    return (
        connection.execute(
            select(assets.c.id, assets.c.dataset_id, assets.c.integrity, assets.c.metadata)
            .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
            .where(assets.c.id == asset_id, project_datasets.c.project_id == project_id)
        )
        .mappings()
        .one_or_none()
    )


def _schema_evidence(asset) -> dict[str, Any]:
    metadata = asset["metadata"] or {}
    schema = metadata.get("schema") or metadata.get("profile", {}).get("schema")
    return schema if isinstance(schema, dict) else {}


def _compare_schemas(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    def fields(schema):
        raw = schema.get("fields", schema.get("columns", []))
        return raw if isinstance(raw, list) else []

    old, new = fields(left), fields(right)
    old_map: dict[str, dict[str, Any]] = {
        str(x["name"]): x for x in old if isinstance(x, dict) and isinstance(x.get("name"), str)
    }
    new_map: dict[str, dict[str, Any]] = {
        str(x["name"]): x for x in new if isinstance(x, dict) and isinstance(x.get("name"), str)
    }
    common = old_map.keys() & new_map.keys()
    reordered = [
        name
        for name in common
        if [x.get("name") for x in old if isinstance(x, dict)].index(name)
        != [x.get("name") for x in new if isinstance(x, dict)].index(name)
    ]
    return {
        "added": sorted(new_map.keys() - old_map.keys()),
        "removed": sorted(old_map.keys() - new_map.keys()),
        "reordered": sorted(reordered),
        "type_changes": [
            {"column": n, "before": old_map[n].get("type"), "after": new_map[n].get("type")}
            for n in sorted(common)
            if old_map[n].get("type") != new_map[n].get("type")
        ],
        "nullability_changes": [
            {"column": n, "before": old_map[n].get("nullable"), "after": new_map[n].get("nullable")}
            for n in sorted(common)
            if old_map[n].get("nullable") != new_map[n].get("nullable")
        ],
        "metadata_state": "known" if old and new else "unknown",
    }


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _project(request: Request, workspace_id: uuid.UUID, project_id: uuid.UUID) -> uuid.UUID:
    actor = uuid.UUID(str(request.state.session["user_id"]))
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
    return actor


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/evaluations", status_code=201,
    response_model=EvaluationSubmissionResponse,
)
def submit_evaluation(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: EvaluationSubmission, request: Request
):
    actor = _project(request, workspace_id, project_id)
    engine = request.app.state.engine
    with engine.begin() as connection:
        asset_row = (
            connection.execute(select(assets).where(assets.c.id == body.asset_id))
            .mappings()
            .one_or_none()
        )
        if (
            asset_row is None
            or asset_row["dataset_id"] is None
            or connection.execute(
                select(project_datasets.c.dataset_id).where(
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.dataset_id == asset_row["dataset_id"],
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Registered project asset not found")
        rule_set = (
            connection.execute(
                select(quality_rule_sets).where(
                    quality_rule_sets.c.id == body.rule_set_id,
                    quality_rule_sets.c.project_id == project_id,
                    quality_rule_sets.c.enabled.is_(True),
                )
            )
            .mappings()
            .one_or_none()
        )
        if rule_set is None:
            raise HTTPException(404, "Quality rule set not found")
        assignment = (
            connection.execute(
                select(quality_rule_set_assignments).where(
                    quality_rule_set_assignments.c.project_id == project_id,
                    quality_rule_set_assignments.c.rule_set_id == body.rule_set_id,
                    quality_rule_set_assignments.c.rule_set_revision == body.rule_set_revision,
                    (quality_rule_set_assignments.c.asset_id == body.asset_id)
                    | (quality_rule_set_assignments.c.dataset_id == asset_row["dataset_id"]),
                )
            )
            .mappings()
            .first()
        )
        if assignment is None:
            raise HTTPException(422, "Asset is not assigned the pinned rule-set revision")
        revision = (
            connection.execute(
                select(quality_rule_set_revisions).where(
                    quality_rule_set_revisions.c.rule_set_id == body.rule_set_id,
                    quality_rule_set_revisions.c.revision == body.rule_set_revision,
                )
            )
            .mappings()
            .one_or_none()
        )
        if revision is None:
            raise HTTPException(404, "Rule-set revision not found")
        resolved = []
        for binding in revision["bindings"]:
            row = (
                connection.execute(
                    select(
                        quality_rule_revisions,
                        quality_rule_revisions.c.rule_id.label("bound_rule_id"),
                    )
                    .join(quality_rules, quality_rules.c.id == quality_rule_revisions.c.rule_id)
                    .where(
                        quality_rules.c.project_id == project_id,
                        quality_rule_revisions.c.rule_id == uuid.UUID(str(binding["rule_id"])),
                        quality_rule_revisions.c.revision == int(binding["revision"]),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is not None:
                resolved.append(
                    (
                        row,
                        QualityRule(
                            str(row["rule_id"]),
                            row["rule_type"],
                            row["column_name"],
                            dict(row["parameters"]),
                        ),
                    )
                )
        if not resolved:
            raise HTTPException(422, "Pinned rule set has no resolvable rules")
        now, evaluation_id = datetime.now(UTC), uuid.uuid4()
        config_fingerprint = _fingerprint(
            {
                "rule_set_id": str(body.rule_set_id),
                "revision": body.rule_set_revision,
                "fingerprint": revision["fingerprint"],
            }
        )
        connection.execute(
            insert(quality_evaluations).values(
                id=evaluation_id,
                project_id=project_id,
                asset_id=body.asset_id,
                rule_set_id=body.rule_set_id,
                rule_set_revision=body.rule_set_revision,
                input_checksum=asset_row["integrity"].get("observed_sha256", ""),
                configuration_fingerprint=config_fingerprint,
                evaluator_version=EVALUATOR_VERSION,
                status="failed",
                outcome="unknown",
                submitted_by=actor,
                started_at=now,
                completed_at=None,
                created_at=now,
            )
        )
    violations: list[dict[str, Any]] = []
    error = False
    try:
        with tempfile.TemporaryDirectory(prefix="dataris-quality-") as temporary:
            assessed = assess_registered_asset(
                AssetRegistry(),
                engine.connect,
                asset_id=body.asset_id,
                rules=[item[1] for item in resolved],
                context=AssessmentContext(
                    "asset",
                    str(body.asset_id),
                    "registered",
                    str(body.rule_set_id),
                    str(body.rule_set_revision),
                ),
                temporary_root=Path(temporary),
                max_bytes=getattr(request.app.state, "quality_max_bytes", 256 * 1024 * 1024),
                max_scan_bytes=getattr(
                    request.app.state, "quality_max_scan_bytes", 256 * 1024 * 1024
                ),
                max_scan_rows=getattr(request.app.state, "quality_max_scan_rows", 1_000_000),
                max_violations=getattr(request.app.state, "quality_max_violations", 20),
                violation_sink=violations,
            )
    except Exception:
        error = True
        assessed = []
    result_rows = []
    for (definition, rule), assessment in zip(resolved, assessed, strict=False):
        outcome = {"pass": "passed", "fail": "failed"}.get(assessment["result"], "unknown")
        scope = assessment.get("scope", {})
        raw = next(
            (item["violations"] for item in violations if item["assessment_ref"] == rule.rule_ref),
            [],
        )
        evidence = [
            {key: value for key, value in item.items() if key != "value"} for item in raw[:20]
        ]
        result_rows.append(
            {
                "id": uuid.uuid4(),
                "evaluation_id": evaluation_id,
                "rule_id": definition["rule_id"],
                "rule_revision": definition["revision"],
                "rule_type": definition["rule_type"],
                "severity": definition["severity"],
                "outcome": outcome,
                "evaluated_rows": int(
                    scope.get("evaluated_count", scope.get("evaluated_rows", 0)) or 0
                ),
                "violation_count": scope.get("violation_count") if outcome != "unknown" else None,
                "coverage": "complete"
                if scope.get("measurement_basis") == "exact"
                else "incomplete",
                "evidence": evidence,
                "created_at": datetime.now(UTC),
            }
        )
    final = (
        "unknown"
        if error
        else "failed"
        if any(item["outcome"] == "failed" for item in result_rows)
        else "unknown"
        if any(item["outcome"] == "unknown" for item in result_rows)
        else "passed"
    )
    with engine.begin() as connection:
        for item in result_rows:
            connection.execute(insert(quality_evaluation_results).values(**item))
        connection.execute(
            quality_evaluations.update()
            .where(quality_evaluations.c.id == evaluation_id)
            .values(
                status="failed" if error else "succeeded",
                outcome=final,
                completed_at=datetime.now(UTC),
            )
        )
    return {"id": evaluation_id, "status": "failed" if error else "succeeded", "outcome": final}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/evaluations", response_model=EvaluationHistoryResponse)
def evaluation_history(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(quality_evaluations)
                .where(quality_evaluations.c.project_id == project_id)
                .order_by(quality_evaluations.c.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/evaluations/{evaluation_id}", response_model=EvaluationDetailResponse)
def evaluation_detail(
    workspace_id: uuid.UUID, project_id: uuid.UUID, evaluation_id: uuid.UUID, request: Request
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(quality_evaluations).where(
                    quality_evaluations.c.id == evaluation_id,
                    quality_evaluations.c.project_id == project_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Quality evaluation not found")
        results = (
            connection.execute(
                select(quality_evaluation_results)
                .where(quality_evaluation_results.c.evaluation_id == evaluation_id)
                .order_by(quality_evaluation_results.c.created_at)
            )
            .mappings()
            .all()
        )
    return {"evaluation": dict(row), "results": [dict(item) for item in results]}


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/evaluations/{evaluation_id}/results/{rule_id}/violations",
    response_model=ViolationPageResponse,
)
def rule_violations(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    evaluation_id: uuid.UUID,
    rule_id: uuid.UUID,
    request: Request,
    limit: int = Query(20, ge=1, le=20),
    offset: int = Query(0, ge=0),
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        evaluation = connection.execute(
            select(quality_evaluations.c.id).where(
                quality_evaluations.c.id == evaluation_id,
                quality_evaluations.c.project_id == project_id,
            )
        ).scalar_one_or_none()
        if evaluation is None:
            raise HTTPException(404, "Quality evaluation not found")
        row = (
            connection.execute(
                select(quality_evaluation_results).where(
                    quality_evaluation_results.c.evaluation_id == evaluation_id,
                    quality_evaluation_results.c.rule_id == rule_id,
                )
            )
            .mappings()
            .one_or_none()
        )
    return {
        "items": [] if row is None else row["evidence"][offset : offset + limit],
        "limit": limit,
        "offset": offset,
        "bounded": True,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/datasets/{dataset_id}/summary",
    response_model=DatasetQualitySummaryResponse,
)
def dataset_quality_summary(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    dataset_id: uuid.UUID,
    request: Request,
    limit: int = Query(20, ge=1, le=100),
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        linked = connection.execute(
            select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.dataset_id == dataset_id,
            )
        ).scalar_one_or_none()
        if linked is None:
            raise HTTPException(404, "Project dataset not found")
        rows = (
            connection.execute(
                select(quality_evaluations)
                .join(assets, assets.c.id == quality_evaluations.c.asset_id)
                .where(
                    quality_evaluations.c.project_id == project_id,
                    assets.c.dataset_id == dataset_id,
                )
                .order_by(quality_evaluations.c.created_at.desc())
                .limit(limit)
            )
            .mappings()
            .all()
        )
    return {
        "items": [dict(row) for row in rows],
        "limit": limit,
        "sampled": True,
        "exact_dataset_statistics": False,
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/comparisons/{left_id}/{right_id}",
    response_model=EvaluationComparisonResponse,
)
def compare_evaluations(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    left_id: uuid.UUID,
    right_id: uuid.UUID,
    request: Request,
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        evaluations = (
            connection.execute(
                select(quality_evaluations).where(
                    quality_evaluations.c.project_id == project_id,
                    quality_evaluations.c.id.in_([left_id, right_id]),
                )
            )
            .mappings()
            .all()
        )
        if len(evaluations) != 2:
            raise HTTPException(404, "Quality evaluation not found")
        results = (
            connection.execute(
                select(quality_evaluation_results).where(
                    quality_evaluation_results.c.evaluation_id.in_([left_id, right_id])
                )
            )
            .mappings()
            .all()
        )
    grouped = {
        identity: {row["rule_id"]: row for row in results if row["evaluation_id"] == identity}
        for identity in (left_id, right_id)
    }
    items = []
    for rule_id in sorted(grouped[left_id].keys() | grouped[right_id].keys(), key=str):
        before, after = grouped[left_id].get(rule_id), grouped[right_id].get(rule_id)
        comparable = bool(
            before
            and after
            and before["rule_revision"] == after["rule_revision"]
            and before["rule_type"] == after["rule_type"]
            and before["coverage"] == after["coverage"] == "complete"
            and before["evaluated_rows"] > 0
            and after["evaluated_rows"] > 0
            and before["violation_count"] is not None
            and after["violation_count"] is not None
        )
        left_rate: float | None = None
        right_rate: float | None = None
        if comparable and before is not None and after is not None:
            left_rate = before["violation_count"] / before["evaluated_rows"]
            right_rate = after["violation_count"] / after["evaluated_rows"]
        items.append(
            {
                "rule_id": rule_id,
                "comparable": comparable,
                "reason": None
                if comparable
                else "missing_or_incompatible_revision_scope_or_coverage",
                "before_revision": before["rule_revision"] if before else None,
                "after_revision": after["rule_revision"] if after else None,
                "before_scope": before["rule_type"] if before else None,
                "after_scope": after["rule_type"] if after else None,
                "before_coverage": before["coverage"] if before else None,
                "after_coverage": after["coverage"] if after else None,
                "before_assessed_rows": before["evaluated_rows"] if before else None,
                "after_assessed_rows": after["evaluated_rows"] if after else None,
                "before_violation_rate": left_rate,
                "after_violation_rate": right_rate,
                "change": None
                if left_rate is None or right_rate is None
                else "improved"
                if right_rate < left_rate
                else "deteriorated"
                if right_rate > left_rate
                else "unchanged",
            }
        )
    return {"items": items}


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/schema-drift/{before_id}/{after_id}",
    response_model=SchemaDriftResponse,
)
def schema_drift(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    before_id: uuid.UUID,
    after_id: uuid.UUID,
    request: Request,
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        before, after = (
            _asset_in_project(connection, project_id, before_id),
            _asset_in_project(connection, project_id, after_id),
        )
    if before is None or after is None:
        raise HTTPException(404, "Registered project asset not found")
    return {
        "before_asset_id": before_id,
        "after_asset_id": after_id,
        "drift": _compare_schemas(_schema_evidence(before), _schema_evidence(after)),
    }


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/acceptance-eligibility/{asset_id}/{evaluation_id}",
    response_model=AcceptanceEligibilityResponse,
)
def acceptance_eligibility(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    asset_id: uuid.UUID,
    evaluation_id: uuid.UUID,
    request: Request,
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        asset = _asset_in_project(connection, project_id, asset_id)
        evaluation = (
            connection.execute(
                select(quality_evaluations).where(
                    quality_evaluations.c.id == evaluation_id,
                    quality_evaluations.c.project_id == project_id,
                    quality_evaluations.c.asset_id == asset_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        rows = (
            connection.execute(
                select(quality_evaluation_results).where(
                    quality_evaluation_results.c.evaluation_id == evaluation_id
                )
            )
            .mappings()
            .all()
            if evaluation
            else []
        )
    reasons = []
    if asset is None:
        raise HTTPException(404, "Registered project asset not found")
    if evaluation is None:
        raise HTTPException(404, "Quality evaluation not found")
    if evaluation["status"] != "succeeded":
        reasons.append("evaluation_not_succeeded")
    if evaluation["input_checksum"] != (asset["integrity"] or {}).get("observed_sha256"):
        reasons.append("asset_checksum_changed")
    if not rows or any(
        row["outcome"] != "passed" or row["coverage"] != "complete" or row["evaluated_rows"] <= 0
        for row in rows
    ):
        reasons.append("quality_evidence_incomplete_or_not_passing")
    return {"eligible": not reasons, "reasons": reasons, "automatic_decision": False}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/acceptance-decisions", status_code=201,
    response_model=AcceptanceDecisionResponse,
)
def create_acceptance_decision(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: AcceptanceDecisionInput, request: Request
):
    actor = _project(request, workspace_id, project_id)
    now, identity = datetime.now(UTC), uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        if body.decision == "accepted" and "project:update" not in scoped_permissions(
            connection, actor, "project", str(project_id)
        ):
            raise HTTPException(403, "Project update permission required")
        asset = _asset_in_project(connection, project_id, body.asset_id)
        evaluation = (
            connection.execute(
                select(quality_evaluations).where(
                    quality_evaluations.c.id == body.evaluation_id,
                    quality_evaluations.c.project_id == project_id,
                    quality_evaluations.c.asset_id == body.asset_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if asset is None or evaluation is None:
            raise HTTPException(404, "Asset or evaluation not found in project")
        evidence = (
            connection.execute(
                select(quality_evaluation_results).where(
                    quality_evaluation_results.c.evaluation_id == body.evaluation_id
                )
            )
            .mappings()
            .all()
        )
        if body.decision == "accepted" and (
            evaluation["status"] != "succeeded"
            or evaluation["input_checksum"] != (asset["integrity"] or {}).get("observed_sha256")
            or not evidence
            or any(
                item["outcome"] != "passed"
                or item["coverage"] != "complete"
                or item["evaluated_rows"] <= 0
                for item in evidence
            )
        ):
            raise HTTPException(422, "Incomplete, stale or failing evidence cannot be accepted")
        connection.execute(
            insert(quality_acceptance_decisions).values(
                id=identity,
                project_id=project_id,
                asset_id=body.asset_id,
                asset_checksum=(asset["integrity"] or {}).get("observed_sha256", ""),
                evaluation_id=body.evaluation_id,
                policy_ref=body.policy_ref,
                policy_revision=body.policy_revision,
                decision=body.decision,
                reason=body.reason,
                actor_id=actor,
                created_at=now,
            )
        )
    return {"id": identity, "decision": body.decision, "created_at": now}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/acceptance-decisions", response_model=AcceptanceHistoryResponse)
def acceptance_history(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    request: Request,
    asset_id: uuid.UUID | None = None,
):
    _project(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        query = (
            select(quality_acceptance_decisions)
            .where(quality_acceptance_decisions.c.project_id == project_id)
            .order_by(quality_acceptance_decisions.c.created_at.desc())
        )
        if asset_id is not None:
            query = query.where(quality_acceptance_decisions.c.asset_id == asset_id)
        rows = connection.execute(query).mappings().all()
    return {"items": [dict(row) for row in rows]}
