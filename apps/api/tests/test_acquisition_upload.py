"""Focused application acquisition boundary checks."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from dataris_api.acquisition import MAX_REQUEST_BYTES, MAX_UPLOAD_BYTES, _safe_filename
from dataris_api.config import ApplicationSettings
from dataris_api.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from sqlalchemy.engine import Engine


pytestmark = pytest.mark.postgres


@pytest.fixture
def upload_engine() -> Iterator[Engine]:
    from sqlalchemy import create_engine

    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"upload_test_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    from sqlalchemy.engine import make_url

    url = make_url(dsn)
    config = Path(os.environ.get("DATARIS_VERIFY_CONFIG_DIR", ".cache/verify")) / f"{schema}.yml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        "database:\n"
        f"  host: {url.host}\n  port: {url.port or 5432}\n"
        f"  database: {url.database}\n  username: {url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(config.resolve())
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    environment["DATARIS_TEST_PASSWORD"] = url.password or ""
    environment["DATARIS_APPLICATION_ROOT"] = str(Path("apps/api").resolve())
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "src/dataris/migrations/alembic.ini",
            "upgrade",
            "head",
        ],
        env=environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    try:
        yield engine.execution_options(schema_translate_map={None: schema})
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


@pytest.fixture
def upload_journey(upload_engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Build a real authenticated application path over isolated PostgreSQL and staging."""
    from dataris_api.authorization import assign_scoped_role, bootstrap_admin
    from dataris_api.identity import (
        create_session,
        digest,
        resolve_user,
    )
    from dataris_api.main import _csrf_valid

    from dataris.asset_registry import AssetRegistry

    monkeypatch.setenv("DATARIS_TEMP_STORAGE_ROOT", str(tmp_path / "materialized"))
    now = datetime.now(UTC)
    owner_cookie, owner_csrf = None, None
    other_cookie, other_csrf = None, None
    s3_client = None
    s3_bucket = None
    remote_root = None
    with upload_engine.begin() as connection:
        from dataris_api.authorization import assign_scoped_role, bootstrap_admin

        owner = resolve_user(connection, {"iss": "https://id.example", "sub": "upload-owner"}, now)
        other = resolve_user(connection, {"iss": "https://id.example", "sub": "upload-other"}, now)
        bootstrap_admin(connection, owner["id"], now)
        raw, csrf, _ = create_session(connection, owner["id"], now, 3600)
        other_raw, other_token, _ = create_session(connection, other["id"], now, 3600)
        owner_cookie, owner_csrf = raw, csrf
        other_cookie, other_csrf = other_raw, other_token

    app = FastAPI()
    app.state.engine = upload_engine
    app.state.csrf_valid = _csrf_valid

    def authenticate(request):
        token = request.cookies.get("dataris_session")
        is_other = token == other_cookie
        selected_user = other["id"] if is_other else owner["id"]
        selected_csrf = other_csrf if is_other else owner_csrf
        request.state.session = {
            "user_id": selected_user,
            "csrf_hash": digest(selected_csrf or ""),
            "session_id": uuid.uuid4(),
        }

    app.state.authenticate_session = authenticate
    from dataris_api.acquisition import router as acquisition_router
    from dataris_api.catalog import router as catalog_router
    from dataris_api.operations import router as operations_router
    from dataris_api.storage import router as storage_router
    from dataris_api.workspaces import router as workspace_router

    for router in (
        workspace_router,
        catalog_router,
        storage_router,
        acquisition_router,
        operations_router,
    ):
        app.include_router(router)

    client = TestClient(app, raise_server_exceptions=False)
    client.cookies.set("dataris_session", owner_cookie)
    client.cookies.set("dataris_csrf", owner_csrf)
    headers = {"X-CSRF-Token": owner_csrf}
    workspace = client.post(
        "/api/v1/workspaces", json={"name": "Upload test", "description": ""}, headers=headers
    )
    assert workspace.status_code == 201, workspace.text
    workspace_id = workspace.json()["id"]
    with upload_engine.begin() as connection:
        assign_scoped_role(
            connection, owner["id"], "workspace_owner", "workspace", workspace_id, now
        )
    project = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects",
        json={"name": "Upload project", "description": ""},
        headers=headers,
    )
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    quota = client.put(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/quota",
        json={
            "quota_bytes": 100_000,
            "operation_limit_bytes": 100_000,
            "temporary_limit_bytes": 100_000,
        },
        headers=headers,
    )
    assert quota.status_code == 200, quota.text
    remote_endpoint = os.environ.get("DATARIS_TEST_S3_ENDPOINT")
    if remote_endpoint:
        import boto3
        from botocore.config import Config

        s3_client = boto3.client(
            "s3",
            endpoint_url=remote_endpoint,
            region_name="us-east-1",
            aws_access_key_id=os.environ["DATARIS_TEST_S3_ACCESS"],
            aws_secret_access_key=os.environ["DATARIS_TEST_S3_SECRET"],
            config=Config(s3={"addressing_style": "path"}),
        )
        s3_bucket = f"dataris-upload-{uuid.uuid4().hex[:16]}"
        s3_client.create_bucket(Bucket=s3_bucket)
    root_path = tmp_path / "managed"
    root_path.mkdir()
    storage_id = uuid.uuid4()
    with upload_engine.begin() as connection:
        registry = AssetRegistry()
        local_document = {
            "contract_version": "1.0",
            "storage_id": str(storage_id),
            "type": "local_filesystem",
            "role": "preserved_data",
            "root": {"uri": str(root_path)},
            "access": {"read": "allowed", "write": "allowed"},
            "capacity": {"minimum_free_bytes": 0},
            "availability": "required",
        }
        if s3_bucket:
            remote_id = uuid.uuid4()
            remote_document = {
                "contract_version": "1.0",
                "storage_id": str(remote_id),
                "type": "object_storage",
                "role": "preserved_data",
                "root": {
                    "uri": f"s3://{s3_bucket}/uploads",
                    "bucket": s3_bucket,
                    "prefix": "uploads",
                    "region": "us-east-1",
                    "endpoint_url": remote_endpoint,
                    "access_key_environment_variable": "DATARIS_TEST_S3_ACCESS",
                    "secret_key_environment_variable": "DATARIS_TEST_S3_SECRET",
                },
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
                "access_boundary_ref": "urn:dataris:test:owned-upload-s3",
            }
            remote_root = AssetRegistry().register_storage_root(connection, remote_document)
        else:
            remote_root = None
        registry.register_storage_root(connection, local_document)
    selected_storage = remote_root.id if remote_root else storage_id
    for endpoint, body in (
        ("locations", {"storage_ids": [str(selected_storage)]}),
        ("policies", {"purpose": "preserved_data", "storage_id": str(selected_storage)}),
    ):
        response = client.put(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/storage/{endpoint}",
            json=body,
            headers=headers,
        )
        assert response.status_code == 200, response.text
    dataset_id = str(uuid.uuid4())
    dataset = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/catalog/datasets",
        json={
            "document": {
                "contract_version": "1.0",
                "id": dataset_id,
                "kind": "dataset",
                "name": "Upload dataset",
                "description": "synthetic",
            }
        },
        headers=headers,
    )
    assert dataset.status_code == 201, dataset.text

    def session(content: bytes, *, filename: str = "payload.csv"):
        response = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload-sessions",
            data={
                "dataset_id": dataset_id,
                "filename": filename,
                "expected_size": len(content),
                "expected_sha256": hashlib.sha256(content).hexdigest(),
            },
            headers=headers,
        )
        return response

    def path_for(session_id: str) -> Path:
        if remote_root:
            return (
                Path(os.environ["DATARIS_TEMP_STORAGE_ROOT"])
                / "dataris-staging"
                / str(remote_root.id)
                / session_id
            )
        return root_path / ".dataris-staging" / session_id

    yield {
        "client": client,
        "engine": upload_engine,
        "app": app,
        "workspace": workspace_id,
        "project": project_id,
        "dataset": dataset_id,
        "headers": headers,
        "other_cookie": other_cookie,
        "other_csrf": other_csrf,
        "owner_cookie": owner_cookie,
        "session": session,
        "root": root_path,
        "s3": s3_client,
        "s3_bucket": s3_bucket,
        "remote_storage_id": str(selected_storage),
        "path_for": path_for,
        "actor": owner["id"],
    }
    client.close()


