"""Fenced workers for managed product packaging and publication."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update

from dataris.asset_registry import AssetRegistry
from dataris.packaging import build_package, validate_package
from dataris.publication import publish_package
from dataris.registry import (
    application_operations,
    assets,
    data_product_versions,
    delivery_attempts,
    delivery_destinations,
    delivery_publications,
    layer_acceptance_decisions,
    packages,
    project_datasets,
    project_storage_policies,
    project_storage_reservations,
)


def _claim(factory: Any, operation_id: UUID, attempt: int, kind: str) -> dict:
    with factory() as connection, connection.begin():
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
            or op["kind"] != kind
            or op["status"] != "queued"
            or op["attempt"] != 0
            or attempt != 1
            or op["cancellation_requested_at"] is not None
            or op["airflow_run_id"] != f"dataris_{operation_id.hex}_attempt_{attempt}"
        ):
            raise RuntimeError("Product operation identity or ownership is invalid")
        if kind == "package":
            version = (
                connection.execute(
                    select(data_product_versions).where(
                        data_product_versions.c.id == op["product_version_id"],
                        data_product_versions.c.project_id == op["project_id"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if version is None or op["request_configuration"]["asset_id"] != str(
                version["asset_id"]
            ):
                raise RuntimeError("Product version binding changed")
            config = op["request_configuration"]
            if (
                version["version"] != config["version"]
                or version["product_ref"] != UUID(config["product_ref"])
                or version["acceptance_id"] != UUID(config["acceptance_id"])
            ):
                raise RuntimeError("Product version identity changed")
            acceptance = connection.execute(
                select(layer_acceptance_decisions.c.id).where(
                    layer_acceptance_decisions.c.id == version["acceptance_id"],
                    layer_acceptance_decisions.c.asset_id == version["asset_id"],
                )
            ).scalar_one_or_none()
            if acceptance is None:
                raise RuntimeError("Product acceptance binding changed")
            authorized = connection.execute(
                select(project_storage_policies.c.storage_id).where(
                    project_storage_policies.c.project_id == op["project_id"],
                    project_storage_policies.c.purpose == "packages",
                    project_storage_policies.c.storage_id == op["output_storage_id"],
                )
            ).scalar_one_or_none()
            if authorized is None:
                raise RuntimeError("Package storage policy changed")
        else:
            destination = (
                connection.execute(
                    select(delivery_destinations).where(
                        delivery_destinations.c.id == op["delivery_destination_id"],
                        delivery_destinations.c.project_id == op["project_id"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if destination is None or destination["destination_type"] != "local_archive":
                raise RuntimeError("Publication destination is unavailable or gated")
            config = op["request_configuration"]
            package = (
                connection.execute(
                    select(packages).where(
                        packages.c.id == UUID(config["package_id"]),
                        packages.c.project_id == op["project_id"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if package is None:
                raise RuntimeError("Publication package binding changed")
            submitted_subject = config["subject"]
            package_subject = package["subject"]
            if package_subject.get("id") != submitted_subject.get("id") or package_subject.get(
                "version"
            ) != submitted_subject.get("version"):
                raise RuntimeError("Publication package binding changed")
            subject = config["subject"]
            version = (
                connection.execute(
                    select(data_product_versions).where(
                        data_product_versions.c.project_id == op["project_id"],
                        data_product_versions.c.product_ref == UUID(subject["id"]),
                        data_product_versions.c.version == subject["version"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if version is None:
                raise RuntimeError("Publication product version is unavailable")
            asset = (
                connection.execute(
                    select(assets.c.dataset_id, assets.c.integrity)
                    .join(project_datasets, project_datasets.c.dataset_id == assets.c.dataset_id)
                    .where(
                        assets.c.id == version["asset_id"],
                        project_datasets.c.project_id == op["project_id"],
                        project_datasets.c.enabled.is_(True),
                    )
                )
                .mappings()
                .one_or_none()
            )
            policy = destination["redistribution_policy"]
            scope = policy.get("scope", {})
            if (
                asset is None
                or policy.get("redistribution_decision") != "permitted"
                or policy.get("project_ref") != str(op["project_id"])
                or policy.get("destination_ref") != str(op["delivery_destination_id"])
                or str(asset["dataset_id"]) not in scope.get("datasets", [])
                or "Gold" not in scope.get("layers", [])
                or (scope.get("versions") and subject["version"] not in scope["versions"])
                or str(version["acceptance_id"]) != subject["acceptance_ref"]
            ):
                raise RuntimeError("Publication authorization binding changed")
            acceptance = connection.execute(
                select(layer_acceptance_decisions.c.decision).where(
                    layer_acceptance_decisions.c.id == version["acceptance_id"],
                    layer_acceptance_decisions.c.asset_id == version["asset_id"],
                )
            ).scalar_one_or_none()
            if (
                acceptance is None
                or acceptance.get("decision") != "accepted"
                or acceptance.get("subject", {}).get("version")
                != f"sha256:{asset['integrity'].get('observed_sha256')}"
            ):
                raise RuntimeError("Publication acceptance evidence changed")
            op = {**op, "destination": dict(destination)}
        changed = connection.execute(
            update(application_operations)
            .where(
                application_operations.c.id == operation_id,
                application_operations.c.status == "queued",
                application_operations.c.attempt == 0,
                application_operations.c.cancellation_requested_at.is_(None),
            )
            .values(status="running", attempt=attempt, updated_at=func.now())
        )
        if changed.rowcount != 1:
            raise RuntimeError("Product operation claim lost ownership")
        return dict(op)


def execute_managed_package(factory: Any, *, operation_id: UUID, attempt: int) -> dict[str, Any]:
    op = _claim(factory, operation_id, attempt, "package")
    try:
        config = op["request_configuration"]
        result = build_package(
            AssetRegistry(),
            factory,
            asset_ids=[UUID(config["asset_id"])],
            destination_root=Path(config["location"]),
            package_metadata={
                "name": config["document"].get("purpose", "data-product"),
                "title": config["document"].get("purpose", "Data product"),
            },
        )
        manifest_hash = hashlib.sha256(
            (result.path / "manifest-sha256.txt").read_bytes()
        ).hexdigest()
        validation = validate_package(result.path, expected_fingerprint=result.fingerprint)
        package_id = uuid.uuid5(
            uuid.NAMESPACE_URL, f"dataris:package:{op['project_id']}:{result.fingerprint}"
        )
        with factory() as connection, connection.begin():
            owner = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if (
                owner["status"] != "running"
                or owner["attempt"] != attempt
                or owner["cancellation_requested_at"]
            ):
                raise RuntimeError("Package attempt lost ownership before settlement")
            prior = (
                connection.execute(
                    select(packages).where(packages.c.fingerprint == result.fingerprint)
                )
                .mappings()
                .one_or_none()
            )
            if prior is not None:
                if (
                    prior["project_id"] != op["project_id"]
                    or prior["manifest_sha256"] != manifest_hash
                    or prior["location"] != str(result.path)
                ):
                    raise RuntimeError("Package identity conflicts with existing registration")
                package_id = prior["id"]
            else:
                connection.execute(
                    packages.insert().values(
                        id=package_id,
                        fingerprint=result.fingerprint,
                        project_id=op["project_id"],
                        subject={
                            "kind": "data_product",
                            "id": config["product_ref"],
                            "version": config["version"],
                            "acceptance_ref": config["acceptance_id"],
                        },
                        asset_ids=[config["asset_id"]],
                        location=str(result.path),
                        manifest_sha256=manifest_hash,
                        validation=validation,
                    )
                )
            reservation = (
                connection.execute(
                    select(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.purpose == "packages",
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if reservation is not None and reservation["state"] == "active":
                total_bytes = sum(
                    path.stat().st_size for path in result.path.rglob("*") if path.is_file()
                )
                if total_bytes > reservation["reserved_bytes"]:
                    raise RuntimeError("Package exceeds its reserved byte budget")
                connection.execute(
                    update(project_storage_reservations)
                    .where(project_storage_reservations.c.id == reservation["id"])
                    .values(state="released", actual_bytes=None, updated_at=func.now())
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
                    request_configuration={
                        **config,
                        "result": {
                            "package_id": str(package_id),
                            "fingerprint": result.fingerprint,
                            "manifest_sha256": manifest_hash,
                            "integrity_verified": True,
                        },
                    },
                    updated_at=func.now(),
                )
            )
        return {
            "package_id": str(package_id),
            "fingerprint": result.fingerprint,
            "integrity_verified": True,
        }
    except Exception:
        _fail(factory, operation_id, attempt, "package_worker_failed")
        raise


def execute_managed_publication(
    factory: Any, *, operation_id: UUID, attempt: int
) -> dict[str, Any]:
    op = _claim(factory, operation_id, attempt, "publication")
    try:
        config = op["request_configuration"]
        with factory() as connection:
            package = (
                connection.execute(
                    select(packages).where(
                        packages.c.id == UUID(config["package_id"]),
                        packages.c.project_id == op["project_id"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if package is None:
                raise RuntimeError("Publication package is unavailable in project scope")
            destination = op["destination"]
        checked = validate_package(
            Path(package["location"]), expected_fingerprint=package["fingerprint"]
        )
        if (
            hashlib.sha256(
                (Path(package["location"]) / "manifest-sha256.txt").read_bytes()
            ).hexdigest()
            != package["manifest_sha256"]
        ):
            raise RuntimeError("Package manifest integrity changed")
        publication_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"{op['project_id']}:{op['delivery_destination_id']}:{config['subject']['id']}:{config['subject']['version']}:{checked['fingerprint']}",
        )
        attempt_id = uuid.uuid5(uuid.NAMESPACE_URL, f"{operation_id}:{attempt}")
        result = publish_package(
            Path(package["location"]),
            destination["uri"],
            project_ref=op["project_id"],
            destination_ref=op["delivery_destination_id"],
            subject=config["subject"],
            authorization=config["authorization"],
            publication_id=publication_id,
            attempt_id=attempt_id,
        )
        with factory() as connection, connection.begin():
            owner = (
                connection.execute(
                    select(application_operations)
                    .where(application_operations.c.id == operation_id)
                    .with_for_update()
                )
                .mappings()
                .one()
            )
            if (
                owner["status"] != "running"
                or owner["attempt"] != attempt
                or owner["cancellation_requested_at"]
            ):
                raise RuntimeError("Publication attempt lost ownership before settlement")
            exists = connection.execute(
                select(delivery_publications.c.id).where(
                    delivery_publications.c.id == publication_id
                )
            ).scalar_one_or_none()
            if exists is None:
                connection.execute(
                    delivery_publications.insert().values(
                        id=publication_id,
                        package_id=package["id"],
                        project_id=op["project_id"],
                        destination_id=op["delivery_destination_id"],
                        destination_configuration=destination["configuration"],
                        subject=config["subject"],
                        destination=result.destination,
                        status="complete",
                        evidence=result.evidence,
                    )
                )
            attempt_exists = connection.execute(
                select(delivery_attempts.c.id).where(delivery_attempts.c.id == attempt_id)
            ).scalar_one_or_none()
            if attempt_exists is None:
                connection.execute(
                    delivery_attempts.insert().values(
                        id=attempt_id,
                        publication_id=publication_id,
                        outcome=result.outcome,
                        evidence=result.evidence,
                        completed_at=datetime.now(UTC),
                    )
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
                    request_configuration={
                        **config,
                        "result": {
                            "publication_id": str(publication_id),
                            "attempt_id": str(attempt_id),
                            "outcome": result.outcome,
                            "integrity_verified": result.integrity_verified,
                        },
                    },
                    updated_at=func.now(),
                )
            )
        return {
            "publication_id": str(publication_id),
            "integrity_verified": result.integrity_verified,
        }
    except Exception:
        _fail(factory, operation_id, attempt, "publication_worker_failed")
        raise


def _fail(factory: Any, operation_id: UUID, attempt: int, category: str) -> None:
    with factory() as connection, connection.begin():
        connection.execute(
            update(application_operations)
            .where(
                application_operations.c.id == operation_id,
                application_operations.c.status == "running",
                application_operations.c.attempt == attempt,
            )
            .values(status="failed", failure={"category": category}, updated_at=func.now())
        )
        connection.execute(
            update(project_storage_reservations)
            .where(
                project_storage_reservations.c.operation_id == str(operation_id),
                project_storage_reservations.c.state == "active",
            )
            .values(state="released", actual_bytes=None, updated_at=func.now())
        )
