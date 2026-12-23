"""Project-scoped reusable declarative quality rule management."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, select, update

from dataris.quality import SUPPORTED_RULES
from dataris.registry import assets, project_datasets

from .catalog import _authorized_project
from .identity import (
    quality_rule_revisions,
    quality_rule_set_assignments,
    quality_rule_set_revisions,
    quality_rule_sets,
    quality_rules,
)

router = APIRouter(prefix="/api/v1")


def authenticate_request(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(authenticate_request))

RULE_CAPABILITIES: dict[str, dict[str, Any]] = {
    "required": {
        "scope": "column",
        "parameters": {},
        "types": ["any"],
        "constraints": {"threshold": False},
    },
    "missing_threshold": {
        "scope": "column",
        "parameters": {"max_ratio": {"type": "number", "minimum": 0, "maximum": 1}},
        "types": ["any"],
        "constraints": {"threshold": False},
    },
    "type": {
        "scope": "column",
        "parameters": {
            "type": {"enum": ["integer", "number", "string", "boolean", "object", "array"]}
        },
        "types": ["any"],
        "constraints": {"threshold": False},
    },
    "unique": {
        "scope": "column",
        "parameters": {},
        "types": ["any"],
        "constraints": {"threshold": False},
    },
    "allowed_values": {
        "scope": "column",
        "parameters": {"values": {"type": "array", "min_items": 1}},
        "types": ["any"],
        "constraints": {"threshold": False},
    },
    "numeric_range": {
        "scope": "column",
        "parameters": {
            "minimum": {"type": "number", "optional": True},
            "maximum": {"type": "number", "optional": True},
        },
        "types": ["integer", "number"],
        "constraints": {"threshold": False},
    },
    "temporal_range": {
        "scope": "column",
        "parameters": {
            "minimum": {"type": "string", "optional": True},
            "maximum": {"type": "string", "optional": True},
        },
        "types": ["string", "date", "datetime"],
        "constraints": {"threshold": False},
    },
    "pattern": {
        "scope": "column",
        "parameters": {"pattern": {"type": "string", "max_length": 512}},
        "types": ["string"],
        "constraints": {"threshold": False},
    },
    "record_count": {
        "scope": "dataset",
        "parameters": {
            "minimum": {"type": "integer", "optional": True},
            "maximum": {"type": "integer", "optional": True},
        },
        "types": [],
        "constraints": {"threshold": False},
    },
}
for _kind in sorted(SUPPORTED_RULES - RULE_CAPABILITIES.keys()):
    RULE_CAPABILITIES[_kind] = {
        "scope": "dataset",
        "parameters": {},
        "types": [],
        "constraints": {"threshold": False},
    }


class RuleDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    rule_type: str
    scope: Literal["column", "dataset"]
    column_name: str | None = Field(default=None, max_length=255)
    severity: Literal["info", "warning", "error", "critical"] = "error"
    parameters: dict[str, Any] = Field(default_factory=dict)
    threshold: dict[str, Any] | None = None
    enabled: bool = True


class RuleSetDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    enabled: bool = True
    bindings: list[dict[str, Any]]


class QualityCapabilitiesResponse(BaseModel):
    items: list[dict[str, Any]]


class QualityRuleMutationResponse(BaseModel):
    id: uuid.UUID
    revision: int | None = None
    fingerprint: str | None = None
    archived: bool | None = None


class QualityRuleListResponse(BaseModel):
    items: list[dict[str, Any]]


class QualityRuleDetailResponse(BaseModel):
    rule: dict[str, Any]
    revision: dict[str, Any]


class QualityRuleSetDetailResponse(BaseModel):
    rule_set: dict[str, Any]
    revision: dict[str, Any]


class QualityAssignmentResponse(BaseModel):
    id: uuid.UUID
    rule_set_id: uuid.UUID
    revision: int
    dataset_id: uuid.UUID | None
    asset_id: uuid.UUID | None


class QualityValidationResponse(BaseModel):
    valid: bool
    errors: list[dict[str, Any]]


def _authorized(
    request: Request,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    permission: str = "project:read",
) -> uuid.UUID:
    actor = uuid.UUID(str(request.state.session["user_id"]))
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, permission)
    return actor


def _fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _validate_rule(
    rule: dict[str, Any], *, schema: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    kind, scope, params = rule["rule_type"], rule["scope"], rule["parameters"]
    capability = RULE_CAPABILITIES.get(kind)
    if capability is None or kind not in {
        "required",
        "missing_threshold",
        "type",
        "unique",
        "allowed_values",
        "numeric_range",
        "temporal_range",
        "pattern",
        "record_count",
    }:
        return [{"code": "unsupported_rule_type", "rule_type": kind}]
    if capability["scope"] != scope:
        errors.append({"code": "invalid_scope", "rule_type": kind, "scope": scope})
    if (scope == "column") != bool(rule.get("column_name")):
        errors.append({"code": "column_scope_mismatch", "column": rule.get("column_name")})
    allowed = capability["parameters"]
    for key in params:
        if key not in allowed:
            errors.append(
                {
                    "code": "unsupported_parameter",
                    "rule_type": kind,
                    "parameter": key,
                    "column": rule.get("column_name"),
                }
            )
    for key, spec in allowed.items():
        if key not in params:
            if not spec.get("optional"):
                errors.append(
                    {
                        "code": "missing_parameter",
                        "rule_type": kind,
                        "parameter": key,
                        "column": rule.get("column_name"),
                    }
                )
            continue
        value = params[key]
        if (
            "enum" in spec
            and value not in spec["enum"]
            or spec.get("type") == "number"
            and (not isinstance(value, (int, float)) or isinstance(value, bool))
            or spec.get("type") == "string"
            and (not isinstance(value, str) or len(value) > spec.get("max_length", 10000))
            or spec.get("type") == "array"
            and (not isinstance(value, list) or len(value) < spec.get("min_items", 0))
        ):
            errors.append(
                {
                    "code": "invalid_parameter",
                    "rule_type": kind,
                    "parameter": key,
                    "column": rule.get("column_name"),
                }
            )
    if kind == "pattern" and isinstance(params.get("pattern"), str):
        try:
            re.compile(params["pattern"])
        except re.error:
            errors.append(
                {
                    "code": "invalid_pattern",
                    "rule_type": kind,
                    "parameter": "pattern",
                    "column": rule.get("column_name"),
                }
            )
    if kind in {"numeric_range", "temporal_range", "record_count"}:
        low, high = params.get("minimum"), params.get("maximum")
        if low is not None and high is not None and low > high:
            errors.append(
                {
                    "code": "invalid_range",
                    "rule_type": kind,
                    "parameter": "maximum",
                    "column": rule.get("column_name"),
                }
            )
    if rule.get("threshold") is not None:
        errors.append(
            {"code": "unsupported_threshold", "rule_type": kind, "column": rule.get("column_name")}
        )
    if schema is not None and rule.get("column_name"):
        fields = schema.get("fields") if isinstance(schema, dict) else None
        field = next((f for f in fields or [] if f.get("name") == rule["column_name"]), None)
        if field is None:
            errors.append(
                {"code": "column_not_found", "rule_type": kind, "column": rule["column_name"]}
            )
        elif field.get("type") not in capability["types"] and "any" not in capability["types"]:
            errors.append(
                {
                    "code": "schema_type_mismatch",
                    "rule_type": kind,
                    "column": rule["column_name"],
                    "actual_type": field.get("type"),
                }
            )
    return errors


def _insert_rule_revision(
    connection: Any,
    rule_id: uuid.UUID,
    revision: int,
    value: dict[str, Any],
    actor: uuid.UUID,
    now: datetime,
) -> None:
    body = {
        key: value[key]
        for key in ("rule_type", "scope", "column_name", "severity", "parameters", "threshold")
    }
    connection.execute(
        insert(quality_rule_revisions).values(
            id=uuid.uuid4(),
            rule_id=rule_id,
            revision=revision,
            **body,
            fingerprint=_fingerprint(body),
            created_by=actor,
            created_at=now,
        )
    )


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/capabilities", response_model=QualityCapabilitiesResponse)
def capabilities(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    _authorized(request, workspace_id, project_id)
    return {
        "items": [
            {
                "id": key,
                "available": key
                in {
                    "required",
                    "missing_threshold",
                    "type",
                    "unique",
                    "allowed_values",
                    "numeric_range",
                    "temporal_range",
                    "pattern",
                    "record_count",
                },
                **value,
            }
            for key, value in sorted(RULE_CAPABILITIES.items())
        ]
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/quality/rules", status_code=201, response_model=QualityRuleMutationResponse)
def create_rule(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: RuleDefinition, request: Request
):
    actor = _authorized(request, workspace_id, project_id, "project:update")
    value = body.model_dump()
    errors = _validate_rule(value)
    if errors:
        raise HTTPException(422, detail={"errors": errors})
    now, rule_id = datetime.now(UTC), uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        connection.execute(
            insert(quality_rules).values(
                id=rule_id,
                project_id=project_id,
                name=body.name,
                description=body.description,
                current_revision=1,
                enabled=body.enabled,
                created_by=actor,
                updated_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
        _insert_rule_revision(connection, rule_id, 1, value, actor, now)
    return {
        "id": rule_id,
        "revision": 1,
        "fingerprint": _fingerprint(
            {
                key: value[key]
                for key in (
                    "rule_type",
                    "scope",
                    "column_name",
                    "severity",
                    "parameters",
                    "threshold",
                )
            }
        ),
    }


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/rules", response_model=QualityRuleListResponse)
def list_rules(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    _authorized(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(quality_rules)
                .where(
                    quality_rules.c.project_id == project_id, quality_rules.c.archived_at.is_(None)
                )
                .order_by(quality_rules.c.name)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows]}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/rules/{rule_id}", response_model=QualityRuleDetailResponse)
def get_rule(workspace_id: uuid.UUID, project_id: uuid.UUID, rule_id: uuid.UUID, request: Request):
    _authorized(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(quality_rules).where(
                    quality_rules.c.id == rule_id, quality_rules.c.project_id == project_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Quality rule not found")
        revision = (
            connection.execute(
                select(quality_rule_revisions).where(
                    quality_rule_revisions.c.rule_id == rule_id,
                    quality_rule_revisions.c.revision == row["current_revision"],
                )
            )
            .mappings()
            .one()
        )
    return {"rule": dict(row), "revision": dict(revision)}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/rules/{rule_id}/history", response_model=QualityRuleListResponse)
def rule_history(
    workspace_id: uuid.UUID, project_id: uuid.UUID, rule_id: uuid.UUID, request: Request
):
    _authorized(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        exists = connection.execute(
            select(quality_rules.c.id).where(
                quality_rules.c.id == rule_id, quality_rules.c.project_id == project_id
            )
        ).scalar_one_or_none()
        if exists is None:
            raise HTTPException(404, "Quality rule not found")
        rows = (
            connection.execute(
                select(quality_rule_revisions)
                .where(quality_rule_revisions.c.rule_id == rule_id)
                .order_by(quality_rule_revisions.c.revision)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows]}


@router.put("/workspaces/{workspace_id}/projects/{project_id}/quality/rules/{rule_id}", response_model=QualityRuleMutationResponse)
def revise_rule(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    rule_id: uuid.UUID,
    body: RuleDefinition,
    request: Request,
):
    actor = _authorized(request, workspace_id, project_id, "project:update")
    value = body.model_dump()
    errors = _validate_rule(value)
    if errors:
        raise HTTPException(422, detail={"errors": errors})
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(quality_rules)
                .where(
                    quality_rules.c.id == rule_id,
                    quality_rules.c.project_id == project_id,
                    quality_rules.c.archived_at.is_(None),
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Quality rule not found")
        revision = row["current_revision"] + 1
        _insert_rule_revision(connection, rule_id, revision, value, actor, now)
        connection.execute(
            update(quality_rules)
            .where(quality_rules.c.id == rule_id)
            .values(
                name=body.name,
                description=body.description,
                enabled=body.enabled,
                current_revision=revision,
                updated_by=actor,
                updated_at=now,
            )
        )
    return {"id": rule_id, "revision": revision}


@router.post("/workspaces/{workspace_id}/projects/{project_id}/quality/rules/{rule_id}/archive", response_model=QualityRuleMutationResponse)
def archive_rule(
    workspace_id: uuid.UUID, project_id: uuid.UUID, rule_id: uuid.UUID, request: Request
):
    actor = _authorized(request, workspace_id, project_id, "project:update")
    with request.app.state.engine.begin() as connection:
        changed = connection.execute(
            update(quality_rules)
            .where(
                quality_rules.c.id == rule_id,
                quality_rules.c.project_id == project_id,
                quality_rules.c.archived_at.is_(None),
            )
            .values(
                archived_at=datetime.now(UTC),
                enabled=False,
                updated_by=actor,
                updated_at=datetime.now(UTC),
            )
        )
        if changed.rowcount != 1:
            raise HTTPException(404, "Quality rule not found")
    return {"id": rule_id, "archived": True}


@router.post("/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets", status_code=201, response_model=QualityRuleMutationResponse)
def create_rule_set(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: RuleSetDefinition, request: Request
):
    actor = _authorized(request, workspace_id, project_id, "project:update")
    errors = validate_rule_set(request.app.state.engine.connect, project_id, body.bindings)
    if errors:
        raise HTTPException(422, detail={"errors": errors})
    now, set_id = datetime.now(UTC), uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        connection.execute(
            insert(quality_rule_sets).values(
                id=set_id,
                project_id=project_id,
                name=body.name,
                description=body.description,
                current_revision=1,
                enabled=body.enabled,
                created_by=actor,
                updated_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
        content = {"bindings": body.bindings}
        connection.execute(
            insert(quality_rule_set_revisions).values(
                id=uuid.uuid4(),
                rule_set_id=set_id,
                revision=1,
                bindings=body.bindings,
                fingerprint=_fingerprint(content),
                created_by=actor,
                created_at=now,
            )
        )
    return {"id": set_id, "revision": 1}


def validate_rule_set(
    connection_factory: Any,
    project_id: uuid.UUID,
    bindings: list[dict[str, Any]],
    subject_schema: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    seen: set[uuid.UUID] = set()
    with connection_factory() as connection:
        for binding in bindings:
            try:
                rule_id, revision = uuid.UUID(str(binding["rule_id"])), int(binding["revision"])
            except (KeyError, ValueError, TypeError):
                errors.append({"code": "invalid_rule_binding"})
                continue
            if rule_id in seen:
                errors.append({"code": "duplicate_rule_binding", "rule_id": str(rule_id)})
            seen.add(rule_id)
            row = (
                connection.execute(
                    select(quality_rules, quality_rule_revisions)
                    .join(
                        quality_rule_revisions,
                        quality_rule_revisions.c.rule_id == quality_rules.c.id,
                    )
                    .where(
                        quality_rules.c.id == rule_id,
                        quality_rules.c.project_id == project_id,
                        quality_rules.c.archived_at.is_(None),
                        quality_rule_revisions.c.revision == revision,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                errors.append(
                    {
                        "code": "rule_revision_unavailable",
                        "rule_id": str(rule_id),
                        "revision": revision,
                    }
                )
                continue
            if not row["enabled"]:
                errors.append(
                    {"code": "rule_disabled", "rule_id": str(rule_id), "revision": revision}
                )
            raw = {
                "rule_type": row["rule_type"],
                "scope": row["scope"],
                "column_name": row["column_name"],
                "severity": row["severity"],
                "parameters": row["parameters"],
                "threshold": row["threshold"],
            }
            errors.extend(
                {**error, "rule_id": str(rule_id), "revision": revision}
                for error in _validate_rule(raw, schema=subject_schema)
            )
    return errors


@router.post("/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets/validate", response_model=QualityValidationResponse)
def validate_set(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: RuleSetDefinition, request: Request
):
    _authorized(request, workspace_id, project_id)
    errors = validate_rule_set(request.app.state.engine.connect, project_id, body.bindings)
    return {"valid": not errors, "errors": errors}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets", response_model=QualityRuleListResponse)
def list_rule_sets(workspace_id: uuid.UUID, project_id: uuid.UUID, request: Request):
    _authorized(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        rows = (
            connection.execute(
                select(quality_rule_sets)
                .where(
                    quality_rule_sets.c.project_id == project_id,
                    quality_rule_sets.c.archived_at.is_(None),
                )
                .order_by(quality_rule_sets.c.name)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows]}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets/{rule_set_id}", response_model=QualityRuleSetDetailResponse)
def get_rule_set(
    workspace_id: uuid.UUID, project_id: uuid.UUID, rule_set_id: uuid.UUID, request: Request
):
    _authorized(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(quality_rule_sets).where(
                    quality_rule_sets.c.id == rule_set_id,
                    quality_rule_sets.c.project_id == project_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Quality rule set not found")
        revision = (
            connection.execute(
                select(quality_rule_set_revisions).where(
                    quality_rule_set_revisions.c.rule_set_id == rule_set_id,
                    quality_rule_set_revisions.c.revision == row["current_revision"],
                )
            )
            .mappings()
            .one()
        )
    return {"rule_set": dict(row), "revision": dict(revision)}


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets/{rule_set_id}/history",
    response_model=QualityRuleListResponse,
)
def rule_set_history(
    workspace_id: uuid.UUID, project_id: uuid.UUID, rule_set_id: uuid.UUID, request: Request
):
    _authorized(request, workspace_id, project_id)
    with request.app.state.engine.begin() as connection:
        exists = connection.execute(
            select(quality_rule_sets.c.id).where(
                quality_rule_sets.c.id == rule_set_id, quality_rule_sets.c.project_id == project_id
            )
        ).scalar_one_or_none()
        if exists is None:
            raise HTTPException(404, "Quality rule set not found")
        rows = (
            connection.execute(
                select(quality_rule_set_revisions)
                .where(quality_rule_set_revisions.c.rule_set_id == rule_set_id)
                .order_by(quality_rule_set_revisions.c.revision)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows]}


@router.put("/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets/{rule_set_id}", response_model=QualityRuleMutationResponse)
def revise_rule_set(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    rule_set_id: uuid.UUID,
    body: RuleSetDefinition,
    request: Request,
):
    actor = _authorized(request, workspace_id, project_id, "project:update")
    errors = validate_rule_set(request.app.state.engine.connect, project_id, body.bindings)
    if errors:
        raise HTTPException(422, detail={"errors": errors})
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        row = (
            connection.execute(
                select(quality_rule_sets)
                .where(
                    quality_rule_sets.c.id == rule_set_id,
                    quality_rule_sets.c.project_id == project_id,
                    quality_rule_sets.c.archived_at.is_(None),
                )
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise HTTPException(404, "Quality rule set not found")
        revision = row["current_revision"] + 1
        connection.execute(
            insert(quality_rule_set_revisions).values(
                id=uuid.uuid4(),
                rule_set_id=rule_set_id,
                revision=revision,
                bindings=body.bindings,
                fingerprint=_fingerprint({"bindings": body.bindings}),
                created_by=actor,
                created_at=now,
            )
        )
        connection.execute(
            update(quality_rule_sets)
            .where(quality_rule_sets.c.id == rule_set_id)
            .values(
                name=body.name,
                description=body.description,
                enabled=body.enabled,
                current_revision=revision,
                updated_by=actor,
                updated_at=now,
            )
        )
    return {"id": rule_set_id, "revision": revision}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets/{rule_set_id}/archive",
    response_model=QualityRuleMutationResponse,
)
def archive_rule_set(
    workspace_id: uuid.UUID, project_id: uuid.UUID, rule_set_id: uuid.UUID, request: Request
):
    actor = _authorized(request, workspace_id, project_id, "project:update")
    with request.app.state.engine.begin() as connection:
        changed = connection.execute(
            update(quality_rule_sets)
            .where(
                quality_rule_sets.c.id == rule_set_id,
                quality_rule_sets.c.project_id == project_id,
                quality_rule_sets.c.archived_at.is_(None),
            )
            .values(
                archived_at=datetime.now(UTC),
                enabled=False,
                updated_by=actor,
                updated_at=datetime.now(UTC),
            )
        )
        if changed.rowcount != 1:
            raise HTTPException(404, "Quality rule set not found")
    return {"id": rule_set_id, "archived": True}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/quality/rule-sets/{rule_set_id}/assign",
    response_model=QualityAssignmentResponse,
)
def assign_rule_set(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    rule_set_id: uuid.UUID,
    request: Request,
    dataset_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
    revision: int | None = None,
):
    actor = _authorized(request, workspace_id, project_id, "project:update")
    if (dataset_id is None) == (asset_id is None):
        raise HTTPException(422, detail={"errors": [{"code": "one_subject_required"}]})
    with request.app.state.engine.begin() as connection:
        rule_set = (
            connection.execute(
                select(quality_rule_sets).where(
                    quality_rule_sets.c.id == rule_set_id,
                    quality_rule_sets.c.project_id == project_id,
                    quality_rule_sets.c.archived_at.is_(None),
                    quality_rule_sets.c.enabled.is_(True),
                )
            )
            .mappings()
            .one_or_none()
        )
        if rule_set is None:
            raise HTTPException(404, "Quality rule set not found")
        selected_revision = revision or rule_set["current_revision"]
        if dataset_id is not None:
            authorized = connection.execute(
                select(project_datasets.c.dataset_id).where(
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.dataset_id == dataset_id,
                    project_datasets.c.enabled.is_(True),
                )
            ).scalar_one_or_none()
            subject_schema = None
        else:
            asset_row = (
                connection.execute(
                    select(assets.c.dataset_id, assets.c.metadata)
                    .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                    .where(
                        assets.c.id == asset_id,
                        assets.c.state == "finalized",
                        project_datasets.c.project_id == project_id,
                        project_datasets.c.enabled.is_(True),
                    )
                )
                .mappings()
                .one_or_none()
            )
            authorized = asset_row["dataset_id"] if asset_row else None
            subject_schema = (
                asset_row["metadata"].get("schema")
                if asset_row and isinstance(asset_row["metadata"], dict)
                else None
            )
        if authorized is None:
            raise HTTPException(404, "Registered project dataset or asset not found")
        rev = connection.execute(
            select(quality_rule_set_revisions.c.bindings).where(
                quality_rule_set_revisions.c.rule_set_id == rule_set_id,
                quality_rule_set_revisions.c.revision == selected_revision,
            )
        ).scalar_one_or_none()
        if rev is None:
            raise HTTPException(404, "Rule set revision not found")
        errors = validate_rule_set(
            request.app.state.engine.connect, project_id, rev, subject_schema
        )
        if errors:
            raise HTTPException(422, detail={"errors": errors})
        assignment_id = uuid.uuid4()
        connection.execute(
            insert(quality_rule_set_assignments).values(
                id=assignment_id,
                project_id=project_id,
                rule_set_id=rule_set_id,
                rule_set_revision=selected_revision,
                dataset_id=dataset_id,
                asset_id=asset_id,
                created_by=actor,
                created_at=datetime.now(UTC),
            )
        )
    return {
        "id": assignment_id,
        "rule_set_id": rule_set_id,
        "revision": selected_revision,
        "dataset_id": dataset_id,
        "asset_id": asset_id,
    }