@pytest.mark.parametrize(
    ("supplied", "expected"),
    [
        ("../../escape.csv", "escape.csv"),
        ("C:\\temp\\data.csv", "data.csv"),
        ("..", "upload.bin"),
        ("bad name?.csv", "bad_name_.csv"),
    ],
)
def test_upload_filename_is_confined_and_portable(supplied: str, expected: str) -> None:
    assert _safe_filename(supplied) == expected


def test_upload_limits_fit_documented_form_overhead() -> None:
    assert MAX_UPLOAD_BYTES == 100_000_000
    assert MAX_REQUEST_BYTES > MAX_UPLOAD_BYTES
    assert MAX_REQUEST_BYTES - MAX_UPLOAD_BYTES <= 1_000_000


def test_upload_route_requires_authenticated_application_session() -> None:
    app = create_app(ApplicationSettings(None))
    path = f"/api/v1/workspaces/{uuid.uuid4()}/projects/{uuid.uuid4()}/acquisitions/upload"
    with TestClient(app) as client:
        response = client.post(
            path,
            data={"dataset_id": str(uuid.uuid4())},
            files={"file": ("tiny.csv", b"a,b\n1,2\n")},
        )
    assert response.status_code == 503


def test_upload_route_uses_fastapi_sync_worker_boundary() -> None:
    from dataris_api.acquisition import upload_asset

    assert not __import__("inspect").iscoroutinefunction(upload_asset)


def test_independent_acquisition_cancellation_route_persists_pending_intent(upload_journey) -> None:
    from dataris.asset_registry import AssetRegistry
    from dataris.registry import Registry, acquisitions

    journey = upload_journey
    source_id, acquisition_id = uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    with journey["engine"].begin() as connection:
        Registry().register(
            connection,
            "source",
            {
                "contract_version": "1.0",
                "id": str(source_id),
                "kind": "source",
                "name": "Cancellation test source",
                "access_locations": ["https://example.invalid/data"],
                "access_method": "direct_http",
                "datasets": [{"id": journey["dataset"]}],
                "refresh": {"policy": "manual"},
                "acquisition_strategy": "full",
                "collector": {"name": "test", "version": "1"},
                "enabled": True,
            },
        )
        AssetRegistry().start_acquisition(
            connection,
            identity=acquisition_id,
            source_id=source_id,
            dataset_id=uuid.UUID(journey["dataset"]),
            distribution_id=None,
            storage_id=uuid.UUID(journey["remote_storage_id"]),
            requested_url="https://example.invalid/data",
            started_at=now,
        )
    path = (
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/acquisitions/{acquisition_id}/cancel"
    )
    first = journey["client"].post(path, headers=journey["headers"])
    assert first.status_code == 200, first.text
    assert first.json() == {
        "acquisition_id": str(acquisition_id),
        "status": "running",
        "cancellation_requested": True,
        "cancellation_pending": True,
    }
    with journey["engine"].connect() as connection:
        first_record = (
            connection.execute(select(acquisitions).where(acquisitions.c.id == acquisition_id))
            .mappings()
            .one()
        )
    assert first_record["status"] == "running"
    assert first_record["cancellation_requested_at"] is not None
    assert first_record["cancellation_requested_by"] == journey["actor"]
    owner = (
        first_record["owner_host"],
        first_record["owner_boot_id"],
        first_record["owner_pid"],
        first_record["owner_started_at"],
    )
    second = journey["client"].post(path, headers=journey["headers"])
    assert second.status_code == 200, second.text
    with journey["engine"].connect() as connection:
        second_record = (
            connection.execute(select(acquisitions).where(acquisitions.c.id == acquisition_id))
            .mappings()
            .one()
        )
    assert second_record["cancellation_requested_at"] == first_record["cancellation_requested_at"]
    assert second_record["owner_host"] == owner[0]
    assert second_record["owner_boot_id"] == owner[1]
    assert second_record["owner_pid"] == owner[2]
    assert second_record["owner_started_at"] == owner[3]


def test_upload_session_planned_asset_has_no_pre_finalization_foreign_key() -> None:
    from dataris.registry import application_upload_sessions

    asset_column = application_upload_sessions.c.asset_id
    assert not asset_column.foreign_keys


def _session_url(journey, session_id: str) -> str:
    return (
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/acquisitions/upload-sessions/{session_id}"
    )


def _upload_chunk(journey, session_id: str, offset: int, content: bytes):
    return journey["client"].patch(
        _session_url(journey, session_id),
        content=content,
        headers={
            **journey["headers"],
            "Upload-Offset": str(offset),
            "Content-Length": str(len(content)),
        },
    )


