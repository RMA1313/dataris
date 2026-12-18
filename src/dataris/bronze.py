"""Composable local-file Bronze inspection and assessment workflow."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dataris.discovery import discover
from dataris.metadata import extract_metadata
from dataris.quality import AssessmentContext, QualityRule, assess
from dataris.validation import SchemaRegistry


def process_bronze(
    path: str | Path,
    rules: list[QualityRule],
    context: AssessmentContext,
    *,
    discovery_options: dict[str, Any] | None = None,
    max_scan_rows: int = 1_000_000,
    max_scan_bytes: int = 256 * 1024 * 1024,
    max_violations: int = 20,
    max_unique_values: int = 1_000_000,
    execution_id: str | None = None,
    cancellation_check: Any = None,
) -> dict[str, Any]:
    """Inspect one existing file and assemble portable processing evidence."""
    source = Path(path)
    started = datetime.now(UTC)
    if cancellation_check is not None:
        cancellation_check()
    before = _sha256(source)
    diagnostics: list[str] = []
    stages: dict[str, dict[str, Any]] = {}
    try:
        discovery = discover(source, **(discovery_options or {}))
        if cancellation_check is not None:
            cancellation_check()
        stages["discovery"] = {"outcome": discovery["outcome"]}
    except Exception as error:
        discovery = None
        diagnostics.append(f"Discovery failed: {type(error).__name__}: {error}")
        stages["discovery"] = {"outcome": "failed"}

    metadata = extract_metadata(discovery) if discovery is not None else None
    stages["metadata"] = {"outcome": "succeeded" if metadata is not None else "skipped"}
    quality_evidence: list[dict[str, Any]] = []
    violation_evidence: list[dict[str, Any]] = []
    if discovery is not None:
        try:
            quality_evidence = assess(
                source,
                rules,
                context,
                discovery_result=discovery,
                evidence_ref=f"discovery:{discovery['input']['sha256']}",
                max_violations=max_violations,
                max_scan_rows=max_scan_rows,
                max_scan_bytes=max_scan_bytes,
                max_unique_values=max_unique_values,
                violation_sink=violation_evidence,
                cancellation_check=cancellation_check,
            )
            stages["quality"] = {
                "outcome": "succeeded"
                if all(item["execution"] == "succeeded" for item in quality_evidence)
                else "partial"
            }
        except Exception as error:
            diagnostics.append(f"Quality assessment failed: {type(error).__name__}: {error}")
            stages["quality"] = {"outcome": "failed"}
    else:
        stages["quality"] = {"outcome": "skipped"}

    if cancellation_check is not None:
        cancellation_check()
    after = _sha256(source)
    integrity = {"outcome": "pass" if before == after else "fail", "sha256": after}
    stages["integrity"] = {"outcome": "succeeded" if before == after else "failed"}
    started_at = started.isoformat()
    completed_at = datetime.now(UTC).isoformat()
    identity = str(uuid.UUID(execution_id)) if execution_id else str(uuid.uuid4())
    fingerprint_payload = {
        "input_sha256": before,
        "rules": [rule.__dict__ for rule in rules],
        "discovery_options": discovery_options or {},
        "limits": {
            "max_scan_rows": max_scan_rows,
            "max_scan_bytes": max_scan_bytes,
            "max_violations": max_violations,
            "max_unique_values": max_unique_values,
        },
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":"), default=str).encode()
    ).hexdigest()
    stages["profiling"] = {
        "outcome": "succeeded"
        if discovery is not None and discovery.get("structures")
        else "unavailable"
    }
    if any(item["result"] == "unknown" for item in quality_evidence):
        stages["quality"]["outcome"] = "partial"
    failed = any(stage["outcome"] == "failed" for stage in stages.values()) or after != before
    incomplete = any(
        stage["outcome"] in {"partial", "skipped", "unavailable"} for stage in stages.values()
    )
    evidence = {
        "contract_version": "1.0",
        "execution_id": identity,
        "definition": {"id": identity, "version": "1", "operation": "transformation"},
        "fingerprint": {
            "specification": "dataris-processing-v2",
            "algorithm": "sha-256",
            "value": fingerprint,
            "reuse_eligibility": "unknown",
            "limitation": (
                "Rule execution timestamps and environment identity are not canonicalized."
            ),
        },
        "started_at": started_at,
        "completed_at": completed_at,
        "outcome": "failed" if failed else "succeeded",
        "inputs": [
            {
                "role": "source",
                "position": 0,
                "entity_ref": f"file:{source.name}",
                "content_sha256": before,
            }
        ],
        "outputs": [
            {
                "logical_ref": f"bronze-evidence:{identity}",
                "asset_ref": identity,
                "disposition": "produced",
                "content_sha256": _sha256_bytes(
                    _json_bytes(
                        {"discovery": discovery, "metadata": metadata, "quality": quality_evidence}
                    )
                ),
            }
        ],
        "agent_ref": "dataris:bronze-processor",
        "configuration_ref": "sha256:"
        + hashlib.sha256(
            json.dumps(fingerprint_payload, sort_keys=True, default=str).encode()
        ).hexdigest(),
        "environment_ref": "dataris-runtime:version-recorded-in-discovery",
        "contract_refs": [
            "https://dataris.invalid/schemas/discovery.schema.json",
            "https://dataris.invalid/schemas/quality-assessment.schema.json",
            "https://dataris.invalid/schemas/processing.schema.json",
        ],
        "evidence_refs": [f"discovery:{before}", f"metadata:{before}", f"quality:{identity}"],
        "limitations": diagnostics
        + (
            ["One or more processing stages were incomplete; see stage outcomes and quality scope."]
            if incomplete
            else []
        ),
    }
    result = {
        "contract_version": "1.0",
        "input": {"path_name": source.name, "byte_size": source.stat().st_size, "sha256": before},
        "configuration": fingerprint_payload,
        "tools": discovery.get("tools", {}) if discovery else {},
        "discovery": discovery,
        "profiling": discovery.get("structures", []) if discovery else [],
        "metadata": metadata,
        "quality_assessments": quality_evidence,
        "violation_evidence": violation_evidence,
        "integrity": integrity,
        "stages": stages,
        "processing": evidence,
        "elapsed_seconds": (datetime.fromisoformat(completed_at) - started).total_seconds(),
    }
    _validate_evidence(result)
    return result


def _validate_evidence(result: dict[str, Any]) -> None:
    registry = SchemaRegistry()
    if result["discovery"] is not None:
        registry.validate(
            "https://dataris.invalid/schemas/discovery.schema.json", result["discovery"]
        )
    for assessment in result["quality_assessments"]:
        registry.validate(
            "https://dataris.invalid/schemas/quality-assessment.schema.json", assessment
        )
    registry.validate(
        "https://dataris.invalid/schemas/processing.schema.json", result["processing"]
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()
