"""Registration and retrieval for immutable logical Gold data product versions."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from dataris.registry import data_product_versions, layer_acceptance_decisions, projects

if TYPE_CHECKING:
    from dataris.asset_registry import AssetRegistry


def register_product_version(
    registry: AssetRegistry,
    connection_factory: Any,
    *,
    product: dict[str, Any],
    asset_id: UUID,
    acceptance_id: UUID,
) -> dict[str, Any]:
    """Register or resolve one immutable product version bound to accepted Gold."""
    required = {
        "product_ref",
        "project_ref",
        "purpose",
        "intended_use",
        "output_schema",
        "grain",
        "input_dependencies",
        "integration_policy",
        "quality_policy",
        "access_limitations",
    }
    if required - set(product) or any(not product[key] for key in required):
        raise ValueError("Product descriptor is incomplete")
    product_id = UUID(product["product_ref"])
    project_id = UUID(product["project_ref"])
    descriptor_keys = required | {"contract_version", "kind", "delivery_policy", "provenance"}
    with connection_factory() as connection:
        asset = registry.get_asset(connection, asset_id)
        decision = connection.execute(
            select(layer_acceptance_decisions.c.decision).where(
                layer_acceptance_decisions.c.id == acceptance_id
            )
        ).scalar_one_or_none()
        project_exists = connection.execute(
            select(projects.c.id).where(projects.c.id == project_id)
        ).scalar_one_or_none()
        if (
            asset is None
            or asset.state != "finalized"
            or asset.role != "derived"
            or not project_exists
            or decision is None
            or decision.get("layer") != "Gold"
            or decision.get("decision") != "accepted"
            or decision.get("subject", {}).get("id") != str(asset_id)
            or decision.get("subject", {}).get("version")
            != f"sha256:{asset.integrity.get('observed_sha256')}"
            or decision.get("project_ref") != str(project_id)
        ):
            raise ValueError("Product version requires an accepted Gold asset in its project")
        for dependency in decision.get("evidence", {}).get("input_dependencies", []):
            current = (
                connection.execute(
                    select(layer_acceptance_decisions.c.decision)
                    .where(layer_acceptance_decisions.c.asset_id == UUID(dependency["asset_id"]))
                    .order_by(layer_acceptance_decisions.c.created_at.desc())
                )
                .scalars()
                .first()
            )
            if (
                current is None
                or current.get("decision") != "accepted"
                or current.get("acceptance_id") != dependency.get("acceptance_id")
                or current.get("fingerprint") != dependency.get("acceptance_fingerprint")
            ):
                raise ValueError("Product version dependencies are stale")
        digest = asset.integrity.get("observed_sha256")
        if not isinstance(digest, str) or len(digest) != 64:
            raise ValueError("Gold asset checksum is unavailable")
        existing = connection.execute(
            select(data_product_versions.c.document).where(
                data_product_versions.c.product_ref == product_id,
                data_product_versions.c.asset_id == asset_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            prior_descriptor = {key: existing[key] for key in descriptor_keys if key in existing}
            current_descriptor = {key: product[key] for key in descriptor_keys if key in product}
            if existing.get("asset_sha256") != digest or prior_descriptor != current_descriptor:
                raise ValueError(
                    "Gold asset is already registered with a different product descriptor"
                )
            return {"disposition": "reused", **existing}
        document = {
            **product,
            "contract_version": "1.0",
            "asset_id": str(asset_id),
            "asset_sha256": digest,
            "acceptance_id": str(acceptance_id),
            "lineage": decision.get("evidence", {}),
        }
        release_fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "asset_sha256": digest,
                    "acceptance_fingerprint": decision["fingerprint"],
                    "product": product,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        version = f"sha256:{release_fingerprint}"
        document["version"] = version
    identity = uuid5(NAMESPACE_URL, f"dataris:data-product-version:{product_id}:{version}")
    with connection_factory() as connection, connection.begin():
        inserted = connection.execute(
            insert(data_product_versions)
            .values(
                id=identity,
                product_ref=product_id,
                project_id=project_id,
                version=version,
                asset_id=asset_id,
                acceptance_id=acceptance_id,
                document=document,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    data_product_versions.c.product_ref,
                    data_product_versions.c.version,
                ]
            )
        )
        row = connection.execute(
            select(data_product_versions.c.document).where(
                data_product_versions.c.product_ref == product_id,
                data_product_versions.c.version == version,
            )
        ).scalar_one()
    if row.get("asset_sha256") != digest or row.get("acceptance_id") != str(acceptance_id):
        raise ValueError("Existing product version conflicts with current evidence")
    return {"disposition": "registered" if inserted.rowcount == 1 else "reused", **row}


def get_product_version(
    connection: Any, product_ref: UUID, version: str | None = None
) -> list[dict[str, Any]]:
    query = select(data_product_versions.c.document).where(
        data_product_versions.c.product_ref == product_ref
    )
    if version is not None:
        query = query.where(data_product_versions.c.version == version)
    return list(connection.execute(query.order_by(data_product_versions.c.created_at)).scalars())