def _stored_session(journey, session_id: str):
    from dataris.registry import application_upload_sessions

    with journey["engine"].connect() as connection:
        return (
            connection.execute(
                select(application_upload_sessions).where(
                    application_upload_sessions.c.id == uuid.UUID(session_id)
                )
            )
            .mappings()
            .one()
        )


def _quota_usage(journey):
    from dataris_api.quotas import usage

    with journey["engine"].connect() as connection:
        return usage(connection, uuid.UUID(journey["project"]))


def test_queued_operation_cancellation_is_durable_idempotent_and_project_scoped(upload_journey):
    from dataris.registry import (
        application_operations,
        assets,
        project_storage_reservations,
        registry_identities,
    )

    journey = upload_journey
    operation_id = uuid.uuid4()
    reservation_id = uuid.uuid4()
    input_asset_id = uuid.uuid4()
    with journey["engine"].begin() as connection:
        connection.execute(registry_identities.insert().values(id=input_asset_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=input_asset_id,
                role="original",
                byte_size=0,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=reservation_id,
                project_id=uuid.UUID(journey["project"]),
                operation_id=str(operation_id),
                purpose="bronze_outputs",
                reserved_bytes=100,
                state="active",
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=uuid.UUID(journey["project"]),
                submitted_by=journey["actor"],
                kind="bronze",
                input_asset_id=input_asset_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="queued",
            )
        )
    client = journey["client"]
    url = (
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/operations/{operation_id}/cancel"
    )
    first = client.post(url, headers=journey["headers"])
    second = client.post(url, headers=journey["headers"])
    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == second.json()["status"] == "cancelled"
    with journey["engine"].connect() as connection:
        operation = (
            connection.execute(
                select(application_operations).where(application_operations.c.id == operation_id)
            )
            .mappings()
            .one()
        )
        reservation = (
            connection.execute(
                select(project_storage_reservations).where(
                    project_storage_reservations.c.id == reservation_id
                )
            )
            .mappings()
            .one()
        )
    assert operation["status"] == "cancelled"
    assert operation["cancellation_requested_at"] is not None
    assert operation["cancellation_requested_by"] == journey["actor"]
    assert reservation["state"] == "released"
    client.cookies.set("dataris_session", journey["other_cookie"])
    client.cookies.set("dataris_csrf", journey["other_csrf"])
    denied = client.post(url, headers={"X-CSRF-Token": journey["other_csrf"]})
    assert denied.status_code == 404


def test_operation_listing_and_detail_contract_are_project_scoped(upload_journey):
    from dataris.registry import application_operations, assets, registry_identities

    journey = upload_journey
    operation_id = uuid.uuid4()
    workspace_id = journey["workspace"]
    project_id = journey["project"]
    asset_id = uuid.uuid4()
    with journey["engine"].begin() as connection:
        connection.execute(registry_identities.insert().values(id=asset_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=asset_id,
                role="original",
                byte_size=0,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=journey["actor"],
                kind="bronze",
                input_asset_id=asset_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="queued",
            )
        )

    base = f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/operations"
    listed = journey["client"].get(base)
    assert listed.status_code == 200
    body = listed.json()
    assert body["has_more"] is False
    assert body["items"][0]["operation_id"] == str(operation_id)
    item = body["items"][0]
    assert item["type"] == "bronze"
    assert item["status"] == "queued"
    assert item["progress"] is None and item["progress_known"] is False
    assert item["available_actions"] == ["cancel"]
    assert item["quota_reservation_state"] is None
    detail = journey["client"].get(f"{base}/{operation_id}")
    assert detail.status_code == 200
    assert detail.json()["available_actions"] == item["available_actions"]
    assert detail.json()["attempt_history"] == item["attempt_history"]
    assert (
        journey["client"]
        .get(f"/api/v1/workspaces/{workspace_id}/projects/{uuid.uuid4()}/operations/{operation_id}")
        .status_code
        == 404
    )
    schema = journey["client"].get("/openapi.json").json()
    operation_path = (
        "/api/v1/workspaces/{workspace_id}/projects/{project_id}/operations/{operation_id}"
    )
    assert f"{operation_path}/retry" in schema["paths"]
    assert f"{operation_path}/recover" in schema["paths"]


def test_running_and_terminal_operation_cancellation_preserves_truth(upload_journey):
    from dataris.registry import application_operations, assets, registry_identities

    journey = upload_journey
    operation_id = uuid.uuid4()
    input_asset_id = uuid.uuid4()
    with journey["engine"].begin() as connection:
        connection.execute(registry_identities.insert().values(id=input_asset_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=input_asset_id,
                role="original",
                byte_size=0,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=uuid.UUID(journey["project"]),
                submitted_by=journey["actor"],
                kind="bronze",
                input_asset_id=input_asset_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="running",
                dispatch_handed_off_at=datetime.now(UTC),
            )
        )
    response = journey["client"].post(
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/operations/{operation_id}/cancel",
        headers=journey["headers"],
    )
    assert response.status_code == 200 and response.json()["status"] == "running"
    with journey["engine"].connect() as connection:
        row = (
            connection.execute(
                select(application_operations).where(application_operations.c.id == operation_id)
            )
            .mappings()
            .one()
        )
        assert row["cancellation_requested_at"] is not None
    queued_id = uuid.uuid4()
    with journey["engine"].begin() as connection:
        connection.execute(registry_identities.insert().values(id=queued_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=queued_id,
                role="original",
                byte_size=0,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=queued_id,
                project_id=uuid.UUID(journey["project"]),
                submitted_by=journey["actor"],
                kind="bronze",
                input_asset_id=queued_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{queued_id.hex}_attempt_1",
                status="queued",
                dispatch_handed_off_at=datetime.now(UTC),
            )
        )
    queued_url = (
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/operations/{queued_id}/cancel"
    )
    handed_off = journey["client"].post(queued_url, headers=journey["headers"])
    assert handed_off.status_code == 200 and handed_off.json()["status"] == "queued"
    with journey["engine"].connect() as connection:
        queued = (
            connection.execute(
                select(application_operations).where(application_operations.c.id == queued_id)
            )
            .mappings()
            .one()
        )
    assert queued["status"] == "queued" and queued["cancellation_requested_at"] is not None
    with journey["engine"].begin() as connection:
        connection.execute(
            application_operations.update()
            .where(application_operations.c.id == operation_id)
            .values(status="succeeded")
        )
    terminal = journey["client"].post(
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/operations/{operation_id}/cancel",
        headers=journey["headers"],
    )
    assert terminal.status_code == 409


