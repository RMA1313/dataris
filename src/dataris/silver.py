"""Explicit, bounded structural conversion of CSV assets to analytical Parquet."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import time
import unicodedata
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pint
import pyarrow as pa
import pyarrow.parquet as pq

from dataris.local_storage import StorageAccessError, inspect_file, resolve_local_path
from dataris.registry import RegistryError
from dataris.validation import SchemaRegistry

if TYPE_CHECKING:
    from pathlib import Path

    from dataris.asset_registry import AssetRegistry, StorageRootRecord

_CONFIG = "https://dataris.invalid/schemas/silver-transformation.schema.json"


def _convert(
    value: str | None, rule: dict[str, Any], units: pint.UnitRegistry | None = None
) -> Any:
    if rule.get("trim_whitespace") and value is not None:
        value = value.strip()
    if value is None or value == "" or value in rule.get("null_values", []):
        return None
    semantic = rule.get("semantic")
    if value is not None and semantic:
        original = value
        if semantic.get("unicode_normalization"):
            value = unicodedata.normalize(semantic["unicode_normalization"], value)
        if "mappings" in semantic:
            candidates = [item for item in semantic["mappings"] if item["source"] == value]
            if len(candidates) > 1:
                raise ValueError("ambiguous semantic mapping")
            if candidates:
                if candidates[0]["match_type"] != "exact":
                    raise ValueError("approximate mapping is not applied automatically")
                value = candidates[0].get("concept_id", candidates[0]["target"])
            elif semantic.get("unmapped", "error") == "preserve":
                value = original
            elif semantic.get("unmapped") == "reject":
                raise ValueError("unmapped semantic value")
            else:
                raise ValueError("unmapped semantic value")
        if "source_unit" in semantic:
            if rule["type"] not in {"decimal", "float64"}:
                raise ValueError("unit conversion requires decimal or float64 output")
            if value is None:
                return None
            if units is None:
                units = pint.UnitRegistry()
            magnitude = Decimal(value) if rule["type"] == "decimal" else float(value)
            converted = units.Quantity(magnitude, semantic["source_unit"])
            converted_value = converted.to(semantic["target_unit"]).magnitude
            if rule["type"] == "decimal":
                quantum = Decimal(1).scaleb(-rule["decimal_scale"])
                value = str(Decimal(str(converted_value)).quantize(quantum))
            else:
                value = str(converted_value)
    if value is None:
        return None
    kind = rule["type"]
    if kind == "string":
        return value
    if kind == "boolean":
        normalized = value.casefold()
        if normalized == "true":
            return True
        if normalized == "false":
            return False
        raise ValueError("boolean values require explicit true/false mapping")
    if kind == "int64":
        return int(value)
    if kind == "float64":
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("non-finite number")
        return result
    if kind == "decimal":
        number = Decimal(value)
        precision, scale = rule.get("decimal_precision"), rule.get("decimal_scale")
        if precision is None or scale is None:
            raise ValueError("decimal requires explicit precision and scale")
        quantum = Decimal(1).scaleb(-scale)
        if (
            number.quantize(quantum) != number
            or len(number.quantize(quantum).as_tuple().digits) > precision
        ):
            raise ValueError("decimal exceeds declared precision or scale")
        return number
    if kind == "date":
        return datetime.strptime(value, rule["format"]).date()  # noqa: DTZ007
    if kind == "timestamp":
        parsed = datetime.strptime(value, rule["format"])  # noqa: DTZ007
        if parsed.tzinfo is None:
            raise ValueError("timestamp format must include a timezone")
        return parsed.astimezone(UTC)
    raise ValueError("unsupported type")


def transform_csv(source: Path, destination: Path, configuration: dict[str, Any]) -> dict[str, Any]:
    """Convert a CSV into a schema-enforced Parquet file using bounded record batches."""
    SchemaRegistry().validate(_CONFIG, configuration)
    semantic_rules = [rule["semantic"] for rule in configuration["columns"] if "semantic" in rule]
    if semantic_rules and configuration["kind"] != "silver_semantic_transformation":
        raise ValueError("Semantic rules require semantic transformation kind")
    for semantic in semantic_rules:
        if not all(
            semantic.get(key) for key in ("rule_id", "rule_version", "authority", "provenance")
        ):
            raise ValueError("Semantic rules require identity, version, authority, and provenance")
        if "source_unit" in semantic and not semantic.get("target_unit"):
            raise ValueError("Unit conversions require a target unit")
    if configuration.get("format", "parquet") != "parquet":
        raise ValueError("Only Parquet output is supported")
    before = inspect_file(source)
    rules = configuration["columns"]
    units = (
        pint.UnitRegistry() if any("source_unit" in r.get("semantic", {}) for r in rules) else None
    )
    if len({rule["name"] for rule in rules}) != len(rules):
        raise ValueError("Output column names must be unique")
    types = {
        "string": pa.string(),
        "boolean": pa.bool_(),
        "int64": pa.int64(),
        "float64": pa.float64(),
        "date": pa.date32(),
        "timestamp": pa.timestamp("us", tz="UTC"),
    }
    fields = []
    for rule in rules:
        kind = rule["type"]
        if kind == "decimal":
            if rule.get("decimal_precision") is None or rule.get("decimal_scale") is None:
                raise ValueError("decimal requires explicit precision and scale")
            dtype = pa.decimal128(rule["decimal_precision"], rule["decimal_scale"])
        else:
            dtype = types[kind]
        fields.append(pa.field(rule["name"], dtype, nullable=True))
    schema = pa.schema(fields)
    output = destination.with_name(destination.name + ".tmp-" + uuid4().hex)
    writer = None
    rows = rejected = duplicates = input_rows = converted = unmapped = ambiguous = 0
    approximate = semantic_rejected = 0
    duplicate_policy = configuration.get("duplicate_policy", "preserve")
    seen: set[bytes] | None = set() if duplicate_policy in {"drop_exact", "fail"} else None
    started = time.perf_counter()
    try:
        encoding = configuration.get("encoding", "utf-8")
        with source.open("r", encoding=encoding, newline="") as stream:
            for _ in range(configuration.get("skip_rows", 0)):
                next(stream, None)
            reader = csv.DictReader(stream)
            if reader.fieldnames is None:
                raise ValueError("CSV header is required")
            absent = sorted({rule["source"] for rule in rules} - set(reader.fieldnames))
            if absent:
                raise ValueError("Configured source columns are missing")
            batch_size = configuration.get("batch_size", 65536)
            batch: list[list[Any]] = []
            for record in reader:
                input_rows += 1
                values = []
                try:
                    values = [_convert(record.get(rule["source"]), rule, units) for rule in rules]
                    for rule in rules:
                        semantic = rule.get("semantic", {})
                        value = record.get(rule["source"])
                        if value is None or value in rule.get("null_values", []):
                            continue
                        mappings = semantic.get("mappings", [])
                        if mappings:
                            normalized_value = value
                            if semantic.get("unicode_normalization"):
                                normalized_value = unicodedata.normalize(
                                    semantic["unicode_normalization"], normalized_value
                                )
                            candidates = [
                                item for item in mappings if item["source"] == normalized_value
                            ]
                            if not candidates:
                                unmapped += 1
                            elif len(candidates) == 1 and candidates[0]["match_type"] == "exact":
                                converted += 1
                        if "source_unit" in semantic:
                            converted += 1
                except (ValueError, TypeError, InvalidOperation, OverflowError) as error:
                    if semantic_rules:
                        semantic_rejected += 1
                    if "unmapped" in str(error):
                        unmapped += 1
                    if "ambiguous" in str(error):
                        ambiguous += 1
                    if "approximate" in str(error):
                        approximate += 1
                    if configuration.get("invalid_records", "fail") == "fail":
                        raise ValueError(
                            f"Invalid record at CSV row {rows + rejected + 2}"
                        ) from None
                    rejected += 1
                    continue
                if seen is not None:
                    key = json.dumps(
                        [str(item) if item is not None else None for item in values],
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode()
                    if key in seen:
                        if duplicate_policy == "fail":
                            raise ValueError("Duplicate output record")
                        duplicates += 1
                        continue
                    if len(seen) >= configuration.get("duplicate_tracking_limit", 1000000):
                        raise ValueError("Duplicate tracking limit exceeded")
                    seen.add(key)
                batch.append(values)
                if len(batch) >= batch_size:
                    table = pa.Table.from_pylist(
                        [dict(zip((f.name for f in fields), row, strict=True)) for row in batch],
                        schema=schema,
                    )
                    if writer is None:
                        writer = pq.ParquetWriter(output, schema, compression="zstd")
                    writer.write_table(table)
                    rows += len(batch)
                    batch.clear()
            if batch or writer is None:
                table = pa.Table.from_pylist(
                    [dict(zip((f.name for f in fields), row, strict=True)) for row in batch],
                    schema=schema,
                )
                if writer is None:
                    writer = pq.ParquetWriter(output, schema, compression="zstd")
                writer.write_table(table)
                rows += len(batch)
        writer.close()
        writer = None
        if inspect_file(source).observed_sha256 != before.observed_sha256:
            raise StorageAccessError("Source bytes changed during transformation")
        after = inspect_file(output)
        os.link(output, destination)
        output.unlink()
        return {
            "input_sha256": before.observed_sha256,
            "input_byte_size": before.observed_byte_size,
            "output_sha256": after.observed_sha256,
            "output_byte_size": after.observed_byte_size,
            "input_rows": input_rows,
            "output_rows": rows,
            "rejected_rows": rejected,
            "duplicate_rows": duplicates,
            "semantic_converted_values": converted,
            "semantic_unmapped_values": unmapped,
            "semantic_ambiguous_values": ambiguous,
            "semantic_approximate_values": approximate,
            "semantic_rejected_values": semantic_rejected,
            "altered_rows": rejected + duplicates,
            "schema": [
                {"name": f.name, "type": str(f.type), "nullable": f.nullable} for f in schema
            ],
            "elapsed_seconds": time.perf_counter() - started,
        }
    except Exception:
        if writer is not None:
            writer.close()
        output.unlink(missing_ok=True)
        raise


def execute_silver(
    registry: AssetRegistry,
    connection_factory: Any,
    *,
    asset_id: UUID,
    output_storage_id: UUID,
    configuration: dict[str, Any],
) -> dict[str, Any]:
    """Transform a verified registered CSV and register a distinct immutable derived asset."""
    SchemaRegistry().validate(_CONFIG, configuration)
    with connection_factory() as connection:
        asset = registry.get_asset(connection, asset_id)
        locations = registry.list_locations(connection, asset_id)
        target = registry.get_storage_root(connection, output_storage_id)
        roots = {
            str(loc.storage_id): registry.get_storage_root(connection, loc.storage_id)
            for loc in locations
        }
    if asset is None or asset.state != "finalized":
        raise RegistryError("Silver processing requires a finalized registered asset")
    if (
        target is None
        or target.role != "derived_outputs"
        or target.configuration.get("access", {}).get("write") != "allowed"
        or target.configuration.get("access", {}).get("read") != "allowed"
    ):
        raise RegistryError("Output storage root must permit verified derived output")
    selected = None
    for location in locations:
        root: StorageRootRecord | None = roots[str(location.storage_id)]
        if (
            root is None
            or root.configuration.get("access", {}).get("read") != "allowed"
            or location.availability != "available"
            or location.integrity_status != "verified"
        ):
            continue
        path = resolve_local_path(root, location.relative_path)
        observed = inspect_file(path)
        if (
            observed.observed_sha256 == asset.integrity.get("observed_sha256")
            and observed.observed_byte_size == asset.byte_size
        ):
            selected = path
            break
    if selected is None:
        raise StorageAccessError("No intact readable input location")
    output_probe = resolve_local_path(
        target, f"silver/.write-probe-{uuid4().hex}", allow_missing=True
    )
    output_probe.parent.mkdir(parents=True, exist_ok=True)
    probe = output_probe.with_suffix(".tmp")
    try:
        with probe.open("xb") as stream:
            stream.write(b"")
        probe.unlink()
    except OSError as error:
        probe.unlink(missing_ok=True)
        raise StorageAccessError("Output storage root is not writable") from error
    fingerprint_payload = {
        "operation": "silver-semantic-v2"
        if configuration.get("kind") == "silver_semantic_transformation"
        else "silver-structural-v2",
        "input_asset": str(asset_id),
        "input_sha256": asset.integrity["observed_sha256"],
        "configuration": configuration,
        "pyarrow": pa.__version__,
    }
    fingerprint = hashlib.sha256(
        json.dumps(fingerprint_payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    config_identity = hashlib.sha256(
        json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    with connection_factory() as connection:
        reusable = registry.find_reusable_processing_execution(
            connection,
            asset_id=asset_id,
            fingerprint=fingerprint,
            configuration_identity=config_identity,
        )
    if reusable is not None:
        for reference in reusable["evidence_refs"]:
            with connection_factory() as connection:
                evidence_root = registry.get_storage_root(connection, UUID(reference["storage_id"]))
            if evidence_root is None:
                break
            try:
                existing = inspect_file(
                    resolve_local_path(evidence_root, reference["relative_path"])
                )
                if existing.observed_sha256 != reference["sha256"]:
                    break
            except (OSError, StorageAccessError):
                break
        else:
            if reusable["evidence_refs"]:
                return {
                    "execution_id": reusable["id"],
                    "asset_id": asset_id,
                    "output_asset_id": UUID(reusable["evidence_refs"][0]["asset_id"]),
                    "status": reusable["status"],
                    "reused": True,
                    "result": reusable["result"],
                    "evidence_artifacts": reusable["evidence_refs"],
                }
    execution_id = uuid4()
    started = datetime.now(UTC)
    registry.start_processing_execution(
        connection_factory,
        execution_id=execution_id,
        asset_id=asset_id,
        configuration_identity=config_identity,
        fingerprint=fingerprint,
        started_at=started,
    )
    rel = f"silver/{fingerprint}.parquet"
    destination = resolve_local_path(target, rel, allow_missing=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".stage-" + execution_id.hex)
    evidence_rel = f"silver/{execution_id}.json"
    evidence_path = resolve_local_path(target, evidence_rel, allow_missing=True)
    evidence_tmp: Path | None = None
    committed = False
    try:
        result = transform_csv(selected, temporary, configuration)
        if destination.exists():
            raise StorageAccessError(
                "Immutable Silver destination already exists without reusable evidence"
            )
        result.update(
            {
                "fingerprint": fingerprint,
                "configuration": configuration,
                "tool": {"dataris": "0.1.0", "pyarrow": pa.__version__},
                "input_asset_id": str(asset_id),
            }
        )
        artifact_bytes = json.dumps(result, sort_keys=True, separators=(",", ":")).encode()
        evidence_tmp = evidence_path.with_name(evidence_path.name + ".stage-" + execution_id.hex)
        with evidence_tmp.open("xb") as stream:
            stream.write(artifact_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        output_inspection = inspect_file(temporary)
        evidence_inspection = inspect_file(evidence_tmp)
        if output_inspection.observed_sha256 != result["output_sha256"]:
            raise StorageAccessError("Staged Parquet checksum changed")
        os.link(temporary, destination)
        try:
            os.link(evidence_tmp, evidence_path)
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        output_asset_id, location_id = uuid4(), uuid4()
        completed = datetime.now(UTC)
        with connection_factory() as connection, connection.begin():
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(output_asset_id),
                    "dataset_ref": str(asset.dataset_id) if asset.dataset_id else None,
                    "role": "derived",
                    "original_filename": destination.name,
                    "media_type": "application/vnd.apache.parquet",
                    "byte_size": result["output_byte_size"],
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": result["output_sha256"],
                        "observed_byte_size": result["output_byte_size"],
                        "verified_at": completed.isoformat(),
                        "verification_evidence_ref": f"processing:{execution_id}",
                    },
                    "provenance_refs": [f"asset:{asset_id}", f"processing:{execution_id}"],
                    "relationships": [
                        {"type": "parent", "asset_ref": str(asset_id)},
                        {"type": "input", "asset_ref": str(asset_id)},
                    ],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(output_asset_id),
                    "storage_ref": str(target.id),
                    "relative_path": rel,
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "observed_sha256": result["output_sha256"],
                        "observed_byte_size": result["output_byte_size"],
                        "verified_at": completed.isoformat(),
                        "evidence_ref": f"processing:{execution_id}",
                    },
                },
            )
            ref = {
                "asset_id": str(output_asset_id),
                "location_id": str(location_id),
                "storage_id": str(target.id),
                "relative_path": rel,
                "sha256": result["output_sha256"],
                "integrity_status": "verified",
            }
            evidence_asset_id, evidence_location_id = uuid4(), uuid4()
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(evidence_asset_id),
                    "dataset_ref": str(asset.dataset_id) if asset.dataset_id else None,
                    "role": "supporting_evidence",
                    "original_filename": evidence_path.name,
                    "media_type": "application/json",
                    "byte_size": evidence_inspection.observed_byte_size,
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": evidence_inspection.observed_sha256,
                        "observed_byte_size": evidence_inspection.observed_byte_size,
                        "verified_at": completed.isoformat(),
                        "verification_evidence_ref": f"processing:{execution_id}",
                    },
                    "provenance_refs": [f"asset:{asset_id}", f"processing:{execution_id}"],
                    "relationships": [{"type": "parent", "asset_ref": str(asset_id)}],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(evidence_location_id),
                    "asset_ref": str(evidence_asset_id),
                    "storage_ref": str(target.id),
                    "relative_path": evidence_rel,
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "observed_sha256": evidence_inspection.observed_sha256,
                        "observed_byte_size": evidence_inspection.observed_byte_size,
                        "verified_at": completed.isoformat(),
                        "evidence_ref": f"processing:{execution_id}",
                    },
                },
            )
            refs = [
                ref,
                {
                    "asset_id": str(evidence_asset_id),
                    "location_id": str(evidence_location_id),
                    "storage_id": str(target.id),
                    "relative_path": evidence_rel,
                    "sha256": evidence_inspection.observed_sha256,
                    "integrity_status": "verified",
                },
            ]
            registry.finish_processing_execution_in_transaction(
                connection,
                execution_id,
                status="succeeded",
                stage_outcomes={
                    "transformation": {"outcome": "succeeded"},
                    "schema": {"outcome": "conforms"},
                    "quality": {"outcome": "not_assessed"},
                    "acceptance": {"outcome": "not_decided"},
                },
                evidence_refs=refs,
                result=result,
                completed_at=completed,
            )
        committed = True
        temporary.unlink(missing_ok=True)
        evidence_tmp.unlink(missing_ok=True)
        return {
            "execution_id": execution_id,
            "asset_id": asset_id,
            "output_asset_id": output_asset_id,
            "status": "succeeded",
            "reused": False,
            "result": result,
            "evidence_artifacts": [ref],
        }
    except Exception as error:
        temporary.unlink(missing_ok=True)
        if evidence_tmp is not None:
            evidence_tmp.unlink(missing_ok=True)
        if not committed:
            destination.unlink(missing_ok=True)
            evidence_path.unlink(missing_ok=True)
        registry.finish_processing_execution(
            connection_factory,
            execution_id,
            status="failed",
            stage_outcomes={"transformation": {"outcome": "failed"}},
            evidence_refs=[],
            result={"error_category": type(error).__name__},
            completed_at=datetime.now(UTC),
        )
        raise
