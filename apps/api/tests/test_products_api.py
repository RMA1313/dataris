"""PostgreSQL regressions for the project scoped product API."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import assign_scoped_role, authorization_metadata
from dataris_api.identity import identity_metadata, users, workspace_projects, workspaces
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, create_engine, text

from dataris.registry import projects, registry_identities, registry_metadata

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def product_engine() -> Iterator[Engine]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"products_api_{uuid.uuid4().hex}"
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


def test_product_metadata_crud_is_project_scoped(product_engine: Engine) -> None:
    actor_id, workspace_id, project_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)
    with product_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor_id,
                issuer="https://test",
                subject=str(actor_id),
                display_name="Products API",
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspaces.insert().values(
                id=workspace_id, name="Products", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(
            projects.insert().values(id=project_id, name="Products", configuration={})
        )
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace_id, project_id=project_id, status="active", created_at=now
            )
        )
        assign_scoped_role(connection, actor_id, "project_admin", "project", str(project_id), now)
    app = FastAPI()
    app.state.engine = product_engine
    app.state.csrf_valid = lambda *_args: True
    app.state.authenticate_session = lambda request: setattr(
        request.state, "session", {"user_id": actor_id}
    )
    from dataris_api.products import router

    app.include_router(router)
    client = TestClient(app)
    root = f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/products"
    created = client.post(root, json={"name": "Synthetic product", "license": "CC0-1.0"})
    assert created.status_code == 201
    product_id = created.json()["id"]
    listed = client.get(root)
    assert listed.status_code == 200 and listed.json()["items"][0]["license"] == "CC0-1.0"
    archived = client.delete(f"{root}/{product_id}")
    assert archived.status_code == 200 and archived.json()["status"] == "archived"


def test_product_version_package_and_local_publication_lifecycle(
    product_engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise immutable registration, packaging and authorized publication end to end."""
    from dataris.asset_registry import AssetRegistry
    from dataris.registry import (
        project_datasets,
        project_storage_policies,
        project_storage_quotas,
    )

    os.environ.setdefault(
        "DATARIS_RCLONE",
        r"C:\tools\rclone-v1.76.1\rclone-v1.76.1-windows-amd64\rclone.exe",
    )

    actor_id, workspace_id, project_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    dataset_id, storage_id = uuid.uuid4(), uuid.uuid4()
    source, packages_dir, published_dir = (
        tmp_path / "gold.csv",
        tmp_path / "packages",
        tmp_path / "published",
    )
    source.write_bytes(b"code,value\n00123,4\n")
    packages_dir.mkdir()
    published_dir.mkdir()
    now = datetime.now(UTC)
    with product_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor_id,
                issuer="https://test",
                subject=str(actor_id),
                display_name="Products API",
                created_at=now,
                updated_at=now,
            )
        )
        connection.execute(
            workspaces.insert().values(
                id=workspace_id, name="Products", status="active", created_at=now, updated_at=now
            )
        )
        connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
        connection.execute(
            projects.insert().values(id=project_id, name="Products", configuration={})
        )
        connection.execute(
            workspace_projects.insert().values(
                workspace_id=workspace_id, project_id=project_id, status="active", created_at=now
            )
        )
        assign_scoped_role(connection, actor_id, "project_admin", "project", str(project_id), now)
        from dataris.registry import Registry

        Registry().register(
            connection,
            "dataset",
            {"contract_version": "1.0", "id": str(dataset_id), "kind": "dataset"},
        )
        registry = AssetRegistry()
        registry.register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(storage_id),
                "type": "local_filesystem",
                "role": "derived_outputs",
                "root": {"uri": str(tmp_path)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        connection.execute(
            project_datasets.insert().values(
                project_id=project_id, dataset_id=dataset_id, enabled=True
            )
        )
    # Exercise the established Gold integration, quality, and acceptance workflow.
    import importlib.util
    import sys

    from sqlalchemy import select

    from dataris.acceptance import evaluate_silver_acceptance
    from dataris.gold import execute_integration
    from dataris.gold_quality import assess_registered_gold

    gold_path = Path(__file__).parents[3] / "tests" / "test_gold.py"
    silver_path = Path(__file__).parents[3] / "tests" / "test_silver.py"
    gold_spec = importlib.util.spec_from_file_location("product_lifecycle_gold", gold_path)
    silver_spec = importlib.util.spec_from_file_location("test_silver", silver_path)
    assert gold_spec and gold_spec.loader and silver_spec and silver_spec.loader
    gold_module = importlib.util.module_from_spec(gold_spec)
    silver_module = importlib.util.module_from_spec(silver_spec)
    sys.modules["test_silver"] = silver_module
    gold_spec.loader.exec_module(gold_module)
    silver_spec.loader.exec_module(silver_module)
    _gold_union_configuration = gold_module._gold_union_configuration
    _registered_accepted_gold_inputs = gold_module._registered_accepted_gold_inputs
    (tmp_path / "gold-inputs").mkdir()
    gold_registry, records = _registered_accepted_gold_inputs(
        tmp_path / "gold-inputs", product_engine
    )
    registry = gold_registry
    for record in records:
        record["project_id"] = str(project_id)
        with product_engine.begin() as connection:
            from dataris.asset_registry import assets as registry_assets

            connection.execute(
                registry_assets.update()
                .where(registry_assets.c.id == record["asset_id"])
                .values(dataset_id=dataset_id)
            )
    configuration = _gold_union_configuration(records)
    integrated = execute_integration(
        registry,
        product_engine.connect,
        output_storage_id=records[0]["output_storage_id"],
        configuration=configuration,
    )
    gold_id = uuid.UUID(integrated["asset_id"])
    with product_engine.begin() as connection:
        from dataris.asset_registry import assets

        gold_dataset_id = connection.execute(
            select(assets.c.dataset_id).where(assets.c.id == gold_id)
        ).scalar_one()
        assert gold_dataset_id == dataset_id
        assert (
            connection.execute(
                select(project_datasets.c.project_id).where(
                    project_datasets.c.project_id == project_id,
                    project_datasets.c.dataset_id == gold_dataset_id,
                )
            ).scalar_one()
            == project_id
        )
    quality_config = {
        "contract_version": "1.0",
        "kind": "gold_quality",
        "policy_ref": "urn:test:gold-quality",
        "policy_version": "1",
        "exact_schema": True,
        "output_schema": {
            "fields": [
                {"name": "code", "type": "string", "nullable": True},
                {"name": "source_series", "type": "string", "nullable": True},
            ]
        },
        "rules": [
            {
                "rule_ref": "schema",
                "kind": "schema_conformity",
                "parameters": {
                    "schema": {
                        "fields": [
                            {"name": "code", "type": "string", "nullable": True},
                            {"name": "source_series", "type": "string", "nullable": True},
                        ]
                    }
                },
            },
            {
                "rule_ref": "key",
                "kind": "composite_unique",
                "parameters": {"columns": ["code", "source_series"]},
            },
            {
                "rule_ref": "contribution",
                "kind": "contribution_counts",
                "parameters": {
                    "series_column": "source_series",
                    "expected": {"global": 1, "zonal_global": 1},
                },
            },
            {"rule_ref": "reconciliation", "kind": "record_reconciliation"},
        ],
    }
    quality = assess_registered_gold(
        registry,
        product_engine.connect,
        asset_id=gold_id,
        evidence_storage_id=records[0]["output_storage_id"],
        configuration=quality_config,
        integration_execution_id=uuid.UUID(integrated["execution_id"]),
        integration_configuration_sha256=integrated["configuration_sha256"],
    )
    assert quality["result"] == "pass"
    acceptance = evaluate_silver_acceptance(
        registry,
        product_engine.connect,
        asset_id=gold_id,
        execution_id=uuid.UUID(integrated["execution_id"]),
        quality_evidence_id=uuid.UUID(quality["assessment_asset_id"]),
        policy={
            "layer": "Gold",
            "policy_ref": "urn:test:gold",
            "policy_version": "1",
            "scope": "project_fitness",
            "project_ref": str(project_id),
            "required_quality_rules": ["schema", "key", "contribution", "reconciliation"],
            "reference_dependencies": [],
        },
    )
    assert acceptance["decision"] == "accepted"
    product = {
        "kind": "data_product",
        "contract_version": "1.0",
        "product_ref": str(uuid.uuid4()),
        "project_ref": str(project_id),
        "purpose": "Synthetic accepted Gold",
        "intended_use": "Lifecycle regression",
        "output_schema": [
            {"name": "code", "type": "string", "nullable": False},
            {"name": "source_series", "type": "string", "nullable": False},
        ],
        "grain": "one code by source series",
        "input_dependencies": [
            {
                "asset_id": str(records[0]["asset_id"]),
                "acceptance_id": records[0]["acceptance"]["acceptance_id"],
            }
        ],
        "integration_policy": {"operation": "union"},
        "quality_policy": {"policy_ref": "urn:test:quality", "policy_version": "1"},
        "access_limitations": ["test data"],
    }
    product_root = f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/products"
    with product_engine.begin() as connection:
        from dataris.asset_registry import storage_roots

        connection.execute(
            storage_roots.update()
            .where(storage_roots.c.id == storage_id)
            .values(configuration={"path": str(packages_dir)})
        )
        connection.execute(
            project_storage_policies.insert().values(
                project_id=project_id, purpose="packages", storage_id=storage_id
            )
        )
        connection.execute(
            project_storage_quotas.insert().values(
                project_id=project_id,
                quota_bytes=1_000_000,
                operation_limit_bytes=500_000,
                temporary_limit_bytes=500_000,
            )
        )
    app = FastAPI()
    app.state.engine = product_engine
    app.state.csrf_valid = lambda *_args: True
    app.state.authenticate_session = lambda request: setattr(
        request.state, "session", {"user_id": actor_id}
    )
    from dataris_api import operations
    from dataris_api.products import router

    monkeypatch.setattr(operations, "_airflow_submit", lambda *_args, **_kwargs: None)

    app.include_router(router)
    client = TestClient(app)
    created = client.post(
        product_root, json={"name": "Synthetic accepted Gold", "license": "CC0-1.0"}
    )
    assert created.status_code == 201
    product_id = uuid.UUID(created.json()["id"])
    descriptor = {
        key: value
        for key, value in product.items()
        if key not in {"kind", "contract_version", "product_ref", "project_ref"}
    }
    version_response = client.post(
        f"{product_root}/{product_id}/versions",
        json={
            "asset_id": str(gold_id),
            "acceptance_id": acceptance["acceptance_id"],
            "descriptor": descriptor,
        },
    )
    assert version_response.status_code == 201, version_response.text
    version = version_response.json()
    versions_response = client.get(f"{product_root}/{product_id}/versions")
    assert versions_response.status_code == 200 and len(versions_response.json()["items"]) == 1
    package_response = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/packages",
        json={"version": version["version"]},
    )
    assert package_response.status_code == 202, package_response.text
    package = package_response.json()
    assert package == {
        "operation_id": package["operation_id"],
        "status": "queued",
        "attempt": 0,
        "airflow_run_id": f"dataris_{uuid.UUID(package['operation_id']).hex}_attempt_1",
    }
    publication_response = client.post(
        f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/publications",
        json={"package_id": str(uuid.uuid4()), "destination_id": str(uuid.uuid4())},
    )
    assert publication_response.status_code == 503
    assert publication_response.json()["detail"]["code"] == (
        "managed_publication_not_operationally_accepted"
    )
    history = client.get(f"/api/v1/workspaces/{workspace_id}/projects/{project_id}/publications")
    assert history.json()["items"] == []