def test_cancellation_and_success_settlement_serialize_on_operation_row(upload_journey):
    """Both lock orderings produce one terminal state and one quota outcome."""
    from threading import Event, Thread

    from dataris.bronze_operations import settle_bronze_operation
    from dataris.registry import (
        application_operations,
        asset_locations,
        assets,
        project_storage_reservations,
        registry_identities,
    )

    journey = upload_journey
    engine = journey["engine"]
    operation_id, input_id, output_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    reservation_id, execution_id = uuid.uuid4(), uuid.uuid4()
    actor = journey["actor"]
    project_id = uuid.UUID(journey["project"])
    digest = "a" * 64
    location_id = uuid.uuid4()
    evidence: list[Mapping[str, Any]] = [
        {
            "asset_id": str(output_id),
            "sha256": digest,
            "location_id": str(location_id),
            "storage_id": journey["remote_storage_id"],
            "relative_path": "out.json",
        }
    ]
    with engine.begin() as connection:
        connection.execute(
            registry_identities.insert(),
            [
                {"id": input_id, "kind": "asset"},
                {"id": output_id, "kind": "asset"},
                {"id": execution_id, "kind": "execution"},
                {"id": location_id, "kind": "location"},
            ],
        )
        connection.execute(
            assets.insert(),
            [
                {
                    "id": input_id,
                    "role": "original",
                    "byte_size": 0,
                    "integrity": {},
                    "provenance_refs": [],
                    "relationships": [],
                    "state": "finalized",
                },
                {
                    "id": output_id,
                    "role": "derived",
                    "byte_size": 7,
                    "integrity": {
                        "status": "verified",
                        "observed_sha256": digest,
                        "observed_byte_size": 7,
                    },
                    "provenance_refs": [],
                    "relationships": [],
                    "state": "finalized",
                },
            ],
        )
        from dataris.registry import processing_executions

        connection.execute(
            processing_executions.insert().values(
                id=execution_id,
                asset_id=input_id,
                configuration_identity=digest,
                fingerprint=digest,
                status="succeeded",
                application_operation_id=operation_id,
                application_attempt=1,
                stage_outcomes={},
                evidence_refs=evidence,
                result={},
                started_at=datetime.now(UTC),
                completed_at=datetime.now(UTC),
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=project_id,
                submitted_by=actor,
                kind="bronze",
                input_asset_id=input_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="running",
                attempt=1,
                dispatch_handed_off_at=datetime.now(UTC),
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=reservation_id,
                project_id=project_id,
                operation_id=str(operation_id),
                purpose="bronze_outputs",
                reserved_bytes=100,
                state="active",
            )
        )

    with engine.begin() as connection:
        connection.execute(
            asset_locations.insert().values(
                id=location_id,
                asset_id=output_id,
                storage_id=uuid.UUID(journey["remote_storage_id"]),
                relative_path="out.json",
                availability="available",
                integrity_status="verified",
                verification={"observed_sha256": digest, "observed_byte_size": 7},
            )
        )

    ready, release, cancellation_started = Event(), Event(), Event()
    errors: list[BaseException] = []

    def complete_first() -> None:
        try:
            with engine.begin() as connection:
                connection.execute(
                    select(application_operations.c.id)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                ).scalar_one()
                ready.set()
                assert release.wait(10)
                settle_bronze_operation(
                    connection,
                    operation_id=operation_id,
                    attempt=1,
                    execution_id=execution_id,
                    output_ids=[str(output_id)],
                    evidence=evidence,
                )
        except BaseException as error:
            errors.append(error)

    worker = Thread(target=complete_first)

    def cancel_after_success() -> None:
        assert ready.wait(10)
        cancellation_started.set()
        response = journey["client"].post(
            f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
            f"/operations/{operation_id}/cancel",
            headers=journey["headers"],
        )
        assert response.status_code == 409

    canceller = Thread(target=cancel_after_success)
    worker.start()
    assert ready.wait(10)
    canceller.start()
    assert cancellation_started.wait(10)
    release.set()
    worker.join(10)
    canceller.join(10)
    assert not worker.is_alive() and not canceller.is_alive() and not errors
    with engine.connect() as connection:
        assert (
            connection.execute(
                select(application_operations.c.status).where(
                    application_operations.c.id == operation_id
                )
            ).scalar_one()
            == "succeeded"
        )
        assert (
            connection.execute(
                select(project_storage_reservations.c.state).where(
                    project_storage_reservations.c.id == reservation_id
                )
            ).scalar_one()
            == "committed"
        )
        assert connection.execute(
            select(application_operations.c.output_asset_ids).where(
                application_operations.c.id == operation_id
            )
        ).scalar_one() == [str(output_id)]

    # Cancellation-intent-first: a real worker settlement sees committed intent and is fenced.
    second_id, second_reservation = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            application_operations.insert().values(
                id=second_id,
                project_id=project_id,
                submitted_by=actor,
                kind="bronze",
                input_asset_id=input_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{second_id.hex}_attempt_1",
                status="running",
                attempt=1,
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=second_reservation,
                project_id=project_id,
                operation_id=str(second_id),
                purpose="bronze_outputs",
                reserved_bytes=100,
                state="active",
            )
        )
    cancel_url = (
        f"/api/v1/workspaces/{journey['workspace']}/projects/{project_id}"
        f"/operations/{second_id}/cancel"
    )
    cancelled = journey["client"].post(cancel_url, headers=journey["headers"])
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "running"
    with (
        engine.begin() as connection,
        pytest.raises(Exception, match="cancellation was requested"),
    ):
        settle_bronze_operation(
            connection,
            operation_id=second_id,
            attempt=1,
            execution_id=execution_id,
            output_ids=[str(output_id)],
            evidence=evidence,
        )
    with engine.connect() as connection:
        assert (
            connection.execute(
                select(application_operations.c.status).where(
                    application_operations.c.id == second_id
                )
            ).scalar_one()
            == "running"
        )
        assert (
            connection.execute(
                select(project_storage_reservations.c.state).where(
                    project_storage_reservations.c.id == second_reservation
                )
            ).scalar_one()
            == "active"
        )


