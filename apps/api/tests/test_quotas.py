from __future__ import annotations

import os
import socket
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from dataris_api.quotas import reserve, settle, usage
from fastapi import HTTPException
from sqlalchemy import create_engine, text, update

from dataris.registry import (
    assets,
    project_storage_quotas,
    project_storage_reservations,
    projects,
    registry_identities,
)
from dataris.storage_lifecycle import reconcile_project_operations


@pytest.mark.postgres
@pytest.mark.skipif(not os.environ.get("DATARIS_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_project_storage_quota_reservations_are_serialized_and_idempotent():
    engine = create_engine(os.environ["DATARIS_TEST_DSN"])
    project_id = uuid4()
    schema = f"quota_test_{uuid4().hex}"
    connection = None
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection = engine.connect()
        transaction = connection.begin()
        connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        from dataris.registry import registry_metadata

        registry_metadata.create_all(connection)
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(
            projects.insert().values(id=project_id, name="Quota test", configuration={})
        )
        connection.execute(
            project_storage_quotas.insert().values(
                project_id=project_id,
                quota_bytes=100,
                operation_limit_bytes=100,
                temporary_limit_bytes=20,
            )
        )
        transaction.commit()
        connection.close()

        def reserve_half(operation: str):
            with engine.connect() as concurrent_connection:
                transaction = concurrent_connection.begin()
                concurrent_connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                concurrent_connection.execute(text("SELECT 1 FROM project_storage_quotas LIMIT 0"))
                try:
                    result = reserve(
                        concurrent_connection, project_id, operation, "preserved_data", 60
                    )
                    transaction.commit()
                    return result
                except HTTPException:
                    transaction.rollback()
                    return None
                finally:
                    concurrent_connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(reserve_half, ("first", "second")))
        assert sum(item is not None for item in outcomes) == 1
    finally:
        if connection is not None and not connection.closed:
            connection.close()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


@pytest.mark.postgres
@pytest.mark.skipif(not os.environ.get("DATARIS_TEST_DSN"), reason="requires isolated PostgreSQL")
def test_reservation_retries_commit_once_and_release_unused_bytes(monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(os.environ["DATARIS_TEST_DSN"])
    project_id = uuid4()
    schema = f"quota_test_{uuid4().hex}"
    connection = None
    transaction = None
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        connection = engine.connect()
        transaction = connection.begin()
        connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        from dataris.registry import registry_metadata

        registry_metadata.create_all(connection)
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(
            projects.insert().values(id=project_id, name="Quota test", configuration={})
        )
        asset_id = uuid4()
        connection.execute(registry_identities.insert().values(id=asset_id, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=asset_id,
                dataset_id=None,
                release_id=None,
                snapshot_id=None,
                role="original",
                original_filename="synthetic.bin",
                media_type="application/octet-stream",
                byte_size=35,
                integrity={},
                provenance_refs=[],
                relationships=[],
                state="finalized",
                metadata={},
            )
        )
        connection.execute(
            project_storage_quotas.insert().values(
                project_id=project_id,
                quota_bytes=100,
                operation_limit_bytes=80,
                temporary_limit_bytes=20,
            )
        )
        reservation_id = reserve(connection, project_id, "retry-key", "preserved_data", 80)
        assert reserve(connection, project_id, "retry-key", "preserved_data", 80) == reservation_id
        settle(connection, reservation_id, 35, commit=True, asset_id=asset_id)
        settle(connection, reservation_id, 35, commit=True, asset_id=asset_id)
        assert usage(connection, project_id)["committed_bytes"] == 35
        assert usage(connection, project_id)["reserved_bytes"] == 0
        transaction.commit()
        transaction = connection.begin()
        connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        with pytest.raises(HTTPException):
            reserve(connection, project_id, "too-large", "temporary_workspace", 21)
        unused = reserve(connection, project_id, "unused", "temporary_workspace", 20)
        settle(connection, unused, 0, commit=False)
        assert usage(connection, project_id)["reserved_bytes"] == 0
        abandoned = reserve(connection, project_id, "abandoned", "temporary_workspace", 15)
        connection.execute(
            update(project_storage_reservations)
            .where(project_storage_reservations.c.id == abandoned)
            .values(owner_pid=987654321, owner_host=socket.gethostname())
        )

        monkeypatch.setattr("dataris.storage_lifecycle._owner_process_stopped", lambda _pid: True)
        plan = reconcile_project_operations(connection, project_id, dry_run=True)
        assert {item["id"] for item in plan["candidates"]} == {str(abandoned)}
        assert usage(connection, project_id)["reserved_bytes"] == 15
        reconcile_project_operations(connection, project_id, dry_run=False)
        assert usage(connection, project_id)["reserved_bytes"] == 0
    finally:
        if connection is not None and not connection.closed:
            if transaction is not None:
                transaction.rollback()
            connection.close()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
