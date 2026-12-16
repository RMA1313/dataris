"""Deterministic, evidence bound layer acceptance decisions."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from dataris.registry import layer_acceptance_decisions
from dataris.storage_backends import open_registered_asset

if TYPE_CHECKING:
    from dataris.asset_registry import AssetRegistry


def evaluate_silver_acceptance(
    registry: AssetRegistry,
    connection_factory: Any,
    *,
    asset_id: UUID,
    execution_id: UUID,
    quality_evidence_id: UUID | None,
    policy: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate mandatory layer evidence and append/retrieve a fingerprinted decision."""
    layer = policy.get("layer")
    if (
        layer not in {"Silver", "Gold"}
        or not policy.get("policy_ref")
        or not policy.get("policy_version")
    ):
        raise ValueError("Acceptance requires a versioned Silver or Gold policy")
    required = policy.get("required_quality_rules")
    if (
        not isinstance(required, list)
        or not required
        or any(not isinstance(x, str) or not x.strip() for x in required)
        or len(set(required)) != len(required)
    ):
        raise ValueError("Acceptance policy must name distinct required quality rules")
    scope = policy.get("scope", "intrinsic")
    project_ref = policy.get("project_ref")
    if scope not in {"intrinsic", "project_fitness"}:
        raise ValueError("Acceptance policy scope is invalid")
    authorization_ref = policy.get("authorization_ref")
    if scope == "project_fitness":
        try:
            project_ref = str(UUID(str(project_ref)))
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError("Project fitness acceptance requires a project identity") from error
        if authorization_ref is not None and (
            not isinstance(authorization_ref, str) or not authorization_ref.strip()
        ):
            raise ValueError("Project fitness authorization reference is invalid")
    elif project_ref is not None:
        raise ValueError("Intrinsic acceptance cannot name a project")
    with connection_factory() as connection:
        asset = registry.get_asset(connection, asset_id)
        execution = registry.get_processing_execution(connection, execution_id)
        quality_asset = (
            registry.get_asset(connection, quality_evidence_id) if quality_evidence_id else None
        )
        quality_locations = (
            registry.list_locations(connection, quality_evidence_id) if quality_evidence_id else []
        )
        roots = {
            item.storage_id: registry.get_storage_root(connection, item.storage_id)
            for item in quality_locations
        }
    quality_evidence = None
    quality_digest = None
    if quality_asset and quality_asset.role == "supporting_evidence":
        for location in quality_locations:
            root = roots.get(location.storage_id)
            if (
                location.availability != "available"
                or location.integrity_status != "verified"
                or root is None
            ):
                continue
            try:
                resolved = open_registered_asset(
                    registry,
                    connection_factory,
                    asset_id=quality_evidence_id,
                    location_id=location.id,
                )
                with resolved.open() as stream:
                    evidence_bytes = stream.read(5_000_001)
                if len(evidence_bytes) > 5_000_000:
                    continue
                observed = hashlib.sha256(evidence_bytes).hexdigest()
                if (
                    observed != quality_asset.integrity.get("observed_sha256")
                    or len(evidence_bytes) != quality_asset.byte_size
                ):
                    continue
                candidate = json.loads(evidence_bytes)
                if not isinstance(candidate, dict):
                    continue
                quality_digest = observed
                quality_evidence = candidate
                break
            except (OSError, ValueError, json.JSONDecodeError):
                continue
    reasons: list[str] = []
    if asset is None or asset.state != "finalized" or asset.role != "derived":
        reasons.append(f"{layer.lower()}_asset_missing_or_not_finalized")
    if (
        execution is None
        or execution["status"] != "succeeded"
        or str(asset_id)
        not in {
            str(execution.get("result", {}).get("output_asset_id")),
            str(execution.get("result", {}).get("asset_id")),
            *(str(reference.get("asset_id")) for reference in execution.get("evidence_refs", [])),
        }
    ):
        reasons.append("processing_execution_missing_or_mismatched")
    if execution is not None and asset is not None:
        output_checksum = execution.get("result", {}).get("output_sha256")
        if output_checksum is None:
            output_checksum = execution.get("result", {}).get("sha256")
        if output_checksum != asset.integrity.get("observed_sha256"):
            reasons.append("processing_output_checksum_mismatch")
    lineage = (execution or {}).get("result", {}).get("structural_asset")
    if isinstance(lineage, dict) and lineage.get("asset_id"):
        source_ids = {
            str(reference.get("asset_id"))
            for reference in (execution or {}).get("evidence_refs", [])
        }
        if str(lineage["asset_id"]) not in source_ids:
            reasons.append("transformation_lineage_incomplete")
    integrity = asset.integrity if asset else {}
    asset_sha = integrity.get("observed_sha256")
    if not isinstance(asset_sha, str):
        reasons.append("silver_asset_checksum_missing")
    assessments = (quality_evidence or {}).get("assessments", [])
    quality_checks: dict[str, dict[str, Any]] = {}
    malformed_assessments = not isinstance(assessments, list)
    for item in assessments if isinstance(assessments, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("rule_ref"), str):
            malformed_assessments = True
            continue
        rule_ref = item["rule_ref"]
        if rule_ref in quality_checks:
            malformed_assessments = True
        quality_checks[rule_ref] = item
    if malformed_assessments:
        reasons.append("quality_evidence_assessments_ambiguous_or_malformed")
    if quality_evidence is None:
        reasons.append("quality_evidence_missing")
    elif not isinstance(quality_evidence, dict):
        reasons.append("quality_evidence_malformed")
    elif quality_evidence.get("input_asset_id") is None:
        reasons.append("quality_evidence_input_identity_missing")
    for rule in required:
        item = quality_checks.get(rule)
        if not item:
            reasons.append(f"quality_requirement_missing:{rule}")
        elif (
            item.get("execution") == "succeeded"
            and item.get("applicability") == "applicable"
            and item.get("result") == "fail"
        ):
            reasons.append(f"quality_requirement_not_passing:{rule}")
        elif (
            item.get("execution") != "succeeded"
            or item.get("applicability") != "applicable"
            or item.get("result") != "pass"
        ):
            reasons.append(f"quality_requirement_insufficient:{rule}")
    evidence_id = str(quality_evidence_id) if quality_evidence is not None else None
    if isinstance(quality_evidence, dict) and quality_evidence.get("asset_id") != str(asset_id):
        reasons.append("quality_evidence_subject_mismatch")
    if isinstance(quality_evidence, dict) and quality_evidence.get("input_sha256") != asset_sha:
        reasons.append("quality_evidence_checksum_mismatch")
    if quality_evidence is not None and quality_digest is None:
        reasons.append("quality_evidence_integrity_unverified")
    if (
        isinstance(quality_evidence, dict)
        and quality_evidence.get("input_asset_id") is not None
        and quality_evidence.get("input_asset_id") != str(asset_id)
    ):
        reasons.append("quality_evidence_input_mismatch")
    if layer == "Gold" and isinstance(quality_evidence, dict):
        if quality_evidence.get("integration_execution_id") != str(execution_id):
            reasons.append("gold_quality_execution_mismatch")
        recorded_configuration_sha256 = (
            (execution or {})
            .get("result", {})
            .get("configuration_sha256", (execution or {}).get("configuration_identity"))
        )
        if (
            quality_evidence.get("integration_configuration_sha256")
            != recorded_configuration_sha256
        ):
            reasons.append("gold_quality_configuration_mismatch")
        with connection_factory() as connection:
            for dependency in (execution or {}).get("result", {}).get("input_dependencies", []):
                current = (
                    connection.execute(
                        select(layer_acceptance_decisions.c.decision)
                        .where(
                            layer_acceptance_decisions.c.asset_id == UUID(dependency["asset_id"])
                        )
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
                    reasons.append("gold_input_acceptance_stale")
    refs = sorted(str(ref) for ref in (execution or {}).get("evidence_refs", []))
    dependencies = sorted(policy.get("reference_dependencies", []))
    effective = {
        "asset_id": str(asset_id),
        "asset_sha256": asset_sha,
        "execution_id": str(execution_id),
        "execution_fingerprint": (execution or {}).get("fingerprint"),
        "quality_evidence_id": evidence_id,
        "quality_evidence_sha256": quality_digest,
        "quality_assessment_fingerprint": (
            quality_evidence.get("fingerprint") if isinstance(quality_evidence, dict) else None
        ),
        "quality_assessments": quality_checks,
        "integration_configuration_sha256": (execution or {})
        .get("result", {})
        .get("configuration_sha256", (execution or {}).get("configuration_identity"))
        if layer == "Gold"
        else None,
        "input_dependencies": (execution or {}).get("result", {}).get("input_dependencies", [])
        if layer == "Gold"
        else [],
        "quality_dependency_fingerprint": (quality_evidence or {}).get("dependency_fingerprint")
        if layer == "Gold" and isinstance(quality_evidence, dict)
        else None,
        "processing_evidence_refs": refs,
        "reference_dependencies": dependencies,
        "policy": policy,
        "project_ref": project_ref,
        "policy_authorization_ref": authorization_ref,
    }
    fingerprint = hashlib.sha256(
        json.dumps(effective, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()
    decision = {
        "contract_version": "1.0",
        "acceptance_id": str(uuid5(NAMESPACE_URL, f"dataris:acceptance:{asset_id}:{fingerprint}")),
        "subject": {
            "kind": "asset",
            "id": str(asset_id),
            "version": f"sha256:{asset_sha or 'unknown'}",
        },
        "layer": layer,
        "scope": scope,
        **({"project_ref": project_ref} if project_ref else {}),
        "policy_ref": policy["policy_ref"],
        "policy_version": policy["policy_version"],
        "assessment_refs": [str(evidence_id)] if evidence_id else [],
        "decision": "accepted"
        if not reasons
        else "rejected"
        if any(reason.startswith("quality_requirement_not_passing:") for reason in reasons)
        else "not_assessed",
        "decided_at": datetime.now(UTC).isoformat(),
        "reason": "All mandatory pilot requirements passed." if not reasons else ";".join(reasons),
        "fingerprint": fingerprint,
        "evidence": effective,
    }
    identity = UUID(decision["acceptance_id"])
    with connection_factory() as connection, connection.begin():
        connection.execute(
            insert(layer_acceptance_decisions)
            .values(id=identity, asset_id=asset_id, fingerprint=fingerprint, decision=decision)
            .on_conflict_do_nothing(
                index_elements=[
                    layer_acceptance_decisions.c.asset_id,
                    layer_acceptance_decisions.c.fingerprint,
                ]
            )
        )
        persisted = connection.execute(
            select(layer_acceptance_decisions.c.decision).where(
                layer_acceptance_decisions.c.asset_id == asset_id,
                layer_acceptance_decisions.c.fingerprint == fingerprint,
            )
        ).scalar_one()
    return persisted


def get_acceptance_decision(connection: Any, acceptance_id: UUID) -> dict[str, Any] | None:
    row = connection.execute(
        select(layer_acceptance_decisions.c.decision).where(
            layer_acceptance_decisions.c.id == acceptance_id
        )
    ).scalar_one_or_none()
    return row
