"""Managed worker for persisted Gold recipe operations."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update

from dataris.asset_registry import AssetRegistry, asset_locations, assets
from dataris.registry import (
    application_operations,
    gold_recipe_revisions,
    layer_acceptance_decisions,
    project_datasets,
    project_storage_policies,
    project_storage_reservations,
)


def _settle_quota(
    connection,
    reservation_id: UUID,
    actual_bytes: int,
    *,
    commit: bool,
    asset_id: UUID | None = None,
) -> None:
    reservation = (
        connection.execute(
            select(project_storage_reservations)
            .where(project_storage_reservations.c.id == reservation_id)
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if reservation is None:
        raise RuntimeError("Gold quota reservation is missing")
    if reservation["state"] == "committed":
        if reservation["actual_bytes"] != actual_bytes or reservation["asset_id"] != asset_id:
            raise RuntimeError("Gold quota was already settled with different output")
        return
    if reservation["state"] != "active":
        return
    if commit and (actual_bytes < 0 or actual_bytes > reservation["reserved_bytes"]):
        raise RuntimeError("Gold output exceeds its reserved byte budget")
    connection.execute(
        update(project_storage_reservations)
        .where(project_storage_reservations.c.id == reservation_id)
        .values(
            state="committed" if commit else "released",
            actual_bytes=actual_bytes if commit else None,
            asset_id=asset_id if commit else None,
            updated_at=func.now(),
        )
    )


def execute_managed_gold(
    connection_factory: Any, *, operation_id: UUID, attempt: int
) -> dict[str, Any]:
    with connection_factory() as connection, connection.begin():
        op = (
            connection.execute(
                select(application_operations)
                .where(application_operations.c.id == operation_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if (
            op is None
            or op["kind"] != "gold"
            or op["status"] != "queued"
            or attempt < 1
            or op["attempt"] != attempt - 1
            or op["cancellation_requested_at"] is not None
            or op["airflow_run_id"] != f"dataris_{operation_id.hex}_attempt_{attempt}"
        ):
            raise RuntimeError("Gold operation identity or ownership is invalid")
        bound = op["request_configuration"]
        config = bound["configuration"]
        bindings = bound["bindings"]
        revision = (
            connection.execute(
                select(gold_recipe_revisions).where(
                    gold_recipe_revisions.c.recipe_id == op["recipe_id"],
                    gold_recipe_revisions.c.revision == op["recipe_revision"],
                )
            )
            .mappings()
            .one_or_none()
        )
        if (
            revision is None
            or revision["fingerprint"] != op["configuration_fingerprint"]
            or revision["configuration"] != config
        ):
            raise RuntimeError("Gold immutable recipe revision is missing or changed")
        authorized_output = connection.execute(
            select(project_storage_policies.c.storage_id).where(
                project_storage_policies.c.project_id == op["project_id"],
                project_storage_policies.c.purpose == "gold_outputs",
                project_storage_policies.c.storage_id == op["output_storage_id"],
            )
        ).scalar_one_or_none()
        if authorized_output is None:
            raise RuntimeError("Gold output storage policy changed")
        if len(bindings) != len(config.get("inputs", [])):
            raise RuntimeError("Gold input binding set is incomplete")
        for spec, binding in zip(config["inputs"], bindings, strict=True):
            if str(spec["asset_id"]) != binding["asset_id"]:
                raise RuntimeError("Gold recipe input binding changed")
            current = connection.execute(
                select(assets.c.integrity)
                .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                .where(
                    assets.c.id == UUID(binding["asset_id"]),
                    project_datasets.c.project_id == op["project_id"],
                    project_datasets.c.enabled.is_(True),
                    assets.c.state == "finalized",
                )
            ).scalar_one_or_none()
            if current is None or current.get("observed_sha256") != binding["sha256"]:
                raise RuntimeError("Gold input checksum or project registration changed")
            for location in binding["locations"]:
                valid_location = connection.execute(
                    select(asset_locations.c.id).where(
                        asset_locations.c.id == UUID(location["location_id"]),
                        asset_locations.c.asset_id == UUID(binding["asset_id"]),
                        asset_locations.c.storage_id == UUID(location["storage_id"]),
                        asset_locations.c.availability == "available",
                        asset_locations.c.integrity_status == "verified",
                    )
                ).scalar_one_or_none()
                if valid_location is None:
                    raise RuntimeError("Gold registered input location changed")
            decisions = connection.execute(
                select(layer_acceptance_decisions.c.decision)
                .where(layer_acceptance_decisions.c.asset_id == UUID(binding["asset_id"]))
                .order_by(layer_acceptance_decisions.c.created_at.desc())
            ).scalars()
            acceptance = next(
                (
                    item
                    for item in decisions
                    if item.get("layer") == "Silver"
                    and item.get("scope") == binding["acceptance"].get("scope")
                    and item.get("fingerprint") == binding["acceptance"].get("fingerprint")
                ),
                None,
            )
            if acceptance is None or acceptance.get("decision") != "accepted":
                raise RuntimeError("Gold input acceptance binding is no longer valid")
        changed = connection.execute(
            update(application_operations)
            .where(
                application_operations.c.id == operation_id,
                application_operations.c.status == "queued",
                application_operations.c.attempt == attempt - 1,
            )
            .values(status="running", attempt=attempt, updated_at=func.now())
        )
        if changed.rowcount != 1:
            raise RuntimeError("Gold operation claim lost ownership")
    try:
        from dataris.gold import execute_integration

        result = execute_integration(
            AssetRegistry(),
            connection_factory,
            output_storage_id=op["output_storage_id"],
            configuration=config,
            operation_id=operation_id,
            attempt=attempt,
        )
        output_id = UUID(result["asset_id"])
        with connection_factory() as connection, connection.begin():
            owner = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if (
                owner is None
                or owner["kind"] != "gold"
                or owner["status"] != "running"
                or owner["attempt"] != attempt
                or owner["cancellation_requested_at"] is not None
            ):
                raise RuntimeError("Gold attempt lost ownership before settlement")
            reservation = connection.execute(
                select(project_storage_reservations.c.id).where(
                    project_storage_reservations.c.operation_id == str(operation_id),
                    project_storage_reservations.c.purpose == "gold_outputs",
                )
            ).scalar_one()
            _settle_quota(
                connection, reservation, result["byte_size"], commit=True, asset_id=output_id
            )
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                )
                .values(
                    status="succeeded",
                    execution_id=UUID(result["execution_id"]),
                    output_asset_ids=[str(output_id)],
                    request_configuration={**bound, "result": result},
                    updated_at=func.now(),
                )
            )
        return result
    except Exception:
        with connection_factory() as connection, connection.begin():
            owned = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.kind == "gold",
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                )
                .values(
                    status="failed",
                    failure={"category": "gold_worker_failed"},
                    updated_at=func.now(),
                )
            )
            if owned.rowcount == 1:
                reservation = connection.execute(
                    select(project_storage_reservations.c.id).where(
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.purpose == "gold_outputs",
                    )
                ).scalar_one_or_none()
                if reservation is not None:
                    state = connection.execute(
                        select(project_storage_reservations.c.state).where(
                            project_storage_reservations.c.id == reservation
                        )
                    ).scalar_one()
                    if state == "active":
                        _settle_quota(connection, reservation, 0, commit=False)
        raise