def test_concurrent_cancellation_requests_release_one_queued_reservation(upload_journey):
    """Concurrent authorized requests share one durable intent and release."""
    from dataris.registry import (
        application_operations,
        assets,
        project_storage_reservations,
        registry_identities,
    )

    journey = upload_journey
    operation_id, reservation_id, input_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with journey["engine"].begin() as connection:
        connection.execute(registry_identities.insert().values(id=input_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=input_id,
                role="original",
                byte_size=0,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=uuid.UUID(journey["project"]),
                submitted_by=journey["actor"],
                kind="bronze",
                input_asset_id=input_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="queued",
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=reservation_id,
                project_id=uuid.UUID(journey["project"]),
                operation_id=str(operation_id),
                purpose="bronze_outputs",
                reserved_bytes=100,
                state="active",
            )
        )

    url = (
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/operations/{operation_id}/cancel"
    )
    # Two request workers and this coordinator all rendezvous before requests start.
    ready = threading.Barrier(3)
    release = threading.Event()
    responses: list[tuple[int, dict[str, Any]]] = []

    clients = [TestClient(journey["client"].app) for _ in range(2)]
    for client in clients:
        client.cookies.set("dataris_session", journey["owner_cookie"])
        client.cookies.set("dataris_csrf", journey["headers"]["X-CSRF-Token"])

    def cancel(client: TestClient) -> None:
        ready.wait(timeout=10)
        assert release.wait(10)
        response = client.post(url, headers=journey["headers"])
        responses.append((response.status_code, response.json()))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(cancel, clients[0])
        second = pool.submit(cancel, clients[1])
        # Both requests reach the gate before release; PostgreSQL row locking serializes them.
        ready.wait(timeout=10)
        release.set()
        first.result(timeout=15)
        second.result(timeout=15)

    assert [status for status, _ in responses] == [200, 200]
    assert all(body["status"] == "cancelled" for _, body in responses)
    with journey["engine"].connect() as connection:
        operation = (
            connection.execute(
                select(application_operations).where(application_operations.c.id == operation_id)
            )
            .mappings()
            .one()
        )
        reservation = (
            connection.execute(
                select(project_storage_reservations).where(
                    project_storage_reservations.c.id == reservation_id
                )
            )
            .mappings()
            .one()
        )
    assert operation["status"] == "cancelled"
    assert operation["cancellation_requested_at"] is not None
    assert operation["cancellation_requested_by"] == journey["actor"]
    assert reservation["state"] == "released"


