from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from dataris_api import operations
from dataris_api.authorization import assign_scoped_role, assignments, ensure_role
from dataris_api.identity import identity_metadata, users, workspace_projects, workspaces
from dataris_api.operations import submit_acquisition_service
from fastapi import HTTPException
from sqlalchemy import MetaData, create_engine, func, select, text
from sqlalchemy.exc import IntegrityError

from dataris.registry import (
    acquisition_schedule_runs,
    acquisition_schedules,
    projects,
    registry_identities,
    registry_metadata,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine


@pytest.fixture
def schedule_engine() -> Iterator[Engine]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"schedule_test_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = MetaData()
    for table in (*registry_metadata.sorted_tables, *identity_metadata.sorted_tables):
        if table.name not in metadata.tables:
            table.to_metadata(metadata, schema=schema)
    metadata.create_all(engine)
    yield engine.execution_options(schema_translate_map={None: schema})
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()


@pytest.mark.postgres
def test_scheduled_submission_rechecks_revoked_principal(schedule_engine: Engine) -> None:
    now = datetime.now(UTC)
    actor, workspace_id, project_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    dataset_id, source_id = uuid.uuid4(), uuid.uuid4()
    with schedule_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://issuer.test",
                subject=str(actor),
                display_name="Principal",
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspaces.insert().values(
                id=workspace_id, name="W", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(projects.insert().values(id=project_id, name="P", configuration={}))
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace_id, project_id=project_id, status="active", created_at=now
            )
        )
        role_id = ensure_role(connection, "project_admin")
        assign_scoped_role(connection, actor, "project_admin", "project", str(project_id), now)
        connection.execute(
            assignments.delete().where(
                assignments.c.user_id == actor, assignments.c.role_id == role_id
            )
        )
        connection.execute(
            acquisition_schedules.insert().values(
                id=uuid.uuid4(),
                project_id=project_id,
                created_by=actor,
                execution_principal_id=actor,
                name="revoked",
                kind="url",
                configuration={
                    "url": "https://example.test/data",
                    "dataset_id": str(dataset_id),
                    "source_id": str(source_id),
                },
                schedule_type="once",
                schedule_value=now.isoformat(),
                timezone="UTC",
                enabled=True,
                next_run_at=now,
                next_dispatch_at=now,
            )
        )
    with pytest.raises(HTTPException):
        submit_acquisition_service(
            schedule_engine,
            actor,
            project_id,
            "url",
            {
                "url": "https://example.test/data",
                "dataset_id": str(dataset_id),
                "source_id": str(source_id),
            },
            lambda *_: None,
        )


@pytest.mark.postgres
def test_schedule_occurrence_has_unique_identity(schedule_engine: Engine) -> None:
    schedule_id, project_id = uuid.uuid4(), uuid.uuid4()
    instant = datetime.now(UTC)
    with schedule_engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(projects.insert().values(id=project_id, name="P", configuration={}))
        connection.execute(
            acquisition_schedules.insert().values(
                id=schedule_id,
                project_id=project_id,
                created_by=uuid.uuid4(),
                execution_principal_id=uuid.uuid4(),
                name="unique",
                kind="url",
                configuration={},
                schedule_type="once",
                schedule_value=instant.isoformat(),
                timezone="UTC",
                enabled=True,
                next_run_at=instant,
                next_dispatch_at=instant,
            )
        )
    # The database uniqueness constraint is the final cross-dispatcher fence.
    with pytest.raises(IntegrityError), schedule_engine.begin() as connection:
        values = {
            "id": uuid.uuid4(),
            "schedule_id": schedule_id,
            "scheduled_for": instant,
            "status": "skipped",
        }
        connection.execute(acquisition_schedule_runs.insert().values(**values))
        connection.execute(
            acquisition_schedule_runs.insert().values(**(values | {"id": uuid.uuid4()}))
        )


@pytest.mark.postgres
def test_dispatch_retry_reuses_operation_identity(
    schedule_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataris_api import operations
    from dataris_api.schedules import dispatch_due_schedules

    schedule_id, project_id = uuid.uuid4(), uuid.uuid4()
    instant = datetime.now(UTC)
    with schedule_engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(projects.insert().values(id=project_id, name="P", configuration={}))
        connection.execute(
            acquisition_schedules.insert().values(
                id=schedule_id,
                project_id=project_id,
                created_by=uuid.uuid4(),
                execution_principal_id=uuid.uuid4(),
                name="retry",
                kind="url",
                configuration={
                    "url": "https://example.test/data",
                    "dataset_id": str(uuid.uuid4()),
                    "source_id": str(uuid.uuid4()),
                },
                schedule_type="once",
                schedule_value=instant.isoformat(),
                timezone="UTC",
                enabled=True,
                next_run_at=instant,
                next_dispatch_at=instant,
            )
        )
    identities: list[uuid.UUID] = []

    def service(engine, actor, project, kind, config, dispatch, *, operation_id):
        identities.append(operation_id)
        if len(identities) == 1:
            raise HTTPException(503, "Airflow handoff uncertain")
        return {"operation_id": str(operation_id)}

    monkeypatch.setattr(operations, "submit_acquisition_service", service)
    assert dispatch_due_schedules(schedule_engine, lambda *_: None, now=instant) == 0
    assert (
        dispatch_due_schedules(
            schedule_engine, lambda *_: None, now=instant + timedelta(seconds=121)
        )
        == 1
    )
    assert identities[0] == identities[1]
    with schedule_engine.connect() as connection:
        assert (
            connection.execute(
                select(func.count())
                .select_from(acquisition_schedule_runs)
                .where(acquisition_schedule_runs.c.schedule_id == schedule_id)
            ).scalar_one()
            == 1
        )


@pytest.mark.postgres
def test_dispatch_retries_same_occurrence_operation_identity(
    schedule_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataris_api.schedules import dispatch_due_schedules

    schedule_id, project_id = uuid.uuid4(), uuid.uuid4()
    instant = datetime.now(UTC)
    with schedule_engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(projects.insert().values(id=project_id, name="P", configuration={}))
        connection.execute(
            acquisition_schedules.insert().values(
                id=schedule_id,
                project_id=project_id,
                created_by=uuid.uuid4(),
                execution_principal_id=uuid.uuid4(),
                name="retry",
                kind="url",
                configuration={
                    "url": "https://example.test/data",
                    "dataset_id": str(uuid.uuid4()),
                    "source_id": str(uuid.uuid4()),
                },
                schedule_type="once",
                schedule_value=instant.isoformat(),
                timezone="UTC",
                enabled=True,
                next_run_at=instant,
                next_dispatch_at=instant,
            )
        )

    operation_ids: list[uuid.UUID] = []
    fail = True

    def service(engine, actor, project, kind, configuration, dispatch, *, operation_id):
        nonlocal fail
        operation_ids.append(operation_id)
        if fail:
            fail = False
            raise HTTPException(503, "temporary Airflow failure")
        return {"operation_id": str(operation_id)}

    monkeypatch.setattr(operations, "submit_acquisition_service", service)
    dispatch_due_schedules(schedule_engine, lambda *_: None, now=instant)
    dispatch_due_schedules(schedule_engine, lambda *_: None, now=instant + timedelta(seconds=121))
    assert len(operation_ids) == 2
    assert operation_ids[0] == operation_ids[1]
    with schedule_engine.connect() as connection:
        assert (
            connection.execute(
                acquisition_schedule_runs.select().where(
                    acquisition_schedule_runs.c.schedule_id == schedule_id
                )
            )
            .all()
            .__len__()
            == 1
        )
