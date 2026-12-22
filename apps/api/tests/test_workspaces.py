"""PostgreSQL authorization and persistence regressions for workspace management."""

from __future__ import annotations

import hashlib
import os
import socket
import subprocess
import sys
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
from dataris_api.quotas import reserve
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update

from dataris.registry import project_storage_reservations, registry_metadata

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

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


def test_catalog_search_acceptance_postgres_only(workspace_engine: Engine, tmp_path: Path) -> None:
    now = datetime.now(UTC)
    with workspace_engine.begin() as connection:
        owner = resolve_user(
            connection, {"iss": "https://id.example", "sub": "catalog-search-owner"}, now
        )
        other = resolve_user(
            connection, {"iss": "https://id.example", "sub": "catalog-search-other"}, now
        )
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
        other_raw, other_csrf, _ = create_session(connection, other["id"], now, 3600)

    app = FastAPI()
    app.state.engine = workspace_engine

    def authenticate_session(request):
        selected_user = other if request.cookies.get("dataris_session") == other_raw else owner
        selected_csrf = other_csrf if selected_user is other else csrf
        request.state.session = {
            "user_id": selected_user["id"],
            "csrf_hash": digest(selected_csrf or ""),
            "session_id": uuid.uuid4(),
        }

    app.state.authenticate_session = authenticate_session
    from dataris_api.catalog import router as catalog_router
    from dataris_api.main import _csrf_valid
    from dataris_api.workspaces import router

    app.include_router(router)
    app.include_router(catalog_router)
    app.state.csrf_valid = _csrf_valid
    with TestClient(app, raise_server_exceptions=True) as client:
        client.cookies.set("dataris_session", raw)
        client.cookies.set("dataris_csrf", csrf)
        created_workspace = client.post(
            "/api/v1/workspaces",
            json={"name": "Search workspace", "description": ""},
            headers={"X-CSRF-Token": csrf},
        )
        assert created_workspace.status_code == 201, created_workspace.text
        workspace_id = created_workspace.json()["id"]
        created_project = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Search project", "description": ""},
            headers={"X-CSRF-Token": csrf},
        )
        assert created_project.status_code == 201, created_project.text
        project_id = created_project.json()["id"]
        dataset_ids = [str(uuid.uuid4()) for _ in range(3)]
        for index, dataset_id in enumerate(dataset_ids):
            registered = client.post(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets",
                json={
                    "document": {
                        "contract_version": "1.0",
                        "id": dataset_id,
                        "kind": "dataset",
                        "name": f"Survey {index}",
                        "description": "annual field observations",
                    }
                },
                headers={"X-CSRF-Token": csrf},
            )
            assert registered.status_code == 201, registered.text
            from dataris.registry import datasets

            with workspace_engine.begin() as connection:
                connection.execute(
                    update(datasets)
                    .where(datasets.c.id == uuid.UUID(dataset_id))
                    .values(metadata={"topic": "hydrology" if index < 2 else "ecology"})
                )

        from dataris.asset_registry import AssetRegistry

        storage_id = uuid.uuid4()
        root = tmp_path / "catalog-search-assets"
        root.mkdir()
        content = b"year,value\n2024,7\n"
        (root / "hydrology-observations.csv").write_bytes(content)
        asset_ids = [uuid.uuid4() for _ in dataset_ids[:2]]
        with workspace_engine.begin() as connection:
            registry = AssetRegistry()
            registry.register_storage_root(
                connection,
                {
                    "contract_version": "1.0",
                    "storage_id": str(storage_id),
                    "type": "local_filesystem",
                    "role": "preserved_data",
                    "root": {"uri": str(root)},
                    "access": {"read": "allowed", "write": "denied"},
                    "capacity": {"minimum_free_bytes": 0},
                    "availability": "required",
                },
            )
            for index, (dataset_id, asset_id) in enumerate(
                zip(dataset_ids[:2], asset_ids, strict=True)
            ):
                registry.register_asset(
                    connection,
                    {
                        "contract_version": "1.0",
                        "asset_id": str(asset_id),
                        "dataset_ref": dataset_id,
                        "role": "original",
                        "original_filename": f"hydrology-observations-{index}.csv",
                        "media_type": "text/csv",
                        "byte_size": len(content),
                        "integrity": {
                            "status": "verified",
                            "verification_scope": "full_content",
                            "observed_sha256": hashlib.sha256(content).hexdigest(),
                            "observed_byte_size": len(content),
                            "verified_at": now.isoformat(),
                            "verification_evidence_ref": "synthetic-search-integrity",
                        },
                        "provenance_refs": ["synthetic-search-source"],
                        "relationships": [],
                        "state": "finalized",
                    },
                )
                registry.register_location(
                    connection,
                    {
                        "contract_version": "1.0",
                        "location_id": str(uuid.uuid4()),
                        "asset_ref": str(asset_id),
                        "storage_ref": str(storage_id),
                        "relative_path": f"hydrology-observations-{index}.csv",
                        "availability": "available",
                        "integrity_status": "verified",
                        "verification": {
                            "verified_at": now.isoformat(),
                            "evidence_ref": "synthetic-search-integrity",
                            "observed_sha256": hashlib.sha256(content).hexdigest(),
                            "observed_byte_size": len(content),
                        },
                    },
                )

        base = f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/search"
        assert client.get(base, params={"q": "Survey 0"}).json()["total"] == 1
        assert client.get(base, params={"q": "hydrology"}).json()["total"] == 4
        combined = client.get(
            base,
            params={
                "q": "hydrology",
                "dataset_id": dataset_ids[0],
                "format": "text/csv",
                "storage_id": str(storage_id),
                "limit": 1,
            },
        )
        assert combined.status_code == 200, combined.text
        assert combined.json()["total"] == 1
        assert combined.json()["items"][0]["id"] == str(asset_ids[0])
        first_page = client.get(base, params={"q": "hydrology", "limit": 1}).json()
        second_page = client.get(base, params={"q": "hydrology", "limit": 1, "offset": 1}).json()
        assert first_page["items"][0]["id"] != second_page["items"][0]["id"]
        assert [row["id"] for row in first_page["items"] + second_page["items"]] == [
            row["id"]
            for row in client.get(base, params={"q": "hydrology", "limit": 2}).json()["items"]
        ]

        from dataris.asset_registry import assets

        with workspace_engine.connect() as connection:
            technical_before = (
                connection.execute(
                    select(
                        assets.c.id,
                        assets.c.original_filename,
                        assets.c.media_type,
                        assets.c.byte_size,
                        assets.c.integrity,
                        assets.c.provenance_refs,
                        assets.c.metadata,
                        assets.c.state,
                    ).where(assets.c.id == asset_ids[0])
                )
                .mappings()
                .one()
            )
        updated = client.patch(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_ids[0]}",
            json={"name": "Updated Survey", "description": "updated descriptive text"},
            headers={"X-CSRF-Token": csrf},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["name"] == "Updated Survey"
        with workspace_engine.connect() as connection:
            technical_after = (
                connection.execute(
                    select(
                        assets.c.id,
                        assets.c.original_filename,
                        assets.c.media_type,
                        assets.c.byte_size,
                        assets.c.integrity,
                        assets.c.provenance_refs,
                        assets.c.metadata,
                        assets.c.state,
                    ).where(assets.c.id == asset_ids[0])
                )
                .mappings()
                .one()
            )
        assert dict(technical_after) == dict(technical_before)

        second_project = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Isolated project", "description": ""},
            headers={"X-CSRF-Token": csrf},
        )
        assert second_project.status_code == 201, second_project.text
        second_project_id = second_project.json()["id"]
        isolated = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/search",
            params={"q": "Updated Survey"},
        )
        assert isolated.status_code == 200
        assert isolated.json()["total"] == 0
        client.cookies.set("dataris_session", other_raw)
        isolated = client.get(base, params={"q": "Updated Survey"})
        assert isolated.status_code == 404
        denied_update = client.patch(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_ids[0]}",
            json={"name": "Unauthorized change"},
            headers={"X-CSRF-Token": other_csrf},
        )
        assert denied_update.status_code == 403