def test_cancellation_and_dispatch_handoff_serialize_on_operation_row(upload_journey):
    """Dispatch-first leaves pending intent; cancellation-first prevents handoff."""
    from dataris.registry import application_operations, assets, registry_identities

    journey = upload_journey
    engine = journey["engine"]
    operation_id, input_id = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=input_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=input_id,
                role="original",
                byte_size=0,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=uuid.UUID(journey["project"]),
                submitted_by=journey["actor"],
                kind="bronze",
                input_asset_id=input_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="queued",
            )
        )

    from dataris_api import operations

    original_submit = operations._airflow_submit
    submitted: list[tuple[str, int]] = []
    operations._airflow_submit = lambda _request, run_id, _operation_id, attempt: submitted.append(
        (run_id, attempt)
    )
    try:
        # Dispatch acquires the operation row first and pauses before commit.
        dispatch_locked, dispatch_release = threading.Event(), threading.Event()
        results: dict[str, Any] = {}

        def claim_dispatch() -> None:
            with engine.begin() as connection:
                row = (
                    connection.execute(
                        select(application_operations)
                        .where(application_operations.c.id == operation_id)
                        .with_for_update()
                    )
                    .mappings()
                    .one()
                )
                changed = connection.execute(
                    application_operations.update()
                    .where(
                        application_operations.c.id == operation_id,
                        application_operations.c.status == "queued",
                        application_operations.c.cancellation_requested_at.is_(None),
                    )
                    .values(dispatch_handed_off_at=datetime.now(UTC))
                )
                assert changed.rowcount == 1 and row["status"] == "queued"
                dispatch_locked.set()
                assert dispatch_release.wait(10)

        def cancel_dispatch_first() -> None:
            assert dispatch_locked.wait(10)
            results["cancel"] = journey["client"].post(
                f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
                f"/operations/{operation_id}/cancel",
                headers=journey["headers"],
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            dispatch_future = pool.submit(claim_dispatch)
            cancel_future = pool.submit(cancel_dispatch_first)
            assert dispatch_locked.wait(10)
            dispatch_release.set()
            dispatch_future.result(timeout=15)
            cancel_future.result(timeout=15)

        assert results["cancel"].status_code == 200
        assert results["cancel"].json()["status"] == "queued"
        with engine.connect() as connection:
            row = (
                connection.execute(
                    select(application_operations).where(
                        application_operations.c.id == operation_id
                    )
                )
                .mappings()
                .one()
            )
        assert row["status"] == "queued"
        assert row["dispatch_handed_off_at"] is not None
        assert row["cancellation_requested_at"] is not None
        # The dispatch endpoint must see the durable intent before contacting Airflow.
        journey["client"].post(
            f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
            f"/operations/{operation_id}/dispatch",
            headers=journey["headers"],
        )
        assert submitted == []

        # Cancellation-first on a fresh queued row terminalizes it before dispatch.
        second_id, second_input = uuid.uuid4(), uuid.uuid4()
        with engine.begin() as connection:
            connection.execute(registry_identities.insert().values(id=second_input, kind="asset"))
            connection.execute(
                assets.insert().values(
                    id=second_input,
                    role="original",
                    byte_size=0,
                    integrity={},
                    provenance_refs=[],
                    relationships=[],
                    state="finalized",
                )
            )
            connection.execute(
                application_operations.insert().values(
                    id=second_id,
                    project_id=uuid.UUID(journey["project"]),
                    submitted_by=journey["actor"],
                    kind="bronze",
                    input_asset_id=second_input,
                    output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                    airflow_run_id=f"dataris_{second_id.hex}_attempt_1",
                    status="queued",
                )
            )
        second_url = (
            f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
            f"/operations/{second_id}"
        )
        cancelled = journey["client"].post(second_url + "/cancel", headers=journey["headers"])
        assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
        dispatch = journey["client"].post(second_url + "/dispatch", headers=journey["headers"])
        assert dispatch.status_code == 409
        assert submitted == []
    finally:
        operations._airflow_submit = original_submit


def test_cancellation_reconciliation_preserves_active_and_unknown_owners(
    upload_journey, monkeypatch
):
    from dataris_api import operations

    from dataris.registry import (
        application_operations,
        asset_locations,
        assets,
        project_storage_reservations,
        registry_identities,
    )

    journey = upload_journey
    engine = journey["engine"]
    states = iter(("active", "unknown", "confirmed_terminated", "confirmed_terminated"))
    monkeypatch.setattr(operations, "_process_owner_state", lambda *_: next(states))
    operation_ids = [uuid.uuid4() for _ in range(4)]
    reservation_ids = [uuid.uuid4() for _ in range(4)]
    input_ids = [uuid.uuid4() for _ in range(4)]
    output_id, output_location_id = uuid.uuid4(), uuid.uuid4()
    digest = "b" * 64
    with engine.begin() as connection:
        connection.execute(
            registry_identities.insert(),
            [
                {"id": output_id, "kind": "asset"},
                {"id": output_location_id, "kind": "location"},
            ],
        )
        connection.execute(
            assets.insert().values(
                id=output_id,
                role="derived",
                byte_size=4,
                integrity={
                    "status": "verified",
                    "observed_sha256": digest,
                    "observed_byte_size": 4,
                },
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            asset_locations.insert().values(
                id=output_location_id,
                asset_id=output_id,
                storage_id=uuid.UUID(journey["remote_storage_id"]),
                relative_path="previous.json",
                availability="available",
                integrity_status="verified",
                verification={"observed_sha256": digest, "observed_byte_size": 4},
            )
        )
        for operation_id, reservation_id, input_id in zip(
            operation_ids, reservation_ids, input_ids, strict=True
        ):
            connection.execute(registry_identities.insert().values(id=input_id, kind="asset"))
            connection.execute(
                assets.insert().values(
                    id=input_id,
                    role="original",
                    byte_size=0,
                    integrity={},
                    provenance_refs=[],
                    relationships=[],
                    state="finalized",
                )
            )
            connection.execute(
                application_operations.insert().values(
                    id=operation_id,
                    project_id=uuid.UUID(journey["project"]),
                    submitted_by=journey["actor"],
                    kind="bronze",
                    input_asset_id=input_id,
                    output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                    airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                    status="running",
                    attempt=1,
                    cancellation_requested_at=datetime.now(UTC),
                    cancellation_requested_by=journey["actor"],
                )
            )
            connection.execute(
                project_storage_reservations.insert().values(
                    id=reservation_id,
                    project_id=uuid.UUID(journey["project"]),
                    operation_id=str(operation_id),
                    purpose="bronze_outputs",
                    reserved_bytes=100,
                    state="active",
                )
            )

    monkeypatch.setattr(operations, "_airflow_run", lambda *_args, **_kwargs: {"state": "failed"})
    monkeypatch.setattr(operations, "_airflow_task_states", lambda *_args, **_kwargs: ["failed"])
    request = journey["client"]

    def endpoint(operation_id):
        return (
            f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
            f"/operations/{operation_id}/reconcile"
        )

    for operation_id in operation_ids[:2]:
        response = request.post(endpoint(operation_id), headers=journey["headers"])
        assert response.status_code == 200 and response.json()["state"] == "preserved"

    with engine.begin() as connection:
        connection.execute(
            application_operations.update()
            .where(application_operations.c.id == operation_ids[2])
            .values(output_asset_ids=[str(output_id)])
        )
    settled = request.post(endpoint(operation_ids[2]), headers=journey["headers"])
    assert settled.status_code == 200 and settled.json()["state"] == "cancelled"
    assert settled.json()["quota_reservation"] == "released"
    assert request.post(endpoint(operation_ids[2]), headers=journey["headers"]).status_code == 409
    assert (
        request.post(
            endpoint(operation_ids[2]).removesuffix("/reconcile") + "/dispatch",
            headers=journey["headers"],
        ).status_code
        == 409
    )
    with engine.connect() as connection:
        assert connection.execute(
            select(project_storage_reservations.c.state)
            .where(project_storage_reservations.c.id.in_(reservation_ids[:2]))
            .order_by(project_storage_reservations.c.id)
        ).all() == [("active",), ("active",)]
        assert connection.execute(
            select(
                application_operations.c.status, application_operations.c.output_asset_ids
            ).where(application_operations.c.id == operation_ids[2])
        ).one() == ("cancelled", [str(output_id)])
        assert (
            connection.execute(
                select(project_storage_reservations.c.state).where(
                    project_storage_reservations.c.id == reservation_ids[2]
                )
            ).scalar_one()
            == "released"
        )
        assert connection.execute(
            select(assets.c.state, assets.c.integrity).where(assets.c.id == output_id)
        ).one() == (
            "finalized",
            {"status": "verified", "observed_sha256": digest, "observed_byte_size": 4},
        )


def test_recover_action_confirms_persisted_terminated_attempt_idempotently(
    upload_journey, monkeypatch
):
    from dataris_api import operations

    from dataris.registry import (
        application_operations,
        assets,
        project_storage_reservations,
        registry_identities,
    )

    journey = upload_journey
    operation_id, input_id, reservation_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    with journey["engine"].begin() as connection:
        connection.execute(registry_identities.insert().values(id=input_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=input_id,
                role="original",
                byte_size=0,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=operation_id,
                project_id=uuid.UUID(journey["project"]),
                submitted_by=journey["actor"],
                kind="bronze",
                input_asset_id=input_id,
                output_storage_id=uuid.UUID(journey["remote_storage_id"]),
                airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                status="failed",
                attempt=1,
                failure={"category": "airflow_attempt_terminated", "attempt": 1},
                owner_host="synthetic-host",
                owner_boot_id="synthetic-boot",
                owner_pid=987654,
                owner_started_at=1.0,
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            project_storage_reservations.insert().values(
                id=reservation_id,
                project_id=uuid.UUID(journey["project"]),
                operation_id=str(operation_id),
                purpose="bronze_outputs",
                reserved_bytes=100,
                state="active",
            )
        )

    monkeypatch.setattr(operations, "_airflow_run", lambda *_args, **_kwargs: {"state": "failed"})
    monkeypatch.setattr(operations, "_airflow_task_states", lambda *_args, **_kwargs: ["failed"])
    monkeypatch.setattr(operations, "_process_owner_state", lambda *_: "confirmed_terminated")
    monkeypatch.setattr(
        operations, "classify_execution", lambda *_args, **_kwargs: "confirmed_terminated"
    )
    client = journey["client"]
    endpoint = (
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}"
        f"/operations/{operation_id}"
    )

    recovered = client.post(f"{endpoint}/recover", headers=journey["headers"])
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["state"] == "recoverable"
    assert recovered.json()["terminated_attempt"] == 1
    assert client.post(f"{endpoint}/recover", headers=journey["headers"]).json() == recovered.json()
    observed = client.get(endpoint)
    assert observed.status_code == 200
    assert observed.json()["status"] == "failed"
    assert observed.json()["recovery_eligible"] is True

    with journey["engine"].connect() as connection:
        assert connection.execute(
            select(application_operations.c.status, application_operations.c.attempt).where(
                application_operations.c.id == operation_id
            )
        ).one() == ("failed", 1)
        assert (
            connection.execute(
                select(project_storage_reservations.c.state).where(
                    project_storage_reservations.c.id == reservation_id
                )
            ).scalar_one()
            == "active"
        )


def test_upload_session_identity_offsets_staging_and_restart(upload_journey, monkeypatch):
    journey = upload_journey
    content = b"identity and restart bytes"
    created = journey["session"](content)
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]
    # A reconstructed app and client see the same persisted session through the API.
    from fastapi.testclient import TestClient

    rebuilt = FastAPI()
    rebuilt.state.engine = journey["engine"]
    rebuilt.state.authenticate_session = journey["app"].state.authenticate_session
    from dataris_api.acquisition import router

    rebuilt.include_router(router)
    restarted_client = TestClient(rebuilt, raise_server_exceptions=False)
    restarted_client.cookies.set(
        "dataris_session", journey["client"].cookies.get("dataris_session")
    )
    restarted_client.cookies.set("dataris_csrf", journey["headers"]["X-CSRF-Token"])
    assert restarted_client.get(_session_url(journey, session_id)).json()["offset"] == 0
    mismatch = journey["client"].post(
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}/acquisitions/upload-sessions",
        data={
            "dataset_id": journey["dataset"],
            "filename": "payload.csv",
            "expected_size": len(content),
            "expected_sha256": "0" * 64,
        },
        headers=journey["headers"],
    )
    assert mismatch.status_code == 201
    mismatch_id = mismatch.json()["id"]
    wrong_file = journey["client"].patch(
        _session_url(journey, mismatch_id),
        content=content,
        headers={**journey["headers"], "Upload-Offset": "0", "Content-Length": str(len(content))},
    )
    assert wrong_file.status_code == 200
    assert (
        journey["client"]
        .post(_session_url(journey, mismatch_id) + "/finalize", headers=journey["headers"])
        .status_code
        == 409
    )
    first = content[:8]
    assert _upload_chunk(journey, session_id, 0, first).status_code == 200
    conflict = _upload_chunk(journey, session_id, 0, content[8:])
    assert conflict.status_code == 409
    assert _stored_session(journey, session_id)["committed_offset"] == len(first)
    staged = journey["path_for"](session_id)
    staged.write_bytes(first + b"uncommitted-tail")
    assert restarted_client.get(_session_url(journey, session_id)).json()["offset"] == len(first)
    assert staged.read_bytes() == first
    staged.write_bytes(b"corrupt!")
    assert restarted_client.get(_session_url(journey, session_id)).status_code == 409
    assert _stored_session(journey, session_id)["status"] == "failed"
    restarted_client.close()


