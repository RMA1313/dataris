"""Integrated Gold quality assessments using the registered Parquet quality boundary."""

from __future__ import annotations

import hashlib
import json
import tempfile
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

try:
    import pyarrow.parquet as pq
except ImportError as error:
    raise ImportError(
        "Gold quality requires PyArrow. Install Dataris with `pip install dataris[columnar]`."
    ) from error
from sqlalchemy import select

from dataris.local_storage import StorageAccessError, inspect_file, resolve_local_path
from dataris.quality import AssessmentContext, QualityRule
from dataris.registry import RegistryError, layer_acceptance_decisions
from dataris.silver_quality import _assessment, _parquet_rule, _persist, _unknown
from dataris.storage_backends import open_registered_asset
from dataris.validation import SchemaRegistry


def assess_registered_gold(
    registry: Any,
    connection_factory: Any,
    *,
    asset_id: UUID,
    evidence_storage_id: UUID,
    configuration: dict[str, Any],
    integration_execution_id: UUID,
    integration_configuration_sha256: str,
) -> dict[str, Any]:
    with ExitStack() as temporary_assets:
        return _assess_registered_gold(
            registry,
            connection_factory,
            asset_id=asset_id,
            evidence_storage_id=evidence_storage_id,
            configuration=configuration,
            integration_execution_id=integration_execution_id,
            integration_configuration_sha256=integration_configuration_sha256,
            temporary_assets=temporary_assets,
        )


