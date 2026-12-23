"""PostgreSQL coverage for project-scoped metadata intelligence."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import (
    assign_scoped_role,
    authorization_metadata,
    bootstrap_admin,
    ensure_role,
)
from dataris_api.catalog import router
from dataris_api.identity import (
    create_session,
    digest,
    identity_metadata,
    users,
    workspace_projects,
    workspaces,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, insert, text

from dataris.registry import (
    dataset_releases,
    datasets,
    project_datasets,
    projects,
    registry_identities,
    registry_metadata,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def metadata_engine() -> Iterator[Engine]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"metadata_intelligence_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = MetaData()
    for source_meta in (authorization_metadata, identity_metadata, registry_metadata):
        for table in source_meta.sorted_tables:
            if f"{schema}.{table.name}" not in metadata.tables:
                table.to_metadata(metadata, schema=schema)
    metadata.create_all(engine)
    yield engine.execution_options(schema_translate_map={None: schema})
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()


def test_metadata_completeness_comparison_and_project_isolation(metadata_engine: Engine) -> None:
    now = datetime.now(UTC)
    actor_id, workspace_id, project_id, other_project_id = (uuid.uuid4() for _ in range(4))
    dataset_id, hidden_dataset_id = uuid.uuid4(), uuid.uuid4()
    left_id, right_id, unknown_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with metadata_engine.begin() as connection:
        connection.execute(
            insert(users).values(
                id=actor_id,
                issuer="https://id.example",
                subject=str(actor_id),
                display_name="Reviewer",
                email=f"{actor_id}@example.test",
                email_verified=True,
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            insert(workspaces).values(
                id=workspace_id,
                name="Metadata workspace",
                description="",
                status="active",
                created_at=now,
                updated_at=now,
            )
        )
        for entity_id, kind in (
            (project_id, "project"),
            (other_project_id, "project"),
            (dataset_id, "dataset"),
            (hidden_dataset_id, "dataset"),
            (left_id, "release"),
            (right_id, "release"),
            (unknown_id, "release"),
        ):
            connection.execute(insert(registry_identities).values(id=entity_id, kind=kind))
        connection.execute(
            insert(projects).values(
                id=project_id,
                name="Visible",
                configuration={},
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            insert(projects).values(
                id=other_project_id,
                name="Other",
                configuration={},
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            insert(workspace_projects),
            [
                {
                    "workspace_id": workspace_id,
                    "project_id": project_id,
                    "status": "active",
                    "created_at": now,
                },
                {
                    "workspace_id": workspace_id,
                    "project_id": other_project_id,
                    "status": "active",
                    "created_at": now,
                },
            ],
        )
        bootstrap_admin(connection, actor_id, now)
        for role_name in (
            "workspace_owner",
            "workspace_admin",
            "project_admin",
            "project_member",
            "viewer",
        ):
            ensure_role(connection, role_name)
        assign_scoped_role(
            connection, actor_id, "workspace_owner", "workspace", str(workspace_id), now
        )
        assign_scoped_role(connection, actor_id, "project_admin", "project", str(project_id), now)
        raw, csrf, _ = create_session(connection, actor_id, now, 3600)
        connection.execute(
            insert(datasets),
            [
                {
                    "id": dataset_id,
                    "name": "Complete example",
                    "description": "Recorded",
                    "metadata": {
                        "license": "https://example.test/license",
                        "language": "en",
                        "accessRights": "restricted",
                        "temporal": "2020/2025",
                        "spatial": "region-x",
                        "accrualPeriodicity": "P1M",
                    },
                },
                {"id": hidden_dataset_id, "name": "Hidden", "description": "", "metadata": {}},
            ],
        )
        connection.execute(
            insert(project_datasets),
            [
                {"project_id": project_id, "dataset_id": dataset_id, "enabled": True},
                {"project_id": other_project_id, "dataset_id": hidden_dataset_id, "enabled": True},
            ],
        )
        connection.execute(
            insert(dataset_releases),
            [
                {
                    "id": left_id,
                    "dataset_id": dataset_id,
                    "version": "1.0",
                    "version_known": True,
                    "published_at": None,
                    "metadata": {"language": "en", "license": "CC-BY-4.0"},
                    "supersedes_id": None,
                },
                {
                    "id": right_id,
                    "dataset_id": dataset_id,
                    "version": "2.0",
                    "version_known": True,
                    "published_at": None,
                    "metadata": {"language": "en", "license": "CC0"},
                    "supersedes_id": left_id,
                },
                {
                    "id": unknown_id,
                    "dataset_id": dataset_id,
                    "version": None,
                    "version_known": False,
                    "published_at": None,
                    "metadata": {},
                    "supersedes_id": right_id,
                },
            ],
        )
    app = FastAPI()
    app.state.engine = metadata_engine
    app.state.authenticate_session = lambda request: setattr(
        request.state,
        "session",
        {
            "user_id": actor_id,
            "csrf_hash": digest(csrf),
            "session_id": uuid.uuid4(),
        },
    )
    app.include_router(router)
    root = f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets"
    with TestClient(app) as client:
        client.cookies.set("dataris_session", raw)
        completeness = client.get(f"{root}/{dataset_id}/metadata-completeness")
        assert completeness.status_code == 200
        body = completeness.json()
        assert body["completeness"] == "complete"
        assert body["profile"] == "dataris-catalog/1.0"
        assert body["unsupported_fields"]
        assert client.get(f"{root}/{hidden_dataset_id}/metadata-completeness").status_code == 404
        compare_url = f"{root}/{dataset_id}/release-comparison"
        compared = client.get(
            compare_url, params={"left_release_id": left_id, "right_release_id": right_id}
        )
        assert compared.status_code == 200
        assert compared.json()["outcome"] == "comparable"
        assert compared.json()["changes"] == [
            {"field": "license", "left": "CC-BY-4.0", "right": "CC0"}
        ]
        unknown = client.get(
            compare_url, params={"left_release_id": left_id, "right_release_id": unknown_id}
        )
        assert unknown.json()["outcome"] == "incomparable"
        assert unknown.json()["reason"] == "version_unknown"
        with metadata_engine.begin() as connection:
            connection.execute(
                dataset_releases.update()
                .where(dataset_releases.c.id == right_id)
                .values(metadata={"language": "en"})
            )
        incomplete = client.get(
            compare_url, params={"left_release_id": left_id, "right_release_id": right_id}
        )
        assert incomplete.json()["outcome"] == "incomparable"
        assert incomplete.json()["reason"] == "profile_mismatch"
        missing = client.get(
            compare_url, params={"left_release_id": left_id, "right_release_id": uuid.uuid4()}
        )
        assert missing.json()["reason"] == "release_not_found"
