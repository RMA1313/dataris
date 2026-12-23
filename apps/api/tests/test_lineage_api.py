"""PostgreSQL regressions for authorized recorded lineage traversal."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import assign_scoped_role, authorization_metadata
from dataris_api.identity import identity_metadata, users, workspace_projects, workspaces
from dataris_api.lineage import router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, text

from dataris.registry import (
    application_operations,
    datasets,
    processing_executions,
    project_datasets,
    project_sources,
    projects,
    registry_identities,
    registry_metadata,
    source_datasets,
    sources,
    storage_roots,
)
from dataris.registry import assets as registry_assets

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def lineage_engine() -> Iterator[Engine]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"lineage_api_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = MetaData()
    _ = authorization_metadata
    for table in registry_metadata.sorted_tables:
        table.to_metadata(metadata, schema=schema)
    for table in identity_metadata.sorted_tables:
        if f"{schema}.{table.name}" not in metadata.tables:
            table.to_metadata(metadata, schema=schema)
    metadata.create_all(engine)
    yield engine.execution_options(schema_translate_map={None: schema})
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    engine.dispose()


def test_traversal_uses_project_associations_and_direction(lineage_engine: Engine) -> None:
    actor, workspace, project = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    source, dataset, first_asset, second_asset, third_asset, execution, cycle_execution = (
        uuid.uuid4() for _ in range(7)
    )
    storage_id = uuid.uuid4()
    now = datetime.now(UTC)
    with lineage_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://test",
                subject=str(actor),
                display_name="Lineage",
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspaces.insert().values(
                id=workspace, name="Lineage", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(registry_identities.insert().values(id=project, kind="project"))
        connection.execute(projects.insert().values(id=project, name="Lineage", configuration={}))
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace, project_id=project, status="active", created_at=now
            )
        )
        assign_scoped_role(connection, actor, "project_admin", "project", str(project), now)
        connection.execute(registry_identities.insert().values(id=source, kind="source"))
        connection.execute(
            sources.insert().values(
                id=source,
                name="Synthetic source",
                description="",
                publisher_id=None,
                configuration={},
                metadata={},
            )
        )
        connection.execute(registry_identities.insert().values(id=dataset, kind="dataset"))
        connection.execute(registry_identities.insert().values(id=first_asset, kind="asset"))
        connection.execute(registry_identities.insert().values(id=second_asset, kind="asset"))
        connection.execute(registry_identities.insert().values(id=third_asset, kind="asset"))
        connection.execute(
            registry_identities.insert().values(id=execution, kind="processing_execution")
        )
        connection.execute(
            registry_identities.insert().values(id=cycle_execution, kind="processing_execution")
        )
        connection.execute(registry_identities.insert().values(id=storage_id, kind="storage"))
        connection.execute(
            storage_roots.insert().values(
                id=storage_id,
                storage_type="local_filesystem",
                role="derived_outputs",
                configuration={},
            )
        )
        connection.execute(
            datasets.insert().values(
                id=dataset, name="Synthetic dataset", description="", metadata={}
            )
        )
        connection.execute(
            project_datasets.insert().values(project_id=project, dataset_id=dataset, enabled=True)
        )
        connection.execute(
            project_sources.insert().values(project_id=project, source_id=source, enabled=True)
        )
        connection.execute(source_datasets.insert().values(source_id=source, dataset_id=dataset))
        for asset_id, role, layer in (
            (first_asset, "original", "bronze"),
            (second_asset, "derived", "silver"),
            (third_asset, "derived", "silver"),
        ):
            connection.execute(
                registry_assets.insert().values(
                    id=asset_id,
                    dataset_id=dataset,
                    role=role,
                    byte_size=10,
                    integrity={},
                    provenance_refs=[],
                    relationships=[],
                    state="finalized",
                    metadata={"layer": layer},
                )
            )
        connection.execute(
            processing_executions.insert().values(
                id=execution,
                asset_id=second_asset,
                configuration_identity="a" * 64,
                fingerprint="b" * 64,
                status="succeeded",
                stage_outcomes={},
                evidence_refs=["synthetic:evidence"],
                result={"asset_id": str(second_asset)},
                started_at=now,
                completed_at=now,
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=uuid.uuid4(),
                project_id=project,
                submitted_by=actor,
                kind="silver",
                airflow_run_id=f"lineage-{uuid.uuid4()}",
                status="succeeded",
                input_asset_id=first_asset,
                recipe_id=uuid.uuid4(),
                recipe_revision=1,
                configuration_fingerprint="c" * 64,
                output_storage_id=storage_id,
                execution_id=execution,
                reference_asset_ids=[str(third_asset)],
                output_asset_ids=[str(second_asset), str(third_asset)],
            )
        )
        connection.execute(
            processing_executions.insert().values(
                id=cycle_execution,
                asset_id=first_asset,
                configuration_identity="d" * 64,
                fingerprint="e" * 64,
                status="succeeded",
                stage_outcomes={},
                evidence_refs=["synthetic:cycle-evidence"],
                result={"asset_id": str(first_asset)},
                started_at=now,
                completed_at=now,
            )
        )
        connection.execute(
            application_operations.insert().values(
                id=uuid.uuid4(),
                project_id=project,
                submitted_by=actor,
                kind="silver",
                airflow_run_id=f"lineage-cycle-{uuid.uuid4()}",
                status="succeeded",
                input_asset_id=second_asset,
                recipe_id=uuid.uuid4(),
                recipe_revision=1,
                configuration_fingerprint="f" * 64,
                output_storage_id=storage_id,
                execution_id=cycle_execution,
                output_asset_ids=[str(first_asset)],
            )
        )
    app = FastAPI()
    app.state.engine = lineage_engine
    app.state.authenticate_session = lambda request: setattr(
        request.state, "session", {"user_id": actor}
    )
    app.include_router(router)
    client = TestClient(app)
    path = f"/api/v1/workspaces/{workspace}/projects/{project}/lineage"
    downstream = client.get(f"{path}/source/{source}?direction=downstream")
    assert downstream.status_code == 200
    assert f"dataset:{dataset}" in {item["id"] for item in downstream.json()["nodes"]}
    upstream = client.get(f"{path}/dataset/{dataset}?direction=upstream")
    assert f"source:{source}" in {item["id"] for item in upstream.json()["nodes"]}
    limited = client.get(f"{path}/source/{source}?direction=downstream&limit=1")
    assert limited.json()["truncated"] is True
    execution_graph = client.get(
        f"{path}/processing_execution/{execution}?direction=downstream"
    ).json()
    assert f"asset:{first_asset}" in {item["id"] for item in execution_graph["nodes"]}
    assert f"processing_execution:{cycle_execution}" in {
        item["id"] for item in execution_graph["nodes"]
    }
    assert any(
        edge["kind"] == "operation_output" and edge["target"] == f"asset:{second_asset}"
        for edge in execution_graph["edges"]
    ), execution_graph
    upstream_execution_graph = client.get(
        f"{path}/processing_execution/{execution}?direction=upstream"
    ).json()
    assert any(edge["kind"] == "operation_input" for edge in upstream_execution_graph["edges"])
    assert f"asset:{third_asset}" in {item["id"] for item in upstream_execution_graph["nodes"]}

    cycle_results = [
        client.get(f"{path}/asset/{first_asset}?direction={direction}&limit=20").json()
        for direction in ("upstream", "downstream")
        for _ in range(2)
    ]
    assert cycle_results[0] == cycle_results[1]
    assert cycle_results[2] == cycle_results[3]
    for result in cycle_results:
        assert result["truncated"] is False
        assert result["nodes"] == sorted(result["nodes"], key=lambda item: item["id"])
        assert result["edges"] == sorted(
            result["edges"],
            key=lambda item: (item["source"], item["target"], item["kind"], item["id"]),
        )

    branch_results = [
        client.get(f"{path}/asset/{first_asset}?direction=downstream&limit=2").json()
        for _ in range(2)
    ]
    assert branch_results[0] == branch_results[1]
    assert branch_results[0]["truncated"] is True
    assert len(branch_results[0]["nodes"]) == 2
    full_branch = client.get(f"{path}/asset/{first_asset}?direction=downstream&limit=20").json()
    full_branch_ids = {item["id"] for item in full_branch["nodes"]}
    assert f"asset:{second_asset}" in full_branch_ids
    assert f"asset:{third_asset}" in full_branch_ids

    hidden_source, hidden_dataset, hidden_project = (uuid.uuid4() for _ in range(3))
    with lineage_engine.begin() as connection:
        connection.execute(registry_identities.insert().values(id=hidden_source, kind="source"))
        connection.execute(
            sources.insert().values(
                id=hidden_source,
                name="Inaccessible source",
                description="",
                configuration={},
                metadata={},
            )
        )
        connection.execute(registry_identities.insert().values(id=hidden_dataset, kind="dataset"))
        connection.execute(
            datasets.insert().values(
                id=hidden_dataset, name="Inaccessible dataset", description="", metadata={}
            )
        )
        connection.execute(registry_identities.insert().values(id=hidden_project, kind="project"))
        connection.execute(
            projects.insert().values(id=hidden_project, name="Other project", configuration={})
        )
        connection.execute(
            project_sources.insert().values(
                project_id=hidden_project, source_id=hidden_source, enabled=True
            )
        )
        connection.execute(
            project_datasets.insert().values(
                project_id=hidden_project, dataset_id=hidden_dataset, enabled=True
            )
        )
        connection.execute(
            source_datasets.insert().values(source_id=hidden_source, dataset_id=dataset)
        )
        connection.execute(
            source_datasets.insert().values(source_id=source, dataset_id=hidden_dataset)
        )
    scoped = client.get(f"{path}/source/{source}?direction=downstream").json()
    visible_ids = {item["id"] for item in scoped["nodes"]}
    visible_ids.update(edge[key] for edge in scoped["edges"] for key in ("source", "target"))
    assert f"source:{hidden_source}" not in visible_ids
    assert f"dataset:{hidden_dataset}" not in visible_ids
    denied = client.get(f"{path}/dataset/{hidden_dataset}?direction=upstream")
    assert denied.status_code == 404
    assert str(hidden_dataset) not in denied.text
    assert "total" not in denied.json() and "count" not in denied.json()
    cross_project = client.get(
        f"/api/v1/workspaces/{workspace}/projects/{hidden_project}/lineage/"
        f"source/{hidden_source}?direction=downstream"
    )
    assert cross_project.status_code == 404
    assert str(hidden_source) not in cross_project.text
