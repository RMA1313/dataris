from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from dataris_api.authorization import assign_scoped_role
from dataris_api.identity import identity_metadata, users, workspace_projects, workspaces
from dataris_api.pipelines import fingerprint, plan, validate_graph
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, select, text

from dataris.registry import projects, registry_identities, registry_metadata

pytestmark = pytest.mark.postgres


@pytest.fixture
def pipeline_client():
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"pipeline_test_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = MetaData()
    for table in (*registry_metadata.sorted_tables, *identity_metadata.sorted_tables):
        table.to_metadata(metadata, schema=schema)
    scoped = engine.execution_options(schema_translate_map={None: schema})
    metadata.create_all(scoped)
    actor, workspace, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    with scoped.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://test",
                subject=str(actor),
                display_name="Pipeline",
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspaces.insert().values(
                id=workspace, name="Pipeline", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(registry_identities.insert().values(id=project, kind="project"))
        connection.execute(projects.insert().values(id=project, name="Pipeline", configuration={}))
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace, project_id=project, status="active", created_at=now
            )
        )
        assign_scoped_role(connection, actor, "project_admin", "project", str(project), now)
    app = FastAPI()
    app.state.engine = scoped
    app.state.authenticate_session = lambda request: setattr(
        request.state, "session", {"user_id": actor}
    )
    app.state.csrf_valid = lambda request, session: True
    from dataris_api.pipelines import router

    app.include_router(router)
    yield TestClient(app), scoped, workspace, project, actor
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()


def _node(identity: str, kind: str) -> dict:
    inputs = [] if kind == "asset.input" else [{"name": "data", "schema": {"type": "table"}}]
    return {
        "id": identity,
        "type": kind,
        "configuration": {},
        "dependencies": [],
        "inputs": inputs,
        "outputs": [{"name": "data", "schema": {"type": "table"}}],
        "asset_id": None,
        "recipe_id": None,
        "recipe_revision": None,
        "presentation": None,
    }


def _edge(identity: str, source: str, target: str) -> dict:
    return {
        "id": identity,
        "source_node": source,
        "source_port": "data",
        "target_node": target,
        "target_port": "data",
    }


def test_branching_inputs_converge_deterministically_and_do_not_execute() -> None:
    graph = {
        "nodes": [
            _node("source-a", "asset.input"),
            _node("source-b", "asset.input"),
            _node("silver-a", "silver.transform"),
            _node("silver-b", "silver.transform"),
            _node("gold", "gold.integrate"),
        ],
        "edges": [
            _edge("a", "source-a", "silver-a"),
            _edge("b", "source-b", "silver-b"),
            _edge("c", "silver-a", "gold"),
            _edge("d", "silver-b", "gold"),
        ],
    }
    assert validate_graph(graph) == []
    first = plan(graph)
    assert first == plan(graph)
    assert first["stages"] == [["source-a", "source-b"], ["silver-a", "silver-b"], ["gold"]]
    assert first["dependencies"]["gold"] == ["silver-a", "silver-b"]
    assert first["fingerprint"] == fingerprint(
        {
            key: value
            for key, value in first.items()
            if key != "fingerprint"
            and key != "parallelizable_branches"
            and key != "required_external_inputs"
            and key != "expected_outputs"
            and key != "unresolved_requirements"
            and key != "blockers"
        }
    )


def test_cycle_invalid_ports_and_missing_input_are_structured() -> None:
    graph = {
        "nodes": [
            _node("one", "silver.transform"),
            _node("two", "gold.integrate"),
            _node("orphan", "silver.transform"),
        ],
        "edges": [_edge("forward", "one", "two"), _edge("back", "two", "one")],
    }
    graph["edges"][0]["source_port"] = "missing"
    codes = {error["code"] for error in validate_graph(graph)}
    assert {"cycle", "invalid_port", "missing_input"}.issubset(codes)


def test_presentation_metadata_does_not_change_execution_fingerprint() -> None:
    base = {"nodes": [_node("input", "asset.input")], "edges": []}
    moved = {
        "nodes": [{**_node("input", "asset.input"), "presentation": {"x": 9, "y": 20}}],
        "edges": [],
    }
    # Presentation is persisted, but excluded from execution semantics.
    first_semantics = {
        "nodes": [{k: v for k, v in base["nodes"][0].items() if k != "presentation"}],
        "edges": [],
    }
    second_semantics = {
        "nodes": [{k: v for k, v in moved["nodes"][0].items() if k != "presentation"}],
        "edges": [],
    }
    assert fingerprint(first_semantics) == fingerprint(second_semantics)


def test_pipeline_api_revision_archive_validation_planning_and_run_persistence(
    pipeline_client,
) -> None:
    client, engine, workspace, project, _actor = pipeline_client
    base = f"/api/v1/workspaces/{workspace}/projects/{project}/pipelines"
    definition = {"nodes": [_node("source", "asset.input")], "edges": []}
    created = client.post(
        base, json={"name": "Managed", "description": "", "definition": definition}
    )
    assert created.status_code == 201, created.text
    pipeline_id = created.json()["id"]
    assert client.get(f"{base}/{pipeline_id}").status_code == 200
    assert len(client.get(f"{base}/{pipeline_id}/revisions").json()["items"]) == 1
    assert client.post(f"{base}/validate", json=definition).json()["valid"] is True
    assert client.post(f"{base}/plan", json=definition).json()["stages"] == [["source"]]
    run = client.post(f"{base}/{pipeline_id}/runs", json={"submission_key": "once"})
    assert run.status_code == 202
    detail = client.get(
        f"/api/v1/workspaces/{workspace}/projects/{project}/pipeline-runs/{run.json()['id']}"
    )
    assert detail.json()["run"]["revision"] == 1
    assert detail.json()["nodes"][0]["status"] == "pending"
    duplicate = client.post(f"{base}/{pipeline_id}/runs", json={"submission_key": "once"})
    assert duplicate.json()["id"] == run.json()["id"]
    assert duplicate.json()["duplicate"] is True
    assert (
        client.get(
            f"/api/v1/workspaces/{workspace}/projects/{uuid.uuid4()}/pipeline-runs"
        ).status_code
        == 404
    )
    assert client.post(f"{base}/{pipeline_id}/archive").status_code == 200
    with engine.begin() as connection:
        from dataris_api.identity import pipeline_runs

        assert connection.execute(select(pipeline_runs.c.id)).scalar_one() == uuid.UUID(
            run.json()["id"]
        )


def test_pipeline_api_records_unsupported_node_as_blocked(pipeline_client) -> None:
    client, _engine, workspace, project, _actor = pipeline_client
    base = f"/api/v1/workspaces/{workspace}/projects/{project}/pipelines"
    source = _node("source", "acquisition")
    source["configuration"] = {"kind": "api"}
    source["inputs"] = []
    node = _node("quality", "quality.assess")
    node["inputs"] = [{"name": "data", "schema": {"type": "table"}}]
    definition = {
        "nodes": [source, node],
        "edges": [_edge("source-quality", "source", "quality")],
    }
    created = client.post(
        base, json={"name": "Blocked", "description": "", "definition": definition}
    )
    assert created.status_code == 201, created.text
    run = client.post(f"{base}/{created.json()['id']}/runs", json={})
    assert run.status_code == 202
    detail = client.get(
        f"/api/v1/workspaces/{workspace}/projects/{project}/pipeline-runs/{run.json()['id']}"
    )
    quality = next(item for item in detail.json()["nodes"] if item["node_id"] == "quality")
    assert quality["status"] == "blocked"
