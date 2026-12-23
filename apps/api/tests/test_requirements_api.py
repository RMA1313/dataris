"""PostgreSQL coverage for project requirements and dataset mappings."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import assign_scoped_role, authorization_metadata
from dataris_api.identity import identity_metadata, users, workspace_projects, workspaces
from dataris_api.requirements import coverage_reviews, mappings, requirements, router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, insert, text

from dataris.registry import (
    datasets,
    project_datasets,
    projects,
    registry_identities,
)
from dataris.registry import (
    registry_metadata as registry_meta,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def requirement_engine() -> Iterator[Engine]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"requirement_api_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = MetaData()
    for source_meta in (authorization_metadata, identity_metadata, registry_meta):
        for table in source_meta.sorted_tables:
            if f"{schema}.{table.name}" not in metadata.tables:
                table.to_metadata(metadata, schema=schema)
    for table in (requirements, mappings, coverage_reviews):
        if f"{schema}.{table.name}" not in metadata.tables:
            table.to_metadata(metadata, schema=schema)
    metadata.create_all(engine)
    yield engine.execution_options(schema_translate_map={None: schema})
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()


def test_requirement_version_mapping_coverage_and_project_isolation(
    requirement_engine: Engine,
) -> None:
    actor, workspace, project, other_project, dataset = (uuid.uuid4() for _ in range(5))
    now = datetime.now(UTC)
    with requirement_engine.begin() as connection:
        connection.execute(
            insert(users).values(
                id=actor,
                issuer="https://id.example",
                subject=str(actor),
                display_name="Reviewer",
                email=f"{actor}@example.org",
                email_verified=True,
                created_at=now,
                updated_at=now,
            )
        )
        for project_id in (project, other_project):
            connection.execute(insert(registry_identities).values(id=project_id, kind="project"))
            connection.execute(
                insert(projects).values(id=project_id, name=str(project_id), configuration={})
            )
        connection.execute(insert(registry_identities).values(id=dataset, kind="dataset"))
        connection.execute(
            insert(datasets).values(
                id=dataset, name="Synthetic rainfall", description="Daily values", metadata={}
            )
        )
        connection.execute(
            insert(project_datasets).values(
                project_id=project,
                dataset_id=dataset,
                scope="project",
                enabled=True,
                configuration={},
            )
        )
        connection.execute(
            insert(workspaces).values(
                id=workspace, name="Research", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(
            insert(workspace_projects).values(
                workspace_id=workspace, project_id=project, status="active", created_at=now
            )
        )
        assign_scoped_role(connection, actor, "project_admin", "project", str(project), now)
    app = FastAPI()
    app.include_router(router)
    app.state.engine = requirement_engine
    app.state.authenticate_session = lambda request: setattr(
        request.state, "session", {"user_id": actor}
    )
    app.state.csrf_valid = lambda request, session: True
    body = {
        "identifier": "rainfall",
        "description": "Daily rainfall by region",
        "priority": "high",
        "owner": "hydrology",
        "acceptance_criteria": ["daily values cover all regions"],
        "information_need": {
            "subject": "rainfall",
            "variables": ["precipitation_mm"],
            "temporal_coverage": {"from": "2000-01-01"},
            "spatial_coverage": "all regions",
            "granularity": "daily",
            "update_frequency": "annual",
        },
    }
    with TestClient(app) as client:
        base = f"/api/v1/workspaces/{workspace}/projects/{project}/requirements"
        created = client.post(base, json=body)
        assert created.status_code == 201
        requirement_id = created.json()["id"]
        assert created.json()["version"] == 1
        revised = client.post(base, json=body)
        assert revised.json()["version"] == 2
        assert client.get(f"{base}/{requirement_id}/coverage").json()["status"] == "unknown"
        dataset_url = f"{base}/{requirement_id}/datasets/{dataset}"
        assert client.put(dataset_url).status_code == 200
        assert client.put(dataset_url).status_code == 200
        reviewed = client.post(
            f"{base}/{requirement_id}/coverage",
            json={
                "status": "partial",
                "evidence": [{"dataset_id": str(dataset), "reference": "synthetic release 1"}],
                "decision": "Temporal range is incomplete",
            },
        )
        assert reviewed.status_code == 200
        assert client.get(f"{base}/{requirement_id}/coverage").json()["status"] == "partial"
        candidate = client.post(
            f"{base}/{requirement_id}/candidates",
            json={
                "name": "National climate service",
                "description": "Synthetic source candidate",
                "publisher": "Climate Office",
                "dataset_name": "Regional rainfall",
                "evidence": [
                    {"reference": "https://example.invalid/catalog/42", "observed_at": "2026-01-01"}
                ],
                "access_conditions": "Open download",
                "license": "CC-BY-4.0",
                "limitations": ["Coverage begins in 2010"],
            },
        )
        assert candidate.status_code == 201
        candidate_id = candidate.json()["id"]
        assert candidate.json()["status"] == "pending"
        decision = {"decision": "approve", "review_decision": "Evidence and license reviewed"}
        approved = client.post(
            f"/api/v1/workspaces/{workspace}/projects/{project}/candidates/{candidate_id}/review",
            json=decision,
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved"
        assert approved.json()["canonical_source_id"]
        assert approved.json()["canonical_dataset_id"]
        repeated = client.post(
            f"/api/v1/workspaces/{workspace}/projects/{project}/candidates/{candidate_id}/review",
            json=decision,
        )
        assert repeated.status_code == 200
        assert repeated.json()["canonical_dataset_id"] == approved.json()["canonical_dataset_id"]
        assert client.get(f"{base}/{requirement_id}/coverage").json()["status"] == "partial"
        assert (
            client.get(
                f"/api/v1/workspaces/{uuid.uuid4()}/projects/{other_project}/requirements"
            ).status_code
            == 404
        )