def test_upload_session_parallel_write_quota_and_oversize(upload_journey):
    journey = upload_journey
    content = b"a" * 240
    created = journey["session"](content)
    assert created.status_code == 201
    session_id = created.json()["id"]
    barrier = threading.Barrier(2)

    def write_chunk():
        barrier.wait(timeout=10)
        return _upload_chunk(journey, session_id, 0, content[:120]).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted([pool.submit(write_chunk), pool.submit(write_chunk)], key=id)
        statuses = sorted(f.result(timeout=30) for f in outcomes)
    assert statuses == [200, 409]
    assert _stored_session(journey, session_id)["committed_offset"] == 120
    set_quota = journey["client"].put(
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}/storage/quota",
        json={
            "quota_bytes": 4096,
            "operation_limit_bytes": 4096,
            "temporary_limit_bytes": 4096,
        },
        headers=journey["headers"],
    )
    assert set_quota.status_code == 200
    exhausted = journey["session"](b"q" * 4097)
    assert exhausted.status_code == 413
    oversized = journey["client"].post(
        f"/api/v1/workspaces/{journey['workspace']}/projects/{journey['project']}/acquisitions/upload-sessions",
        data={
            "dataset_id": journey["dataset"],
            "filename": "large.bin",
            "expected_size": 100_000_001,
            "expected_sha256": hashlib.sha256(b"x").hexdigest(),
        },
        headers=journey["headers"],
    )
    assert oversized.status_code == 413
    assert _quota_usage(journey)["reserved_bytes"] == len(content)


