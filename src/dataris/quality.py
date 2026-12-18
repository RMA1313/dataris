"""Incremental configurable quality evaluation with portable evidence."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator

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
    max_unique_values: int = 1_000_000,
    violation_sink: list[dict[str, Any]] | None = None,
    cancellation_check: Any = None,
) -> list[dict[str, Any]]:
    """Evaluate applicable field rules in one bounded-memory sequential scan."""
    if min(max_violations, max_unique_values) < 0 or min(max_scan_rows, max_scan_bytes) < 1:
        raise ValueError("assessment limits are invalid")
    source = Path(path)
    discovery_result = discovery_result or discover(source)
    table = next(
        (item for item in discovery_result.get("structures", []) if item.get("fields") is not None),
        None,
    )
    fields = {item["name"]: item for item in (table or {}).get("fields", [])}
    fmt = discovery_result.get("detected_format")
    supported = table is not None and fmt in {"csv", "tsv", "jsonl"}
    rules_by_index: dict[int, QualityRule] = {}
    for i, rule in enumerate(rules):
        if (
            rule.kind in SUPPORTED_RULES
            and supported
            and rule.target in fields
            and rule.kind
            not in {
                "structural_validity",
                "schema_conformity",
                "parsing_errors",
                "file_integrity",
                "record_count",
            }
        ):
            rules_by_index[i] = rule

    aggregates = {
        i: _Aggregate(rule, max_violations, max_unique_values) for i, rule in rules_by_index.items()
    }
    evaluated_rows = 0
    scan_complete = False
    scan_limited = False
    if aggregates:
        rows, scan_state = _iter_records(
            source, discovery_result, max_scan_rows, max_scan_bytes, cancellation_check
        )
        for row_number, record in enumerate(rows, 1):
            if cancellation_check is not None and row_number % 256 == 1:
                cancellation_check()
            evaluated_rows += 1
            for aggregate in aggregates.values():
                target = aggregate.rule.target
                if target is not None:
                    aggregate.consume(record.get(target), row_number)
        scan_complete, scan_limited = scan_state()

    reference = evidence_ref or "discovery:" + str(
        discovery_result.get("input", {}).get("sha256", "unknown")
    )
    result = []
    for index, rule in enumerate(rules):
        aggregate = aggregates.get(index)
        record = _evaluate(
            rule,
            context,
            discovery_result,
            table,
            aggregate,
            evaluated_rows,
            scan_complete,
            scan_limited,
            reference,
            max_violations,
            source,
        )
        result.append(record)
        if record.pop("_violations", None):
            evidence = record.pop("_bounded_violations")
            if violation_sink is not None:
                violation_sink.append({"assessment_ref": rule.rule_ref, "violations": evidence})
            record["evidence_refs"] = [reference]
    return result


def assess_registered_asset(
    registry: Any,
    connection_factory: Any,
    *,
    asset_id: Any,
    rules: list[QualityRule],
    context: AssessmentContext,
    temporary_root: Path,
    location_id: Any = None,
    allowed_storage_ids: set[Any] | None = None,
    max_bytes: int = 256 * 1024 * 1024,
    max_disk_bytes: int | None = None,
    **options: Any,
) -> list[dict[str, Any]]:
    """Assess an authorized registered asset using bounded integrity-checked materialization."""
    from dataris.storage_backends import open_registered_asset

    resolved = open_registered_asset(
        registry,
        connection_factory,
        asset_id=asset_id,
        location_id=location_id,
        allowed_storage_ids=allowed_storage_ids,
    )
    with resolved.materialize(
        temporary_root=temporary_root,
        max_bytes=max_bytes,
        max_disk_bytes=max_disk_bytes if max_disk_bytes is not None else max_bytes,
    ) as path:
        return assess(path, rules, context, **options)


class _Aggregate:
    def __init__(self, rule: QualityRule, max_violations: int, max_unique_values: int):
        self.rule = rule
        self.max_violations = max_violations
        self.max_unique_values = max_unique_values
        self.evidence: list[dict[str, Any]] = []
        self.failures = 0
        self.count = 0
        self.missing = 0
        self.unique: set[str] = set()
        self.unique_exhausted = False

    def consume(self, value: Any, row_number: int) -> None:
        self.count += 1
        missing = value in (None, "")
        self.missing += missing
        kind = self.rule.kind
        if kind == "missing_threshold":
            # The final ratio is evaluated once the denominator is known.
            return
        if kind == "unique":
            key = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
            if key in self.unique:
                passed = False
            elif len(self.unique) < self.max_unique_values:
                self.unique.add(key)
                passed = True
            else:
                self.unique_exhausted = True
                return
        else:
            passed = _check(kind, value, self.rule.parameters)
        if not passed:
            self.failures += 1
            if len(self.evidence) < self.max_violations:
                self.evidence.append({"row": row_number, "value": value})

    def finalize(self) -> None:
        if (
            self.rule.kind == "missing_threshold"
            and self.count
            and self.missing / self.count > self.rule.parameters.get("max_ratio", 0.0)
        ):
            self.failures = 1
            if self.evidence and self.max_violations:
                self.evidence[0] = {"missing_count": self.missing, "row_count": self.count}
            elif self.max_violations:
                self.evidence.append({"missing_count": self.missing, "row_count": self.count})


def _evaluate(
    rule: QualityRule,
    context: AssessmentContext,
    discovery_result: dict[str, Any],
    table: dict[str, Any] | None,
    aggregate: _Aggregate | None,
    evaluated_rows: int,
    scan_complete: bool,
    scan_limited: bool,
    evidence_ref: str,
    max_violations: int,
    source: Path,
) -> dict[str, Any]:
    kind, params = rule.kind, rule.parameters
    outcome = discovery_result.get("outcome")
    fields = {item["name"]: item for item in (table or {}).get("fields", [])}
    tabular = table is not None and discovery_result.get("detected_format") in {
        "csv",
        "tsv",
        "jsonl",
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
        or tabular
        and (rule.target is None or rule.target in fields)
    )
    execution, result, reason = "succeeded", "unknown", None
    scope: dict[str, Any] = {
        "unit": "records",
        "population": "unknown",
        "measurement_basis": "unavailable",
        "measurement_method": "bounded streaming scan",
    }
    violations: list[dict[str, Any]] = []
    if not applicable:
        execution, reason = "skipped", "Rule is unsupported or has no applicable structure."
        scope.update(
            measurement_method="applicability evaluation",
            evaluated_count=0,
            empty_population="not_applicable",
        )
    elif kind == "structural_validity":
        result = (
            "pass"
            if outcome == "complete"
            else "fail"
            if outcome in {"failed", "incomplete"}
            else "unknown"
        )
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
        errors = discovery_result.get("warnings", [])
        if kind == "schema_conformity" and params.get("schema") is None:
            execution, reason = "skipped", "Schema conformity requires a supplied schema."
            scope.update(
                unit="files",
                measurement_method="schema availability check",
                evaluated_count=0,
                empty_population="not_applicable",
            )
        else:
            if kind == "schema_conformity":
                try:
                    schema = params["schema"]
                    if not isinstance(schema, dict) or not isinstance(schema.get("$id"), str):
                        raise ValueError
                    SchemaRegistry({"inline.schema.json": schema}).validator(
                        schema["$id"]
                    ).validate(_parse_document(source, discovery_result))
                except Exception:
                    errors = [*errors, {"kind": "schema_violation"}]
            count = sum(e.get("kind") in {"parse_error", "schema_violation"} for e in errors)
            result = "fail" if count else "pass" if outcome == "complete" else "unknown"
            scope.update(
                unit="files",
                population="full" if outcome == "complete" else "unknown",
                measurement_basis="exact" if outcome == "complete" else "unavailable",
                measurement_method="discovery and schema validation",
                evaluated_count=1,
            )
            if count:
                violations.append({"count": count, "kind": "validation_error"})
            elif result == "unknown":
                reason = "Discovery or schema evaluation was incomplete."
    elif kind == "file_integrity":
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        expected = params.get("sha256", discovery_result.get("input", {}).get("sha256"))
        result = "pass" if digest == expected else "fail"
        scope.update(
            unit="files",
            population="full",
            measurement_basis="exact",
            measurement_method="SHA-256 digest comparison",
            evaluated_count=1,
        )
        if result == "fail":
            violations.append({"expected_sha256": expected, "observed_sha256": digest})
    elif kind == "record_count":
        count = (table or {}).get("row_count", {}).get("value")
        status = (table or {}).get("row_count", {}).get("status")
        if count is not None and status in {"exact", "declared"}:
            result = "pass" if _within(count, params) else "fail"
            scope.update(
                unit="records",
                population="full",
                measurement_basis="exact" if status == "exact" else "estimated",
                measurement_method="discovery row count",
                evaluated_count=1,
                measured_value=count,
            )
            if result == "fail":
                violations.append({"observed_count": count})
        else:
            reason = "Exact or declared record count is unavailable."
    elif rule.target is None or rule.target not in fields:
        execution, reason = "skipped", "Target field is absent from discovered schema."
        scope.update(
            unit="field values",
            measurement_method="discovery schema lookup",
            evaluated_count=0,
            empty_population="not_applicable",
        )
    else:
        aggregate = aggregate or _Aggregate(rule, max_violations, 0)
        aggregate.finalize()
        scope.update(
            unit="field values",
            population="full" if scan_complete else "sampled" if evaluated_rows else "unknown",
            measurement_basis="exact"
            if scan_complete
            else "sampled"
            if evaluated_rows
            else "unavailable",
            evaluated_count=aggregate.count,
            violation_count=aggregate.failures,
        )
        if scope["population"] == "sampled":
            scope.update(sampling_method="sequential_prefix", sample_size=aggregate.count)
        if kind == "missing_threshold":
            scope.update(
                measured_value=aggregate.missing / aggregate.count if aggregate.count else None,
                denominator=aggregate.count,
                threshold=params.get("max_ratio"),
            )
        if aggregate.evidence:
            violations = aggregate.evidence
        if aggregate.failures:
            result = "fail"
        elif kind == "unique" and (not scan_complete or aggregate.unique_exhausted):
            result = "unknown"
        elif scan_complete:
            result = "pass"
        else:
            result = "unknown"
        if kind == "unique" and not scan_complete:
            reason = "Sample observations cannot establish full-population uniqueness."
        elif result == "unknown":
            reason = (
                "Exact evaluation was not completed within the configured scan or state budget."
            )
            if aggregate.unique_exhausted:
                reason = (
                    "Exact uniqueness state limit was reached; "
                    "full-population uniqueness is unknown."
                )
    if result == "unknown" and reason is None:
        reason = "The available evidence cannot establish complete conformity."
    evidence_refs = [evidence_ref] if execution == "succeeded" else []
    if violations and execution == "succeeded":
        evidence_refs = [evidence_ref]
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
        "evidence_refs": evidence_refs,
    }
    if reason:
        record["reason"] = reason
    if violations:
        record["reason"] = (
            f"{len(violations)} bounded violation example(s) are available "
            "in the referenced assessment evidence."
        )
        record["_violations"] = True
        record["_bounded_violations"] = violations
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
        }.get(expected if isinstance(expected, str) else "", lambda _: False)(value)
    if kind == "allowed_values":
        allowed = params.get("values", [])
        return isinstance(allowed, list) and value in allowed
    if kind == "pattern":
        pattern = params.get("pattern")
        try:
            return (
                isinstance(value, str)
                and isinstance(pattern, str)
                and re.search(pattern, value) is not None
            )
        except re.error:
            return False
    if kind == "numeric_range":
        try:
            return _within(float(value), params)
        except (TypeError, ValueError):
            return False
    if kind == "temporal_range":
        return isinstance(value, str) and _within(value, params)
    return False


def _within(value: Any, params: dict[str, Any]) -> bool:
    minimum, maximum = params.get("minimum"), params.get("maximum")
    return (minimum is None or value >= minimum) and (maximum is None or value <= maximum)


def _iter_records(
    path: Path,
    discovery_result: dict[str, Any],
    max_rows: int,
    max_bytes: int,
    cancellation_check: Any = None,
) -> tuple[Iterator[dict[str, Any]], Any]:
    table = next(
        (item for item in discovery_result.get("structures", []) if "fields" in item), None
    )
    fmt = discovery_result.get("detected_format")
    if table is None or fmt not in {"csv", "tsv", "jsonl"}:
        return iter(()), lambda: (False, False)
    fields = [f["name"] for f in table["fields"]]

    def rows() -> Iterator[dict[str, Any]]:
        nonlocal_complete[0] = True
        used = count = 0
        if fmt == "jsonl":
            stream = path.open(encoding="utf-8-sig")
            try:
                for line in stream:
                    if not line.strip():
                        continue
                    if cancellation_check is not None and count % 256 == 0:
                        cancellation_check()
                    size = len(line.encode("utf-8"))
                    if count >= max_rows or used + size > max_bytes:
                        nonlocal_complete[0] = False
                        nonlocal_limited[0] = True
                        return
                    used += size
                    count += 1
                    value = json.loads(line)
                    if not isinstance(value, dict):
                        nonlocal_complete[0] = False
                        return
                    yield value
            finally:
                stream.close()
        else:
            stream = path.open(encoding=table.get("encoding", "utf-8-sig"), newline="")
            try:
                reader = csv.reader(stream, delimiter=table.get("delimiter", ","), strict=True)
                for _ in range(table.get("skipped_rows", 0)):
                    next(reader, None)
                if table.get("header"):
                    next(reader, None)
                for row in reader:
                    if cancellation_check is not None and count % 256 == 0:
                        cancellation_check()
                    size = sum(len(item.encode("utf-8")) for item in row) + max(0, len(row) - 1)
                    if count >= max_rows or used + size > max_bytes:
                        nonlocal_complete[0] = False
                        nonlocal_limited[0] = True
                        return
                    used += size
                    count += 1
                    if len(row) != len(fields):
                        nonlocal_complete[0] = False
                        return
                    yield dict(zip(fields, row, strict=True))
            finally:
                stream.close()
        nonlocal_complete[0] = (
            nonlocal_complete[0]
            and discovery_result.get("outcome") == "complete"
            and count == (table.get("row_count", {}).get("value") or count)
        )

    nonlocal_complete = [False]
    nonlocal_limited = [False]
    iterator = rows()
    return iterator, lambda: (nonlocal_complete[0], nonlocal_limited[0])


def _parse_document(path: Path, discovery_result: dict[str, Any]) -> Any:
    if path.suffix.lower() == ".json":
        return json.loads(path.read_text(encoding="utf-8-sig"))
    if path.suffix.lower() == ".jsonl":
        with path.open(encoding="utf-8-sig") as stream:
            return [json.loads(line) for line in stream if line.strip()]
    return []
