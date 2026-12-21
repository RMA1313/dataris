"""Typed persistence operations for logical assets and configured storage roots."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from dataris.execution_owner import ProcessOwner, classify_process_owner, current_process_owner
from dataris.registry import (
    IdentityConflictError,
    RegistryError,
    RegistryValidationError,
    acquisitions,
    api_checkpoints,
    application_operations,
    asset_distributions,
    asset_locations,
    assets,
    distributions,
    processing_executions,
    registry_identities,
    storage_roots,
)
from dataris.validation import SchemaRegistry

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection
    from sqlalchemy.engine.row import RowMapping

_STORAGE_CONTRACT = "https://dataris.invalid/schemas/storage.schema.json"
_ASSET_CONTRACT = "https://dataris.invalid/schemas/asset.schema.json"
_LOCATION_CONTRACT = "https://dataris.invalid/schemas/asset-location.schema.json"
_MAX_PAGE_SIZE = 200


@dataclass(frozen=True)
class StorageRootRecord:
    id: UUID
    storage_type: str
    role: str
    configuration: Mapping[str, Any]


@dataclass(frozen=True)
class AssetRecord:
    id: UUID
    dataset_id: UUID | None
    release_id: UUID | None
    snapshot_id: UUID | None
    role: str
    original_filename: str | None
    media_type: str | None
    byte_size: int
    integrity: Mapping[str, Any]
    provenance_refs: tuple[str, ...]
    relationships: tuple[Mapping[str, Any], ...]
    state: str
    metadata: Mapping[str, Any]


@dataclass(frozen=True)
class AssetLocationRecord:
    id: UUID
    asset_id: UUID
    storage_id: UUID
    relative_path: str
    availability: str
    integrity_status: str
    verification: Mapping[str, Any] | None


@dataclass(frozen=True)
class AcquisitionRecord:
    id: UUID
    source_id: UUID
    dataset_id: UUID
    distribution_id: UUID
    storage_id: UUID
    asset_id: UUID | None
    requested_url: str
    status: str
    failure_category: str | None
    started_at: Any
    completed_at: Any | None
    byte_size: int | None
    sha256: str | None
    response_metadata: Mapping[str, Any]
    owner_host: str | None = None
    owner_boot_id: str | None = None
    owner_pid: int | None = None
    owner_started_at: float | None = None
    cancellation_requested_at: Any | None = None
    cancellation_requested_by: UUID | None = None


class AcquisitionCancelledError(RegistryError):
    """The active acquisition observed durable cancellation intent."""


class AssetRegistry:
    """Persist contract-validated asset records in caller-owned transactions."""

    def __init__(self, validator: SchemaRegistry | None = None) -> None:
        self._validator = validator or SchemaRegistry()

    def register_storage_root(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> StorageRootRecord:
        self._validate(_STORAGE_CONTRACT, document)
        _reject_secrets(document)
        _validate_storage_root(document)
        identity = UUID(str(document["storage_id"]))
        values = {
            "storage_type": document["type"],
            "role": document["role"],
            "configuration": dict(document),
        }
        try:
            with connection.begin_nested():
                _claim_identity(connection, identity, "storage")
                connection.execute(
                    pg_insert(storage_roots)
                    .values(id=identity, **values)
                    .on_conflict_do_nothing(index_elements=[storage_roots.c.id])
                )
                row = (
                    connection.execute(
                        select(storage_roots)
                        .where(storage_roots.c.id == identity)
                        .with_for_update()
                    )
                    .mappings()
                    .one()
                )
                if any(row[key] != value for key, value in values.items()):
                    raise IdentityConflictError(
                        f"Storage root {identity} has conflicting configuration"
                    )
        except IntegrityError as error:
            raise IdentityConflictError(
                f"Storage root {identity} conflicts with stored data"
            ) from error
        return _storage_record(row)

    def start_acquisition(
        self,
        connection: Connection,
        *,
        identity: UUID,
        source_id: UUID,
        dataset_id: UUID,
        distribution_id: UUID | None,
        storage_id: UUID,
        requested_url: str,
        started_at: Any,
    ) -> AcquisitionRecord:
        owner = current_process_owner()
        connection.execute(pg_insert(registry_identities).values(id=identity, kind="acquisition"))
        row = (
            connection.execute(
                acquisitions.insert()
                .values(
                    id=identity,
                    source_id=source_id,
                    dataset_id=dataset_id,
                    distribution_id=distribution_id,
                    storage_id=storage_id,
                    requested_url=requested_url,
                    status="running",
                    started_at=started_at,
                    owner_host=owner.host_id,
                    owner_boot_id=owner.boot_id,
                    owner_pid=owner.pid,
                    owner_started_at=owner.process_started_at,
                )
                .returning(acquisitions)
            )
            .mappings()
            .one()
        )
        return _acquisition_record(row)

    def claim_interrupted_acquisition(
        self,
        connection: Connection,
        *,
        source_id: UUID,
        dataset_id: UUID,
        distribution_id: UUID | None,
        storage_id: UUID,
        requested_url: str,
    ) -> bool:
        """Fail a matching running attempt only when its exact local owner is dead."""
        statement = select(acquisitions).where(
            acquisitions.c.source_id == source_id,
            acquisitions.c.dataset_id == dataset_id,
            acquisitions.c.storage_id == storage_id,
            acquisitions.c.requested_url == requested_url,
            acquisitions.c.status == "running",
        )
        statement = statement.where(
            acquisitions.c.distribution_id.is_(None)
            if distribution_id is None
            else acquisitions.c.distribution_id == distribution_id
        )
        statement = statement.where(acquisitions.c.cancellation_requested_at.is_(None))
        # A terminated attempt can keep committed checkpoints on its running row.
        # Reclaim exactly that row before a new attempt looks for continuation state.
        prior = (
            connection.execute(
                statement.order_by(acquisitions.c.started_at.desc()).with_for_update()
            )
            .mappings()
            .first()
        )
        if prior is None:
            return False
        if prior["status"] != "running":
            return False
        owner_fields = ("owner_host", "owner_boot_id", "owner_pid", "owner_started_at")
        if any(prior[key] is None for key in owner_fields):
            raise RegistryError("Running acquisition owner is unknown; preserved")
        prior_owner = ProcessOwner(
            prior["owner_host"],
            prior["owner_boot_id"],
            int(prior["owner_pid"]),
            float(prior["owner_started_at"]),
        )
        if classify_process_owner(prior_owner) != "terminated":
            raise RegistryError("Running acquisition owner is active or unknown; preserved")
        connection.execute(
            update(acquisitions)
            .where(acquisitions.c.id == prior["id"], acquisitions.c.status == "running")
            .values(
                status="failed",
                failure_category="process_terminated",
                completed_at=func.now(),
                response_metadata=dict(prior["response_metadata"]),
            )
        )
        return True

    def finish_acquisition(
        self,
        connection_factory: Any,
        identity: UUID,
        *,
        status: str,
        completed_at: Any,
        asset_id: UUID | None = None,
        byte_size: int | None = None,
        sha256: str | None = None,
        failure_category: str | None = None,
        response_metadata: Mapping[str, Any] | None = None,
    ) -> AcquisitionRecord:
        with connection_factory() as connection, connection.begin():
            return self.finish_acquisition_in_transaction(
                connection,
                identity,
                status=status,
                completed_at=completed_at,
                asset_id=asset_id,
                byte_size=byte_size,
                sha256=sha256,
                failure_category=failure_category,
                response_metadata=response_metadata,
            )

    def finish_acquisition_in_transaction(
        self,
        connection: Connection,
        identity: UUID,
        *,
        status: str,
        completed_at: Any,
        asset_id: UUID | None = None,
        byte_size: int | None = None,
        sha256: str | None = None,
        failure_category: str | None = None,
        response_metadata: Mapping[str, Any] | None = None,
    ) -> AcquisitionRecord:
        existing = connection.execute(
            select(acquisitions.c.response_metadata, acquisitions.c.cancellation_requested_at)
            .where(acquisitions.c.id == identity, acquisitions.c.status == "running")
            .with_for_update()
        ).one_or_none()
        if existing is None:
            raise RegistryError("Acquisition is no longer running")
        existing_metadata = existing.response_metadata
        if existing.cancellation_requested_at is not None and status != "cancelled":
            raise AcquisitionCancelledError("Acquisition cancellation was requested")
        final_metadata = dict(existing_metadata)
        if response_metadata is not None:
            final_metadata.update(response_metadata)
        values = {
            "status": status,
            "completed_at": completed_at,
            "asset_id": asset_id,
            "byte_size": byte_size,
            "sha256": sha256,
            "failure_category": failure_category,
        }
        values["response_metadata"] = final_metadata
        row = (
            connection.execute(
                update(acquisitions)
                .where(acquisitions.c.id == identity, acquisitions.c.status == "running")
                .values(**values)
                .returning(acquisitions)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RegistryError("Acquisition is no longer running")
        return _acquisition_record(row)

    def checkpoint_acquisition(
        self,
        connection: Connection,
        identity: UUID,
        *,
        checkpoint_key: str,
        checkpoint: Mapping[str, Any],
    ) -> None:
        """Persist progress only while the attempt remains authoritative."""
        row = connection.execute(
            select(acquisitions.c.response_metadata)
            .where(
                acquisitions.c.id == identity,
                acquisitions.c.status == "running",
                acquisitions.c.cancellation_requested_at.is_(None),
            )
            .with_for_update()
        ).scalar_one_or_none()
        if row is not None:
            metadata = dict(row)
            metadata[checkpoint_key] = dict(checkpoint)
            connection.execute(
                update(acquisitions)
                .where(
                    acquisitions.c.id == identity,
                    acquisitions.c.status == "running",
                    acquisitions.c.cancellation_requested_at.is_(None),
                )
                .values(response_metadata=metadata)
            )
        else:
            cancelled = connection.execute(
                select(acquisitions.c.cancellation_requested_at).where(
                    acquisitions.c.id == identity,
                    acquisitions.c.status == "running",
                )
            ).scalar_one_or_none()
            if cancelled is not None:
                raise AcquisitionCancelledError("Acquisition cancellation was requested")
            raise RegistryError("Acquisition is no longer running")

    def assert_acquisition_running(self, connection: Connection, identity: UUID) -> None:
        running = connection.execute(
            select(acquisitions.c.cancellation_requested_at).where(
                acquisitions.c.id == identity, acquisitions.c.status == "running"
            )
        ).one_or_none()
        if running is None:
            raise RegistryError("Acquisition is no longer running")
        if running[0] is not None:
            raise AcquisitionCancelledError("Acquisition cancellation was requested")

    def request_acquisition_cancellation(
        self, connection: Connection, identity: UUID, actor: UUID, requested_at: Any
    ) -> Mapping[str, Any] | None:
        """Persist intent once while running; return durable acquisition state."""
        row = (
            connection.execute(
                select(acquisitions).where(acquisitions.c.id == identity).with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["status"] == "running" and row["cancellation_requested_at"] is None:
            connection.execute(
                update(acquisitions)
                .where(
                    acquisitions.c.id == identity,
                    acquisitions.c.status == "running",
                    acquisitions.c.cancellation_requested_at.is_(None),
                )
                .values(cancellation_requested_at=requested_at, cancellation_requested_by=actor)
            )
            row = dict(row) | {
                "cancellation_requested_at": requested_at,
                "cancellation_requested_by": actor,
            }
        return dict(row)

    def check_acquisition_cancellation(self, connection_factory: Any, identity: UUID) -> None:
        with connection_factory() as connection:
            row = connection.execute(
                select(acquisitions.c.status, acquisitions.c.cancellation_requested_at).where(
                    acquisitions.c.id == identity
                )
            ).one_or_none()
        if row is None or row.status != "running":
            raise RegistryError("Acquisition is no longer running")
        if row.cancellation_requested_at is not None:
            raise AcquisitionCancelledError("Acquisition cancellation was requested")

    def get_acquisition(self, connection: Connection, identity: UUID) -> AcquisitionRecord | None:
        row = (
            connection.execute(select(acquisitions).where(acquisitions.c.id == identity))
            .mappings()
            .one_or_none()
        )
        return None if row is None else _acquisition_record(row)

    def create_processing_execution(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> None:
        identity = UUID(str(document["execution_id"]))
        _claim_identity(connection, identity, "processing_execution")
        connection.execute(
            processing_executions.insert().values(
                id=identity,
                asset_id=UUID(str(document["asset_id"])),
                configuration_identity=document["configuration_identity"],
                fingerprint=document["fingerprint"],
                status=document["status"],
                stage_outcomes=dict(document["stage_outcomes"]),
                evidence_refs=list(document["evidence_refs"]),
                result=dict(document["result"]),
                started_at=document["started_at"],
                completed_at=document["completed_at"],
            )
        )

    def start_processing_execution(
        self,
        connection_factory: Any,
        *,
        execution_id: UUID,
        asset_id: UUID,
        configuration_identity: str,
        fingerprint: str,
        started_at: Any,
    ) -> None:
        with connection_factory() as connection, connection.begin():
            _claim_identity(connection, execution_id, "processing_execution")
            connection.execute(
                processing_executions.insert().values(
                    id=execution_id,
                    asset_id=asset_id,
                    configuration_identity=configuration_identity,
                    fingerprint=fingerprint,
                    status="running",
                    stage_outcomes={},
                    evidence_refs=[],
                    result={},
                    started_at=started_at,
                    completed_at=started_at,
                )
            )

    def start_owned_processing_execution(
        self,
        connection_factory: Any,
        *,
        execution_id: UUID,
        asset_id: UUID,
        configuration_identity: str,
        fingerprint: str,
        started_at: Any,
        operation_id: UUID,
        attempt: int,
        expected_kind: str | None = None,
    ) -> None:
        """Create a processing execution and bind it to its fenced operation attempt."""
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
                or owner["status"] != "running"
                or owner["attempt"] != attempt
                or (expected_kind is not None and owner["kind"] != expected_kind)
            ):
                raise RegistryError("Application operation attempt no longer owns Bronze execution")
            _claim_identity(connection, execution_id, "processing_execution")
            connection.execute(
                processing_executions.insert().values(
                    id=execution_id,
                    asset_id=asset_id,
                    configuration_identity=configuration_identity,
                    fingerprint=fingerprint,
                    status="running",
                    stage_outcomes={},
                    evidence_refs=[],
                    result={},
                    started_at=started_at,
                    completed_at=started_at,
                    application_operation_id=operation_id,
                    application_attempt=attempt,
                )
            )
            connection.execute(
                update(application_operations)
                .where(
                    application_operations.c.id == operation_id,
                    application_operations.c.status == "running",
                    application_operations.c.attempt == attempt,
                )
                .values(execution_id=execution_id, updated_at=func.now())
            )

    def finish_processing_execution(
        self,
        connection_factory: Any,
        execution_id: UUID,
        *,
        status: str,
        stage_outcomes: Mapping[str, Any],
        evidence_refs: list[Mapping[str, Any]],
        result: Mapping[str, Any],
        completed_at: Any,
        allow_cancelled_attempt: bool = False,
    ) -> None:
        if status not in {"succeeded", "failed"}:
            raise RegistryValidationError("Invalid processing execution status")
        with connection_factory() as connection, connection.begin():
            self.finish_processing_execution_in_transaction(
                connection,
                execution_id,
                status=status,
                stage_outcomes=stage_outcomes,
                evidence_refs=evidence_refs,
                result=result,
                completed_at=completed_at,
                allow_cancelled_attempt=allow_cancelled_attempt,
            )

    def finish_processing_execution_in_transaction(
        self,
        connection: Connection,
        execution_id: UUID,
        *,
        status: str,
        stage_outcomes: Mapping[str, Any],
        evidence_refs: list[Mapping[str, Any]],
        result: Mapping[str, Any],
        completed_at: Any,
        allow_cancelled_attempt: bool = False,
    ) -> None:
        if status not in {"succeeded", "failed"}:
            raise RegistryValidationError("Invalid processing execution status")
        updated = connection.execute(
            update(processing_executions)
            .where(
                processing_executions.c.id == execution_id,
                processing_executions.c.status == "running",
                *(
                    [
                        processing_executions.c.application_operation_id.is_(None)
                        | (
                            select(application_operations.c.cancellation_requested_at)
                            .where(
                                application_operations.c.id
                                == processing_executions.c.application_operation_id
                            )
                            .scalar_subquery()
                            .is_(None)
                        )
                    ]
                    if not allow_cancelled_attempt
                    else []
                ),
            )
            .values(
                status=status,
                stage_outcomes=dict(stage_outcomes),
                evidence_refs=list(evidence_refs),
                result=dict(result),
                completed_at=completed_at,
            )
        )
        if updated.rowcount != 1:
            raise RegistryError("Processing execution is not running")

    def get_processing_execution(
        self, connection: Connection, identity: UUID
    ) -> Mapping[str, Any] | None:
        row = (
            connection.execute(
                select(processing_executions).where(processing_executions.c.id == identity)
            )
            .mappings()
            .one_or_none()
        )
        return None if row is None else dict(row)

    def find_reusable_processing_execution(
        self,
        connection: Connection,
        *,
        asset_id: UUID | None = None,
        fingerprint: str,
        configuration_identity: str,
    ) -> Mapping[str, Any] | None:
        criteria = [
            processing_executions.c.fingerprint == fingerprint,
            processing_executions.c.configuration_identity == configuration_identity,
            processing_executions.c.status == "succeeded",
        ]
        if asset_id is not None:
            criteria.append(processing_executions.c.asset_id == asset_id)
        rows = connection.execute(
            select(processing_executions)
            .where(*criteria)
            .order_by(processing_executions.c.completed_at.desc())
        ).mappings()
        for row in rows:
            refs = row["evidence_refs"]
            if refs and all(ref.get("integrity_status") == "verified" for ref in refs):
                return dict(row)
        return None

    def get_api_checkpoint(
        self, connection: Connection, source_id: UUID, dataset_id: UUID, scope_key: str
    ) -> str | None:
        return connection.execute(
            select(api_checkpoints.c.cursor).where(
                api_checkpoints.c.source_id == source_id,
                api_checkpoints.c.dataset_id == dataset_id,
                api_checkpoints.c.scope_key == scope_key,
            )
        ).scalar_one_or_none()

    def set_api_checkpoint(
        self,
        connection: Connection,
        *,
        source_id: UUID,
        dataset_id: UUID,
        scope_key: str,
        cursor: str | None,
        expected_cursor: str | None,
        acquisition_id: UUID | None = None,
    ) -> None:
        from sqlalchemy.dialects.postgresql import insert

        if acquisition_id is not None:
            self.assert_acquisition_running(connection, acquisition_id)
        if expected_cursor is None:
            statement = (
                insert(api_checkpoints)
                .values(
                    source_id=source_id,
                    dataset_id=dataset_id,
                    scope_key=scope_key,
                    cursor=cursor,
                )
                .on_conflict_do_nothing(
                    index_elements=[
                        api_checkpoints.c.source_id,
                        api_checkpoints.c.dataset_id,
                        api_checkpoints.c.scope_key,
                    ]
                )
            )
        else:
            statement = (
                update(api_checkpoints)
                .where(
                    api_checkpoints.c.source_id == source_id,
                    api_checkpoints.c.dataset_id == dataset_id,
                    api_checkpoints.c.scope_key == scope_key,
                    api_checkpoints.c.cursor == expected_cursor,
                )
                .values(cursor=cursor, updated_at=func.now())
            )
        result = connection.execute(statement.returning(api_checkpoints.c.scope_key))
        if result.scalar_one_or_none() is None:
            raise RegistryError("API checkpoint changed during acquisition; retry safely")

    def get_storage_root(self, connection: Connection, identity: UUID) -> StorageRootRecord | None:
        row = (
            connection.execute(select(storage_roots).where(storage_roots.c.id == identity))
            .mappings()
            .one_or_none()
        )
        return None if row is None else _storage_record(row)

    def register_asset(self, connection: Connection, document: Mapping[str, Any]) -> AssetRecord:
        self._validate(_ASSET_CONTRACT, document)
        _reject_secrets(document)
        identity = UUID(str(document["asset_id"]))
        values = {
            "dataset_id": _uuid_or_none(document.get("dataset_ref")),
            "release_id": _uuid_or_none(document.get("release_ref")),
            "snapshot_id": _uuid_or_none(document.get("snapshot_ref")),
            "role": document["role"],
            "original_filename": document.get("original_filename"),
            "media_type": document.get("media_type"),
            "byte_size": document["byte_size"],
            "integrity": dict(document["integrity"]),
            "provenance_refs": list(document["provenance_refs"]),
            "relationships": list(document["relationships"]),
            "state": document["state"],
            "metadata": dict(document.get("metadata", {})),
        }
        if (values["release_id"] is not None or values["snapshot_id"] is not None) and values[
            "dataset_id"
        ] is None:
            raise RegistryValidationError(
                "Release and snapshot references require a dataset reference"
            )
        try:
            with connection.begin_nested():
                _claim_identity(connection, identity, "asset")
                connection.execute(
                    pg_insert(assets)
                    .values(id=identity, **values)
                    .on_conflict_do_nothing(index_elements=[assets.c.id])
                )
                row = (
                    connection.execute(
                        select(assets).where(assets.c.id == identity).with_for_update()
                    )
                    .mappings()
                    .one()
                )
                if any(row[key] != value for key, value in values.items() if key != "metadata"):
                    raise IdentityConflictError(
                        f"Asset {identity} has conflicting registration metadata"
                    )
        except IntegrityError as error:
            raise RegistryError(
                f"Asset {identity} has an invalid or cross-dataset reference"
            ) from error
        return _asset_record(row)

    def get_asset(self, connection: Connection, identity: UUID) -> AssetRecord | None:
        row = (
            connection.execute(select(assets).where(assets.c.id == identity))
            .mappings()
            .one_or_none()
        )
        return None if row is None else _asset_record(row)

    def update_asset_metadata(
        self, connection: Connection, identity: UUID, *, metadata: Mapping[str, Any]
    ) -> AssetRecord:
        _reject_secrets(metadata)
        row = (
            connection.execute(
                update(assets)
                .where(assets.c.id == identity)
                .values(metadata=dict(metadata), updated_at=func.now())
                .returning(assets)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RegistryError(f"Unknown asset identity {identity}")
        return _asset_record(row)

    def transition_asset(
        self,
        connection_factory: Any,
        identity: UUID,
        *,
        expected_state: str,
        state: str,
        byte_size: int | None = None,
        integrity: Mapping[str, Any] | None = None,
    ) -> AssetRecord:
        """Apply a guarded lifecycle transition in a short transaction."""
        allowed = {"staging": {"incomplete", "finalized"}, "incomplete": {"staging"}}
        if state not in allowed.get(expected_state, set()):
            raise RegistryValidationError(
                f"Invalid asset lifecycle transition: {expected_state} -> {state}"
            )
        values: dict[str, Any] = {"state": state, "updated_at": func.now()}
        if byte_size is not None:
            values["byte_size"] = byte_size
        if integrity is not None:
            values["integrity"] = dict(integrity)
        with connection_factory() as connection, connection.begin():
            row = (
                connection.execute(
                    update(assets)
                    .where(assets.c.id == identity, assets.c.state == expected_state)
                    .values(**values)
                    .returning(assets)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                current = connection.execute(
                    select(assets.c.state).where(assets.c.id == identity)
                ).scalar_one_or_none()
                if current is None:
                    raise RegistryError(f"Unknown asset identity {identity}")
                raise RegistryValidationError(
                    f"Asset {identity} is {current}; expected {expected_state}"
                )
        return _asset_record(row)

    def mark_location_integrity(
        self,
        connection_factory: Any,
        *,
        location_id: UUID,
        asset_id: UUID,
        storage_id: UUID,
        relative_path: str,
        verification: Mapping[str, Any],
        integrity_status: str,
    ) -> AssetLocationRecord:
        """Persist failed integrity evidence without changing asset lifecycle state."""
        document = {
            "contract_version": "1.0",
            "location_id": str(location_id),
            "asset_ref": str(asset_id),
            "storage_ref": str(storage_id),
            "relative_path": relative_path,
            "availability": "available",
            "integrity_status": integrity_status,
            "verification": dict(verification),
        }
        self._validate(_LOCATION_CONTRACT, document)
        with connection_factory() as connection, connection.begin():
            row = (
                connection.execute(
                    select(
                        asset_locations.c.asset_id.label("location_asset_id"),
                        asset_locations.c.storage_id.label("location_storage_id"),
                        asset_locations.c.relative_path.label("location_relative_path"),
                    )
                    .where(asset_locations.c.id == location_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None or any(
                row[key] != value
                for key, value in (
                    ("location_asset_id", asset_id),
                    ("location_storage_id", storage_id),
                    ("location_relative_path", relative_path),
                )
            ):
                raise RegistryError("Asset location changed during integrity assessment")
            connection.execute(
                update(asset_locations)
                .where(asset_locations.c.id == location_id)
                .values(
                    integrity_status=integrity_status,
                    verification=dict(verification),
                    updated_at=func.now(),
                )
            )
            updated = (
                connection.execute(
                    select(asset_locations).where(asset_locations.c.id == location_id)
                )
                .mappings()
                .one()
            )
        return _location_record(updated)

    def record_location_publication(
        self,
        connection_factory: Any,
        *,
        location_id: UUID,
        asset_id: UUID,
        storage_id: UUID,
        relative_path: str,
        verification: Mapping[str, Any],
        integrity_status: str,
    ) -> AssetLocationRecord:
        """Record publication evidence only for the unchanged reserved location."""
        with connection_factory() as connection, connection.begin():
            row = (
                connection.execute(
                    select(asset_locations)
                    .where(asset_locations.c.id == location_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None or any(
                row[key] != value
                for key, value in (
                    ("asset_id", asset_id),
                    ("storage_id", storage_id),
                    ("relative_path", relative_path),
                )
            ):
                raise RegistryError("Asset location changed during finalization")
            connection.execute(
                update(asset_locations)
                .where(asset_locations.c.id == location_id)
                .values(
                    availability="available",
                    integrity_status=integrity_status,
                    verification=dict(verification),
                    updated_at=func.now(),
                )
            )
            updated = (
                connection.execute(
                    select(asset_locations).where(asset_locations.c.id == location_id)
                )
                .mappings()
                .one()
            )
        return _location_record(updated)

    def record_acquisition_publication(
        self,
        connection: Connection,
        *,
        acquisition_id: UUID,
        location_id: UUID,
        asset_id: UUID,
        storage_id: UUID,
        relative_path: str,
        byte_size: int,
        integrity: Mapping[str, Any],
        verification: Mapping[str, Any],
    ) -> None:
        """Atomically fence acquisition cancellation with authoritative publication."""
        acquisition = connection.execute(
            select(acquisitions.c.status, acquisitions.c.cancellation_requested_at)
            .where(acquisitions.c.id == acquisition_id)
            .with_for_update()
        ).one_or_none()
        if acquisition is None or acquisition.status != "running":
            raise RegistryError("Acquisition is no longer running")
        if acquisition.cancellation_requested_at is not None:
            raise AcquisitionCancelledError("Acquisition cancellation was requested")
        location = (
            connection.execute(
                select(asset_locations).where(asset_locations.c.id == location_id).with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if location is None or any(
            location[key] != value
            for key, value in (
                ("asset_id", asset_id),
                ("storage_id", storage_id),
                ("relative_path", relative_path),
            )
        ):
            raise RegistryError("Asset location changed during finalization")
        changed = connection.execute(
            update(assets)
            .where(assets.c.id == asset_id, assets.c.state == "staging")
            .values(
                state="finalized",
                byte_size=byte_size,
                integrity=dict(integrity),
                updated_at=func.now(),
            )
        )
        if changed.rowcount != 1:
            raise RegistryError("Staging asset changed during finalization")
        connection.execute(
            update(asset_locations)
            .where(asset_locations.c.id == location_id)
            .values(
                availability="available",
                integrity_status="verified",
                verification=dict(verification),
                updated_at=func.now(),
            )
        )

    def register_location(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> AssetLocationRecord:
        self._validate(_LOCATION_CONTRACT, document)
        validate_relative_path(document["relative_path"])
        identity = UUID(str(document["location_id"]))
        asset_id = UUID(str(document["asset_ref"]))
        storage_id = UUID(str(document["storage_ref"]))
        path = document["relative_path"]
        with connection.begin_nested():
            root = (
                connection.execute(
                    select(storage_roots).where(storage_roots.c.id == storage_id).with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if root is None:
                raise RegistryError(f"Unknown storage root {storage_id}")
            if (
                connection.execute(
                    select(assets.c.id).where(assets.c.id == asset_id)
                ).scalar_one_or_none()
                is None
            ):
                raise RegistryError(f"Unknown asset identity {asset_id}")
            if _windows_root(root["configuration"]):
                existing = connection.execute(
                    select(asset_locations.c.relative_path)
                    .where(asset_locations.c.storage_id == storage_id)
                    .with_for_update()
                )
                for (existing_path,) in existing:
                    if existing_path.casefold() == path.casefold():
                        raise IdentityConflictError(
                            "Storage location path already exists under Windows case rules"
                        )
            values = {
                "asset_id": asset_id,
                "storage_id": storage_id,
                "relative_path": path,
                "availability": document["availability"],
                "integrity_status": document["integrity_status"],
                "verification": document.get("verification"),
            }
            _claim_identity(connection, identity, "asset_location")
            connection.execute(
                pg_insert(asset_locations)
                .values(id=identity, **values)
                .on_conflict_do_nothing(index_elements=[asset_locations.c.id])
            )
            row = (
                connection.execute(
                    select(asset_locations)
                    .where(asset_locations.c.id == identity)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if any(row[key] != value for key, value in values.items()):
                raise IdentityConflictError(f"Location {identity} has conflicting metadata")
        return _location_record(row)

    def list_locations(self, connection: Connection, asset_id: UUID) -> list[AssetLocationRecord]:
        rows = connection.execute(
            select(asset_locations)
            .where(asset_locations.c.asset_id == asset_id)
            .order_by(
                asset_locations.c.storage_id, asset_locations.c.relative_path, asset_locations.c.id
            )
        ).mappings()
        return [_location_record(row) for row in rows]

    def find_reusable_assets(
        self,
        connection: Connection,
        *,
        dataset_id: UUID | None = None,
        observed_sha256: str | None = None,
        canonical_identity: UUID | None = None,
        limit: int = 100,
    ) -> list[AssetRecord]:
        """Find logical matches without conflating identity and content equivalence."""
        _validate_page(limit, 0)
        if observed_sha256 is not None and not re.fullmatch(r"[a-f0-9]{64}", observed_sha256):
            raise ValueError("Observed SHA-256 must be 64 lowercase hexadecimal characters")
        if canonical_identity is None and observed_sha256 is None:
            raise ValueError("Supply canonical identity or observed SHA-256")
        criteria = []
        if canonical_identity is not None:
            criteria.append(assets.c.id == canonical_identity)
        if observed_sha256 is not None:
            criteria.append(assets.c.integrity["observed_sha256"].astext == observed_sha256)
        query = select(assets).where(assets.c.state == "finalized")
        query = query.where(or_(*criteria)) if len(criteria) == 2 else query.where(criteria[0])
        if dataset_id is not None:
            query = query.where(assets.c.dataset_id == dataset_id)
        rows = connection.execute(query.order_by(assets.c.id).limit(limit)).mappings()
        return [_asset_record(row) for row in rows]

    def list_storage_roots(self, connection: Connection) -> list[StorageRootRecord]:
        rows = connection.execute(select(storage_roots).order_by(storage_roots.c.id)).mappings()
        return [_storage_record(row) for row in rows]

    def list_locations_for_dataset(
        self, connection: Connection, dataset_id: UUID, *, limit: int = 200
    ) -> list[tuple[AssetRecord, AssetLocationRecord]]:
        _validate_page(limit, 0)
        rows = connection.execute(
            select(assets, asset_locations)
            .join(asset_locations, asset_locations.c.asset_id == assets.c.id)
            .where(assets.c.dataset_id == dataset_id)
            .order_by(assets.c.id, asset_locations.c.storage_id, asset_locations.c.relative_path)
            .limit(limit)
        ).mappings()
        return [(_asset_record(row), _location_record(row)) for row in rows]

    def list_locations_with_storage(
        self, connection: Connection
    ) -> list[tuple[AssetRecord, AssetLocationRecord, StorageRootRecord]]:
        locations = connection.execute(
            select(asset_locations).order_by(asset_locations.c.id)
        ).mappings()
        result = []
        for location_row in locations:
            asset = self.get_asset(connection, location_row["asset_id"])
            root = self.get_storage_root(connection, location_row["storage_id"])
            if asset is None or root is None:
                raise RegistryError("Asset location references missing registry records")
            result.append((asset, _location_record(location_row), root))
        return result

    def load_inspection_context(
        self, connection_factory: Any, location_id: UUID
    ) -> tuple[AssetLocationRecord, StorageRootRecord, AssetRecord]:
        """Load the immutable references needed before filesystem work begins."""
        with connection_factory() as connection:
            location_row = (
                connection.execute(
                    select(asset_locations).where(asset_locations.c.id == location_id)
                )
                .mappings()
                .one_or_none()
            )
            if location_row is None:
                raise RegistryError(f"Unknown asset location {location_id}")
            root = self.get_storage_root(connection, location_row["storage_id"])
            asset = self.get_asset(connection, location_row["asset_id"])
        if root is None or asset is None:
            raise RegistryError("Asset location references missing registry records")
        return _location_record(location_row), root, asset

    def record_inspection(
        self,
        connection_factory: Any,
        *,
        location_id: UUID,
        asset_id: UUID,
        storage_id: UUID,
        relative_path: str,
        verification: Mapping[str, Any],
        integrity_status: str,
    ) -> AssetLocationRecord:
        """Persist observed evidence only if the inspected location is unchanged."""
        document = {
            "contract_version": "1.0",
            "location_id": str(location_id),
            "asset_ref": str(asset_id),
            "storage_ref": str(storage_id),
            "relative_path": relative_path,
            "availability": "available",
            "integrity_status": integrity_status,
            "verification": dict(verification),
        }
        self._validate(_LOCATION_CONTRACT, document)
        with connection_factory() as connection, connection.begin():
            row = (
                connection.execute(
                    select(
                        asset_locations.c.asset_id,
                        asset_locations.c.storage_id,
                        asset_locations.c.relative_path,
                    )
                    .where(asset_locations.c.id == location_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None or any(
                row[key] != value
                for key, value in (
                    ("asset_id", asset_id),
                    ("storage_id", storage_id),
                    ("relative_path", relative_path),
                )
            ):
                raise RegistryError("Asset location changed during inspection")
            connection.execute(
                update(asset_locations)
                .where(asset_locations.c.id == location_id)
                .values(
                    availability="available",
                    integrity_status=integrity_status,
                    verification=dict(verification),
                    updated_at=func.now(),
                )
            )
            updated = (
                connection.execute(
                    select(asset_locations).where(asset_locations.c.id == location_id)
                )
                .mappings()
                .one()
            )
        return _location_record(updated)

    def record_location_assessment(
        self,
        connection_factory: Any,
        *,
        location_id: UUID,
        asset_id: UUID,
        storage_id: UUID,
        relative_path: str,
        availability: str,
        integrity_status: str,
        verification: Mapping[str, Any] | None,
    ) -> AssetLocationRecord:
        """Apply an explicit reconciliation result after rechecking location identity."""
        if availability not in {"available", "missing", "inaccessible"}:
            raise RegistryValidationError("Unsupported location availability assessment")
        if integrity_status not in {"unverified", "verified", "corrupted"}:
            raise RegistryValidationError("Unsupported location integrity assessment")
        document: dict[str, Any] = {
            "contract_version": "1.0",
            "location_id": str(location_id),
            "asset_ref": str(asset_id),
            "storage_ref": str(storage_id),
            "relative_path": relative_path,
            "availability": availability,
            "integrity_status": integrity_status,
        }
        if verification is not None:
            document["verification"] = dict(verification)
        self._validate(_LOCATION_CONTRACT, document)
        with connection_factory() as connection, connection.begin():
            row = (
                connection.execute(
                    select(
                        asset_locations.c.asset_id.label("location_asset_id"),
                        asset_locations.c.storage_id.label("location_storage_id"),
                        asset_locations.c.relative_path.label("location_relative_path"),
                    )
                    .where(asset_locations.c.id == location_id)
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise RegistryError("Asset location changed during reconciliation")
            if row["location_asset_id"] != asset_id:
                raise RegistryError("Asset location changed during reconciliation")
            if row["location_storage_id"] != storage_id:
                raise RegistryError("Asset location changed during reconciliation")
            if row["location_relative_path"] != relative_path:
                raise RegistryError("Asset location changed during reconciliation")
            connection.execute(
                update(asset_locations)
                .where(asset_locations.c.id == location_id)
                .values(
                    availability=availability,
                    integrity_status=integrity_status,
                    verification=None if verification is None else dict(verification),
                    updated_at=func.now(),
                )
            )
            updated = (
                connection.execute(
                    select(asset_locations).where(asset_locations.c.id == location_id)
                )
                .mappings()
                .one()
            )
        return _location_record(updated)

    def list_dataset_assets(
        self, connection: Connection, dataset_id: UUID, *, limit: int = 100, offset: int = 0
    ) -> list[AssetRecord]:
        _validate_page(limit, offset)
        rows = connection.execute(
            select(assets)
            .where(assets.c.dataset_id == dataset_id)
            .order_by(assets.c.id)
            .limit(limit)
            .offset(offset)
        ).mappings()
        return [_asset_record(row) for row in rows]

    def get_checksum(self, connection: Connection, identity: UUID) -> Mapping[str, Any] | None:
        row = connection.execute(
            select(assets.c.integrity).where(assets.c.id == identity)
        ).scalar_one_or_none()
        if row is None:
            return None
        evidence = row
        if evidence.get("observed_sha256"):
            return {
                "algorithm": "sha256",
                "value": evidence["observed_sha256"],
                "source": "observed",
            }
        if evidence.get("expected_sha256"):
            return {
                "algorithm": "sha256",
                "value": evidence["expected_sha256"],
                "source": "declared",
            }
        return None

    def link_distribution(
        self, connection: Connection, asset_id: UUID, distribution_id: UUID
    ) -> None:
        asset = connection.execute(
            select(assets.c.dataset_id).where(assets.c.id == asset_id)
        ).scalar_one_or_none()
        distribution = connection.execute(
            select(distributions.c.dataset_id).where(distributions.c.id == distribution_id)
        ).scalar_one_or_none()
        if asset is None or distribution is None or asset != distribution:
            raise RegistryError("Asset and distribution must exist and belong to the same dataset")
        connection.execute(
            pg_insert(asset_distributions)
            .values(dataset_id=asset, asset_id=asset_id, distribution_id=distribution_id)
            .on_conflict_do_nothing()
        )

    def _validate(self, contract: str, document: Mapping[str, Any]) -> None:
        try:
            self._validator.validate(contract, dict(document))
        except (ValueError, KeyError) as error:
            raise RegistryValidationError(str(error)) from error


def validate_relative_path(path: str) -> None:
    """Enforce the portable asset-location path rules; containment remains unverified."""
    if not isinstance(path, str) or not path or path.strip() != path:
        raise RegistryValidationError("Asset location path is empty or has surrounding whitespace")
    if path.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", path) or "\\" in path:
        raise RegistryValidationError("Asset location path must be relative and use '/' separators")
    if any(ord(char) < 32 or ord(char) == 127 for char in path):
        raise RegistryValidationError("Asset location path contains a control character")
    parts = path.split("/")
    if any(
        part in ("", ".", "..") or part != part.strip() or part.endswith((".", " "))
        for part in parts
    ):
        raise RegistryValidationError("Asset location path contains an invalid component")


def _claim_identity(connection: Connection, identity: UUID, kind: str) -> None:
    connection.execute(
        pg_insert(registry_identities)
        .values(id=identity, kind=kind)
        .on_conflict_do_nothing(index_elements=[registry_identities.c.id])
    )
    owner = connection.execute(
        select(registry_identities.c.kind)
        .where(registry_identities.c.id == identity)
        .with_for_update()
    ).scalar_one()
    if owner != kind:
        raise IdentityConflictError(
            f"Canonical identity {identity} is already registered as {owner}"
        )


def _reject_secrets(value: Any) -> None:
    if isinstance(value, Mapping):
        for key, child in value.items():
            lowered = str(key).lower()
            if any(term in lowered for term in ("password", "token", "authorization")):
                raise RegistryValidationError("Secret-bearing fields are prohibited")
            if (
                any(term in lowered for term in ("secret", "credential"))
                and child not in (None, "")
                and not (
                    lowered.endswith("_environment_variable")
                    and isinstance(child, str)
                    and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", child)
                )
                and not (isinstance(child, str) and child.startswith("${") and child.endswith("}"))
            ):
                raise RegistryValidationError("Secret values are prohibited")
            _reject_secrets(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _reject_secrets(child)


def _uuid_or_none(value: Any) -> UUID | None:
    return UUID(str(value)) if value is not None else None


def _windows_root(configuration: Mapping[str, Any]) -> bool:
    root = configuration.get("root", {})
    uri = root.get("uri", "") if isinstance(root, Mapping) else ""
    return uri.startswith("\\\\") or bool(
        re.match(r"^(?:file:///)?[A-Za-z]:[\\/]|^file://[^/]+", uri, re.IGNORECASE)
    )


def _validate_storage_root(document: Mapping[str, Any]) -> None:
    if document["type"] == "rclone_remote":
        root = document["root"]
        remote = root.get("remote")
        uri = root.get("uri")
        if not isinstance(remote, str) or not remote or not isinstance(uri, str):
            raise RegistryValidationError("Rclone storage requires a named remote and URI")
        if not uri.startswith(f"{remote}:"):
            raise RegistryValidationError("Rclone storage URI must use its configured remote")
        return
    if document["type"] == "object_storage":
        root = document["root"]
        if not isinstance(root.get("bucket"), str) or not root["bucket"]:
            raise RegistryValidationError("Object storage requires a bucket")
        if not isinstance(root.get("region"), str) or not root["region"]:
            raise RegistryValidationError("Object storage requires a region")
        if "uri" in root and not root["uri"].startswith("s3://"):
            raise RegistryValidationError("Object storage URI must use s3://")
        return
    root = document["root"]
    uri = root["uri"]
    variable = root.get("environment_variable")
    fallback = root.get("fallback_uri")
    configured = fallback if variable and fallback is not None else uri if not variable else None
    if configured is None:
        return
    if configured.startswith("file://"):
        if not _absolute_file_uri(configured):
            raise RegistryValidationError("Filesystem root URI must identify an absolute path")
    elif not (re.match(r"^[A-Za-z]:[\\/]", configured) or configured.startswith(("\\\\", "/"))):
        raise RegistryValidationError(
            "Filesystem root must be an absolute Windows, UNC, or POSIX path"
        )


def _absolute_file_uri(value: str) -> bool:
    return bool(
        re.match(r"^file:///[^?#]+$", value, re.IGNORECASE)
        or re.match(r"^file://[^/]+/[^?#]+$", value, re.IGNORECASE)
    )


def _validate_page(limit: int, offset: int) -> None:
    if (
        isinstance(limit, bool)
        or not 1 <= limit <= _MAX_PAGE_SIZE
        or isinstance(offset, bool)
        or offset < 0
    ):
        raise ValueError(f"Pagination requires limit 1..{_MAX_PAGE_SIZE} and a non-negative offset")


def _storage_record(row: RowMapping) -> StorageRootRecord:
    return StorageRootRecord(row["id"], row["storage_type"], row["role"], row["configuration"])


def _asset_record(row: RowMapping) -> AssetRecord:
    return AssetRecord(
        row["id"],
        row["dataset_id"],
        row["release_id"],
        row["snapshot_id"],
        row["role"],
        row["original_filename"],
        row["media_type"],
        row["byte_size"],
        row["integrity"],
        tuple(row["provenance_refs"]),
        tuple(row["relationships"]),
        row["state"],
        row["metadata"],
    )


def _location_record(row: RowMapping) -> AssetLocationRecord:
    return AssetLocationRecord(
        row["id"],
        row["asset_id"],
        row["storage_id"],
        row["relative_path"],
        row["availability"],
        row["integrity_status"],
        row["verification"],
    )


def _acquisition_record(row: RowMapping) -> AcquisitionRecord:
    return AcquisitionRecord(
        id=row["id"],
        source_id=row["source_id"],
        dataset_id=row["dataset_id"],
        distribution_id=row["distribution_id"],
        storage_id=row["storage_id"],
        asset_id=row["asset_id"],
        requested_url=row["requested_url"],
        status=row["status"],
        failure_category=row["failure_category"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        byte_size=row["byte_size"],
        sha256=row["sha256"],
        response_metadata=row["response_metadata"],
        owner_host=row["owner_host"],
        owner_boot_id=row["owner_boot_id"],
        owner_pid=row["owner_pid"],
        owner_started_at=row["owner_started_at"],
        cancellation_requested_at=row["cancellation_requested_at"],
        cancellation_requested_by=row["cancellation_requested_by"],
    )
