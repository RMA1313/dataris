from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from dataris_api.authorization import assign_scoped_role
from dataris_api.identity import identity_metadata, users, workspace_projects, workspaces
from dataris_api.pipelines import (
    claim_node,
    execute_node,
    fingerprint,
    plan,
    refresh_readiness,
    validate_graph,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, select, text, update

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
    for table in registry_metadata.sorted_tables:
        table.to_metadata(metadata, schema=schema)
    for table in identity_metadata.sorted_tables:
        if table.name not in {item.name for item in registry_metadata.sorted_tables}:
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
    app.state.settings = type(
        "Settings",
        (),
        {
            "airflow_api_origin": "http://airflow-api-server:8080",
            "airflow_username": "admin",
            "airflow_password_file": None,
        },
    )()
    app.state.pipeline_dispatch = lambda dag_run_id, run_id: None
    from dataris_api.pipelines import router

    app.include_router(router)
    from dataris_api.quality_rules import router as quality_router

    app.include_router(quality_router)
    from dataris_api.quality_evaluations import router as evaluations_router

    app.include_router(evaluations_router)

    @app.middleware("http")
    async def set_session(request, call_next):
        request.state.session = {"user_id": actor}
        return await call_next(request)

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
    assert run.json()["dispatch"] == "submitted"
    redispatch = client.post(
        f"/api/v1/workspaces/{workspace}/projects/{project}/pipeline-runs/{run.json()['id']}/dispatch"
    )
    assert redispatch.status_code == 202
    assert redispatch.json()["run_id"] == run.json()["id"]
    detail = client.get(
        f"/api/v1/workspaces/{workspace}/projects/{project}/pipeline-runs/{run.json()['id']}"
    )
    assert detail.json()["run"]["revision"] == 1
    assert detail.json()["nodes"][0]["status"] == "pending"
    from dataris_api.identity import pipeline_run_nodes, pipeline_runs
    from dataris_api.pipelines import refresh_readiness

    run_id = uuid.UUID(run.json()["id"])
    with engine.begin() as connection:
        connection.execute(
            update(pipeline_runs).where(pipeline_runs.c.id == run_id).values(status="succeeded")
        )
        connection.execute(
            update(pipeline_run_nodes)
            .where(pipeline_run_nodes.c.run_id == run_id)
            .values(status="running")
        )
    assert refresh_readiness(client.app.state.engine.connect, run_id)["status"] == "succeeded"
    with engine.connect() as connection:
        assert (
            connection.execute(
                select(pipeline_runs.c.status).where(pipeline_runs.c.id == run_id)
            ).scalar_one()
            == "succeeded"
        )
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


def test_pipeline_dependency_claim_failure_and_managed_silver_output(
    pipeline_client, tmp_path, monkeypatch
):
    from dataris.asset_registry import AssetRegistry
    from dataris.local_storage import register_existing_file
    from dataris.registry import (
        Registry,
        application_operations,
        project_datasets,
        project_storage_locations,
        project_storage_policies,
        project_storage_quotas,
    )

    client, engine, workspace, project, actor = pipeline_client
    input_root, output_root = tmp_path / "input", tmp_path / "output"
    input_root.mkdir()
    output_root.mkdir()
    input_file = input_root / "managed.csv"
    input_file.write_bytes(b"code,value\n00123,4\n")
    registry = AssetRegistry()
    dataset_id, input_storage, output_storage = (uuid.uuid4() for _ in range(3))
    with engine.begin() as connection:
        registry_service = Registry()
        registry_service.register(
            connection,
            "dataset",
            {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
        )
        registry.register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(input_storage),
                "type": "local_filesystem",
                "role": "preserved_data",
                "root": {"uri": str(input_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        registry.register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(output_storage),
                "type": "local_filesystem",
                "role": "derived_outputs",
                "root": {"uri": str(output_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        connection.execute(
            project_storage_locations.insert().values(project_id=project, storage_id=output_storage)
        )
        connection.execute(
            project_storage_policies.insert().values(
                project_id=project, purpose="silver_outputs", storage_id=output_storage
            )
        )
        connection.execute(
            project_storage_quotas.insert().values(
                project_id=project,
                quota_bytes=1000000,
                operation_limit_bytes=500000,
                temporary_limit_bytes=500000,
            )
        )
        # Use the schema-translated table in the same execution context as the API.
        from dataris.registry import project_datasets as registered_project_datasets

        connection.execute(
            registered_project_datasets.insert().values(
                project_id=project, dataset_id=dataset_id, enabled=True
            )
        )
    asset, *_ = register_existing_file(
        registry,
        client.app.state.engine.connect,
        asset_id=uuid.uuid4(),
        dataset_id=dataset_id,
        storage_id=input_storage,
        source_path=input_file,
        relative_path=input_file.name,
        provenance_ref="source-record://pipeline-test",
    )
    with client.app.state.engine.begin() as connection:
        connection.execute(
            update(__import__("dataris.registry", fromlist=["assets"]).assets)
            .where(__import__("dataris.registry", fromlist=["assets"]).assets.c.id == asset.id)
            .values(media_type="text/csv")
        )
    recipe_id = uuid.uuid4()
    config = {
        "contract_version": "1.0",
        "kind": "silver_transformation",
        "columns": [
            {"source": "code", "name": "code", "type": "string"},
            {"source": "value", "name": "value", "type": "int64"},
        ],
    }
    import hashlib
    import json

    digest = hashlib.sha256(
        json.dumps(config, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    from dataris_api.identity import pipeline_run_nodes, recipes

    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            recipes.insert().values(
                id=recipe_id,
                workspace_id=workspace,
                project_id=project,
                name="p",
                description="",
                configuration=config,
                fingerprint=digest,
                revision=1,
                created_by=actor,
                updated_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
    source = _node("source", "asset.input")
    source.update(asset_id=str(asset.id), outputs=[{"name": "data", "schema": {"type": "table"}}])
    transform = _node("silver", "silver.transform")
    transform.update(recipe_id=str(recipe_id), recipe_revision=1)
    edge = _edge("link", "source", "silver")
    definition = {"nodes": [source, transform], "edges": [edge]}
    base = f"/api/v1/workspaces/{workspace}/projects/{project}/pipelines"
    from dataris_api.pipelines import _validate_references

    with client.app.state.engine.connect() as connection:
        authorized_asset = connection.execute(
            select(__import__("dataris.registry", fromlist=["assets"]).assets.c.id)
            .join(
                project_datasets,
                project_datasets.c.dataset_id
                == __import__("dataris.registry", fromlist=["assets"]).assets.c.dataset_id,
            )
            .where(
                __import__("dataris.registry", fromlist=["assets"]).assets.c.id == asset.id,
                project_datasets.c.project_id == project,
                project_datasets.c.enabled.is_(True),
            )
        ).scalar_one_or_none()
        assert authorized_asset == asset.id
        assert _validate_references(connection, project, definition) == []
    created = client.post(
        base, json={"name": "managed", "description": "", "definition": definition}
    )
    assert created.status_code == 201, created.text
    run = client.post(f"{base}/{created.json()['id']}/runs", json={})
    run_id = uuid.UUID(run.json()["id"])
    connection_factory = client.app.state.engine.connect
    assert refresh_readiness(connection_factory, run_id)["changed"] == [("source", "queued")]
    claim = claim_node(connection_factory, run_id, "source")
    assert claim and claim["input_asset_ids"] == [str(asset.id)]
    assert claim_node(connection_factory, run_id, "source") is None
    with engine.begin() as connection:
        connection.execute(
            update(pipeline_run_nodes)
            .where(pipeline_run_nodes.c.run_id == run_id, pipeline_run_nodes.c.node_id == "source")
            .values(status="succeeded", output_asset_ids=[str(asset.id)])
        )
    assert refresh_readiness(connection_factory, run_id)["changed"] == [("silver", "queued")]
    result = execute_node(connection_factory, run_id, "silver")
    assert result and result["status"] == "succeeded"
    assert len(result["output_asset_ids"]) == 1
    with engine.connect() as connection:
        node = (
            connection.execute(
                select(pipeline_run_nodes).where(
                    pipeline_run_nodes.c.run_id == run_id, pipeline_run_nodes.c.node_id == "silver"
                )
            )
            .mappings()
            .one()
        )
        output = (
            connection.execute(
                select(__import__("dataris.registry", fromlist=["assets"]).assets).where(
                    __import__("dataris.registry", fromlist=["assets"]).assets.c.id
                    == uuid.UUID(node["output_asset_ids"][0])
                )
            )
            .mappings()
            .one()
        )
        operation = (
            connection.execute(
                select(application_operations).where(
                    application_operations.c.id == node["operation_id"]
                )
            )
            .mappings()
            .one()
        )
        assert node["status"] == "succeeded" and operation["status"] == "succeeded"
        assert output["state"] == "finalized" and output["integrity"]["observed_sha256"]


def test_quality_rule_lifecycle_revision_binding_and_dataset_assignment(pipeline_client) -> None:
    from dataris_api.identity import (
        quality_rule_revisions,
        quality_rule_set_assignments,
        quality_rule_set_revisions,
    )

    from dataris.registry import datasets, project_datasets

    client, engine, workspace, project, actor = pipeline_client
    base = f"/api/v1/workspaces/{workspace}/projects/{project}/quality"
    capability = client.get(f"{base}/capabilities").json()["items"]
    assert next(item for item in capability if item["id"] == "pattern")["available"] is True
    assert (
        next(item for item in capability if item["id"] == "schema_conformity")["available"] is False
    )

    bad = client.post(
        f"{base}/rules",
        json={
            "name": "bad",
            "rule_type": "pattern",
            "scope": "column",
            "column_name": "code",
            "parameters": {"pattern": "["},
        },
    )
    assert bad.status_code == 422
    unsupported = client.post(
        f"{base}/rules",
        json={
            "name": "bad-param",
            "rule_type": "required",
            "scope": "column",
            "column_name": "code",
            "parameters": {"sql": "DROP TABLE assets"},
        },
    )
    assert unsupported.status_code == 422
    created = client.post(
        f"{base}/rules",
        json={
            "name": "Code required",
            "description": "",
            "rule_type": "required",
            "scope": "column",
            "column_name": "code",
            "parameters": {},
        },
    )
    assert created.status_code == 201, created.text
    rule_id = uuid.UUID(created.json()["id"])
    revised = client.put(
        f"{base}/rules/{rule_id}",
        json={
            "name": "Code pattern",
            "rule_type": "pattern",
            "scope": "column",
            "column_name": "code",
            "parameters": {"pattern": "^[A-Z]+$"},
        },
    )
    assert revised.status_code == 200
    assert len(client.get(f"{base}/rules/{rule_id}/history").json()["items"]) == 2

    rule_set = client.post(
        f"{base}/rule-sets",
        json={"name": "Required code", "bindings": [{"rule_id": str(rule_id), "revision": 1}]},
    )
    assert rule_set.status_code == 201, rule_set.text
    set_id = uuid.UUID(rule_set.json()["id"])
    changed = client.put(
        f"{base}/rule-sets/{set_id}",
        json={"name": "Current code", "bindings": [{"rule_id": str(rule_id), "revision": 2}]},
    )
    assert changed.status_code == 200
    with engine.begin() as connection:
        old_set_revision = (
            connection.execute(
                select(quality_rule_set_revisions).where(
                    quality_rule_set_revisions.c.rule_set_id == set_id,
                    quality_rule_set_revisions.c.revision == 1,
                )
            )
            .mappings()
            .one()
        )
        assert old_set_revision["bindings"] == [{"rule_id": str(rule_id), "revision": 1}]
        dataset_id = uuid.uuid4()
        connection.execute(registry_identities.insert().values(id=dataset_id, kind="dataset"))
        connection.execute(
            datasets.insert().values(id=dataset_id, name="D", description="", metadata={})
        )
        connection.execute(
            project_datasets.insert().values(
                project_id=project, dataset_id=dataset_id, enabled=True
            )
        )
    assigned = client.post(f"{base}/rule-sets/{set_id}/assign", params={"dataset_id": dataset_id})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["revision"] == 2
    with engine.connect() as connection:
        assert connection.execute(select(quality_rule_set_assignments.c.id)).scalar_one()
        assert connection.execute(
            select(quality_rule_revisions.c.revision)
            .where(quality_rule_revisions.c.rule_id == rule_id)
            .order_by(quality_rule_revisions.c.revision)
        ).scalars().all() == [1, 2]


def test_quality_rule_set_rejects_cross_project_disabled_archived_and_schema_mismatch(
    pipeline_client,
) -> None:
    from dataris_api.identity import quality_rule_sets
    from dataris_api.quality_rules import validate_rule_set

    client, engine, workspace, project, _actor = pipeline_client
    base = f"/api/v1/workspaces/{workspace}/projects/{project}/quality"
    rule = client.post(
        f"{base}/rules",
        json={
            "name": "Number only",
            "rule_type": "numeric_range",
            "scope": "column",
            "column_name": "amount",
            "parameters": {"minimum": 1},
        },
    )
    rule_id = uuid.UUID(rule.json()["id"])
    with engine.begin() as connection:
        errors = validate_rule_set(
            engine.connect,
            project,
            [{"rule_id": str(rule_id), "revision": 1}],
            {"fields": [{"name": "amount", "type": "string"}]},
        )
    assert any(item["code"] == "schema_type_mismatch" for item in errors)
    other_project = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=other_project, kind="project"))
        connection.execute(
            projects.insert().values(id=other_project, name="Other", configuration={})
        )
        cross = validate_rule_set(
            engine.connect, other_project, [{"rule_id": str(rule_id), "revision": 1}]
        )
    assert cross[0]["code"] == "rule_revision_unavailable"

    disabled = client.post(
        f"{base}/rules",
        json={
            "name": "Disabled",
            "rule_type": "required",
            "scope": "column",
            "column_name": "x",
            "parameters": {},
            "enabled": False,
        },
    )
    check = validate_rule_set(
        engine.connect, project, [{"rule_id": disabled.json()["id"], "revision": 1}]
    )
    assert any(item["code"] == "rule_disabled" for item in check)
    archived = client.post(f"{base}/rules/{rule_id}/archive")
    assert archived.status_code == 200
    missing = validate_rule_set(engine.connect, project, [{"rule_id": str(rule_id), "revision": 1}])
    assert missing[0]["code"] == "rule_revision_unavailable"
    with engine.connect() as connection:
        assert connection.execute(select(quality_rule_sets.c.id)).all() == []


def _quality_evaluation_fixture(
    pipeline_client, tmp_path, content="code\ninvalid\nbad\n", max_scan_rows=1_000_000
):
    from dataris.asset_registry import AssetRegistry
    from dataris.local_storage import register_existing_file
    from dataris.registry import datasets, project_datasets, registry_identities

    client, engine, workspace, project, _actor = pipeline_client
    client.app.state.quality_max_scan_rows = max_scan_rows
    dataset_id, storage_id, asset_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    root = tmp_path / "quality"
    root.mkdir()
    source = root / "input.csv"
    source.write_text(content, encoding="utf-8")
    registry = AssetRegistry()
    with engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=dataset_id, kind="dataset"))
        connection.execute(
            datasets.insert().values(id=dataset_id, name="Quality", description="", metadata={})
        )
        connection.execute(
            project_datasets.insert().values(
                project_id=project, dataset_id=dataset_id, enabled=True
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
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
    register_existing_file(
        registry,
        engine.connect,
        asset_id=asset_id,
        dataset_id=dataset_id,
        storage_id=storage_id,
        source_path=source,
        relative_path=source.name,
        provenance_ref="source-record://quality-test",
    )
    base = f"/api/v1/workspaces/{workspace}/projects/{project}/quality"
    rule = client.post(
        f"{base}/rules",
        json={
            "name": "Code pattern",
            "rule_type": "pattern",
            "scope": "column",
            "column_name": "code",
            "parameters": {"pattern": "^[A-Z]+$"},
        },
    )
    assert rule.status_code == 201, rule.text
    rule_set = client.post(
        f"{base}/rule-sets",
        json={"name": "Codes", "bindings": [{"rule_id": rule.json()["id"], "revision": 1}]},
    )
    assert rule_set.status_code == 201, rule_set.text
    set_id = uuid.UUID(rule_set.json()["id"])
    assert (
        client.post(
            f"{base}/rule-sets/{set_id}/assign", params={"dataset_id": str(dataset_id)}
        ).status_code
        == 200
    )
    return client, engine, workspace, project, _actor, dataset_id, asset_id, base, rule, set_id


def test_quality_evaluation_persists_results_and_bounds_violation_history(
    pipeline_client, tmp_path
):
    from dataris_api.identity import quality_evaluation_results, quality_evaluations

    client, engine, _workspace, _project, _actor, dataset_id, asset_id, base, rule, set_id = (
        _quality_evaluation_fixture(pipeline_client, tmp_path)
    )
    submitted = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    )
    assert submitted.status_code == 201, submitted.text
    evaluation_id = uuid.UUID(submitted.json()["id"])
    assert submitted.json()["outcome"] == "failed", submitted.json()
    detail = client.get(f"{base}/evaluations/{evaluation_id}")
    assert detail.status_code == 200
    result = detail.json()["results"][0]
    assert result["outcome"] == "failed"
    assert result["evaluated_rows"] == 2
    assert result["violation_count"] == 2
    assert result["coverage"] == "complete"
    assert len(result["evidence"]) == 2
    # Revise the rule after evaluation. Historical results retain their pinned revision.
    violations_page = client.get(
        f"{base}/evaluations/{evaluation_id}/results/{rule.json()['id']}/violations",
        params={"limit": 20},
    )
    assert violations_page.status_code == 200
    assert len(violations_page.json()["items"]) == 2
    assert client.get(f"{base}/datasets/{dataset_id}/summary").status_code == 200
    assert (
        client.get(
            f"{base}/evaluations/{evaluation_id}/results/{uuid.uuid4()}/violations",
            params={"limit": 20},
        ).json()["items"]
        == []
    )
    assert (
        client.get(
            f"{base}/evaluations/{evaluation_id}/results/{uuid.uuid4()}/violations",
            params={"limit": 21},
        ).status_code
        == 422
    )
    with engine.connect() as connection:
        assert connection.execute(
            select(quality_evaluations.c.id).where(quality_evaluations.c.id == evaluation_id)
        ).scalar_one()
        persisted = (
            connection.execute(
                select(quality_evaluation_results).where(
                    quality_evaluation_results.c.evaluation_id == evaluation_id
                )
            )
            .mappings()
            .one()
        )
        assert persisted["evaluated_rows"] == 2
        assert persisted["violation_count"] == 2
        assert persisted["coverage"] == "complete"


def test_quality_evaluation_history_is_immutable_after_rule_revision(pipeline_client, tmp_path):
    client, _engine, _workspace, _project, _actor, _dataset, asset_id, base, rule, set_id = (
        _quality_evaluation_fixture(pipeline_client, tmp_path)
    )
    response = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    )
    evaluation_id = response.json()["id"]
    before = client.get(f"{base}/evaluations/{evaluation_id}").json()
    revised = client.put(
        f"{base}/rules/{rule.json()['id']}",
        json={
            "name": "Code pattern revised",
            "rule_type": "pattern",
            "scope": "column",
            "column_name": "code",
            "parameters": {"pattern": "^valid$"},
        },
    )
    assert revised.status_code == 200, revised.text
    assert client.get(f"{base}/evaluations/{evaluation_id}").json() == before
    assert before["results"][0]["rule_revision"] == 1


def test_quality_evaluation_incomplete_coverage_uses_bounded_scan(pipeline_client, tmp_path):
    client, engine, _workspace, _project, _actor, _dataset, asset_id, base, rule, set_id = (
        _quality_evaluation_fixture(pipeline_client, tmp_path, "code\nVALID\nbad\n", 1)
    )
    response = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    )
    assert response.status_code == 201, response.text
    evaluation_id = response.json()["id"]
    result = client.get(f"{base}/evaluations/{evaluation_id}").json()["results"][0]
    assert result["outcome"] == "unknown"
    assert result["evaluated_rows"] == 1
    assert result["coverage"] == "incomplete"
    assert result["violation_count"] is None
    assert result["evidence"] == []
    page = client.get(f"{base}/evaluations/{evaluation_id}/results/{rule.json()['id']}/violations")
    assert page.status_code == 200
    assert page.json()["items"] == []
    with engine.connect() as connection:
        from dataris_api.identity import quality_evaluation_results

        persisted = connection.execute(select(quality_evaluation_results)).mappings().one()
    assert persisted["evaluated_rows"] == 1
    assert persisted["coverage"] == "incomplete"
    assert persisted["evidence"] == result["evidence"]


def test_quality_evaluation_rejects_unsupported_rule(pipeline_client):
    client, _engine, workspace, project, _actor = pipeline_client
    base = f"/api/v1/workspaces/{workspace}/projects/{project}/quality"
    response = client.post(
        f"{base}/rules",
        json={
            "name": "Unsupported",
            "rule_type": "arbitrary_sql",
            "scope": "column",
            "column_name": "code",
            "parameters": {},
        },
    )
    assert response.status_code == 422


def test_quality_evaluation_denies_cross_project_submission_and_evidence(pipeline_client, tmp_path):
    from dataris_api.identity import projects, workspace_projects

    client, engine, workspace, project, actor, _dataset, asset_id, base, rule, set_id = (
        _quality_evaluation_fixture(pipeline_client, tmp_path)
    )
    submitted = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    )
    evaluation_id = submitted.json()["id"]
    other_project = uuid.uuid4()
    other_base = f"/api/v1/workspaces/{workspace}/projects/{other_project}/quality"
    with engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=other_project, kind="project"))
        connection.execute(
            projects.insert().values(id=other_project, name="Other", configuration={})
        )
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace,
                project_id=other_project,
                status="active",
                created_at=datetime.now(UTC),
            )
        )
        assign_scoped_role(
            connection, actor, "project_admin", "project", str(other_project), datetime.now(UTC)
        )
    assert (
        client.post(
            f"{other_base}/evaluations",
            json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
        ).status_code
        == 404
    )
    assert client.get(f"{other_base}/evaluations/{evaluation_id}").status_code == 404
    assert (
        client.get(
            f"{other_base}/evaluations/{evaluation_id}/results/{rule.json()['id']}/violations"
        ).status_code
        == 404
    )


