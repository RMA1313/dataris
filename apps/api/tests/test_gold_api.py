from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from dataris_api.authorization import authorization_metadata
from dataris_api.identity import identity_metadata
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, text

from dataris.registry import registry_metadata

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def gold_api_engine() -> Iterator[Engine]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"gold_api_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = MetaData()
    _ = authorization_metadata
    for table in (*registry_metadata.sorted_tables, *identity_metadata.sorted_tables):
        table.to_metadata(metadata, schema=schema)
    metadata.create_all(engine)
    from dataris_api.gold import gold_recipe_metadata

    gold_recipe_metadata.create_all(
        engine.execution_options(schema_translate_map={None: schema}),
        tables=list(gold_recipe_metadata.tables.values()),
    )
    yield engine.execution_options(schema_translate_map={None: schema})
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()


def _client(engine: Engine, actor_id: uuid.UUID, workspace_id: uuid.UUID, project_id: uuid.UUID):
    from dataris_api.authorization import assign_scoped_role
    from dataris_api.identity import users, workspace_projects, workspaces

    from dataris.registry import projects, registry_identities

    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor_id,
                issuer="https://test",
                subject=str(actor_id),
                display_name="Gold API",
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspaces.insert().values(
                id=workspace_id, name="Gold", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(projects.insert().values(id=project_id, name="Gold", configuration={}))
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace_id, project_id=project_id, status="active", created_at=now
            )
        )
        assign_scoped_role(connection, actor_id, "project_admin", "project", str(project_id), now)

    app = FastAPI()
    app.state.engine = engine

    def authenticate(request):
        request.state.session = {"user_id": actor_id}

    app.state.authenticate_session = authenticate
    from dataris_api.gold import router

    app.include_router(router)
    return TestClient(app), workspace_id, project_id


def _valid_configuration() -> dict:
    return {
        "contract_version": "1.0",
        "kind": "gold_integration",
        "definition_id": str(uuid.uuid4()),
        "operation": "join",
        "inputs": [
            {
                "asset_id": str(uuid.uuid4()),
                "alias": "left_data",
                "acceptance_scope": {"scope": "intrinsic"},
                "schema": {
                    "key_a": {"name": "key_a", "type": "int64"},
                    "key_b": {"name": "key_b", "type": "string"},
                },
            },
            {
                "asset_id": str(uuid.uuid4()),
                "alias": "right_data",
                "acceptance_scope": {"scope": "intrinsic"},
                "schema": {
                    "id_a": {"name": "id_a", "type": "int64"},
                    "id_b": {"name": "id_b", "type": "string"},
                    "value": {"name": "value", "type": "string"},
                },
            },
        ],
        "join": {
            "type": "left",
            "keys": [{"left": "key_a", "right": "id_a"}, {"left": "key_b", "right": "id_b"}],
            "cardinality": "one_to_one",
            "null_keys": "report",
            "unmatched": "report",
            "record_loss": "report",
        },
        "columns": [
            {
                "name": "value",
                "expression": {"op": "column", "input": "right_data", "name": "value"},
            }
        ],
        "output_schema": [{"name": "value", "type": "string", "nullable": True}],
        "limits": {
            "memory_limit": "64MB",
            "threads": 1,
            "max_temp_bytes": 1048576,
            "max_output_rows": 100,
            "max_execution_seconds": 30,
        },
    }