def test_upload_session_project_authorization_cancellation_expiry_and_asset_preservation(
    upload_journey,
):
    journey = upload_journey
    content = b"preserve active and accepted data"
    created = journey["session"](content)
    session_id = created.json()["id"]
    other_client = journey["client"]
    other_client.cookies.set("dataris_session", journey["other_cookie"])
    other_headers = {"X-CSRF-Token": journey["other_csrf"]}
    assert other_client.get(_session_url(journey, session_id)).status_code == 404
    denied_cancel = other_client.delete(_session_url(journey, session_id), headers=other_headers)
    assert denied_cancel.status_code == 404
    assert _stored_session(journey, session_id)["status"] == "active"
    journey["client"].cookies.set("dataris_session", journey["owner_cookie"])
    assert (
        journey["client"]
        .delete(_session_url(journey, session_id), headers=journey["headers"])
        .status_code
        == 204
    )
    assert _quota_usage(journey)["reserved_bytes"] == 0
    assert not journey["path_for"](session_id).exists()

    expiring = journey["session"](content)
    expiring_id = expiring.json()["id"]
    accepted = journey["session"](content)
    accepted_id = accepted.json()["id"]
    assert _upload_chunk(journey, accepted_id, 0, content).status_code == 200
    assert (
        journey["client"]
        .post(_session_url(journey, accepted_id) + "/finalize", headers=journey["headers"])
        .status_code
        == 200
    )
    with journey["engine"].begin() as connection:
        from dataris.registry import application_upload_sessions

        connection.execute(
            application_upload_sessions.update()
            .where(application_upload_sessions.c.id == uuid.UUID(expiring_id))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert journey["client"].get(_session_url(journey, expiring_id)).status_code == 200
    assert _stored_session(journey, expiring_id)["status"] == "expired"
    assert _stored_session(journey, accepted_id)["status"] == "finalized"
    assert journey["path_for"](accepted_id).exists() is False
    assert _quota_usage(journey)["committed_bytes"] == len(content)


def test_upload_session_finalization_settlement_retry_is_idempotent(upload_journey, monkeypatch):
    journey = upload_journey
    content = b"verified settlement retry content"
    created = journey["session"](content)
    session_id = created.json()["id"]
    assert _upload_chunk(journey, session_id, 0, content).status_code == 200
    import dataris_api.acquisition as acquisition

    real_settle = acquisition.settle
    interrupted = False

    def fail_commit(connection, reservation_id, actual_bytes, *, commit, asset_id=None):
        nonlocal interrupted
        if commit and not interrupted:
            interrupted = True
            raise RuntimeError("test interruption after physical finalization")
        return real_settle(
            connection, reservation_id, actual_bytes, commit=commit, asset_id=asset_id
        )

    monkeypatch.setattr(acquisition, "settle", fail_commit)
    first = journey["client"].post(
        _session_url(journey, session_id) + "/finalize", headers=journey["headers"]
    )
    assert first.status_code == 500
    row = _stored_session(journey, session_id)
    assert row["status"] == "finalizing"
    asset_id, location_id = row["asset_id"], row["location_id"]
    from dataris.asset_registry import AssetRegistry

    with journey["engine"].connect() as connection:
        asset = AssetRegistry().get_asset(connection, asset_id)
        locations = AssetRegistry().list_locations(connection, asset_id)
    assert asset is not None and asset.state == "finalized"
    assert len(locations) == 1 and locations[0].id == location_id
    with journey["engine"].connect() as connection:
        root = AssetRegistry().get_storage_root(connection, locations[0].storage_id)
    assert root is not None
    if root.storage_type == "object_storage":
        from dataris.storage_backends import S3StorageBackend

        remote_content = S3StorageBackend(root).open(locations[0].relative_path).read()
        assert hashlib.sha256(remote_content).hexdigest() == hashlib.sha256(content).hexdigest()
    else:
        from dataris.local_storage import inspect_file

        physical = Path(root.configuration["root"]["uri"]) / locations[0].relative_path
        assert inspect_file(physical).observed_sha256 == hashlib.sha256(content).hexdigest()
    retried = journey["client"].post(
        _session_url(journey, session_id) + "/finalize", headers=journey["headers"]
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["asset_id"] == str(asset_id)
    assert journey["client"].post(
        _session_url(journey, session_id) + "/finalize", headers=journey["headers"]
    ).json()["asset_id"] == str(asset_id)
    assert _stored_session(journey, session_id)["status"] == "finalized"
    usage_after = _quota_usage(journey)
    assert usage_after["committed_bytes"] == len(content)
    assert usage_after["reserved_bytes"] == 0


@pytest.mark.s3
def test_s3_upload_session_resumes_and_finalizes_remote_content(upload_journey, tmp_path):
    journey = upload_journey
    if journey["s3"] is None:
        pytest.skip("requires explicitly configured disposable S3-compatible endpoint")
    content = bytes(range(251)) * 31
    content_sha256 = hashlib.sha256(content).hexdigest()
    first_part = content[:2048]
    remaining = content[len(first_part) :]
    created = journey["session"](content, filename="remote.csv")
    assert created.status_code == 201, created.text
    session_id = created.json()["id"]
    reservation_id = _stored_session(journey, session_id)["reservation_id"]
    staging = (
        Path(os.environ["DATARIS_TEMP_STORAGE_ROOT"])
        / "dataris-staging"
        / journey["remote_storage_id"]
        / session_id
    )
    assert staging.exists()
    initial = _upload_chunk(journey, session_id, 0, first_part)
    assert initial.status_code == 200, initial.text
    assert initial.json()["offset"] == len(first_part)
    # Simulate the client disappearing after its acknowledged checkpoint.
    resumed_session = journey["client"].get(_session_url(journey, session_id))
    assert resumed_session.status_code == 200
    assert resumed_session.json()["id"] == session_id
    assert resumed_session.json()["offset"] == len(first_part)
    assert _upload_chunk(journey, session_id, len(first_part), remaining).json()["offset"] == len(
        content
    )
    finalized = journey["client"].post(
        _session_url(journey, session_id) + "/finalize", headers=journey["headers"]
    )
    assert finalized.status_code == 200, finalized.text
    asset_id = finalized.json()["asset_id"]
    assert finalized.json()["sha256"] == content_sha256
    from dataris.asset_registry import AssetRegistry, asset_locations
    from dataris.registry import project_storage_reservations

    with journey["engine"].connect() as connection:
        locations = AssetRegistry().list_locations(connection, uuid.UUID(asset_id))
        root = AssetRegistry().get_storage_root(connection, uuid.UUID(journey["remote_storage_id"]))
        reservation = (
            connection.execute(
                select(project_storage_reservations).where(
                    project_storage_reservations.c.id == reservation_id
                )
            )
            .mappings()
            .one()
        )
        count = connection.execute(
            select(text("count(*)"))
            .select_from(asset_locations)
            .where(asset_locations.c.asset_id == uuid.UUID(asset_id))
        ).scalar_one()
    assert root is not None
    key = f"{root.configuration['root']['prefix']}/{locations[0].relative_path}"
    remote = journey["s3"].get_object(Bucket=journey["s3_bucket"], Key=key)
    remote_bytes = remote["Body"].read()
    assert len(remote_bytes) == len(content)
    assert hashlib.sha256(remote_bytes).hexdigest() == content_sha256
    assert count == 1
    assert len(locations) == 1 and locations[0].storage_id == uuid.UUID(
        journey["remote_storage_id"]
    )
    assert locations[0].relative_path == f"uploads/{journey['dataset']}/{asset_id}/remote.csv"
    assert reservation["state"] == "committed"
    assert reservation["actual_bytes"] == len(content)
    assert reservation["asset_id"] == uuid.UUID(asset_id)
    assert _quota_usage(journey)["committed_bytes"] == len(content)
    assert _quota_usage(journey)["reserved_bytes"] == 0
    assert not staging.exists()
    print(
        "S3_UPLOAD_EVIDENCE "
        + __import__("json").dumps(
            {
                "session_id": session_id,
                "asset_id": asset_id,
                "expected_size": len(content),
                "committed_offset": len(first_part),
                "resumed_bytes": len(remaining),
                "sha256": content_sha256,
                "remote_object_size": len(remote_bytes),
                "registry_location_count": count,
                "quota_committed_bytes": len(content),
                "quota_reserved_bytes": 0,
                "storage_id": str(locations[0].storage_id),
                "location_id": str(locations[0].id),
                "relative_path": locations[0].relative_path,
            },
            sort_keys=True,
        ),
    )
    journey["s3"].delete_object(Bucket=journey["s3_bucket"], Key=key)
    journey["s3"].delete_bucket(Bucket=journey["s3_bucket"])