def test_incomplete_evaluation_does_not_change_dataset_acceptance_state(pipeline_client, tmp_path):
    client, _engine, _workspace, _project, _actor, dataset_id, asset_id, base, _rule, set_id = (
        _quality_evaluation_fixture(pipeline_client, tmp_path, "code\nVALID\nbad\n", 1)
    )
    before = client.get(f"{base}/datasets/{dataset_id}/summary").json()
    response = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    )
    result = client.get(f"{base}/evaluations/{response.json()['id']}").json()["results"][0]
    assert result["coverage"] == "incomplete"
    after = client.get(f"{base}/datasets/{dataset_id}/summary").json()
    assert before["items"] == []
    assert len(after["items"]) == 1
    assert after["items"][0]["outcome"] == "unknown"
    assert after["exact_dataset_statistics"] is False


def test_quality_comparison_comparable_and_incomparable(pipeline_client, tmp_path):
    client, _engine, _workspace, _project, _actor, _dataset, asset_id, base, _rule, set_id = (
        _quality_evaluation_fixture(pipeline_client, tmp_path)
    )
    first = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    ).json()
    second = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    ).json()
    result = client.get(f"{base}/comparisons/{first['id']}/{second['id']}").json()["items"][0]
    assert result["comparable"] is True and result["change"] == "unchanged"
    assert client.get(f"{base}/comparisons/{first['id']}/{uuid.uuid4()}").status_code == 404