def _assess_registered_gold(
    registry: Any,
    connection_factory: Any,
    *,
    asset_id: UUID,
    evidence_storage_id: UUID,
    configuration: dict[str, Any],
    integration_execution_id: UUID,
    integration_configuration_sha256: str,
    temporary_assets: ExitStack,
) -> dict[str, Any]:
    """Evaluate only declared requirements and persist a Gold-bound evidence asset."""
    if configuration.get("kind") != "gold_quality":
        raise ValueError("Gold assessment requires a gold_quality policy")
    SchemaRegistry().validate(
        "https://dataris.invalid/schemas/silver-quality.schema.json", configuration
    )
    with connection_factory() as connection:
        asset = registry.get_asset(connection, asset_id)
        locations = registry.list_locations(connection, asset_id) if asset else []
        target = registry.get_storage_root(connection, evidence_storage_id)
    if asset is None or asset.state != "finalized" or asset.role != "derived":
        raise RegistryError("Gold quality requires a finalized registered integration output")
    if asset.media_type != "application/vnd.apache.parquet":
        raise RegistryError("Gold quality requires a registered Parquet asset")
    if target is None or target.role != "derived_outputs":
        raise RegistryError("Quality evidence root is not authorized for derived output")
    source_path = None
    source_owner = None
    for location in locations:
        with connection_factory() as connection:
            root = registry.get_storage_root(connection, location.storage_id)
        if root is None or root.configuration.get("access", {}).get("read") != "allowed":
            continue
        try:
            resolved = open_registered_asset(
                registry,
                connection_factory,
                asset_id=asset_id,
                location_id=location.id,
            )
            if resolved.backend is None:
                candidate = resolve_local_path(root, location.relative_path)
            else:
                from dataris.configuration import materialization_settings

                temporary_root, max_bytes = materialization_settings()
                temporary_root.mkdir(parents=True, exist_ok=True)
                source_owner = temporary_assets.enter_context(
                    tempfile.TemporaryDirectory(prefix="dataris-gold-quality-", dir=temporary_root)
                )
                candidate = resolved.materialize(
                    temporary_root=Path(source_owner),
                    max_bytes=max_bytes,
                    max_disk_bytes=max_bytes,
                )
                candidate = temporary_assets.enter_context(candidate)
            observed = inspect_file(candidate)
        except (OSError, StorageAccessError):
            source_path = None
            continue
        if (
            location.availability == "available"
            and location.integrity_status == "verified"
            and observed.observed_sha256 == asset.integrity.get("observed_sha256")
            and observed.observed_byte_size == asset.byte_size
        ):
            source_path = source_path or candidate
            break
    if source_path is None:
        raise StorageAccessError("No intact registered Gold Parquet location")
    source = pq.ParquetFile(source_path)
    schema = source.schema_arrow
    rows = source.metadata.num_rows
    execution_id = str(integration_execution_id)
    with connection_factory() as connection:
        execution = (
            registry.get_processing_execution(connection, UUID(execution_id))
            if execution_id
            else None
        )
    if (
        execution is None
        or execution.get("status") != "succeeded"
        or execution.get("result", {}).get("asset_id") != str(asset_id)
        or execution.get("result", {}).get("sha256") != asset.integrity.get("observed_sha256")
    ):
        raise RegistryError("Gold quality requires the matching successful integration execution")
    recorded_configuration_sha256 = execution.get("result", {}).get(
        "configuration_sha256", execution.get("configuration_identity")
    )
    if recorded_configuration_sha256 != integration_configuration_sha256:
        raise RegistryError("Gold quality configuration does not match the integration execution")
    context = AssessmentContext(
        "asset",
        str(asset.id),
        f"sha256:{asset.integrity['observed_sha256']}",
        configuration["policy_ref"],
        configuration["policy_version"],
    )
    for rule in configuration.get("rules", []):
        if rule.get("kind") in {"record_reconciliation", "integration_metrics"}:
            rule.setdefault("parameters", {})["integration_metrics"] = execution.get("result", {})
    assessments = []
    dependency_evidence = None
    if execution_id:
        with connection_factory() as connection:
            dependencies = (execution or {}).get("evidence_refs", [])
            decisions = []
            for dependency in dependencies:
                decision = (
                    connection.execute(
                        select(layer_acceptance_decisions.c.decision)
                        .where(
                            layer_acceptance_decisions.c.asset_id == UUID(dependency["asset_id"]),
                            layer_acceptance_decisions.c.id == UUID(dependency["acceptance_id"]),
                        )
                        .order_by(layer_acceptance_decisions.c.created_at.desc())
                    )
                    .scalars()
                    .first()
                )
                decisions.append(decision)
            if len(decisions) == 2 and all(
                item and item.get("decision") == "accepted" for item in decisions
            ):
                contracts = [
                    item.get("evidence", {}).get("policy", {}).get("semantic_contract")
                    for item in decisions
                ]
                intact = all(
                    decision.get("evidence", {}).get("asset_sha256") == dependency.get("sha256")
                    for decision, dependency in zip(decisions, dependencies, strict=True)
                )
                if intact:
                    dependency_evidence = {
                        "asset_ids": [item["asset_id"] for item in dependencies],
                        "acceptance_ids": [item["acceptance_id"] for item in dependencies],
                        "semantic_contracts": contracts,
                    }
    assessments = []
    supported = {
        "structural_validity",
        "schema_conformity",
        "required",
        "missing_threshold",
        "type",
        "unique",
        "allowed_values",
        "numeric_range",
        "temporal_range",
        "pattern",
        "record_count",
        "file_integrity",
        "composite_unique",
        "contribution_counts",
        "cross_series_delta",
        "record_reconciliation",
        "integration_metrics",
        "annual_pair_coverage",
        "referential_integrity",
        "cross_source_consistency",
    }
    for raw_rule in configuration.get("rules", []):
        rule = QualityRule(**raw_rule)
        if rule.kind not in supported:
            result = _unknown(context, rule, "Configured Gold quality check is unsupported.")
        elif rule.kind in {
            "composite_unique",
            "contribution_counts",
            "cross_series_delta",
            "record_reconciliation",
            "integration_metrics",
            "annual_pair_coverage",
        }:
            result = _integrated_rule(source, schema, rows, rule, context)
        elif rule.kind == "cross_source_consistency":
            contracts = (dependency_evidence or {}).get("semantic_contracts", [])
            fields = rule.parameters.get("matching_fields", [])
            compatible = (
                isinstance(contracts, list)
                and len(contracts) == 2
                and isinstance(contracts[0], dict)
                and isinstance(contracts[1], dict)
                and all(contracts[0].get(field) == contracts[1].get(field) for field in fields)
            )
            result = _assessment(
                context,
                rule,
                "pass" if compatible else "unknown",
                len(fields) if compatible else 0,
                "exact comparison of current accepted Silver semantic contracts",
                len(fields) if compatible else 0,
                "exact",
            )
            if not compatible:
                result["execution"] = "skipped"
                result["applicability"] = "not_applicable"
                result["reason"] = (
                    "Current accepted input decisions do not provide a matching semantic contract."
                )
        elif rule.kind == "referential_integrity":
            intact = (
                bool(dependency_evidence)
                and all(dependency_evidence.get(key) for key in ("asset_ids", "acceptance_ids"))
                and len(dependency_evidence.get("asset_ids", []))
                == len(dependency_evidence.get("acceptance_ids", []))
                == 2
            )
            result = _assessment(
                context,
                rule,
                "pass" if intact else "unknown",
                2 if intact else 0,
                "Current input assets and acceptance decisions resolved exactly.",
                2 if intact else 0,
                "exact",
            )
            if not intact:
                result["execution"] = "skipped"
                result["applicability"] = "not_applicable"
                result["reason"] = (
                    "Integration input dependency decisions are missing or insufficient."
                )
        else:
            result, _ = _parquet_rule(source, schema, rule, context, rows, configuration)
        assessments.append(result)
    payload = {
        "contract_version": "1.0",
        "kind": "gold_quality",
        "policy_ref": configuration["policy_ref"],
        "policy_version": configuration["policy_version"],
        "asset_id": str(asset.id),
        "input_asset_id": str(asset.id),
        "input_sha256": asset.integrity.get("observed_sha256"),
        "integration_execution_id": execution_id,
        "integration_configuration_sha256": integration_configuration_sha256,
        "input_dependencies": (execution or {}).get("result", {}).get("input_dependencies", []),
        "record_count": rows,
        "dependency_evidence": dependency_evidence,
        "assessments": assessments,
        "evaluation_coverage": {
            "configured": len(assessments),
            "evaluated": sum(item["execution"] == "succeeded" for item in assessments),
            "unknown": [item["rule_ref"] for item in assessments if item["result"] == "unknown"],
            "inapplicable": [
                item["rule_ref"]
                for item in assessments
                if item["applicability"] == "not_applicable"
            ],
            "unsupported": [
                item["rule_ref"]
                for item in assessments
                if item.get("reason", "").endswith("unsupported.")
            ],
        },
        "dependency_fingerprint": hashlib.sha256(
            json.dumps(
                {
                    "execution_id": str(execution_id),
                    "integration_configuration_sha256": configuration.get(
                        "integration_configuration_sha256"
                    ),
                    "dependencies": dependency_evidence,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest(),
        "result": "fail"
        if any(item["result"] == "fail" for item in assessments)
        else "unknown"
        if any(item["result"] == "unknown" for item in assessments)
        else "pass",
    }
    payload["evaluated_at"] = datetime.now(UTC).isoformat()
    payload["fingerprint"] = hashlib.sha256(
        json.dumps(
            {
                "asset_id": payload["asset_id"],
                "input_sha256": payload["input_sha256"],
                "policy_ref": payload["policy_ref"],
                "policy_version": payload["policy_version"],
                "integration_execution_id": execution_id,
                "integration_configuration_sha256": integration_configuration_sha256,
                "dependency_fingerprint": payload["dependency_fingerprint"],
                "assessments": payload["assessments"],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    SchemaRegistry().validate(
        "https://dataris.invalid/schemas/gold-quality-evidence.schema.json", payload
    )
    return _persist(registry, connection_factory, asset, target, payload)


def _integrated_rule(
    source: pq.ParquetFile, schema: Any, rows: int, rule: QualityRule, context: AssessmentContext
) -> dict[str, Any]:
    p = rule.parameters
    names = p.get("columns", [])
    table = source.read(columns=names) if names else source.read()
    outcome = "pass"
    violations = 0
    evaluated = rows
    method = "exact full-column Arrow evaluation"
    if rule.kind == "composite_unique":
        keys = zip(*(table[name].to_pylist() for name in names), strict=True)
        distinct_keys = len(set(keys))
        duplicate = rows - distinct_keys
        violations = duplicate
        method = "exact composite-key distinct count"
    elif rule.kind == "record_reconciliation":
        metrics = p.get("integration_metrics", {})
        counts = metrics.get("input_record_counts", {})
        output_count = metrics.get("output_row_count", metrics.get("output_record_count"))
        reconciled = bool(counts) and output_count in (None, rows) and rows == sum(counts.values())
        violations = int(not reconciled)
        evaluated = len(counts) + 1
        method = (
            "exact output count reconciled against registered integration input contribution counts"
        )
    elif rule.kind == "integration_metrics":
        metrics = p.get("integration_metrics", {})
        limits = {
            "max_unmatched_record_count": "unmatched_record_count",
            "max_rejected_record_count": "rejected_record_count",
            "max_filtered_record_count": "filtered_record_count",
            "max_joined_pair_excess": "joined_pair_excess",
            "minimum_matched_record_count": "matched_record_count",
        }
        violations = 0
        required_metrics = {metric for parameter, metric in limits.items() if parameter in p}
        if "allow_row_multiplication" in p:
            required_metrics.add("row_multiplication")
        if not isinstance(metrics, dict) or not required_metrics.issubset(metrics):
            return _unknown(
                context, rule, "Registered integration metrics are incomplete for this rule."
            )
        for parameter, metric in limits.items():
            if parameter not in p:
                continue
            observed = metrics[metric]
            threshold = p[parameter]
            if not isinstance(observed, int) or isinstance(observed, bool):
                return _unknown(context, rule, f"Integration metric {metric} is not an integer.")
            if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < 0:
                return _unknown(context, rule, f"Configured threshold {parameter} is invalid.")
            if parameter == "minimum_matched_record_count":
                violations += int(observed < threshold)
            else:
                violations += int(observed > threshold)
        if "allow_row_multiplication" in p:
            allowed = p["allow_row_multiplication"]
            if not isinstance(allowed, bool) or not isinstance(metrics["row_multiplication"], bool):
                return _unknown(context, rule, "Row multiplication policy or metric is invalid.")
            violations += int(metrics["row_multiplication"] and not allowed)
        evaluated = len(p) - int("integration_metrics" in p)
        method = "exact configured thresholds over registered integration execution metrics"
    elif rule.kind == "contribution_counts":
        series_column = p["series_column"]
        counts_table = table.group_by(series_column).aggregate([(series_column, "count")])
        counts = {
            str(label): int(count)
            for label, count in zip(
                counts_table[series_column].to_pylist(),
                counts_table[f"{series_column}_count"].to_pylist(),
                strict=True,
            )
        }
        expected = p["expected"]
        violations = sum(counts.get(key, 0) != value for key, value in expected.items())
        violations += sum(key not in expected for key in counts)
        evaluated = len(p["expected"])
        method = "exact per-series contribution count"
    elif rule.kind == "annual_pair_coverage":
        years, series = (table[p[key]].to_pylist() for key in ("year_column", "series_column"))
        year_series: dict[int, set[str]] = {}
        for year, label in zip(years, series, strict=True):
            year_series.setdefault(year, set()).add(str(label))
        expected_years = set(range(p["minimum_year"], p["maximum_year"] + 1))
        expected_series = set(p["series"])
        violations = len(expected_years - set(year_series)) + sum(
            year_series.get(year, set()) != expected_series
            for year in expected_years & set(year_series)
        )
        evaluated = len(expected_years)
        method = "exact expected year by source-series grid coverage"
    elif rule.kind == "cross_series_delta":
        years, series, values = (
            table[p[key]].to_pylist() for key in ("year_column", "series_column", "value_column")
        )
        paired_values: dict[int, list[float]] = {}
        for year, _label, value in zip(years, series, values, strict=True):
            paired_values.setdefault(year, []).append(float(value))
        missing = sum(len(pair) != 2 for pair in paired_values.values())
        differences = [abs(pair[0] - pair[1]) for pair in paired_values.values() if len(pair) == 2]
        violations = missing + sum(value > p["maximum_absolute_delta"] for value in differences)
        evaluated = len(paired_values)
        method = "exact year-paired absolute anomaly delta; series remain distinct"
    outcome = "fail" if violations else "pass"
    return _assessment(
        context,
        rule,
        outcome,
        evaluated,
        method,
        evaluated,
        "exact",
        violations,
        unit="keys" if rule.kind == "composite_unique" else "records",
    )