def _register_parquet_inputs(
    engine: Engine, project_id: uuid.UUID, workspace_id: uuid.UUID, root: Path
):
    from dataris.asset_registry import AssetRegistry
    from dataris.local_storage import inspect_file
    from dataris.registry import project_datasets, registry_identities

    registry = AssetRegistry()
    dataset_ids = [uuid.uuid4(), uuid.uuid4()]
    asset_ids = [uuid.uuid4(), uuid.uuid4()]
    location_ids = [uuid.uuid4(), uuid.uuid4()]
    storage_id = uuid.uuid4()
    root.mkdir(parents=True, exist_ok=True)
    paths = [root / "left.parquet", root / "right.parquet"]
    pq.write_table(pa.table({"key_a": [1, 2], "key_b": ["x", "y"]}), paths[0])
    pq.write_table(pa.table({"id_a": [1], "id_b": ["x"], "value": ["joined"]}), paths[1])
    with engine.begin() as connection:
        for dataset_id in dataset_ids:
            registry_identities.insert().values(id=dataset_id, kind="dataset")
            from dataris.registry import Registry

            Registry().register(
                connection,
                "dataset",
                {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
            )
            connection.execute(
                project_datasets.insert().values(
                    project_id=project_id, dataset_id=dataset_id, enabled=True
                )
            )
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
        for dataset_id, asset_id, location_id, path in zip(
            dataset_ids, asset_ids, location_ids, paths, strict=True
        ):
            inspection = inspect_file(path)
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "dataset_ref": str(dataset_id),
                    "role": "derived",
                    "original_filename": path.name,
                    "media_type": "application/vnd.apache.parquet",
                    "byte_size": inspection.observed_byte_size,
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": inspection.observed_sha256,
                        "observed_byte_size": inspection.observed_byte_size,
                        "verified_at": datetime.now(UTC).isoformat(),
                        "verification_evidence_ref": "test",
                    },
                    "provenance_refs": ["test://input"],
                    "relationships": [],
                    "state": "finalized",
                    "metadata": {"schema": {"columns": []}},
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(asset_id),
                    "storage_ref": str(storage_id),
                    "relative_path": path.name,
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "verified_at": datetime.now(UTC).isoformat(),
                        "evidence_ref": "test",
                        "observed_sha256": inspection.observed_sha256,
                        "observed_byte_size": inspection.observed_byte_size,
                    },
                },
            )
    return asset_ids, location_ids


def test_gold_validation_rejects_duplicate_composite_keys(gold_api_engine: Engine) -> None:
    actor, workspace, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    client, workspace, project = _client(gold_api_engine, actor, workspace, project)
    configuration = _valid_configuration()
    configuration["join"]["keys"].append(configuration["join"]["keys"][0])
    response = client.post(
        f"/api/v1/workspaces/{workspace}/projects/{project}/gold/validate",
        json={"configuration": configuration},
    )
    assert response.status_code == 200
    assert response.json()["valid"] is False
    unauthorized = client.get(
        f"/api/v1/workspaces/{workspace}/projects/{uuid.uuid4()}/gold/capabilities"
    )
    assert unauthorized.status_code == 404


def test_gold_recipe_revisions_are_immutable_and_project_scoped(gold_api_engine: Engine) -> None:
    actor, workspace, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    client, workspace, project = _client(gold_api_engine, actor, workspace, project)
    configuration = _valid_configuration()
    path = f"/api/v1/workspaces/{workspace}/projects/{project}/gold/recipes"
    payload = {"name": "Join", "description": "", "configuration": configuration}
    created = client.post(path, json=payload)
    assert created.status_code == 201, created.text
    recipe_id = created.json()["id"]
    revised = client.put(f"{path}/{recipe_id}", json={**payload, "name": "Join revised"})
    assert revised.status_code == 200, revised.text
    assert revised.json()["revision"] == 2
    history = client.get(f"{path}/{recipe_id}/revisions")
    assert history.status_code == 200, history.text
    assert [item["revision"] for item in history.json()["items"]] == [1, 2]
    revision = client.get(f"{path}/{recipe_id}/revisions/1")
    assert revision.status_code == 200
    assert revision.json()["configuration"] == configuration
    from dataris_api.gold import gold_recipe_revisions

    with gold_api_engine.begin() as connection:
        revisions = (
            connection.execute(
                gold_recipe_revisions.select()
                .where(gold_recipe_revisions.c.recipe_id == uuid.UUID(recipe_id))
                .order_by(gold_recipe_revisions.c.revision)
            )
            .mappings()
            .all()
        )
    assert [item["revision"] for item in revisions] == [1, 2]
    assert revisions[0]["fingerprint"] == created.json()["fingerprint"]
    assert revisions[0]["configuration"] == configuration
    archived = client.delete(f"{path}/{recipe_id}")
    assert archived.status_code == 204
    assert client.get(path).json()["items"] == []
    foreign = client.get(
        f"/api/v1/workspaces/{workspace}/projects/{uuid.uuid4()}/gold/recipes/{recipe_id}"
    )
    assert foreign.status_code == 404