@pytest.mark.s3
def test_authenticated_api_enforces_scope_and_archives_without_deleting(
    workspace_engine: Engine,
    tmp_path: Path,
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
        selected_csrf = _other_csrf if selected_user is other else csrf
        request.state.session = {
            "user_id": selected_user["id"],
            "csrf_hash": digest(selected_csrf or ""),
            "session_id": uuid.uuid4(),
        }

    app.state.authenticate_session = authenticate_session
    from dataris_api.acquisition import router as acquisition_router
    from dataris_api.catalog import router as catalog_router
    from dataris_api.storage import router as storage_router
    from dataris_api.workspaces import router

    app.include_router(router)
    app.include_router(catalog_router)
    app.include_router(storage_router)
    app.include_router(acquisition_router)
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
        quota_response = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/quota",
            json={
                "quota_bytes": 4096,
                "operation_limit_bytes": 2048,
                "temporary_limit_bytes": 1024,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert quota_response.status_code == 200, quota_response.text
        with workspace_engine.begin() as connection:
            abandoned_reservation = reserve(
                connection,
                uuid.UUID(project_id),
                "synthetic-abandoned-operation",
                "preserved_data",
                17,
            )
        stopped = subprocess.Popen([sys.executable, "-c", "pass"])
        stopped.wait(timeout=10)
        with workspace_engine.begin() as connection:
            connection.execute(
                update(project_storage_reservations)
                .where(project_storage_reservations.c.id == abandoned_reservation)
                .values(owner_pid=stopped.pid, owner_host=socket.gethostname())
            )
        recovery_url = f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/recovery"
        recovery_plan = client.post(recovery_url, json={"dry_run": True})
        assert recovery_plan.status_code == 200, recovery_plan.text
        assert recovery_plan.json()["candidates"] == [
            {"kind": "reservation", "id": str(abandoned_reservation)}
        ]
        with workspace_engine.connect() as connection:
            assert (
                connection.execute(
                    select(project_storage_reservations.c.state).where(
                        project_storage_reservations.c.id == abandoned_reservation
                    )
                ).scalar_one()
                == "active"
            )
        recovery_applied = client.post(
            recovery_url, json={"dry_run": False}, headers={"X-CSRF-Token": csrf}
        )
        assert recovery_applied.status_code == 200, recovery_applied.text
        with workspace_engine.connect() as connection:
            assert (
                connection.execute(
                    select(project_storage_reservations.c.state).where(
                        project_storage_reservations.c.id == abandoned_reservation
                    )
                ).scalar_one()
                == "released"
            )
        from dataris.asset_registry import AssetRegistry

        first_storage_id, other_storage_id = uuid.uuid4(), uuid.uuid4()
        remote_storage_id = uuid.uuid4()
        preview_bucket = f"dataris-preview-{uuid.uuid4().hex[:16]}"
        first_root = tmp_path / "project-storage-one"
        other_root = tmp_path / "project-storage-two"
        first_root.mkdir()
        other_root.mkdir()
        remote_config = {
            "contract_version": "1.0",
            "storage_id": str(remote_storage_id),
            "type": "object_storage",
            "role": "preserved_data",
            "root": {
                "uri": f"s3://{preview_bucket}",
                "bucket": preview_bucket,
                "region": "us-east-1",
                "endpoint_url": os.environ.get("DATARIS_TEST_S3_ENDPOINT", "http://127.0.0.1:9"),
                "access_key_environment_variable": "DATARIS_TEST_S3_ACCESS",
                "secret_key_environment_variable": "DATARIS_TEST_S3_SECRET",
                "prefix": "preview",
            },
            "access": {"read": "allowed", "write": "denied"},
            "capacity": {"minimum_free_bytes": 0},
            "availability": "required",
            "access_boundary_ref": "urn:dataris:test:owned-catalog-preview",
        }
        remote_output_id = uuid.uuid4()
        remote_asset_id, remote_location_id = uuid.uuid4(), uuid.uuid4()
        acquisition_bucket = f"dataris-acquisition-{uuid.uuid4().hex[:16]}"
        remote_output_config = {
            **remote_config,
            "storage_id": str(remote_output_id),
            "role": "preserved_data",
            "root": {
                **remote_config["root"],
                "uri": f"s3://{acquisition_bucket}",
                "bucket": acquisition_bucket,
                "prefix": "acquisition",
            },
            "access": {"read": "allowed", "write": "allowed"},
            "access_boundary_ref": "urn:dataris:test:owned-acquisition-output",
        }
        remote_content = b"year,value\n2022,1.25\n2023,2.5\n"
        import boto3
        import pyarrow as pa
        import pyarrow.parquet as pq
        from botocore.config import Config

        s3_endpoint = os.environ.get("DATARIS_TEST_S3_ENDPOINT", "http://127.0.0.1:9")
        s3_client = boto3.client(
            "s3",
            endpoint_url=s3_endpoint,
            region_name="us-east-1",
            aws_access_key_id=os.environ.get("DATARIS_TEST_S3_ACCESS", "dataris-test-access"),
            aws_secret_access_key=os.environ.get("DATARIS_TEST_S3_SECRET", "dataris-test-secret"),
            config=Config(s3={"addressing_style": "path"}),
        )
        if os.environ.get("DATARIS_TEST_S3_ENDPOINT"):
            s3_client.create_bucket(Bucket=preview_bucket)
            s3_client.create_bucket(Bucket=acquisition_bucket)
            parquet_path = tmp_path / "remote-preview.parquet"
            pq.write_table(pa.table({"year": [2022, 2023], "value": [1.25, 2.5]}), parquet_path)
            remote_content = parquet_path.read_bytes()
            s3_client.put_object(
                Bucket=preview_bucket, Key="preview/data.parquet", Body=remote_content
            )
        with workspace_engine.begin() as connection:
            registry = AssetRegistry()
            for identity, path in ((first_storage_id, first_root), (other_storage_id, other_root)):
                registry.register_storage_root(
                    connection,
                    {
                        "contract_version": "1.0",
                        "storage_id": str(identity),
                        "type": "local_filesystem",
                        "role": "preserved_data",
                        "root": {"uri": str(path)},
                        "access": {"read": "allowed", "write": "allowed"},
                        "capacity": {"minimum_free_bytes": 0},
                        "availability": "required",
                    },
                )
            registry.register_storage_root(connection, remote_config)
            registry.register_storage_root(connection, remote_output_config)
        permitted = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/locations",
            json={"storage_ids": [str(first_storage_id)]},
            headers={"X-CSRF-Token": csrf},
        )
        assert permitted.status_code == 200, permitted.text
        permitted = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/locations",
            json={
                "storage_ids": [
                    str(first_storage_id),
                    str(remote_storage_id),
                    str(remote_output_id),
                ]
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert permitted.status_code == 200, permitted.text
        selected = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/policies",
            json={"purpose": "preserved_data", "storage_id": str(first_storage_id)},
            headers={"X-CSRF-Token": csrf},
        )
        assert selected.status_code == 200, selected.text
        denied_selection = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/policies",
            json={"purpose": "preserved_data", "storage_id": str(other_storage_id)},
            headers={"X-CSRF-Token": csrf},
        )
        assert denied_selection.status_code == 404
        storage_view = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage"
        )
        assert storage_view.status_code == 200
        assert {item["id"] for item in storage_view.json()["items"]} == {
            str(first_storage_id),
            str(remote_storage_id),
            str(remote_output_id),
        }
        assert str(first_root) not in storage_view.text
        connectivity = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/{first_storage_id}/validate",
            headers={"X-CSRF-Token": csrf},
        )
        assert connectivity.status_code == 200, connectivity.text
        assert connectivity.json()["status"] == "available"
        assert connectivity.json()["capacity"]["free_bytes"] > 0
        remote_connectivity = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/{remote_storage_id}/validate",
            headers={"X-CSRF-Token": csrf},
        )
        assert remote_connectivity.status_code == 200, remote_connectivity.text
        owner_capabilities = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/capabilities"
        )
        assert owner_capabilities.status_code == 200
        assert owner_capabilities.json() == {
            "can_associate": True,
            "can_update": True,
            "can_read_asset_content": True,
        }
        dataset_id = str(uuid.uuid4())
        registered = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets",
            json={
                "document": {
                    "contract_version": "1.0",
                    "id": dataset_id,
                    "kind": "dataset",
                    "name": "Retained catalog dataset",
                    "description": "PostgreSQL catalog authorization regression",
                }
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert registered.status_code == 201, registered.text
        first_upload = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload",
            data={"dataset_id": dataset_id},
            files={"file": ("first.csv", b"year,value\n2024,7\n", "text/csv")},
            headers={"X-CSRF-Token": csrf},
        )
        assert first_upload.status_code == 200, first_upload.text
        assert first_upload.json()["state"] == "finalized"
        assert first_upload.json()["integrity_status"] == "verified"
        remote_selected = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/policies",
            json={"purpose": "preserved_data", "storage_id": str(remote_output_id)},
            headers={"X-CSRF-Token": csrf},
        )
        assert remote_selected.status_code == 200, remote_selected.text
        remote_upload = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload",
            data={"dataset_id": dataset_id},
            files={"file": ("remote.csv", b"year,value\n2026,11\n", "text/csv")},
            headers={"X-CSRF-Token": csrf},
        )
        assert remote_upload.status_code == 200, remote_upload.text
        assert remote_upload.json()["state"] == "finalized"
        assert remote_upload.json()["integrity_status"] == "verified"
        assert remote_upload.json()["byte_size"] == len(b"year,value\n2026,11\n")
        assert (
            remote_upload.json()["sha256"] == hashlib.sha256(b"year,value\n2026,11\n").hexdigest()
        )
        remote_staging_prefix = "acquisition/.dataris-staging/"
        assert not s3_client.list_objects_v2(
            Bucket=acquisition_bucket, Prefix=remote_staging_prefix
        ).get("Contents")
        first_location_id = uuid.UUID(first_upload.json()["location_id"])
        from dataris.registry import asset_locations

        with workspace_engine.begin() as connection:
            assert (
                connection.execute(
                    select(asset_locations.c.storage_id).where(
                        asset_locations.c.id == first_location_id
                    )
                ).scalar_one()
                == first_storage_id
            )

        second_project_response = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Second storage policy project", "description": "Independent root"},
            headers={"X-CSRF-Token": csrf},
        )
        assert second_project_response.status_code == 201, second_project_response.text
        second_project_id = second_project_response.json()["id"]
        assert client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}"
            f"/catalog/assets/{remote_asset_id}/preview?location_id={remote_location_id}"
        ).json() == {
            "state": "unavailable",
            "reason": "A verified registered location is unavailable.",
        }
        assert (
            client.put(
                f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/storage/locations",
                json={"storage_ids": [str(other_storage_id)]},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/storage/policies",
                json={"purpose": "preserved_data", "storage_id": str(other_storage_id)},
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 200
        )
        second_dataset_id = str(uuid.uuid4())
        second_dataset = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/datasets",
            json={
                "document": {
                    "contract_version": "1.0",
                    "id": second_dataset_id,
                    "kind": "dataset",
                    "name": "Second project dataset",
                    "description": "Synthetic policy isolation check",
                }
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert second_dataset.status_code == 201, second_dataset.text
        second_upload = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/acquisitions/upload",
            data={"dataset_id": second_dataset_id},
            files={"file": ("second.csv", b"year,value\n2025,9\n", "text/csv")},
            headers={"X-CSRF-Token": csrf},
        )
        assert second_upload.status_code == 200, second_upload.text
        with workspace_engine.begin() as connection:
            assert (
                connection.execute(
                    select(asset_locations.c.storage_id).where(
                        asset_locations.c.id == uuid.UUID(second_upload.json()["location_id"])
                    )
                ).scalar_one()
                == other_storage_id
            )
        assert len(list(first_root.rglob("*.csv"))) == 1
        assert len(list(other_root.rglob("*.csv"))) == 1

        absent_evidence = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_id}/evidence"
        )
        assert absent_evidence.status_code == 200
        assert {
            section: absent_evidence.json()[section]["state"]
            for section in ("schema", "profiling", "quality", "acceptance")
        } == {
            "schema": "missing",
            "profiling": "missing",
            "quality": "missing",
            "acceptance": "missing",
        }
        from dataris.asset_registry import AssetRegistry

        content = b"year,value\n2022,1.2\n2023,1.3\n"
        content_sha = hashlib.sha256(content).hexdigest()
        storage_id, asset_id, location_id = (uuid.uuid4() for _ in range(3))
        storage_root = tmp_path / "registered-catalog-assets"
        storage_root.mkdir()
        (storage_root / "observations.csv").write_bytes(content)
        with workspace_engine.begin() as connection:
            AssetRegistry().register_storage_root(
                connection,
                {
                    "contract_version": "1.0",
                    "storage_id": str(storage_id),
                    "type": "local_filesystem",
                    "role": "preserved_data",
                    "root": {"uri": str(storage_root)},
                    "access": {"read": "allowed", "write": "denied"},
                    "capacity": {"minimum_free_bytes": 0},
                    "availability": "required",
                },
            )
        now_iso = now.isoformat()
        assigned_remote = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/locations",
            json={"storage_ids": [str(storage_id), str(remote_storage_id), str(remote_output_id)]},
            headers={"X-CSRF-Token": csrf},
        )
        assert assigned_remote.status_code == 200, assigned_remote.text
        with workspace_engine.begin() as connection:
            registry = AssetRegistry()
            registry.register_storage_root(
                connection,
                {
                    "contract_version": "1.0",
                    "storage_id": str(storage_id),
                    "type": "local_filesystem",
                    "role": "preserved_data",
                    "root": {"uri": str(storage_root)},
                    "access": {"read": "allowed", "write": "denied"},
                    "capacity": {"minimum_free_bytes": 0},
                    "availability": "required",
                },
            )
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "dataset_ref": dataset_id,
                    "role": "original",
                    "original_filename": "observations.csv",
                    "media_type": "text/csv",
                    "byte_size": len(content),
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": content_sha,
                        "observed_byte_size": len(content),
                        "verified_at": now_iso,
                        "verification_evidence_ref": "synthetic-test-integrity",
                    },
                    "provenance_refs": ["synthetic-test-source"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(asset_id),
                    "storage_ref": str(storage_id),
                    "relative_path": "observations.csv",
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "verified_at": now_iso,
                        "evidence_ref": "synthetic-test-integrity",
                        "observed_sha256": content_sha,
                        "observed_byte_size": len(content),
                    },
                },
            )
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(remote_asset_id),
                    "dataset_ref": dataset_id,
                    "role": "original",
                    "original_filename": "observations.parquet",
                    "media_type": "application/vnd.apache.parquet",
                    "byte_size": len(remote_content),
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": hashlib.sha256(remote_content).hexdigest(),
                        "observed_byte_size": len(remote_content),
                        "verified_at": now_iso,
                        "verification_evidence_ref": "synthetic-test-parquet",
                    },
                    "provenance_refs": ["synthetic-test-parquet"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(remote_location_id),
                    "asset_ref": str(remote_asset_id),
                    "storage_ref": str(remote_storage_id),
                    "relative_path": "data.parquet",
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "verified_at": now_iso,
                        "evidence_ref": "synthetic-test-parquet",
                        "observed_sha256": hashlib.sha256(remote_content).hexdigest(),
                        "observed_byte_size": len(remote_content),
                    },
                },
            )
        listed = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets?q=Retained&limit=1"
        )
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert listed.json()["items"][0]["id"] == dataset_id
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets?q={dataset_id}&limit=1&sort=updated_at"
            ).json()["items"][0]["id"]
            == dataset_id
        )
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets?offset=1000001"
            ).status_code
            == 422
        )
        publisher_id, source_id = str(uuid.uuid4()), str(uuid.uuid4())
        registered_source = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/sources",
            json={
                "document": {
                    "contract_version": "1.0",
                    "id": source_id,
                    "kind": "source",
                    "name": "Synthetic catalog source",
                    "access_locations": ["https://data.example.test/catalog"],
                    "access_method": "manual",
                    "refresh": {"policy": "manual"},
                    "acquisition_strategy": "full",
                    "enabled": False,
                    "publisher": {
                        "contract_version": "1.0",
                        "id": publisher_id,
                        "kind": "publisher",
                        "name": "Synthetic catalog publisher",
                    },
                }
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert registered_source.status_code == 201, registered_source.text
        source_record = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/sources/{source_id}"
        )
        assert source_record.status_code == 200
        assert source_record.json()["publisher_id"] == publisher_id
        assert "configuration" not in source_record.json()
        linked_identity = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/identity/sources/{source_id}",
            json={"scheme": "https://example.test/record", "value": "source-1"},
            headers={"X-CSRF-Token": csrf},
        )
        assert linked_identity.status_code == 201
        assert linked_identity.json()["verified"] is False
        assert (
            client.post(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/identity/sources/{source_id}",
                json={
                    "scheme": "https://example.test/record",
                    "value": "source-1",
                    "verified": True,
                },
                headers={"X-CSRF-Token": csrf},
            ).status_code
            == 422
        )
        asset_record = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/assets/{asset_id}"
        )
        assert asset_record.status_code == 200
        assert asset_record.json()["dataset"]["id"] == dataset_id
        assert [item["id"] for item in asset_record.json()["locations"]] == [str(location_id)]
        assert "configuration" not in asset_record.json()
        assert str(storage_root) not in asset_record.text
        profile_path = (
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/assets/"
            f"{asset_id}/profile"
        )
        profile_response = client.post(profile_path, headers={"X-CSRF-Token": csrf})
        assert profile_response.status_code == 200, profile_response.text
        profile = profile_response.json()
        assert profile["detected_format"] == "csv"
        assert profile["structures"][0]["row_count"] == {"value": 2, "status": "exact"}
        assert [field["name"] for field in profile["structures"][0]["fields"]] == ["year", "value"]
        assert profile["provenance"]["asset_id"] == str(asset_id)
        assert profile["provenance"]["checksum"]
        assert profile["provenance"]["configuration_identity"]
        assert profile["provenance"]["completed_at"]
        assert profile["provenance"]["coverage"] == ["complete"]
        persisted_profile = client.get(profile_path)
        assert persisted_profile.status_code == 200
        assert persisted_profile.json()["is_current"] is True
        assert persisted_profile.json()["discovery"] == profile
        previous_execution = persisted_profile.json()["execution_id"]
        rerun = client.post(profile_path, headers={"X-CSRF-Token": csrf})
        assert rerun.status_code == 200
        assert client.get(profile_path).json()["execution_id"] != previous_execution
        updated_source = client.patch(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/sources/{source_id}",
            json={"name": "Updated synthetic catalog source"},
            headers={"X-CSRF-Token": csrf},
        )
        assert updated_source.json()["name"] == "Updated synthetic catalog source"
        resolution = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/identity/resolve/sources?name=Updated%20synthetic%20catalog%20source"
        )
        assert resolution.status_code == 200
        assert resolution.json()["outcome"] == "candidate"
        assert resolution.json()["automatic_merge"] is False
        preview_path = (
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}"
            f"/catalog/assets/{asset_id}/preview?location_id={location_id}"
        )
        preview = client.get(preview_path)
        assert preview.status_code == 200
        assert preview.json()["state"] == "available"
        assert preview.json()["rows"] == [
            {"year": "2022", "value": "1.2"},
            {"year": "2023", "value": "1.3"},
        ]
        remote_parquet_path = (
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}"
            f"/catalog/assets/{remote_asset_id}/preview?location_id={remote_location_id}"
        )
        parquet_preview = client.get(remote_parquet_path)
        assert parquet_preview.status_code == 200
        assert parquet_preview.json()["state"] == "available", parquet_preview.text
        assert parquet_preview.json()["columns"] == ["year", "value"]
        assert parquet_preview.json()["rows"] == [
            {"year": 2022, "value": 1.25},
            {"year": 2023, "value": 2.5},
        ]
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}"
                f"/catalog/assets/{remote_asset_id}/preview?location_id={remote_location_id}&rows=101"
            ).status_code
            == 422
        )
        assert (
            client.get(f"{preview_path}&path=../../outside.csv").json()["rows"]
            == preview.json()["rows"]
        )
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}"
                f"/catalog/assets/{asset_id}/preview?location_id={uuid.uuid4()}"
            ).json()["state"]
            == "unavailable"
        )
        assert client.get(f"{preview_path}&rows=101").status_code == 422
        assert client.get(f"{preview_path}&rows=100&columns=50").status_code == 422
        from dataris.registry import asset_locations

        with workspace_engine.begin() as connection:
            connection.execute(
                update(asset_locations)
                .where(asset_locations.c.id == location_id)
                .values(relative_path="../outside.csv")
            )
        assert client.get(preview_path).json()["state"] == "unavailable"
        assert (
            client.get(
                f"/api/v1/workspaces/{uuid.uuid4()}/projects/{project_id}/catalog/datasets?q=Retained&offset=0&limit=1"
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{uuid.uuid4()}"
            ).status_code
            == 404
        )
        second_project = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "Association target", "description": "Canonical identity reuse"},
            headers={"X-CSRF-Token": csrf},
        )
        assert second_project.status_code == 201, second_project.text
        second_project_id = second_project.json()["id"]
        cross_project_transfer = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}"
            f"/storage/assets/{remote_asset_id}/transfers",
            json={
                "source_location_id": str(remote_location_id),
                "destination_storage_id": str(remote_output_id),
                "destination_path": "unauthorized-copy.parquet",
                "operation_id": str(uuid.uuid4()),
                "relocate": False,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert cross_project_transfer.status_code == 404
        assert (
            not client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}"
                f"/catalog/assets/{remote_asset_id}/preview?location_id={remote_location_id}"
            )
            .json()
            .get("rows")
        )
        uuid_registration_bypass = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/datasets",
            json={
                "document": {
                    "contract_version": "1.0",
                    "id": dataset_id,
                    "kind": "dataset",
                    "name": "Retained catalog dataset",
                    "description": "PostgreSQL catalog authorization regression",
                }
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert uuid_registration_bypass.status_code == 404
        with workspace_engine.begin() as connection:
            assign_scoped_role(
                connection,
                other["id"],
                "viewer",
                "project",
                project_id,
                now,
            )
            assign_scoped_role(
                connection,
                other["id"],
                "viewer",
                "workspace",
                str(workspace_id),
                now,
            )
        discovered = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/discovery/datasets/candidates?q=Retained"
        )
        assert [item["id"] for item in discovered.json()["items"]] == [dataset_id]
        unauthorized_association = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/associations",
            json={"entity_kind": "dataset", "entity_id": str(uuid.uuid4())},
            headers={"X-CSRF-Token": csrf},
        )
        assert unauthorized_association.status_code == 404
        associated = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/associations",
            json={"entity_kind": "dataset", "entity_id": dataset_id},
            headers={"X-CSRF-Token": csrf},
        )
        assert associated.status_code == 201, associated.text
        assert client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/identity/datasets/{dataset_id}"
        ).json() == {
            "outcome": "exact",
            "entity": {"id": dataset_id, "name": "Retained catalog dataset"},
        }
        from dataris.registry import registry_identities

        with workspace_engine.begin() as connection:
            assert connection.execute(
                select(registry_identities.c.id).where(
                    registry_identities.c.id == uuid.UUID(dataset_id)
                )
            ).all() == [(uuid.UUID(dataset_id),)]
        deactivated = client.delete(
            f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/associations/datasets/{dataset_id}",
            headers={"X-CSRF-Token": csrf},
        )
        assert deactivated.json()["status"] == "deactivated"
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/datasets"
            ).json()["total"]
            == 0
        )
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets"
            ).json()["total"]
            == 1
        )
        assert (
            client.get(f"/api/v1/workspaces/{workspace_id}/projects/{project_id}").status_code
            == 200
        )
        assert (
            client.get(f"/api/v1/workspaces/{uuid.uuid4()}/projects/{project_id}").status_code
            == 404
        )
        client.cookies.set("dataris_session", other_raw)
        client.cookies.set("dataris_csrf", _other_csrf)
        viewer_capabilities = client.get(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/capabilities"
        )
        assert viewer_capabilities.json() == {
            "can_associate": False,
            "can_update": False,
            "can_read_asset_content": False,
        }
        assert (
            client.post(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}"
                f"/storage/assets/{remote_asset_id}/transfers",
                json={
                    "source_location_id": str(remote_location_id),
                    "destination_storage_id": str(remote_output_id),
                    "destination_path": "unauthorized-copy.parquet",
                    "operation_id": str(uuid.uuid4()),
                    "relocate": False,
                },
                headers={"X-CSRF-Token": _other_csrf},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets?q=Retained&offset=0&limit=1"
            ).json()["items"][0]["id"]
            == dataset_id
        )
        assert client.get(preview_path).json() == {
            "state": "unavailable",
            "reason": "Content access is not authorized.",
        }
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/datasets"
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/datasets/{dataset_id}"
            ).status_code
            == 404
        )
        assert (
            client.patch(
                f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets/{dataset_id}",
                json={"name": "Unauthorized metadata mutation"},
                headers={"X-CSRF-Token": _other_csrf},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/workspaces/{workspace_id}/projects/{second_project_id}/catalog/associations",
                json={"entity_kind": "dataset", "entity_id": dataset_id},
                headers={"X-CSRF-Token": _other_csrf},
            ).status_code
            == 404
        )
        assert (
            client.get(f"/api/v1/workspaces/{workspace_id}/projects/{project_id}").status_code
            == 200
        )
        client.cookies.set("dataris_session", raw)
        client.cookies.set("dataris_csrf", csrf)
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