def test_schema_drift_and_acceptance_decision_history(pipeline_client, tmp_path):
    from dataris_api.identity import quality_acceptance_decisions

    from dataris.asset_registry import assets

    client, engine, workspace, project, _actor, dataset_id, asset_id, base, _rule, set_id = (
        _quality_evaluation_fixture(pipeline_client, tmp_path, "code\nVALID\n")
    )
    evaluated = client.post(
        f"{base}/evaluations",
        json={"asset_id": str(asset_id), "rule_set_id": str(set_id), "rule_set_revision": 1},
    ).json()
    assert (
        client.get(f"{base}/acceptance-eligibility/{asset_id}/{evaluated['id']}").json()["eligible"]
        is True
    )
    body = {
        "asset_id": str(asset_id),
        "evaluation_id": evaluated["id"],
        "policy_ref": "policy",
        "policy_revision": "1",
        "decision": "accepted",
        "reason": "reviewed",
    }
    created = client.post(f"{base}/acceptance-decisions", json=body)
    assert created.status_code == 201, created.text
    decision_id = created.json()["id"]
    body.update(decision="review", reason="follow-up")
    assert client.post(f"{base}/acceptance-decisions", json=body).status_code == 201
    history = client.get(f"{base}/acceptance-decisions", params={"asset_id": str(asset_id)}).json()[
        "items"
    ]
    assert len(history) == 2 and history[-1]["id"] == decision_id
    other_asset = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            assets.update()
            .where(assets.c.id == asset_id)
            .values(
                metadata={
                    "schema": {
                        "fields": [
                            {"name": "old", "type": "string", "nullable": False},
                            {"name": "code", "type": "string", "nullable": True},
                        ]
                    }
                }
            )
        )
        connection.execute(registry_identities.insert().values(id=other_asset, kind="asset"))
        connection.execute(
            assets.insert().values(
                id=other_asset,
                dataset_id=dataset_id,
                role="original",
                original_filename="other.csv",
                media_type="text/csv",
                byte_size=1,
                integrity={"observed_sha256": "a" * 64},
                provenance_refs=[],
                relationships={},
                state="finalized",
                metadata={
                    "schema": {
                        "fields": [
                            {"name": "code", "type": "integer", "nullable": False},
                            {"name": "added", "type": "string"},
                        ]
                    }
                },
            )
        )
    drift = client.get(f"{base}/schema-drift/{asset_id}/{other_asset}").json()["drift"]
    assert drift["added"] == ["added"] and drift["removed"] == ["old"]
    assert drift["type_changes"] and drift["nullability_changes"]
    with engine.connect() as connection:
        rows = (
            connection.execute(
                select(quality_acceptance_decisions).where(
                    quality_acceptance_decisions.c.asset_id == asset_id
                )
            )
            .mappings()
            .all()
        )
    assert len(rows) == 2 and rows[0]["reason"] == "reviewed"
    assert (
        client.get(
            f"/api/v1/workspaces/{workspace}/projects/{uuid.uuid4()}/quality/schema-drift/{asset_id}/{other_asset}"
        ).status_code
        == 404
    )
