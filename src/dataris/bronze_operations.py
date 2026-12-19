"""Operational Bronze execution against registered assets and managed storage."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from dataris.bronze import process_bronze
from dataris.configuration import materialization_settings
from dataris.local_storage import (
    StorageAccessError,
    create_staging_file,
    discard_staged_file,
    inspect_file,
    resolve_local_path,
)
from dataris.quality import AssessmentContext, QualityRule
from dataris.registry import (
    RegistryError,
    application_operations,
    asset_locations,
    project_storage_reservations,
)
from dataris.storage_backends import S3StorageBackend, open_registered_asset
from dataris.validation import SchemaRegistry

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from sqlalchemy.engine import Connection

    from dataris.asset_registry import AssetRegistry, StorageRootRecord

_BRONZE_CONFIG = "https://dataris.invalid/schemas/bronze-processing.schema.json"


class BronzeCancellationRequestedError(RegistryError):
    """The active Bronze attempt observed durable cancellation intent."""


def settle_bronze_operation(
    connection: Connection,
    *,
    operation_id: UUID,
    attempt: int,
    execution_id: UUID,
    output_ids: list[str],
    evidence: list[Mapping[str, Any]],
) -> bool:
    """Settle a verified Bronze result once, preserving already committed success."""
    from dataris.registry import assets

    owner = (
        connection.execute(
            select(application_operations)
            .where(application_operations.c.id == operation_id)
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if owner is None:
        raise RegistryError("Application operation is unavailable")
    if owner["status"] == "succeeded":
        if owner["execution_id"] == execution_id and owner["output_asset_ids"] == output_ids:
            return False
        raise RegistryError("Application operation was settled with different outputs")
    if owner["status"] != "running" or owner["attempt"] != attempt:
        raise RegistryError("Application attempt ownership was transferred")
    if owner["cancellation_requested_at"] is not None:
        raise BronzeCancellationRequestedError("Application operation cancellation was requested")

    expected_refs = {item["asset_id"]: item for item in evidence}
    if len(expected_refs) != len(evidence) or set(expected_refs) != set(output_ids):
        raise RegistryError("Bronze output evidence identities are inconsistent")
    output_rows = (
        connection.execute(
            select(
                assets.c.id,
                assets.c.byte_size,
                assets.c.state,
                assets.c.integrity,
            )
            .where(assets.c.id.in_(output_ids))
            .order_by(assets.c.id)
        )
        .mappings()
        .all()
    )
    if len(output_rows) != len(output_ids) or any(
        item["state"] != "finalized"
        or item["integrity"].get("status") != "verified"
        or item["integrity"].get("observed_sha256") != expected_refs[str(item["id"])].get("sha256")
        or item["integrity"].get("observed_byte_size") != item["byte_size"]
        for item in output_rows
    ):
        raise RegistryError("Bronze evidence is not finalized and integrity verified")
    location_ids = [UUID(ref["location_id"]) for ref in evidence]
    locations = (
        connection.execute(
            select(asset_locations)
            .where(asset_locations.c.id.in_(location_ids))
            .order_by(asset_locations.c.asset_id)
        )
        .mappings()
        .all()
    )
    locations_by_asset = {str(item["asset_id"]): item for item in locations}
    if len(locations_by_asset) != len(evidence) or any(
        (location := locations_by_asset.get(asset_id)) is None
        or location["id"] != UUID(ref["location_id"])
        or location["storage_id"] != UUID(ref["storage_id"])
        or location["relative_path"] != ref["relative_path"]
        or location["availability"] != "available"
        or location["integrity_status"] != "verified"
        or location["verification"].get("observed_sha256") != ref.get("sha256")
        or location["verification"].get("observed_byte_size")
        != next(row["byte_size"] for row in output_rows if str(row["id"]) == asset_id)
        for asset_id, ref in expected_refs.items()
    ):
        raise RegistryError("Bronze output location verification is inconsistent")

    reservation = (
        connection.execute(
            select(project_storage_reservations)
            .where(
                project_storage_reservations.c.project_id == owner["project_id"],
                project_storage_reservations.c.operation_id == str(operation_id),
                project_storage_reservations.c.purpose == "bronze_outputs",
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    output_bytes = sum(item["byte_size"] for item in output_rows)
    if reservation is None or reservation["state"] != "active":
        raise RegistryError("Bronze output quota reservation is unavailable")
    if output_bytes > reservation["reserved_bytes"]:
        raise RegistryError("Bronze output exceeded its reserved quota")

    updated_operation = connection.execute(
        update(application_operations)
        .where(
            application_operations.c.id == operation_id,
            application_operations.c.status == "running",
            application_operations.c.attempt == attempt,
            application_operations.c.cancellation_requested_at.is_(None),
        )
        .values(
            status="succeeded",
            execution_id=execution_id,
            output_asset_ids=output_ids,
            failure={},
            updated_at=func.now(),
        )
    )
    if updated_operation.rowcount != 1:
        raise BronzeCancellationRequestedError(
            "Application operation cancellation won settlement race"
        )
    updated_reservation = connection.execute(
        update(project_storage_reservations)
        .where(
            project_storage_reservations.c.id == reservation["id"],
            project_storage_reservations.c.state == "active",
        )
        .values(
            actual_bytes=output_bytes,
            asset_id=output_rows[0]["id"],
            state="committed",
            updated_at=func.now(),
        )
    )
    if updated_reservation.rowcount != 1 or updated_operation.rowcount != 1:
        raise RegistryError("Bronze quota settlement lost operation ownership")
    return True


def execute_registered_asset(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    *,
    asset_id: UUID,
    evidence_storage_id: UUID,
    configuration: Mapping[str, Any],
    checkpoint_execution_id: UUID | None = None,
    operation_id: UUID | None = None,
    operation_attempt: int | None = None,
    before_output_persistence: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Verify, inspect, persist evidence and record one Bronze execution."""
    SchemaRegistry().validate(_BRONZE_CONFIG, configuration)
    if (operation_id is None) != (operation_attempt is None):
        raise RegistryError("Application ownership requires both operation and attempt identities")

    def require_owner(connection: Connection) -> None:
        if operation_id is None:
            return
        owner = connection.execute(
            select(
                application_operations.c.status,
                application_operations.c.attempt,
                application_operations.c.cancellation_requested_at,
            )
            .where(application_operations.c.id == operation_id)
            .with_for_update()
        ).one_or_none()
        if owner is None or owner.status != "running" or owner.attempt != operation_attempt:
            raise RegistryError("Application operation attempt no longer owns Bronze execution")
        if owner.cancellation_requested_at is not None:
            raise BronzeCancellationRequestedError(
                "Application operation cancellation was requested"
            )

    def check_cancellation() -> None:
        if operation_id is None:
            return
        with connection_factory() as connection:
            require_owner(connection)

    with connection_factory() as connection:
        require_owner(connection)
        asset = registry.get_asset(connection, asset_id)
        if asset is None:
            raise RegistryError(f"Unknown asset identity {asset_id}")
        locations = registry.list_locations(connection, asset_id)
        root = registry.get_storage_root(connection, evidence_storage_id)
        if root is None:
            raise RegistryError(f"Unknown evidence storage root {evidence_storage_id}")
    if asset.state != "finalized":
        raise RegistryError("Bronze processing requires a finalized asset")
    if (
        root.role != "derived_outputs"
        or root.configuration.get("access", {}).get("write") != "allowed"
    ):
        raise RegistryError("Selected evidence root is not authorized for derived output")
    if root.configuration.get("access", {}).get("read") != "allowed":
        raise RegistryError("Selected evidence root must permit verification reads")
    selected: tuple[Path | None, Any, StorageRootRecord, Any] | None = None
    failures: list[str] = []
    for location in locations:
        source_root: StorageRootRecord | None = None
        try:
            with connection_factory() as connection:
                source_root = registry.get_storage_root(connection, location.storage_id)
            if (
                source_root is None
                or source_root.configuration.get("access", {}).get("read") != "allowed"
            ):
                failures.append("source location is not readable")
                continue
            resolved = open_registered_asset(
                registry,
                connection_factory,
                asset_id=asset_id,
                location_id=location.id,
            )
            if resolved.root.id != source_root.id:
                continue
            path = (
                resolve_local_path(source_root, location.relative_path)
                if resolved.backend is None
                else None
            )
            if path is not None:
                inspection = inspect_file(path)
            elif resolved.backend is not None:
                inspection = resolved.backend.inspect(location.relative_path)
            else:
                raise StorageAccessError("Registered source has no readable access mechanism")
            expected_hash = asset.integrity.get("observed_sha256")
            if (
                location.availability != "available"
                or location.integrity_status != "verified"
                or inspection.observed_sha256 != expected_hash
                or inspection.observed_byte_size != asset.byte_size
            ):
                registry.mark_location_integrity(
                    connection_factory,
                    location_id=location.id,
                    asset_id=asset.id,
                    storage_id=location.storage_id,
                    relative_path=location.relative_path,
                    verification={
                        "observed_sha256": inspection.observed_sha256,
                        "observed_byte_size": inspection.observed_byte_size,
                        "verified_at": inspection.inspected_at.isoformat(),
                        "evidence_ref": f"asset-location://{location.id}/bronze-integrity",
                    },
                    integrity_status="corrupted",
                )
                failures.append("source integrity check failed")
                continue
            selected = (path, inspection, source_root, resolved)
            break
        except (OSError, StorageAccessError) as error:
            if "content does not match its integrity evidence" in str(error):
                if source_root is None:
                    failures.append(type(error).__name__)
                    continue
                if source_root.storage_type == "object_storage":
                    observed = S3StorageBackend(source_root).inspect(location.relative_path)
                else:
                    observed = inspect_file(resolve_local_path(source_root, location.relative_path))
                registry.mark_location_integrity(
                    connection_factory,
                    location_id=location.id,
                    asset_id=asset.id,
                    storage_id=location.storage_id,
                    relative_path=location.relative_path,
                    verification={
                        "verified_at": observed.inspected_at.isoformat(),
                        "evidence_ref": f"asset-location://{location.id}/bronze-integrity-failure",
                        "observed_sha256": observed.observed_sha256,
                        "observed_byte_size": observed.observed_byte_size,
                    },
                    integrity_status="corrupted",
                )
            failures.append(type(error).__name__)
    if selected is None:
        raise StorageAccessError(
            "No accessible, intact registered source location: " + ", ".join(failures)
        )

    source, before, _, resolved = selected
    rules = [QualityRule(**rule) for rule in configuration["rules"]]
    limits = dict(configuration.get("limits", {}))
    discovery_options = dict(configuration.get("discovery", {}))
    discovery_options.setdefault("sample_size", limits.pop("sample_size", 1000))
    context = AssessmentContext(
        "asset",
        str(asset.id),
        "1",
        configuration.get("policy_ref", "dataris:bronze"),
        configuration.get("policy_version", "1"),
    )
    execution_id = uuid4()
    started = datetime.now(UTC)
    config_identity = hashlib.sha256(
        json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    fingerprint = hashlib.sha256(
        ("dataris-bronze-operational-v1\0" + before.observed_sha256 + config_identity).encode()
    ).hexdigest()
    with connection_factory() as connection:
        if checkpoint_execution_id is not None:
            reusable = registry.get_processing_execution(connection, checkpoint_execution_id)
            if (
                reusable is None
                or reusable["asset_id"] != asset.id
                or reusable["fingerprint"] != fingerprint
                or reusable["configuration_identity"] != config_identity
                or reusable["status"] != "succeeded"
            ):
                reusable = None
        else:
            reusable = registry.find_reusable_processing_execution(
                connection,
                asset_id=asset.id,
                fingerprint=fingerprint,
                configuration_identity=config_identity,
            )
        require_owner(connection)
    if reusable is not None and (
        checkpoint_execution_id is not None
        or reusable["result"].get("processing", {}).get("fingerprint", {}).get("reuse_eligibility")
        == "eligible_for_evaluation"
    ):
        for reference in reusable["evidence_refs"]:
            with connection_factory() as connection:
                evidence_root = registry.get_storage_root(connection, UUID(reference["storage_id"]))
            if evidence_root is None:
                break
            try:
                resolved_evidence = open_registered_asset(
                    registry,
                    connection_factory,
                    asset_id=UUID(reference["asset_id"]),
                    location_id=UUID(reference["location_id"]),
                )
                observed = (
                    resolved_evidence.backend.inspect(reference["relative_path"])
                    if resolved_evidence.backend is not None
                    else inspect_file(resolve_local_path(evidence_root, reference["relative_path"]))
                )
                if observed.observed_sha256 != reference["sha256"]:
                    break
            except (OSError, StorageAccessError):
                break
        else:
            if reusable["evidence_refs"]:
                return {
                    "execution_id": reusable["id"],
                    "asset_id": asset.id,
                    "status": reusable["status"],
                    "reused": True,
                    "integrity": {"outcome": "pass", "sha256": before.observed_sha256},
                    "evidence_artifacts": reusable["evidence_refs"],
                    "result": reusable["result"],
                }
    execution_arguments = {
        "execution_id": execution_id,
        "asset_id": asset.id,
        "configuration_identity": config_identity,
        "fingerprint": fingerprint,
        "started_at": started,
    }
    if operation_id is None:
        registry.start_processing_execution(connection_factory, **execution_arguments)
    else:
        if operation_attempt is None:
            raise RegistryError(
                "Application ownership requires both operation and attempt identities"
            )
        registry.start_owned_processing_execution(
            connection_factory,
            **execution_arguments,
            operation_id=operation_id,
            attempt=operation_attempt,
        )
    materialized = None
    materialized_owner = None
    try:
        if source is None:
            import tempfile

            configured_temp, limit = materialization_settings()
            materialized = tempfile.TemporaryDirectory(
                prefix=f"dataris-bronze-{execution_id.hex}-", dir=configured_temp
            )
            materialized_owner = Path(materialized.name)
            with resolved.materialize(
                temporary_root=materialized_owner,
                max_bytes=limit,
                max_disk_bytes=limit,
            ) as source:
                processed = process_bronze(
                    source,
                    rules,
                    context,
                    discovery_options=discovery_options,
                    execution_id=str(execution_id),
                    cancellation_check=check_cancellation,
                    **limits,
                )
        else:
            processed = process_bronze(
                source,
                rules,
                context,
                discovery_options=discovery_options,
                execution_id=str(execution_id),
                cancellation_check=check_cancellation,
                **limits,
            )
        after = (
            resolved.backend.inspect(resolved.location.relative_path)
            if resolved.backend
            else inspect_file(source)
        )
        if after.observed_sha256 != before.observed_sha256:
            raise StorageAccessError("Source changed during Bronze processing")
    except Exception as error:
        if not (
            operation_id is not None
            and isinstance(error, RegistryError)
            and "no longer owns Bronze execution" in str(error)
        ) and not isinstance(error, BronzeCancellationRequestedError):
            registry.finish_processing_execution(
                connection_factory,
                execution_id,
                status="failed",
                stage_outcomes={"processing": {"outcome": "failed"}},
                evidence_refs=[],
                result={"error_category": type(error).__name__},
                completed_at=datetime.now(UTC),
                allow_cancelled_attempt=isinstance(error, BronzeCancellationRequestedError),
            )
        raise
    finally:
        if materialized is not None:
            materialized.cleanup()

    # Remote artifacts use the shared staged finalizer; local artifacts retain
    # their established same-filesystem atomic publication path.
    relative_path = f"bronze/{execution_id}.json"
    root_config = root.configuration["root"]
    configured = (
        root_config.get("fallback_uri")
        if root_config.get("environment_variable")
        else root_config.get("uri")
    )
    configured = (
        os.environ.get(root_config["environment_variable"], configured)
        if root_config.get("environment_variable")
        else configured
    )
    staging = None
    temporary: Path | None = None
    destination: Path | None = None
    artifact_bytes = json.dumps(
        processed, sort_keys=True, separators=(",", ":"), default=str
    ).encode()
    try:
        if before_output_persistence is not None:
            before_output_persistence()
        check_cancellation()
        gate = os.environ.get("DATARIS_TEST_BRONZE_GATE")
        operation_file = os.environ.get("DATARIS_TEST_BRONZE_GATE_OPERATION_FILE")
        gated_operation = (
            Path(operation_file).read_text(encoding="utf-8").strip()
            if operation_file and Path(operation_file).is_file()
            else None
        )
        if gate and operation_id is not None and gated_operation == str(operation_id):
            gate_path = Path(gate)
            gate_path.write_text(
                json.dumps(
                    {
                        "operation_id": str(operation_id),
                        "attempt": operation_attempt,
                        "execution_id": str(execution_id),
                        "pid": os.getpid(),
                        "parent_pid": os.getppid(),
                    }
                ),
                encoding="utf-8",
            )
            deadline = __import__("time").monotonic() + 180
            mode_file = os.environ.get("DATARIS_TEST_BRONZE_GATE_MODE_FILE")
            gate_mode = (
                Path(mode_file).read_text(encoding="utf-8").strip()
                if mode_file and Path(mode_file).is_file()
                else os.environ.get("DATARIS_TEST_BRONZE_GATE_MODE", "hold")
            )
            if gate_mode == "cancel":
                check_cancellation()
                gate_path.with_suffix(".started").write_text("processing", encoding="utf-8")
            if gate_mode == "force":
                child = __import__("subprocess").Popen(
                    [
                        __import__("sys").executable,
                        "-c",
                        (
                            "import signal,time; "
                            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                            "time.sleep(240)"
                        ),
                    ],
                    start_new_session=False,
                )
                gate_path.with_suffix(".child").write_text(str(child.pid), encoding="ascii")
                gate_path.with_suffix(".started").write_text("processing", encoding="utf-8")
            while not gate_path.with_suffix(".release").exists():
                if gate_mode == "cancel":
                    check_cancellation()
                if __import__("time").monotonic() >= deadline:
                    raise TimeoutError("Verifier Bronze execution gate timed out")
                __import__("time").sleep(0.1)
        if not isinstance(configured, str) or not configured:
            raise StorageAccessError("Evidence storage root is not configured")
        if root.storage_type == "object_storage":
            staging = create_staging_file(root, operation_id=execution_id)
            with staging.path.open("wb") as stream:
                stream.write(artifact_bytes)
                stream.flush()
                os.fsync(stream.fileno())
        else:
            destination = resolve_local_path(root, relative_path, allow_missing=True)
    except Exception as error:
        if staging is not None and staging.path.exists():
            discard_staged_file(root, staging)
        ownership_rejected = (
            operation_id is not None
            and isinstance(error, RegistryError)
            and "no longer owns Bronze execution" in str(error)
        )
        if not ownership_rejected and not isinstance(error, BronzeCancellationRequestedError):
            registry.finish_processing_execution(
                connection_factory,
                execution_id,
                status="failed",
                stage_outcomes={"evidence_persistence": {"outcome": "failed"}},
                evidence_refs=[],
                result={"error_category": type(error).__name__},
                completed_at=datetime.now(UTC),
            )
        raise
    if staging is not None:
        artifact_id, location_id = uuid4(), uuid4()
        completed_at = datetime.fromisoformat(processed["processing"]["completed_at"])
        # A remote object is immutable and attempt-owned until the fenced
        # transaction below accepts it. The key is deliberately not shared by
        # retries, so a stale writer can never replace accepted output.
        attempt_key = (
            f"bronze/{operation_id or execution_id}/attempt-{operation_attempt or 1}/"
            f"{execution_id}.json"
        )
        try:
            backend = S3StorageBackend(root)
            with staging.path.open("rb") as source_stream:
                result = backend.write_staged(
                    attempt_key,
                    source_stream,
                    max_bytes=len(artifact_bytes),
                    expected_sha256=hashlib.sha256(artifact_bytes).hexdigest(),
                )
            if result.observed_byte_size != len(artifact_bytes):
                raise StorageAccessError("Remote evidence size differs from prepared output")
            expected_hash = hashlib.sha256(artifact_bytes).hexdigest()
            if result.observed_sha256 != expected_hash:
                raise StorageAccessError("Remote evidence SHA-256 differs from prepared output")
            discard_staged_file(root, staging)
            evidence_ref = {
                "asset_id": str(artifact_id),
                "location_id": str(location_id),
                "storage_id": str(root.id),
                "relative_path": attempt_key,
                "sha256": result.observed_sha256,
                "integrity_status": "verified",
            }
            status = "failed" if processed["processing"]["outcome"] == "failed" else "succeeded"
            with connection_factory() as connection, connection.begin():
                require_owner(connection)
                verification = {
                    "observed_sha256": result.observed_sha256,
                    "observed_byte_size": result.observed_byte_size,
                    "verified_at": result.inspected_at.isoformat(),
                    "evidence_ref": f"processing:{execution_id}",
                }
                registry.register_asset(
                    connection,
                    {
                        "contract_version": "1.0",
                        "asset_id": str(artifact_id),
                        "dataset_ref": str(asset.dataset_id) if asset.dataset_id else None,
                        "role": "supporting_evidence",
                        "original_filename": f"{execution_id}.json",
                        "media_type": "application/json",
                        "byte_size": result.observed_byte_size,
                        "integrity": {
                            "status": "verified",
                            "verification_scope": "full_content",
                            "observed_sha256": result.observed_sha256,
                            "observed_byte_size": result.observed_byte_size,
                            "verified_at": result.inspected_at.isoformat(),
                            "verification_evidence_ref": f"processing:{execution_id}",
                        },
                        "provenance_refs": [f"asset:{asset.id}", f"processing:{execution_id}"],
                        "relationships": [],
                        "state": "finalized",
                    },
                )
                registry.register_location(
                    connection,
                    {
                        "contract_version": "1.0",
                        "location_id": str(location_id),
                        "asset_ref": str(artifact_id),
                        "storage_ref": str(root.id),
                        "relative_path": attempt_key,
                        "availability": "available",
                        "integrity_status": "verified",
                        "verification": verification,
                    },
                )
                registry.finish_processing_execution_in_transaction(
                    connection,
                    execution_id,
                    status=status,
                    stage_outcomes=processed["stages"],
                    evidence_refs=[evidence_ref],
                    result=processed,
                    completed_at=completed_at,
                )
            return {
                "execution_id": execution_id,
                "asset_id": asset.id,
                "status": status,
                "integrity": processed["integrity"],
                "measurement_scope": [item["scope"] for item in processed["quality_assessments"]],
                "evidence_artifacts": [evidence_ref],
                "result": processed,
            }
        except Exception as error:
            if staging.path.exists():
                discard_staged_file(root, staging)
            ownership_rejected = (
                operation_id is not None
                and isinstance(error, RegistryError)
                and "no longer owns Bronze execution" in str(error)
            )
            if not ownership_rejected:
                registry.finish_processing_execution(
                    connection_factory,
                    execution_id,
                    status="failed",
                    stage_outcomes={"evidence_persistence": {"outcome": "failed"}},
                    evidence_refs=[],
                    result={"error_category": type(error).__name__},
                    completed_at=datetime.now(UTC),
                )
            raise
    if destination is None:
        raise StorageAccessError("Evidence artifact path was not resolved")
    artifact_hash = hashlib.sha256(artifact_bytes).hexdigest()
    artifact_asset_id, location_id = uuid4(), uuid4()
    evidence_ref = {
        "asset_id": str(artifact_asset_id),
        "location_id": str(location_id),
        "storage_id": str(root.id),
        "relative_path": relative_path,
        "sha256": artifact_hash,
        "integrity_status": "verified",
    }
    status = "failed" if processed["processing"]["outcome"] == "failed" else "succeeded"
    completed = datetime.fromisoformat(processed["processing"]["completed_at"])
    published = False
    prepared = None
    try:
        # Prepare durable bytes in an execution-owned location before taking the
        # application-operation row lock. The staging identity is also the
        # processing execution identity, so abandoned preparations are auditable.
        prepared = create_staging_file(root, operation_id=execution_id)
        with prepared.path.open("wb") as stream:
            stream.write(artifact_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        prepared_inspection = inspect_file(prepared.path)
        if (
            prepared_inspection.observed_sha256 != artifact_hash
            or prepared_inspection.observed_byte_size != len(artifact_bytes)
        ):
            raise StorageAccessError("Prepared evidence failed integrity verification")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination = resolve_local_path(root, relative_path, allow_missing=True)
        with connection_factory() as connection, connection.begin():
            require_owner(connection)
            # Hard-link publication is exclusive and same-filesystem. It never
            # overwrites an accepted output. The link and authoritative registry
            # commit share the short owner-fenced transaction boundary.
            try:
                os.link(prepared.path, destination)
            except FileExistsError as error:
                existing = inspect_file(destination)
                if existing.observed_sha256 != artifact_hash:
                    raise StorageAccessError(
                        "Evidence destination already contains different content"
                    ) from error
                raise StorageAccessError(
                    "Evidence destination already exists without an accepted registry result"
                ) from error
            published = True
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(artifact_asset_id),
                    "dataset_ref": str(asset.dataset_id) if asset.dataset_id else None,
                    "role": "supporting_evidence",
                    "original_filename": destination.name,
                    "media_type": "application/json",
                    "byte_size": len(artifact_bytes),
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": artifact_hash,
                        "observed_byte_size": len(artifact_bytes),
                        "verified_at": completed.isoformat(),
                        "verification_evidence_ref": f"processing:{execution_id}",
                    },
                    "provenance_refs": [f"asset:{asset.id}", f"processing:{execution_id}"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(artifact_asset_id),
                    "storage_ref": str(root.id),
                    "relative_path": relative_path,
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "observed_sha256": artifact_hash,
                        "observed_byte_size": len(artifact_bytes),
                        "verified_at": completed.isoformat(),
                        "evidence_ref": f"processing:{execution_id}",
                    },
                },
            )
            registry.finish_processing_execution_in_transaction(
                connection,
                execution_id,
                status=status,
                stage_outcomes=processed["stages"],
                evidence_refs=[evidence_ref],
                result=processed,
                completed_at=completed,
            )
    except Exception as error:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        ownership_rejected = (
            operation_id is not None
            and isinstance(error, RegistryError)
            and "no longer owns Bronze execution" in str(error)
        )
        if (
            not ownership_rejected
            and not published
            and not isinstance(error, BronzeCancellationRequestedError)
        ):
            registry.finish_processing_execution(
                connection_factory,
                execution_id,
                status="failed",
                stage_outcomes={"persistence": {"outcome": "failed"}},
                evidence_refs=[],
                result={"error_category": "PersistenceFailure"},
                completed_at=datetime.now(UTC),
            )
        # If publication happened, preserve both names after any DB error:
        # commit outcome may be ambiguous and reconciliation must compare them.
        if prepared is not None and prepared.path.exists() and not published:
            discard_staged_file(root, prepared)
        raise
    if prepared is not None and prepared.path.exists():
        discard_staged_file(root, prepared)
    return {
        "execution_id": execution_id,
        "asset_id": asset.id,
        "status": status,
        "integrity": processed["integrity"],
        "measurement_scope": [item["scope"] for item in processed["quality_assessments"]],
        "evidence_artifacts": [evidence_ref],
        "result": processed,
    }


def retrieve_processing_execution(
    registry: AssetRegistry, connection_factory: Callable[[], Connection], identity: UUID
) -> Mapping[str, Any]:
    with connection_factory() as connection:
        result = registry.get_processing_execution(connection, identity)
    if result is None:
        raise RegistryError(f"Unknown processing execution {identity}")
    return result
