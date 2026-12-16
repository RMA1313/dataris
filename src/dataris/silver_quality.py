"""Bounded quality assessment for registered Silver Parquet outputs."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

try:
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
except ImportError as error:
    raise ImportError(
        "Silver quality requires PyArrow. Install Dataris with `pip install dataris[columnar]`."
    ) from error

from dataris.local_storage import (
    StorageAccessError,
    create_staging_file,
    discard_staged_file,
    finalize_staged_asset,
    inspect_file,
    resolve_local_path,
)
from dataris.quality import SUPPORTED_RULES, AssessmentContext, QualityRule
from dataris.registry import RegistryError
from dataris.validation import SchemaRegistry

_CONFIG = "https://dataris.invalid/schemas/silver-quality.schema.json"
_ASSESSMENT = "https://dataris.invalid/schemas/quality-assessment.schema.json"
_COMPUTE: Any = pc


def assess_registered_silver(
    registry: Any,
    connection_factory: Any,
    *,
    asset_id: UUID,
    evidence_storage_id: UUID,
    configuration: dict[str, Any],
    allowed_storage_ids: set[UUID] | None = None,
) -> dict[str, Any]:
    """Assess one finalized Parquet asset and persist bounded evidence."""
    SchemaRegistry().validate(_CONFIG, configuration)
    with connection_factory() as connection:
        asset = registry.get_asset(connection, asset_id)
        locations = registry.list_locations(connection, asset_id) if asset else []
        target = registry.get_storage_root(connection, evidence_storage_id)
    if asset is None or asset.state != "finalized":
        raise RegistryError("Silver quality requires a finalized registered asset")
    if asset.media_type != "application/vnd.apache.parquet":
        raise RegistryError("Silver quality requires a registered Parquet asset")
    if (
        target is None
        or target.role != "derived_outputs"
        or target.configuration.get("access", {}).get("read") != "allowed"
        or target.configuration.get("access", {}).get("write") != "allowed"
    ):
        raise RegistryError("Quality evidence root is not authorized for derived output")
    if allowed_storage_ids is not None and not any(
        location.storage_id in allowed_storage_ids
        and location.availability == "available"
        and location.integrity_status == "verified"
        for location in locations
    ):
        raise StorageAccessError("Registered location is not authorized for this operation")
    source_path = None
    materialized_owner = None
    for location in locations:
        with connection_factory() as connection:
            root = registry.get_storage_root(connection, location.storage_id)
        if root is None or root.configuration.get("access", {}).get("read") != "allowed":
            continue
        try:
            if root.storage_type == "object_storage":
                import shutil
                import tempfile

                from dataris.configuration import materialization_settings
                from dataris.storage_backends import open_registered_asset

                temp_root, max_bytes = materialization_settings()
                resolved = open_registered_asset(
                    registry,
                    connection_factory,
                    asset_id=asset_id,
                    location_id=location.id,
                    allowed_storage_ids=allowed_storage_ids,
                )
                materialized_owner = tempfile.TemporaryDirectory(
                    prefix=f"dataris-quality-{asset_id.hex}-", dir=temp_root
                )
                try:
                    with resolved.materialize(
                        temporary_root=Path(materialized_owner.name),
                        max_bytes=max_bytes,
                        max_disk_bytes=max_bytes,
                    ) as candidate:
                        retained = Path(materialized_owner.name) / "verified-source.parquet"
                        shutil.copyfile(candidate, retained)
                    candidate = retained
                except Exception:
                    materialized_owner.cleanup()
                    materialized_owner = None
                    raise
            else:
                candidate = resolve_local_path(root, location.relative_path)
            observed = inspect_file(candidate)
        except (OSError, StorageAccessError):
            continue
        if (
            location.availability == "available"
            and location.integrity_status == "verified"
            and observed.observed_sha256 == asset.integrity.get("observed_sha256")
            and observed.observed_byte_size == asset.byte_size
        ):
            source_path = candidate
            break
    if source_path is None:
        if materialized_owner is not None:
            materialized_owner.cleanup()
        raise StorageAccessError("No intact registered Silver Parquet location")

    source = pq.ParquetFile(source_path)
    arrow_schema = source.schema_arrow
    total_rows = source.metadata.num_rows
    context = AssessmentContext(
        "asset", str(asset.id), "1", configuration["policy_ref"], configuration["policy_version"]
    )
    rules = [QualityRule(**rule) for rule in configuration.get("rules", [])]
    unsupported = [rule for rule in rules if rule.kind not in SUPPORTED_RULES]
    result: list[dict[str, Any]] = []
    violations: list[dict[str, Any]] = []

    for rule in rules:
        if rule.kind not in SUPPORTED_RULES:
            result.append(_unknown(context, rule, "Rule kind is unsupported for Silver Parquet."))
            continue
        record, samples = _parquet_rule(
            source, arrow_schema, rule, context, total_rows, configuration
        )
        retained_samples = record.pop("_violations", [])
        result.append(record)
        samples = samples or retained_samples
        if samples:
            total_violations = record["scope"].get("violation_count", len(samples))
            violations.append(
                {
                    "assessment_ref": record["assessment_id"],
                    "rule_ref": rule.rule_ref,
                    "violations": samples,
                    "omitted_count": max(0, total_violations - len(samples)),
                }
            )
        elif "_violations" in record:
            violations.append(
                {
                    "assessment_ref": record["assessment_id"],
                    "rule_ref": rule.rule_ref,
                    "violations": record.pop("_violations"),
                }
            )

    input_count = configuration.get("input_record_count")
    if input_count is not None:
        reconciled = total_rows == input_count - configuration.get(
            "rejected_record_count", 0
        ) - configuration.get("duplicate_record_count", 0)
        rule = QualityRule("dataris:record-reconciliation", "record_count")
        result.append(
            _assessment(
                context,
                rule,
                "pass" if reconciled else "fail",
                total_rows,
                "Parquet row count reconciled against input, rejected, and duplicate counts.",
                total_rows,
                "exact",
            )
        )
    input_path_inspection = inspect_file(source_path)
    payload = {
        "contract_version": "1.0",
        "policy_ref": configuration["policy_ref"],
        "policy_version": configuration["policy_version"],
        "asset_id": str(asset.id),
        "input_asset_id": str(asset.id),
        "input_sha256": input_path_inspection.observed_sha256,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "record_count": total_rows,
        "assessments": result,
        "unsupported_rules": [
            {"rule_ref": r.rule_ref, "rule_version": r.version, "kind": r.kind} for r in unsupported
        ],
        "violations": violations,
    }
    payload["fingerprint"] = hashlib.sha256(
        json.dumps(
            {
                "asset_id": payload["asset_id"],
                "input_sha256": payload["input_sha256"],
                "policy_ref": payload["policy_ref"],
                "policy_version": payload["policy_version"],
                "assessments": payload["assessments"],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    violations_by_ref = {item["rule_ref"]: item["violations"] for item in payload["violations"]}
    for assessment in payload["assessments"]:
        assessment["evidence_refs"] = ["quality-evidence:pending"]
        if assessment["rule_ref"] in violations_by_ref:
            assessment["reason"] = (
                "Bounded violation examples are present in the assessment artifact."
            )
            SchemaRegistry().validate(_ASSESSMENT, assessment)
    try:
        return _persist(registry, connection_factory, asset, target, payload)
    finally:
        source.close()
        if materialized_owner is not None:
            materialized_owner.cleanup()


def _parquet_rule(
    source: pq.ParquetFile,
    schema: pa.Schema,
    rule: QualityRule,
    context: AssessmentContext,
    row_count: int,
    configuration: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    fields = {field.name: field for field in schema}
    params = rule.parameters
    if rule.kind in {"schema_conformity", "structural_validity"}:
        if rule.kind == "structural_validity":
            return _assessment(
                context,
                rule,
                "pass",
                1,
                "Parquet footer and Arrow schema opened successfully.",
                1,
                "exact",
                unit="files",
            ), []
        expected = configuration.get("output_schema") or params.get("schema")
        if expected is None:
            return _unknown(context, rule, "An explicit expected schema is required."), []
        expected_fields = expected.get("fields", []) if isinstance(expected, dict) else []
        actual = {f.name: (str(f.type), f.nullable) for f in schema}
        failures = []
        for field in expected_fields:
            name = field.get("name")
            if name not in actual:
                failures.append({"field": name, "issue": "missing"})
            elif str(actual[name][0]) != field.get("type"):
                failures.append(
                    {
                        "field": name,
                        "issue": "type",
                        "expected": field.get("type"),
                        "observed": actual[name][0],
                    }
                )
            elif field.get("nullable") is False and actual[name][1]:
                failures.append({"field": name, "issue": "nullable_schema"})
        if configuration.get("exact_schema", False) and set(actual) != {
            f.get("name") for f in expected_fields
        }:
            failures.append({"issue": "unexpected_fields"})
        return _assessment(
            context,
            rule,
            "fail" if failures else "pass",
            len(expected_fields),
            "Expected Arrow schema fields, types, precision and declared nullability.",
            len(expected_fields),
            "exact",
            len(failures),
            unit="fields",
        ), failures[: configuration.get("max_violations", 20)]
    if rule.kind == "file_integrity":
        return _assessment(
            context,
            rule,
            "pass",
            1,
            "Registered SHA-256 and location integrity were verified before assessment.",
            1,
            "exact",
        ), []
    if rule.kind == "parsing_errors":
        return _unknown(context, rule, "Parquet does not retain source parse diagnostics."), []
    if rule.kind == "record_count":
        passed = _within(row_count, params)
        return _assessment(
            context,
            rule,
            "pass" if passed else "fail",
            1,
            "Parquet metadata row count.",
            1,
            "exact",
            0 if passed else 1,
        ), ([] if passed else [{"observed_count": row_count}])
    name = rule.target
    if not name or name not in fields:
        return _unknown(context, rule, "Target field is absent from Parquet schema."), []
    field = fields[name]
    if rule.kind == "type":
        expected = params.get("type")
        matches = {
            "string": pa.types.is_string,
            "integer": pa.types.is_integer,
            "number": lambda t: (
                pa.types.is_integer(t) or pa.types.is_floating(t) or pa.types.is_decimal(t)
            ),
            "boolean": pa.types.is_boolean,
            "date": pa.types.is_date,
            "timestamp": pa.types.is_timestamp,
        }
        passed = matches.get(expected if isinstance(expected, str) else "", lambda _: False)(
            field.type
        )
        return _assessment(
            context,
            rule,
            "pass" if passed else "fail",
            1,
            "Arrow field type inspection including decimal precision and scale.",
            1,
            "exact",
            0 if passed else 1,
            unit="fields",
        ), ([] if passed else [{"field": name, "type": str(field.type)}])
    if rule.kind == "allowed_values":
        values = source.read(columns=[name])[name].combine_chunks()
        allowed = params.get("values", [])
        invalid = _COMPUTE.invert(_COMPUTE.is_in(values, value_set=pa.array(allowed)))
        count = (
            _COMPUTE.sum(_COMPUTE.cast(_COMPUTE.fill_null(invalid, True), pa.int64())).as_py() or 0
        )
        return _assessment(
            context,
            rule,
            "pass" if count == 0 else "fail",
            row_count,
            "Exact Arrow membership evaluation over the complete column.",
            row_count,
            "exact",
            count,
        ), []
    if rule.kind == "unique":
        if row_count > configuration.get("max_unique_rows", 1_000_000):
            return _unknown(context, rule, "Uniqueness row budget exceeded."), []
        vals = source.read(columns=[name])[name]
        unique = _COMPUTE.count_distinct(vals, mode="all").as_py()
        failed = row_count - unique
        return _assessment(
            context,
            rule,
            "pass" if failed == 0 else "fail",
            row_count,
            "Exact Arrow count_distinct over the complete column.",
            row_count,
            "exact",
            failed,
        ), ([] if not failed else [{"duplicate_count": failed}])
    if rule.kind in {"required", "missing_threshold"}:
        vals = source.read(columns=[name])[name]
        missing_mask = _COMPUTE.is_null(vals)
        if pa.types.is_string(field.type) or pa.types.is_large_string(field.type):
            missing_mask = _COMPUTE.or_(missing_mask, _COMPUTE.equal(vals, ""))
        missing = (
            _COMPUTE.sum(_COMPUTE.cast(_COMPUTE.fill_null(missing_mask, True), pa.int64())).as_py()
            or 0
        )
        if rule.kind == "required":
            passed = missing == 0
        else:
            passed = (missing / row_count if row_count else 0) <= params.get("max_ratio", 0)
        return _assessment(
            context,
            rule,
            "pass" if passed else "fail",
            row_count,
            "Arrow null-count evaluation over the complete column.",
            row_count,
            "exact",
            missing,
        ), ([] if passed else [{"missing_count": missing, "row_count": row_count}])
    if rule.kind in {"numeric_range", "temporal_range"}:
        vals = source.read(columns=[name])[name].combine_chunks()
        minimum = params.get("minimum")
        maximum = params.get("maximum")
        try:
            observed_min = _COMPUTE.min(vals).as_py()
            observed_max = _COMPUTE.max(vals).as_py()
            passed = (
                minimum is None
                or observed_min is None
                or observed_min >= _coerce_bound(minimum, observed_min)
            ) and (
                maximum is None
                or observed_max is None
                or observed_max <= _coerce_bound(maximum, observed_max)
            )
        except (TypeError, ValueError, pa.ArrowException):
            return _unknown(context, rule, "Range bounds are incompatible with the Arrow type."), []
        return _assessment(
            context,
            rule,
            "pass" if passed else "fail",
            row_count,
            "Arrow min/max evaluated against configured bounds.",
            row_count,
            "exact",
            0 if passed else 1,
        ), ([] if passed else [{"minimum": str(observed_min), "maximum": str(observed_max)}])
    return _unknown(context, rule, f"Rule kind {rule.kind} is not implemented for Parquet."), []


def _assessment(
    context: AssessmentContext,
    rule: QualityRule,
    outcome: str,
    evaluated: int,
    method: str,
    population: int,
    basis: str,
    violations: int = 0,
    *,
    unit: str = "records",
) -> dict[str, Any]:
    record = {
        "contract_version": "1.0",
        "assessment_id": str(uuid4()),
        "subject": {"kind": "asset", "id": context.subject_id, "version": context.subject_version},
        "rule_ref": rule.rule_ref,
        "rule_version": rule.version,
        "policy_ref": context.policy_ref,
        "policy_version": context.policy_version,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "execution": "succeeded",
        "applicability": "applicable",
        "result": outcome,
        "scope": {
            "unit": unit,
            "population": "full",
            "measurement_basis": basis,
            "measurement_method": method,
            "evaluated_count": evaluated,
            "violation_count": violations,
        },
        "evidence_refs": [f"asset:{context.subject_id}"],
    }
    if evaluated == 0:
        record["scope"]["empty_population"] = "undefined"
        if outcome == "pass":
            record["result"] = "unknown"
            record["reason"] = "Empty populations are not accepted without an explicit policy."
    return record


def _unknown(context: AssessmentContext, rule: QualityRule, reason: str) -> dict[str, Any]:
    record = _assessment(context, rule, "unknown", 0, "applicability evaluation", 0, "unavailable")
    record["execution"] = "skipped"
    record["applicability"] = "not_applicable"
    record["reason"] = reason
    record["scope"].update(
        population="unknown",
        measurement_basis="unavailable",
        evaluated_count=0,
        empty_population="not_applicable",
    )
    return record


def _within(value: int, params: dict[str, Any]) -> bool:
    return (params.get("minimum") is None or value >= params["minimum"]) and (
        params.get("maximum") is None or value <= params["maximum"]
    )


def _coerce_bound(bound: Any, observed: Any) -> Any:
    if isinstance(observed, (datetime,)):
        return datetime.fromisoformat(bound)
    if isinstance(observed, Decimal):
        return Decimal(str(bound))
    if isinstance(observed, (int, float)):
        return type(observed)(bound)
    return bound


def _assess_table(
    table: pa.Table,
    rules: list[QualityRule],
    context: AssessmentContext,
    configuration: dict[str, Any],
) -> list[dict[str, Any]]:
    outputs = []
    for rule in rules:
        if rule.kind == "parsing_errors":
            outputs.append(
                _unknown(context, rule, "Parquet does not retain source parse diagnostics.")
            )
            continue
        if rule.kind not in {
            "required",
            "missing_threshold",
            "unique",
            "allowed_values",
            "numeric_range",
            "pattern",
            "type",
        }:
            outputs.append(
                _unknown(context, rule, f"Rule kind {rule.kind} is unsupported for Silver values.")
            )
            continue
        if not rule.target or rule.target not in table.column_names:
            outputs.append(_unknown(context, rule, "Target field is absent from Parquet schema."))
            continue
        values = table[rule.target].combine_chunks()
        row_count = table.num_rows
        params = rule.parameters
        if rule.kind in {"required", "missing_threshold"}:
            missing_mask = _COMPUTE.is_null(values)
            if pa.types.is_string(values.type) or pa.types.is_large_string(values.type):
                missing_mask = _COMPUTE.or_(missing_mask, _COMPUTE.equal(values, ""))
            missing = (
                _COMPUTE.sum(
                    _COMPUTE.cast(_COMPUTE.fill_null(missing_mask, True), pa.int64())
                ).as_py()
                or 0
            )
            passed = (
                missing == 0
                if rule.kind == "required"
                else (missing / row_count if row_count else 0) <= params.get("max_ratio", 0)
            )
            outputs.append(
                _assessment(
                    context,
                    rule,
                    "pass" if passed else "fail",
                    row_count,
                    "Arrow null count over the complete column.",
                    row_count,
                    "exact",
                    missing,
                )
            )
            continue
        if rule.kind == "unique":
            if row_count > configuration.get("max_unique_rows", 1_000_000):
                outputs.append(_unknown(context, rule, "Uniqueness row budget exceeded."))
                continue
            failed = row_count - _COMPUTE.count_distinct(values, mode="all").as_py()
            outputs.append(
                _assessment(
                    context,
                    rule,
                    "pass" if failed == 0 else "fail",
                    row_count,
                    "Exact Arrow count_distinct over the complete column.",
                    row_count,
                    "exact",
                    failed,
                )
            )
            continue
        if rule.kind == "allowed_values":
            valid = _COMPUTE.is_in(
                values, value_set=pa.array(params.get("values", []), type=values.type)
            )
        elif rule.kind in {"numeric_range", "temporal_range"}:
            lower = params.get("minimum")
            upper = params.get("maximum")
            if pa.types.is_date(values.type) or pa.types.is_timestamp(values.type):
                sample_value = next((v.as_py() for v in values if v.is_valid), None)
                if sample_value is None:
                    outputs.append(
                        _unknown(context, rule, "Range population has no nonnull values.")
                    )
                    continue
                lower = _coerce_bound(lower, sample_value) if lower is not None else None
                upper = _coerce_bound(upper, sample_value) if upper is not None else None
            valid = _COMPUTE.and_(
                _COMPUTE.greater_equal(values, lower)
                if lower is not None
                else pa.array([True] * row_count),
                _COMPUTE.less_equal(values, upper)
                if upper is not None
                else pa.array([True] * row_count),
            )
        elif rule.kind == "pattern":
            valid = _COMPUTE.match_substring_regex(values, params.get("pattern", "(?!)"))
        else:
            expected = params.get("type")
            predicates = {
                "string": pa.types.is_string,
                "integer": pa.types.is_integer,
                "number": lambda t: (
                    pa.types.is_integer(t) or pa.types.is_floating(t) or pa.types.is_decimal(t)
                ),
                "boolean": pa.types.is_boolean,
                "date": pa.types.is_date,
                "timestamp": pa.types.is_timestamp,
            }
            passed = predicates.get(expected if isinstance(expected, str) else "", lambda _: False)(
                values.type
            )
            outputs.append(
                _assessment(
                    context,
                    rule,
                    "pass" if passed else "fail",
                    1,
                    "Arrow field type inspection.",
                    row_count,
                    "exact",
                    0 if passed else 1,
                )
            )
            continue
        invalid = _COMPUTE.and_(
            _COMPUTE.invert(_COMPUTE.fill_null(valid, True)),
            _COMPUTE.invert(_COMPUTE.is_null(values)),
        )
        failure_count = _COMPUTE.sum(_COMPUTE.cast(invalid, pa.int64())).as_py() or 0
        indices = (
            _COMPUTE.indices_nonzero(invalid)
            .slice(0, configuration.get("max_violations", 20))
            .to_pylist()
            if failure_count
            else []
        )
        samples = [{"row": index + 1, "value": values[index].as_py()} for index in indices]
        outputs.append(
            _assessment(
                context,
                rule,
                "pass" if failure_count == 0 else "fail",
                row_count,
                "Bounded Arrow vector evaluation over the complete column.",
                row_count,
                "exact",
                failure_count,
            )
        )
        if samples:
            outputs[-1]["_violations"] = samples
    return outputs


def _persist(
    registry: Any, connection_factory: Any, asset: Any, target: Any, payload: dict[str, Any]
) -> dict[str, Any]:
    execution_id = uuid4()
    asset_id, location_id = uuid4(), uuid4()
    for assessment in payload["assessments"]:
        assessment["evidence_refs"] = [f"asset:{asset_id}"]
        SchemaRegistry().validate(_ASSESSMENT, assessment)
    artifact_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(artifact_bytes).hexdigest()
    kind = payload.get("kind", "silver_quality")
    rel = f"{kind.replace('_', '-')}/{execution_id}.json"
    remote = target.storage_type == "object_storage"
    path = None if remote else resolve_local_path(target, rel, allow_missing=True)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(artifact_bytes)
            stream.flush()
    staged = create_staging_file(target) if remote else None
    if staged is not None:
        with staged.path.open("wb") as stream:
            stream.write(artifact_bytes)
            stream.flush()
    completed = datetime.now(UTC)
    try:
        with connection_factory() as connection, connection.begin():
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    **({"dataset_ref": str(asset.dataset_id)} if asset.dataset_id else {}),
                    "role": "supporting_evidence",
                    "original_filename": f"{execution_id}.json",
                    "media_type": "application/json",
                    "byte_size": len(artifact_bytes),
                    "integrity": (
                        {"status": "unverified", "verification_scope": "none"}
                        if remote
                        else {
                            "status": "verified",
                            "verification_scope": "full_content",
                            "observed_sha256": digest,
                            "observed_byte_size": len(artifact_bytes),
                            "verified_at": completed.isoformat(),
                            "verification_evidence_ref": f"quality:{execution_id}",
                        }
                    ),
                    "provenance_refs": [f"asset:{asset.id}", f"quality:{execution_id}"],
                    "relationships": [{"type": "parent", "asset_ref": str(asset.id)}],
                    "state": "staging" if remote else "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(asset_id),
                    "storage_ref": str(target.id),
                    "relative_path": rel,
                    "availability": "available",
                    "integrity_status": "unverified" if remote else "verified",
                    **(
                        {}
                        if remote
                        else {
                            "verification": {
                                "observed_sha256": digest,
                                "observed_byte_size": len(artifact_bytes),
                                "verified_at": completed.isoformat(),
                                "evidence_ref": f"quality:{execution_id}",
                            }
                        }
                    ),
                },
            )
        if remote and staged is not None:
            finalize_staged_asset(
                registry,
                connection_factory,
                asset_id=asset_id,
                location_id=location_id,
                staged=staged,
            )
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        if staged is not None and staged.path.exists():
            discard_staged_file(target, staged)
        raise
    return {
        "assessment_asset_id": str(asset_id),
        "assessment_location_id": str(location_id),
        "relative_path": rel,
        "sha256": digest,
        "asset_id": payload["asset_id"],
        "input_asset_id": payload["input_asset_id"],
        "input_sha256": payload["input_sha256"],
        "fingerprint": payload["fingerprint"],
        "integration_execution_id": payload.get("integration_execution_id"),
        "integration_configuration_sha256": payload.get("integration_configuration_sha256"),
        "dependency_fingerprint": payload.get("dependency_fingerprint"),
        "evaluation_coverage": payload.get("evaluation_coverage"),
        "kind": payload.get("kind", "silver_quality"),
        "assessments": payload["assessments"],
        "result": "unknown"
        if any(a["result"] == "unknown" for a in payload["assessments"])
        else "fail"
        if any(a["result"] == "fail" for a in payload["assessments"])
        else "pass",
    }