def test_gold_recipe_rejects_invalid_configuration(gold_api_engine: Engine) -> None:
    actor, workspace, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    client, workspace, project = _client(gold_api_engine, actor, workspace, project)
    response = client.post(
        f"/api/v1/workspaces/{workspace}/projects/{project}/gold/recipes",
        json={"name": "Bad", "configuration": {"kind": "gold_integration"}},
    )
    assert response.status_code == 422


def test_gold_preview_uses_registered_parquet_values_without_mutation(
    gold_api_engine: Engine, tmp_path: Path
) -> None:
    actor, workspace, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    client, workspace, project = _client(gold_api_engine, actor, workspace, project)
    assets, locations = _register_parquet_inputs(
        gold_api_engine, project, workspace, tmp_path / "registered"
    )
    configuration = _valid_configuration()
    for index, item in enumerate(configuration["inputs"]):
        item["asset_id"] = str(assets[index])
    response = client.post(
        f"/api/v1/workspaces/{workspace}/projects/{project}/gold/preview",
        json={
            "inputs": [
                {"asset_id": str(assets[index]), "location_id": str(locations[index])}
                for index in range(2)
            ],
            "configuration": configuration,
            "rows": 10,
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["valid"] is True, response.json()
    assert response.json()["rows"] == [{"value": "joined"}, {"value": None}]
    assert response.json()["schema"] == [{"name": "value", "type": "VARCHAR"}]
    assert response.json()["diagnostics"]["input_record_counts"] == {
        "left_data": 2,
        "right_data": 1,
    }
    assert (tmp_path / "registered" / "left.parquet").exists()
    union = {
        "contract_version": "1.0",
        "kind": "gold_integration",
        "definition_id": str(uuid.uuid4()),
        "operation": "union",
        "inputs": [
            {
                "asset_id": str(assets[0]),
                "alias": "left_data",
                "columns": {"value": "key_b"},
            },
            {
                "asset_id": str(assets[1]),
                "alias": "right_data",
                "columns": {"value": "value"},
            },
        ],
        "output_schema": [{"name": "value", "type": "string", "nullable": False}],
        "limits": configuration["limits"],
    }
    union_response = client.post(
        f"/api/v1/workspaces/{workspace}/projects/{project}/gold/preview",
        json={
            "inputs": [
                {"asset_id": str(assets[index]), "location_id": str(locations[index])}
                for index in range(2)
            ],
            "configuration": union,
            "rows": 10,
        },
    )
    assert union_response.json()["valid"] is True, union_response.json()
    assert union_response.json()["rows"] == [
        {"value": "x"},
        {"value": "y"},
        {"value": "joined"},
    ]
    assert union_response.json()["diagnostics"]["input_record_counts"] == {
        "left_data": 2,
        "right_data": 1,
    }


def test_gold_preview_requires_project_content_permission(gold_api_engine: Engine) -> None:
    from dataris_api.identity import users, workspace_projects, workspaces

    from dataris.registry import projects, registry_identities

    actor, workspace, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    with gold_api_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://test",
                subject=str(actor),
                display_name="Viewer",
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspaces.insert().values(
                id=workspace, name="Gold", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(registry_identities.insert().values(id=project, kind="project"))
        connection.execute(projects.insert().values(id=project, name="Gold", configuration={}))
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace, project_id=project, status="active", created_at=now
            )
        )
    app = FastAPI()
    app.state.engine = gold_api_engine
    app.state.authenticate_session = lambda request: setattr(
        request.state, "session", {"user_id": actor}
    )
    from dataris_api.gold import router

    app.include_router(router)
    with TestClient(app) as client:
        response = client.get(f"/api/v1/workspaces/{workspace}/projects/{project}/gold/inputs")
    assert response.status_code == 404
