"""Small configurable rule runner producing authoritative quality evidence."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dataris.discovery import discover
from dataris.validation import SchemaRegistry


@dataclass(frozen=True)
class QualityRule:
    """A supported declarative check; parameters are specific to its rule kind."""

    rule_ref: str
    kind: str
    target: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    version: str = "1"


@dataclass(frozen=True)
class AssessmentContext:
    subject_kind: str
    subject_id: str
    subject_version: str
    policy_ref: str
    policy_version: str


SUPPORTED_RULES = frozenset(
    {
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
        "parsing_errors",
        "file_integrity",
    }
)


def assess(
    path: str | Path,
    rules: list[QualityRule],
    context: AssessmentContext,
    *,
    discovery_result: dict[str, Any] | None = None,
    evidence_ref: str | None = None,
    max_violations: int = 20,
    max_scan_rows: int = 1_000_000,
    max_scan_bytes: int = 256 * 1024 * 1024,
) -> list[dict[str, Any]]:
    """Evaluate checks, bounded by row/byte limits, and return per-rule contract evidence."""
    if max_violations < 0 or max_scan_rows < 1 or max_scan_bytes < 1:
        raise ValueError("assessment limits are invalid")
    source = Path(path)
    discovery_result = discovery_result or discover(source)
    table = next(
        (item for item in discovery_result.get("structures", []) if item.get("fields") is not None),
        None,
    )
    records, scan_complete = _read_records(source, discovery_result, max_scan_rows, max_scan_bytes)
    reference = evidence_ref or "discovery:" + str(
        discovery_result.get("input", {}).get("sha256", "unknown")
    )
    return [
        _evaluate(
            rule,
            context,
            discovery_result,
            table,
            records,
            scan_complete,
            reference,
            max_violations,
        )
        for rule in rules
    ]


def _evaluate(
    rule: QualityRule,
    context: AssessmentContext,
    discovery_result: dict[str, Any],
    table: dict[str, Any] | None,
    records: list[dict[str, Any]],
    scan_complete: bool,
    evidence_ref: str,
    max_violations: int,
) -> dict[str, Any]:
    kind, params = rule.kind, rule.parameters
    outcome = discovery_result.get("outcome")
    tabular_supported = table is not None and discovery_result.get("detected_format") in {
        "csv",
        "tsv",
    }
    applicable = kind in SUPPORTED_RULES and (
        kind
        in {
            "structural_validity",
            "schema_conformity",
            "parsing_errors",
            "file_integrity",
            "record_count",
        }
        or tabular_supported
    )
    execution, result, reason = "succeeded", "unknown", None
    population = "full" if scan_complete else "sampled"
    evaluated = len(records)
    violations: list[dict[str, Any]] = []
    passed = 0
    scope: dict[str, Any] = {
        "unit": "records",
        "population": population,
        "measurement_basis": "exact" if scan_complete else "sampled",
        "measurement_method": "bounded streaming scan" if records else "discovery evidence",
    }
    limitations: list[str] = []
    fields = {field["name"]: field for field in (table or {}).get("fields", [])}
    target = rule.target
    if not applicable:
        execution, reason = "skipped", "Rule is unsupported or has no applicable structure."
        scope.update(
            unit="records",
            population="unknown",
            measurement_basis="unavailable",
            measurement_method="applicability evaluation",
            evaluated_count=0,
        )
    elif kind == "structural_validity":
        result = (
            "pass"
            if outcome == "complete"
            else "fail"
            if outcome in {"failed", "incomplete"}
            else "unknown"
        )
        evaluated, passed = 1, int(result == "pass")
        scope.update(
            unit="files",
            population="full",
            measurement_basis="exact",
            measurement_method="discovery parser outcome",
            evaluated_count=1,
        )
        if result == "unknown":
            reason = "Discovery did not establish complete structural validity."
    elif kind in {"parsing_errors", "schema_conformity"}:
        schema = params.get("schema")
        if kind == "schema_conformity" and schema is None:
            execution, reason = "skipped", "Schema conformity requires a supplied schema."
            scope.update(
                unit="files",
                population="unknown",
                measurement_basis="unavailable",
                measurement_method="schema availability check",
            )
        else:
            errors = discovery_result.get("warnings", [])
            if kind == "schema_conformity":
                try:
                    if not isinstance(schema, dict) or not isinstance(schema.get("$id"), str):
                        raise ValueError("schema requires a valid $id")
                    SchemaRegistry({"inline.schema.json": schema}).validator(
                        schema["$id"]
                    ).validate(
                        _parse_document(
                            Path(discovery_result.get("input", {}).get("name", "")), records
                        )
                    )
                except Exception:
                    errors = [*errors, {"kind": "schema_violation"}]
            count = sum(
                1 for error in errors if error.get("kind") in {"parse_error", "schema_violation"}
            )
            result, passed = (
                (
                    "pass"
                    if count == 0 and outcome == "complete"
                    else "fail"
                    if count
                    else "unknown"
                ),
                int(count == 0 and outcome == "complete"),
            )
            evaluated = 1
            scope.update(
                unit="files",
                population="full" if outcome == "complete" else "unknown",
                measurement_basis="exact" if outcome == "complete" else "unavailable",
                measurement_method="discovery and schema validation",
                evaluated_count=1,
            )
            if result == "unknown":
                reason = "Discovery or schema evaluation was incomplete."
            if count:
                violations.append({"count": count, "kind": "validation_error"})
    elif kind == "file_integrity":
        actual = hashlib.sha256(source.read_bytes()).hexdigest()
        expected = params.get("sha256", discovery_result.get("input", {}).get("sha256"))
        valid = actual == expected
        result, passed, evaluated = ("pass" if valid else "fail"), int(valid), 1
        scope.update(
            unit="files",
            population="full",
            measurement_basis="exact",
            measurement_method="SHA-256 digest comparison",
            evaluated_count=1,
        )
        if not valid:
            violations.append({"expected_sha256": expected, "observed_sha256": actual})
    elif kind == "record_count":
        count = (table or {}).get("row_count", {}).get("value")
        status = (table or {}).get("row_count", {}).get("status")
        if count is not None and status in {"exact", "declared"}:
            valid = _within(count, params)
            result, passed, evaluated = ("pass" if valid else "fail"), int(valid), 1
            scope.update(
                unit="records",
                population="full",
                measurement_basis="exact" if status == "exact" else "estimated",
                measurement_method="discovery row count",
                evaluated_count=1,
                measured_value=count,
            )
            if not valid:
                violations.append({"observed_count": count})
        else:
            reason = "Exact or declared record count is unavailable."
    elif target is None or target not in fields:
        execution, reason = "skipped", "Target field is absent from discovered schema."
        scope.update(
            unit="field values",
            population="unknown",
            measurement_basis="unavailable",
            measurement_method="discovery schema lookup",
            evaluated_count=0,
        )
    else:
        values = [row.get(target) for row in records]
        nonmissing = [value for value in values if value not in (None, "")]
        if kind == "missing_threshold":
            missing_count = sum(value in (None, "") for value in values)
            ratio = missing_count / len(values) if values else 0.0
            checks = [ratio <= params.get("max_ratio", 0.0)] * len(values)
        else:
            checks = [_check(kind, value, params) for value in values]
        if kind == "unique":
            seen: set[str] = set()
            checks = []
            for value in values:
                key = json.dumps(value, sort_keys=True, default=str)
                checks.append(key not in seen)
                seen.add(key)
        failures = [
            (index, value)
            for index, (value, passed_item) in enumerate(zip(values, checks, strict=True))
            if not passed_item
        ]
        passed = len(checks) - len(failures)
        violations = [
            {"row": index + 1, "value": value} for index, value in failures[:max_violations]
        ]
        scope.update(
            unit="field values",
            evaluated_count=len(values),
            violation_count=len(failures),
            sample_size=len(values),
        )
        if kind == "missing_threshold":
            measured = (len(values) - len(nonmissing)) / len(values) if values else None
            scope.update(
                measured_value=measured, denominator=len(values), threshold=params.get("max_ratio")
            )
        if failures:
            result = "fail"
        elif scan_complete:
            result = "pass"
        else:
            result = "unknown"
            reason = "Sampled or bounded evidence cannot prove complete conformity."
            limitations.append("Only the evaluated prefix was checked.")
        if kind == "unique" and not scan_complete and result != "fail":
            result, reason = (
                "unknown",
                "Sample observations cannot establish full-population uniqueness.",
            )
    evidence = [] if execution != "succeeded" else [evidence_ref]
    if violations and len(evidence_ref) + 1:
        # The contract deliberately keeps violation payloads external and portable by reference.
        evidence = [evidence_ref]
    record: dict[str, Any] = {
        "contract_version": "1.0",
        "assessment_id": str(uuid.uuid4()),
        "subject": {
            "kind": context.subject_kind,
            "id": context.subject_id,
            "version": context.subject_version,
        },
        "rule_ref": rule.rule_ref,
        "rule_version": rule.version,
        "policy_ref": context.policy_ref,
        "policy_version": context.policy_version,
        "evaluated_at": datetime.now(UTC).isoformat(),
        "execution": execution,
        "applicability": "applicable" if applicable else "not_applicable",
        "result": result,
        "scope": scope,
        "evidence_refs": evidence,
    }
    if execution == "succeeded" and applicable:
        scope.setdefault("evaluated_count", evaluated)
    if execution == "skipped":
        scope.setdefault("evaluated_count", 0)
    if reason:
        record["reason"] = reason
    elif violations:
        record["reason"] = (
            f"{len(violations)} bounded violation example(s) are available in the referenced assessment evidence."
        )
    if limitations:
        record["limitations"] = limitations
    if result in {"pass", "fail"} and "evaluated_count" not in scope:
        scope["evaluated_count"] = evaluated
    return record


def _check(kind: str, value: Any, params: dict[str, Any]) -> bool:
    if kind == "required":
        return value not in (None, "")
    if kind == "missing_threshold":
        return True
    if kind == "type":
        expected = params.get("type")
        return {
            "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
            "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
            "string": lambda x: isinstance(x, str),
            "boolean": lambda x: isinstance(x, bool),
            "object": lambda x: isinstance(x, dict),
            "array": lambda x: isinstance(x, list),
        }.get(expected, lambda _: False)(value)
    if kind == "allowed_values":
        return value in params.get("values", [])
    if kind == "pattern":
        return isinstance(value, str) and re.search(params["pattern"], value) is not None
    if kind == "numeric_range":
        try:
            number = float(value)
        except (TypeError, ValueError):
            return False
        return _within(number, params)
    if kind == "temporal_range":
        return isinstance(value, str) and _within(value, params)
    return False


def _within(value: Any, params: dict[str, Any]) -> bool:
    return ("minimum" not in params or value >= params["minimum"]) and (
        "maximum" not in params or value <= params["maximum"]
    )


def _read_records(
    path: Path, discovery_result: dict[str, Any], max_rows: int, max_bytes: int
) -> tuple[list[dict[str, Any]], bool]:
    table = next(
        (item for item in discovery_result.get("structures", []) if item.get("fields")), None
    )
    if table is None or discovery_result.get("detected_format") not in {"csv", "tsv"}:
        return [], False
    fields = [item["name"] for item in table["fields"]]
    rows: list[dict[str, Any]] = []
    used = 0
    with path.open(encoding=table.get("encoding", "utf-8-sig"), newline="") as stream:
        reader = csv.reader(stream, delimiter=table.get("delimiter", ","), strict=True)
        if table.get("header"):
            next(reader, None)
        complete = True
        for row in reader:
            used += sum(len(item.encode("utf-8")) for item in row)
            if len(rows) >= max_rows or used > max_bytes:
                complete = False
                break
            rows.append(dict(zip(fields, row, strict=False)))
    complete = (
        complete
        and table.get("row_count", {}).get("status") == "exact"
        and len(rows) == table.get("row_count", {}).get("value")
    )
    return rows, complete


def _parse_document(path: Path, records: list[dict[str, Any]]) -> Any:
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8-sig"))
    return records
