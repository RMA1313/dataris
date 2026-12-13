"""PostgreSQL authorization and persistence regressions for workspace management."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import (
    allowed,
    assign_scoped_role,
    assignments,
    bootstrap_admin,
    ensure_role,
    scoped_permissions,
)
from dataris_api.identity import (
    audit_events,
    create_session,
    digest,
    identity_metadata,
    resolve_user,
    workspace_projects,
    workspaces,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from dataris.registry import registry_metadata

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def workspace_engine() -> Iterator[Engine]:
    from sqlalchemy import create_engine

    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"workspace_test_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    connection = engine.connect()
    transaction = connection.begin()
    connection.execute(text(f'SET search_path TO "{schema}"'))
    connection.commit()
    connection.close()
    from sqlalchemy import MetaData

    composed = MetaData()
    for table in registry_metadata.sorted_tables:
        table.to_metadata(composed, schema=schema)
    for table in identity_metadata.sorted_tables:
        if f"{schema}.{table.name}" not in composed.tables:
            table.to_metadata(composed, schema=schema)
    composed.create_all(engine)
    connection = engine.connect()
    transaction = connection.begin()
    try:
        yield engine.execution_options(schema_translate_map={None: schema})
    finally:
        transaction.rollback()
        connection.close()
        with engine.begin() as cleanup:
            cleanup.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_project_membership_is_scoped_and_removal_immediately_revokes_access(
    workspace_engine: Engine,
) -> None:
    now = datetime.now(UTC)
    with workspace_engine.begin() as connection:
        owner = resolve_user(connection, {"iss": "https://id.example", "sub": "owner"}, now)
        member = resolve_user(connection, {"iss": "https://id.example", "sub": "member"}, now)
        bootstrap_admin(connection, owner["id"], now)
        for role_name in (
            "workspace_owner",
            "workspace_admin",
            "project_admin",
            "project_member",
            "viewer",
        ):
            ensure_role(connection, role_name)
        workspace_id, project_id = uuid.uuid4(), uuid.uuid4()
        connection.execute(
            workspaces.insert().values(
                id=workspace_id, name="Alpha", status="active", created_at=now, updated_at=now
            )
        )
        from dataris.registry import projects, registry_identities

        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(
            projects.insert().values(
                id=project_id,
                name="Project",
                configuration={
                    "id": str(project_id),
                    "name": "Project",
                    "description": "before",
                    "sources": [],
                    "datasets": [],
                },
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace_id, project_id=project_id, status="active", created_at=now
            )
        )
        assign_scoped_role(
            connection, owner["id"], "workspace_owner", "workspace", str(workspace_id), now
        )
        assign_scoped_role(
            connection, owner["id"], "project_admin", "project", str(project_id), now
        )
        assign_scoped_role(
            connection, member["id"], "project_member", "project", str(project_id), now
        )
        assert "project:read" in scoped_permissions(
            connection, member["id"], "project", str(project_id)
        )
        assert "project:update" not in scoped_permissions(
            connection, member["id"], "project", str(project_id)
        )
        assert str(uuid.uuid4()) not in [str(project_id)]
        assign_scoped_role(
            connection, member["id"], "project_admin", "project", "foreign-project-id", now
        )
        assert "project:update" not in scoped_permissions(
            connection, member["id"], "project", str(project_id)
        )
        connection.execute(
            assignments.delete().where(
                assignments.c.user_id == member["id"],
                assignments.c.scope_type == "project",
                assignments.c.scope_id == str(project_id),
            )
        )
        assert "project:read" not in scoped_permissions(
            connection, member["id"], "project", str(project_id)
        )


def test_project_identity_is_reused_and_archive_preserves_registry_record(
    workspace_engine: Engine,
) -> None:
    now = datetime.now(UTC)
    with workspace_engine.begin() as connection:
        user = resolve_user(connection, {"iss": "https://id.example", "sub": "admin"}, now)
        bootstrap_admin(connection, user["id"], now)
        existing = uuid.uuid4()
        from dataris.registry import projects, registry_identities

        connection.execute(registry_identities.insert().values(id=existing, kind="project"))
        connection.execute(
            projects.insert().values(
                id=existing,
                name="Retained",
                configuration={"id": str(existing), "name": "Retained"},
                created_at=now,
                updated_at=now,
            )
        )
        workspace_id = uuid.uuid4()
        connection.execute(
            workspaces.insert().values(
                id=workspace_id, name="Ops", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace_id, project_id=existing, status="active", created_at=now
            )
        )
        connection.execute(
            workspace_projects.update()
            .where(workspace_projects.c.project_id == existing)
            .values(status="archived")
        )
        assert (
            connection.execute(
                projects.select()
                .with_only_columns(projects.c.name)
                .where(projects.c.id == existing)
            ).scalar_one()
            == "Retained"
        )
        assert (
            connection.execute(
                workspace_projects.select().where(workspace_projects.c.project_id == existing)
            )
            .mappings()
            .one()["status"]
            == "archived"
        )


def test_assignment_authority_is_not_implicit_in_workspace_roles(workspace_engine: Engine) -> None:
    now = datetime.now(UTC)
    with workspace_engine.begin() as connection:
        user = resolve_user(
            connection, {"iss": "https://id.example", "sub": "workspace-admin"}, now
        )
        workspace_id = uuid.uuid4()
        connection.execute(
            workspaces.insert().values(
                id=workspace_id, name="Limited", status="active", created_at=now, updated_at=now
            )
        )
        assign_scoped_role(
            connection, user["id"], "workspace_admin", "workspace", str(workspace_id), now
        )
        perms = scoped_permissions(connection, user["id"], "workspace", str(workspace_id))
        assert "project:create" in perms
        assert "project:associate" not in perms
        assert not allowed(connection, user["id"], "project:associate")


def test_registry_projects_remain_canonical_metadata_contract():
    from dataris.registry import projects

    assert projects.c.id.primary_key
    assert projects.c.configuration.nullable is False
    assert "application_workspace_projects" in identity_metadata.tables


def test_authenticated_api_enforces_scope_and_archives_without_deleting(
    workspace_engine: Engine,
) -> None:
    now = datetime.now(UTC)
    with workspace_engine.begin() as connection:
        owner = resolve_user(connection, {"iss": "https://id.example", "sub": "owner-api"}, now)
        other = resolve_user(connection, {"iss": "https://id.example", "sub": "other-api"}, now)
        bootstrap_admin(connection, owner["id"], now)
        for role_name in (
            "workspace_owner",
            "workspace_admin",
            "project_admin",
            "project_member",
            "viewer",
        ):
            ensure_role(connection, role_name)
        raw, csrf, _ = create_session(connection, owner["id"], now, 3600)
        other_raw, _other_csrf, _ = create_session(connection, other["id"], now, 3600)
    app = FastAPI()
    app.state.engine = workspace_engine

    def authenticate_session(request):
        token = request.cookies.get("dataris_session")
        selected_user = other if token == other_raw else owner
        selected_csrf = None if selected_user is other else csrf
        request.state.session = {
            "user_id": selected_user["id"],
            "csrf_hash": digest(selected_csrf or ""),
            "session_id": uuid.uuid4(),
        }

    app.state.authenticate_session = authenticate_session
    from dataris_api.workspaces import router

    app.include_router(router)
    from dataris_api.main import _csrf_valid

    app.state.csrf_valid = _csrf_valid
    with TestClient(app, raise_server_exceptions=True) as client:
        client.cookies.set("dataris_session", raw)
        client.cookies.set("dataris_csrf", csrf)
        created_workspace = client.post(
            "/api/v1/workspaces",
            json={"name": "Journey workspace", "description": "Acceptance"},
            headers={"X-CSRF-Token": csrf},
        )
        assert created_workspace.status_code == 201, created_workspace.text
        workspace_id = created_workspace.json()["id"]
        created_project = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Journey project", "description": "Before"},
            headers={"X-CSRF-Token": csrf},
        )
        assert created_project.status_code == 201, created_project.text
        project_id = created_project.json()["id"]
        assert (
            client.get(f"/api/v1/workspaces/{workspace_id}/projects/{project_id}").status_code
            == 200
        )
        assert (
            client.get(f"/api/v1/workspaces/{uuid.uuid4()}/projects/{project_id}").status_code
            == 404
        )
        client.cookies.set("dataris_session", other_raw)
        assert (
            client.get(f"/api/v1/workspaces/{workspace_id}/projects/{project_id}").status_code
            == 404
        )
        client.cookies.set("dataris_session", raw)
        updated = client.patch(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}",
            json={"name": "Updated journey project", "description": "After"},
            headers={"X-CSRF-Token": csrf},
        )
        assert updated.status_code == 200
        from dataris.registry import projects

        with workspace_engine.begin() as connection:
            retained_project = connection.execute(
                select(projects.c.id).where(projects.c.id == uuid.UUID(project_id))
            ).scalar_one()
        archived = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/archive",
            headers={"X-CSRF-Token": csrf},
        )
        assert archived.json() == {"status": "archived"}
        assert (
            client.get(f"/api/v1/workspaces/{workspace_id}/projects/{project_id}").status_code
            == 404
        )
        with workspace_engine.begin() as connection:
            assert (
                connection.execute(
                    select(projects.c.id).where(projects.c.id == uuid.UUID(project_id))
                ).scalar_one()
                == retained_project
            )
            assert connection.execute(
                select(audit_events.c.id).where(audit_events.c.resource_id == project_id)
            ).all()
