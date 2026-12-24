"""Application worker for claimed, persisted Silver operations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import select, update

from dataris.asset_registry import AssetRegistry
from dataris.registry import application_operations, project_storage_reservations
from dataris.silver import execute_silver

if TYPE_CHECKING:
    from uuid import UUID


def execute_managed_silver(
    connection_factory: Any, *, operation_id: UUID, attempt: int
) -> dict[str, Any]:
    """Claim and run one queued Silver operation using its persisted identity."""
    with connection_factory() as connection, connection.begin():
        operation = (
            connection.execute(
                select(application_operations)
                .where(application_operations.c.id == operation_id)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if (
            operation is None
            or operation["kind"] != "silver"
            or operation["status"] != "queued"
            or operation["cancellation_requested_at"] is not None
            or operation["airflow_run_id"] != f"dataris_{operation_id.hex}_attempt_{attempt}"
            or operation["request_configuration"] is None
            or not operation["recipe_id"]
            or attempt != 1
            or operation["attempt"] != 0
        ):
            raise RuntimeError("Silver operation identity or ownership is invalid")
        duplicate = connection.execute(
            select(application_operations.c.id)
            .where(
                application_operations.c.kind == "silver",
                application_operations.c.input_asset_id == operation["input_asset_id"],
                application_operations.c.configuration_fingerprint
                == operation["configuration_fingerprint"],
                application_operations.c.status.in_(("running", "succeeded")),
                application_operations.c.id != operation_id,
            )
            .limit(1)
        ).scalar_one_or_none()
        if duplicate is not None:
            raise RuntimeError("Equivalent Silver execution is already active or published")
        claimed = connection.execute(
            update(application_operations)
            .where(
                application_operations.c.id == operation_id,
                application_operations.c.kind == "silver",
                application_operations.c.status == "queued",
                application_operations.c.attempt == 0,
                application_operations.c.cancellation_requested_at.is_(None),
            )
            .values(
                status="running",
                attempt=attempt,
                updated_at=__import__("sqlalchemy").func.now(),
            )
        )
        if claimed.rowcount != 1:
            raise RuntimeError("Silver operation claim lost ownership")
        asset_id = operation["input_asset_id"]
        output_storage_id = operation["output_storage_id"]
        stored_configuration = dict(operation["request_configuration"])
        nested_configuration = stored_configuration.get("configuration")
        configuration = (
            dict(nested_configuration)
            if isinstance(nested_configuration, dict)
            else {
                key: value
                for key, value in stored_configuration.items()
                if key not in {"input_asset_id", "input_sha256", "reference_asset_ids"}
            }
        )

    try:
        result = execute_silver(
            AssetRegistry(),
            connection_factory,
            asset_id=asset_id,
            output_storage_id=output_storage_id,
            configuration=configuration,
            operation_id=operation_id,
            attempt=attempt,
        )
        if result.get("status") != "succeeded" or not result.get("output_asset_id"):
            raise RuntimeError("Managed Silver execution did not register a successful output")
        return result
    except Exception:
        with connection_factory() as connection, connection.begin():
            owned = connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.kind == "silver",
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                )
                .values(
                    status="failed",
                    failure={"category": "silver_worker_failed"},
                    updated_at=__import__("sqlalchemy").func.now(),
                )
            )
            if owned.rowcount == 1:
                connection.execute(
                    update(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.purpose == "silver_outputs",
                        project_storage_reservations.c.state == "active",
                    )
                    .values(
                        state="released",
                        actual_bytes=None,
                        asset_id=None,
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
        raise
