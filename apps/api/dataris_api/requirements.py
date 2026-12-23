"""Project-scoped requirements and reviewed dataset coverage."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert

from dataris.registry import Registry, project_datasets, project_sources

from .catalog import _authorized_project
from .identity import audit, identity_metadata
from .transformations import _authenticate

router = APIRouter(prefix="/api/v1", dependencies=[Depends(_authenticate)])
metadata = identity_metadata
requirements = Table(
    "data_requirements",
    metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("identifier", String(128), nullable=False),
    Column("version", Integer, nullable=False),
    Column("description", String(4000), nullable=False),
    Column("priority", String(16), nullable=False),
    Column("owner", String(255), nullable=False),
    Column("status", String(16), nullable=False),
    Column("acceptance_criteria", JSONB, nullable=False),
    Column("information_need", JSONB, nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("id", "project_id", name="uq_data_requirement_project"),
)
source_candidates = Table(
    "source_candidates",
    metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("project_id", Uuid(as_uuid=True), nullable=False),
    Column("name", String(255), nullable=False),
    Column("description", String(4000), nullable=False),
    Column("publisher", String(255)),
    Column("dataset_name", String(255)),
    Column("evidence", JSONB, nullable=False),
    Column("access_conditions", String(4000), nullable=False),
    Column("license", String(255)),
    Column("limitations", JSONB, nullable=False),
    Column("status", String(16), nullable=False),
    Column("canonical_source_id", Uuid(as_uuid=True)),
    Column("canonical_dataset_id", Uuid(as_uuid=True)),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("reviewed_by", Uuid(as_uuid=True)),
    Column("review_decision", String(4000)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("reviewed_at", DateTime(timezone=True)),
)
requirement_candidates = Table(
    "requirement_source_candidates",
    metadata,
    Column("requirement_id", Uuid(as_uuid=True), primary_key=True),
    Column("project_id", Uuid(as_uuid=True), nullable=False),
    Column("candidate_id", Uuid(as_uuid=True), primary_key=True),
)
mappings = Table(
    "requirement_dataset_mappings",
    metadata,
    Column("requirement_id", Uuid(as_uuid=True), primary_key=True),
    Column("project_id", Uuid(as_uuid=True), nullable=False),
    Column("dataset_id", Uuid(as_uuid=True), primary_key=True),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
source_mappings = Table(
    "requirement_source_mappings",
    metadata,
    Column("requirement_id", Uuid(as_uuid=True), primary_key=True),
    Column("project_id", Uuid(as_uuid=True), nullable=False),
    Column("source_id", Uuid(as_uuid=True), primary_key=True),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
coverage_reviews = Table(
    "requirement_coverage_reviews",
    metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("requirement_id", Uuid(as_uuid=True), nullable=False),
    Column("project_id", Uuid(as_uuid=True), nullable=False),
    Column("status", String(16), nullable=False),
    Column("evidence", JSONB, nullable=False),
    Column("decision", String(4000), nullable=False),
    Column("reviewed_by", Uuid(as_uuid=True), nullable=False),
    Column("reviewed_at", DateTime(timezone=True), nullable=False),
)


class RequirementInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=4000)
    priority: Literal["low", "normal", "high", "critical"] = "normal"
    owner: str = Field(min_length=1, max_length=255)
    acceptance_criteria: list[str] = Field(min_length=1)
    information_need: dict[str, Any]


class RequirementUpdate(RequirementInput):
    status: Literal["draft", "active", "fulfilled", "retired"]


class MappingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: uuid.UUID


class CoverageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["complete", "partial", "missing", "unknown"]
    evidence: list[dict[str, Any]] = Field(min_length=1)
    decision: str = Field(min_length=1, max_length=4000)


class CandidateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=4000)
    publisher: str | None = Field(default=None, max_length=255)
    dataset_name: str | None = Field(default=None, max_length=255)
    evidence: list[dict[str, Any]] = Field(min_length=1)
    access_conditions: str = Field(default="Unknown", max_length=4000)
    license: str | None = Field(default=None, max_length=255)
    limitations: list[str] = Field(default_factory=list)


class CandidateDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]
    review_decision: str = Field(min_length=1, max_length=4000)
    source_id: uuid.UUID | None = None
    dataset_id: uuid.UUID | None = None


class RequirementResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    identifier: str
    version: int
    description: str
    priority: Literal["low", "normal", "high", "critical"]
    owner: str
    status: Literal["draft", "active", "fulfilled", "retired"]
    acceptance_criteria: list[str]
    information_need: dict[str, Any]
    coverage: Any = "unknown"


class RequirementPage(BaseModel):
    items: list[RequirementResponse]
    limit: int
    offset: int


class CoverageResponse(BaseModel):
    requirement_id: uuid.UUID
    status: Literal["complete", "partial", "missing", "unknown"]
    evidence: list[dict[str, Any]]
    decision: str
    id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None


class CandidateResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str
    publisher: str | None
    dataset_name: str | None
    evidence: list[dict[str, Any]]
    access_conditions: str
    license: str | None
    limitations: list[str]
    status: Literal["pending", "approved", "rejected"]
    canonical_source_id: uuid.UUID | None
    canonical_dataset_id: uuid.UUID | None
    review_decision: str | None


def _record(row: Any, coverage: Any = None) -> dict[str, Any]:
    result = dict(row)
    result["coverage"] = coverage
    return result


@router.post("/workspaces/{workspace_id}/projects/{project_id}/requirements", status_code=201)
def create_requirement(
    workspace_id: uuid.UUID, project_id: uuid.UUID, body: RequirementInput, request: Request
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    now, identity = datetime.now(UTC), uuid.uuid4()
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        latest = connection.execute(
            select(requirements.c.version)
            .where(
                requirements.c.project_id == project_id,
                requirements.c.identifier == body.identifier,
            )
            .order_by(requirements.c.version.desc())
            .limit(1)
        ).scalar_one_or_none()
        values = {
            **body.model_dump(),
            "acceptance_criteria": body.acceptance_criteria,
            "id": identity,
            "project_id": project_id,
            "version": (latest or 0) + 1,
            "status": "draft",
            "created_by": actor,
            "created_at": now,
            "updated_at": now,
        }
        connection.execute(insert(requirements).values(**values))
        audit(
            connection,
            actor,
            "requirement.create",
            "succeeded",
            now,
            resource_type="data_requirement",
            resource_id=str(identity),
            scope_id=str(project_id),
        )
    return _record(values)


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/requirements",
    response_model=RequirementPage,
)
def list_requirements(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    request: Request,
    search: str | None = None,
    status: Literal["draft", "active", "fulfilled", "retired"] | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        query = select(requirements).where(requirements.c.project_id == project_id)
        if search:
            query = query.where(
                requirements.c.identifier.ilike(f"%{search}%")
                | requirements.c.description.ilike(f"%{search}%")
            )
        if status:
            query = query.where(requirements.c.status == status)
        rows = (
            connection.execute(
                query.order_by(requirements.c.identifier, requirements.c.version.desc())
                .limit(limit)
                .offset(offset)
            )
            .mappings()
            .all()
        )
        items = []
        for row in rows:
            latest = (
                connection.execute(
                    select(coverage_reviews)
                    .where(coverage_reviews.c.requirement_id == row["id"])
                    .order_by(coverage_reviews.c.reviewed_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            items.append(_record(row, dict(latest) if latest else "unknown"))
    return {"items": items, "limit": limit, "offset": offset}


@router.patch("/workspaces/{workspace_id}/projects/{project_id}/requirements/{requirement_id}")
def update_requirement(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    body: RequirementUpdate,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        result = connection.execute(
            update(requirements)
            .where(requirements.c.id == requirement_id, requirements.c.project_id == project_id)
            .values(**body.model_dump(), updated_at=datetime.now(UTC))
        )
        if not result.rowcount:
            raise HTTPException(404, "Requirement not found")
    return {"id": requirement_id, **body.model_dump()}


@router.put(
    "/workspaces/{workspace_id}/projects/{project_id}/requirements/{requirement_id}/datasets/{dataset_id}"
)
def map_dataset(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    dataset_id: uuid.UUID,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:associate")
        exists_req = connection.execute(
            select(requirements.c.id).where(
                requirements.c.id == requirement_id, requirements.c.project_id == project_id
            )
        ).scalar_one_or_none()
        exists_data = connection.execute(
            select(project_datasets.c.dataset_id).where(
                project_datasets.c.project_id == project_id,
                project_datasets.c.dataset_id == dataset_id,
                project_datasets.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if exists_req is None or exists_data is None:
            raise HTTPException(404, "Requirement or project dataset not found")
        connection.execute(
            pg_insert(mappings)
            .values(
                requirement_id=requirement_id,
                project_id=project_id,
                dataset_id=dataset_id,
                created_by=actor,
                created_at=datetime.now(UTC),
            )
            .on_conflict_do_nothing(index_elements=["requirement_id", "dataset_id"])
        )
    return {"requirement_id": requirement_id, "dataset_id": dataset_id, "status": "mapped"}


@router.put(
    "/workspaces/{workspace_id}/projects/{project_id}/requirements/{requirement_id}/sources/{source_id}"
)
def map_source(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    source_id: uuid.UUID,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:associate")
        valid = connection.execute(
            select(requirements.c.id)
            .join(
                project_sources,
                project_sources.c.project_id == requirements.c.project_id,
            )
            .where(
                requirements.c.id == requirement_id,
                requirements.c.project_id == project_id,
                project_sources.c.source_id == source_id,
                project_sources.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        if valid is None:
            raise HTTPException(404, "Requirement or project source not found")
        connection.execute(
            pg_insert(source_mappings)
            .values(
                requirement_id=requirement_id,
                project_id=project_id,
                source_id=source_id,
                created_by=actor,
                created_at=datetime.now(UTC),
            )
            .on_conflict_do_nothing(index_elements=["requirement_id", "source_id"])
        )
    return {"requirement_id": requirement_id, "source_id": source_id, "status": "mapped"}


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/requirements/{requirement_id}/coverage"
)
def review_coverage(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    body: CoverageInput,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        if (
            connection.execute(
                select(requirements.c.id).where(
                    requirements.c.id == requirement_id, requirements.c.project_id == project_id
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Requirement not found")
        values = {
            "id": uuid.uuid4(),
            "requirement_id": requirement_id,
            "project_id": project_id,
            **body.model_dump(),
            "reviewed_by": actor,
            "reviewed_at": now,
        }
        connection.execute(insert(coverage_reviews).values(**values))
        audit(
            connection,
            actor,
            "requirement.coverage.review",
            "succeeded",
            now,
            resource_type="data_requirement",
            resource_id=str(requirement_id),
            scope_id=str(project_id),
        )
    return values


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/requirements/{requirement_id}/coverage",
    response_model=CoverageResponse,
)
def get_coverage(
    workspace_id: uuid.UUID, project_id: uuid.UUID, requirement_id: uuid.UUID, request: Request
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        latest = (
            connection.execute(
                select(coverage_reviews)
                .where(
                    coverage_reviews.c.requirement_id == requirement_id,
                    coverage_reviews.c.project_id == project_id,
                )
                .order_by(coverage_reviews.c.reviewed_at.desc())
                .limit(1)
            )
            .mappings()
            .one_or_none()
        )
        if (
            connection.execute(
                select(requirements.c.id).where(
                    requirements.c.id == requirement_id, requirements.c.project_id == project_id
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Requirement not found")
    return (
        dict(latest)
        if latest
        else {
            "requirement_id": requirement_id,
            "status": "unknown",
            "evidence": [],
            "decision": "No review recorded",
        }
    )


@router.post(
    "/workspaces/{workspace_id}/projects/{project_id}/requirements/{requirement_id}/candidates",
    status_code=201,
)
def create_candidate(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    requirement_id: uuid.UUID,
    body: CandidateInput,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        if (
            connection.execute(
                select(requirements.c.id).where(
                    requirements.c.id == requirement_id, requirements.c.project_id == project_id
                )
            ).scalar_one_or_none()
            is None
        ):
            raise HTTPException(404, "Requirement not found")
        candidate_id = uuid.uuid4()
        values = {
            "id": candidate_id,
            "project_id": project_id,
            **body.model_dump(),
            "status": "pending",
            "created_by": actor,
            "created_at": datetime.now(UTC),
            "canonical_source_id": None,
            "canonical_dataset_id": None,
            "reviewed_by": None,
            "review_decision": None,
            "reviewed_at": None,
        }
        connection.execute(insert(source_candidates).values(**values))
        connection.execute(
            insert(requirement_candidates).values(
                requirement_id=requirement_id, project_id=project_id, candidate_id=candidate_id
            )
        )
        audit(
            connection,
            actor,
            "source_candidate.create",
            "succeeded",
            values["created_at"],
            resource_type="source_candidate",
            resource_id=str(candidate_id),
            scope_id=str(project_id),
        )
    return values


@router.get(
    "/workspaces/{workspace_id}/projects/{project_id}/candidates",
    response_model=dict[str, Any],
)
def list_candidates(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    request: Request,
    status: Literal["pending", "approved", "rejected"] | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        query = select(source_candidates).where(source_candidates.c.project_id == project_id)
        if status:
            query = query.where(source_candidates.c.status == status)
        rows = (
            connection.execute(
                query.order_by(source_candidates.c.created_at.desc()).limit(limit).offset(offset)
            )
            .mappings()
            .all()
        )
    return {"items": [dict(row) for row in rows], "limit": limit, "offset": offset}


@router.post("/workspaces/{workspace_id}/projects/{project_id}/candidates/{candidate_id}/review")
def review_candidate(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    candidate_id: uuid.UUID,
    body: CandidateDecision,
    request: Request,
):
    actor = request.state.session["user_id"]
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    now = datetime.now(UTC)
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id, "project:update")
        candidate = (
            connection.execute(
                select(source_candidates).where(
                    source_candidates.c.id == candidate_id,
                    source_candidates.c.project_id == project_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if candidate is None:
            raise HTTPException(404, "Candidate not found")
        if candidate["status"] != "pending":
            if candidate["status"] == ("approved" if body.decision == "approve" else "rejected"):
                return dict(candidate)
            raise HTTPException(409, "Candidate has already been reviewed")
        canonical_source_id, canonical_dataset_id = body.source_id, body.dataset_id
        if body.decision == "approve":
            registry = Registry()
            if canonical_source_id is None:
                canonical_source_id = uuid.uuid4()
                publisher_id = None
                if candidate["publisher"]:
                    publisher_id = uuid.uuid4()
                    registry.register(
                        connection,
                        "publisher",
                        {
                            "id": str(publisher_id),
                            "contract_version": "1.0",
                            "kind": "publisher",
                            "name": candidate["publisher"],
                        },
                    )
                registry.register(
                    connection,
                    "source",
                    {
                        "id": str(canonical_source_id),
                        "contract_version": "1.0",
                        "name": candidate["name"],
                        "description": candidate["description"],
                        "kind": "source",
                        "access_locations": [
                            item["reference"]
                            for item in candidate["evidence"]
                            if "reference" in item
                        ]
                        or ["urn:dataris:candidate:" + str(candidate_id)],
                        "access_method": candidate["access_conditions"] or "manual",
                        "dataset_discovery": True,
                        "refresh": {"policy": "manual"},
                        "acquisition_strategy": "full",
                        "enabled": False,
                        **(
                            {
                                "publisher": {
                                    "contract_version": "1.0",
                                    "id": str(publisher_id),
                                    "kind": "publisher",
                                    "name": candidate["publisher"],
                                }
                            }
                            if publisher_id
                            else {}
                        ),
                    },
                    original_metadata={
                        "candidate_id": str(candidate_id),
                        "discovery_evidence": candidate["evidence"],
                        "access_conditions": candidate["access_conditions"],
                        "license": candidate["license"],
                        "limitations": candidate["limitations"],
                    },
                )
                connection.execute(
                    pg_insert(project_sources)
                    .values(
                        project_id=project_id,
                        source_id=canonical_source_id,
                        scope="project",
                        enabled=True,
                        configuration={},
                    )
                    .on_conflict_do_nothing()
                )
                linked_requirements = (
                    connection.execute(
                        select(requirement_candidates.c.requirement_id).where(
                            requirement_candidates.c.candidate_id == candidate_id
                        )
                    )
                    .scalars()
                    .all()
                )
                for linked_requirement_id in linked_requirements:
                    connection.execute(
                        pg_insert(source_mappings)
                        .values(
                            requirement_id=linked_requirement_id,
                            project_id=project_id,
                            source_id=canonical_source_id,
                            created_by=actor,
                            created_at=now,
                        )
                        .on_conflict_do_nothing()
                    )
            if candidate["dataset_name"] and canonical_dataset_id is None:
                canonical_dataset_id = uuid.uuid4()
                registry.register(
                    connection,
                    "dataset",
                    {
                        "id": str(canonical_dataset_id),
                        "contract_version": "1.0",
                        "kind": "dataset",
                        "name": candidate["dataset_name"],
                        "description": candidate["description"],
                    },
                )
                connection.execute(
                    pg_insert(project_datasets)
                    .values(
                        project_id=project_id,
                        dataset_id=canonical_dataset_id,
                        scope="project",
                        enabled=True,
                        configuration={},
                    )
                    .on_conflict_do_nothing()
                )
            if canonical_dataset_id is not None:
                if (
                    connection.execute(
                        select(project_datasets.c.dataset_id).where(
                            project_datasets.c.dataset_id == canonical_dataset_id,
                            project_datasets.c.project_id == project_id,
                            project_datasets.c.enabled.is_(True),
                        )
                    ).scalar_one_or_none()
                    is None
                ):
                    raise HTTPException(
                        404, "Canonical dataset is not associated with this project"
                    )
                connection.execute(
                    pg_insert(project_datasets)
                    .values(
                        project_id=project_id,
                        dataset_id=canonical_dataset_id,
                        scope="project",
                        enabled=True,
                        configuration={},
                    )
                    .on_conflict_do_nothing()
                )
                reqs = (
                    connection.execute(
                        select(requirement_candidates.c.requirement_id).where(
                            requirement_candidates.c.candidate_id == candidate_id
                        )
                    )
                    .scalars()
                    .all()
                )
                for requirement_id in reqs:
                    connection.execute(
                        pg_insert(mappings)
                        .values(
                            requirement_id=requirement_id,
                            project_id=project_id,
                            dataset_id=canonical_dataset_id,
                            created_by=actor,
                            created_at=now,
                        )
                        .on_conflict_do_nothing()
                    )
        result = connection.execute(
            update(source_candidates)
            .where(
                source_candidates.c.id == candidate_id,
                source_candidates.c.project_id == project_id,
                source_candidates.c.status == "pending",
            )
            .values(
                status="approved" if body.decision == "approve" else "rejected",
                canonical_source_id=canonical_source_id,
                canonical_dataset_id=canonical_dataset_id,
                reviewed_by=actor,
                review_decision=body.review_decision,
                reviewed_at=now,
            )
        )
        if not result.rowcount:
            raise HTTPException(409, "Candidate review changed concurrently")
        audit(
            connection,
            actor,
            "source_candidate.review",
            "succeeded",
            now,
            resource_type="source_candidate",
            resource_id=str(candidate_id),
            scope_id=str(project_id),
        )
    return {
        "id": candidate_id,
        "status": "approved" if body.decision == "approve" else "rejected",
        "canonical_source_id": canonical_source_id,
        "canonical_dataset_id": canonical_dataset_id,
        "reviewed_by": actor,
        "review_decision": body.review_decision,
    }
