"""Explicit, bounded structural conversion of CSV assets to analytical Parquet."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import time
import unicodedata
from contextlib import ExitStack
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pint

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
except ImportError as error:
    raise ImportError(
        "Silver processing requires PyArrow. Install Dataris with `pip install dataris[columnar]`."
    ) from error

from dataris.local_storage import StorageAccessError, inspect_file, resolve_local_path
from dataris.registry import RegistryError
from dataris.storage_backends import open_registered_asset
from dataris.validation import SchemaRegistry

if TYPE_CHECKING:
    from dataris.asset_registry import AssetRegistry, StorageRootRecord

_CONFIG = "https://dataris.invalid/schemas/silver-transformation.schema.json"
_SOURCE_RECORD_ORDINAL = "__dataris_source_record_ordinal"
_SOURCE_LINE_START = "__dataris_source_line_start"
_SOURCE_LINE_END = "__dataris_source_line_end"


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
    reserved_source_fields = {
        _SOURCE_RECORD_ORDINAL,
        _SOURCE_LINE_START,
        _SOURCE_LINE_END,
    }
    units = (
        pint.UnitRegistry() if any("source_unit" in r.get("semantic", {}) for r in rules) else None
    )
    if len({rule["name"] for rule in rules}) != len(rules) or reserved_source_fields.intersection(
        rule["name"] for rule in rules
    ):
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
    fields.extend(
        (
            pa.field(_SOURCE_RECORD_ORDINAL, pa.int64(), nullable=False),
            pa.field(_SOURCE_LINE_START, pa.int64(), nullable=False),
            pa.field(_SOURCE_LINE_END, pa.int64(), nullable=False),
        )
    )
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
            previous_reader_line = reader.line_num
            for record in reader:
                input_rows += 1
                source_line_start = configuration.get("skip_rows", 0) + previous_reader_line + 1
                source_line_end = configuration.get("skip_rows", 0) + reader.line_num
                previous_reader_line = reader.line_num
                source_record_ordinal = input_rows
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
                            "Invalid record at CSV data record "
                            f"{source_record_ordinal} at physical line(s) "
                            f"{source_line_start}-{source_line_end}"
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
                batch.append(
                    [
                        *values,
                        source_record_ordinal,
                        source_line_start,
                        source_line_end,
                    ]
                )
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


def align_reference(
    source: Path,
    destination: Path,
    configuration: dict[str, Any],
    reference_tables: list[pa.Table],
) -> dict[str, Any]:
    """Apply configured deterministic rules against bounded registered reference tables."""
    validation_configuration = dict(configuration)
    validation_configuration["columns"] = []
    validation_configuration["alignment"] = {
        **configuration["alignment"],
        "structural_asset_id": configuration["alignment"].get(
            "structural_asset_id", "00000000-0000-4000-8000-000000000000"
        ),
    }
    SchemaRegistry().validate(_CONFIG, validation_configuration)
    alignment = configuration["alignment"]
    limits = {
        "unmatched": alignment.get("unmatched", "preserve"),
        "ambiguous": alignment.get("ambiguous", "unresolved"),
    }
    # Arrow buffers provide a deterministic upper-bound input measure. Python's
    # hash-table overhead is implementation-dependent and is not called a byte
    # accurate index size in evidence.
    index_bytes = sum(table.nbytes for table in reference_tables)
    index_limit = alignment.get("max_index_bytes", 64 * 1024 * 1024)
    if index_bytes > index_limit:
        raise ValueError("Reference index capacity limit exceeded")
    references = alignment["references"]
    if len(reference_tables) != len(references):
        raise ValueError("Reference table count does not match configuration")
    indexes: list[dict[str, dict[tuple[str, ...], list[dict[str, Any]]]]] = []
    reference_rows: list[list[dict[str, Any]]] = []
    for specification, table in zip(references, reference_tables, strict=True):
        rows = table.to_pylist()
        reference_rows.append(rows)
        index: dict[str, dict[tuple[str, ...], list[dict[str, Any]]]] = {
            "identifier": {},
            "label": {},
            "alias": {},
            "crosswalk": {},
            "composite": {},
        }
        key_columns = specification.get("key_columns", [specification["id_column"]])
        composite_column_sets = [
            rule.get("reference_key_columns")
            or specification.get("key_columns", [specification["id_column"]])
            for rule in alignment["rules"]
            if rule["reference_index"] == len(indexes) and rule["method"] == "composite"
        ]
        crosswalk_column_sets = [
            rule.get("reference_key_columns")
            or specification.get("key_columns", [specification["id_column"]])
            for rule in alignment["rules"]
            if rule["reference_index"] == len(indexes) and rule["method"] == "crosswalk"
        ]
        for row in rows:
            if row.get("namespace", specification["namespace"]) != specification["namespace"]:
                continue
            required_reference_columns = {
                specification["id_column"],
                specification["label_column"],
                *[
                    column
                    for columns in (*composite_column_sets, *crosswalk_column_sets)
                    for column in columns
                ],
            }
            required_reference_columns.update(
                column
                for column in (
                    specification.get("aliases_column"),
                    specification.get("scope_column"),
                )
                if column
            )
            if "key_columns" in specification:
                required_reference_columns.update(key_columns)
            if not required_reference_columns.issubset(row):
                raise ValueError("Reference dataset is missing a configured column")
            identifier = row.get(specification["id_column"])
            if identifier is not None and str(identifier) != "":
                index["identifier"].setdefault((str(identifier),), []).append(row)
            for crosswalk_columns in crosswalk_column_sets:
                crosswalk_key = tuple(str(row.get(column) or "") for column in crosswalk_columns)
                if all(crosswalk_key):
                    index["crosswalk"].setdefault(crosswalk_key, []).append(row)
            for composite_columns in composite_column_sets:
                composite_key = tuple(str(row.get(column) or "") for column in composite_columns)
                if all(composite_key):
                    index["composite"].setdefault(composite_key, []).append(row)
            label = row.get(specification["label_column"])
            if label is not None and str(label) != "":
                index["label"].setdefault(
                    (unicodedata.normalize("NFKC", str(label)).casefold(),), []
                ).append(row)
            aliases = row.get(specification.get("aliases_column", ""))
            if aliases:
                for alias in aliases if isinstance(aliases, list) else str(aliases).split("|"):
                    index["alias"].setdefault(
                        (unicodedata.normalize("NFKC", str(alias)).casefold(),), []
                    ).append(row)
        indexes.append(index)
    before = inspect_file(source)
    schema = pq.read_schema(source)
    names = set(schema.names)
    additions = []
    for rule in alignment["rules"]:
        for column in rule["source_columns"]:
            if column not in names:
                raise ValueError("Alignment source column is missing")
        if rule["output_column"] in names:
            raise ValueError("Alignment output column already exists")
        additions.extend(
            (
                pa.field(rule["output_column"], pa.string()),
                pa.field(
                    rule.get("outcome_column", rule["output_column"] + "_outcome"), pa.string()
                ),
            )
        )
    for enrichment in alignment.get("enrichment_columns", []):
        reference_number = enrichment["reference_index"]
        if not 0 <= reference_number < len(references):
            raise ValueError("Enrichment references an unknown dataset")
        if enrichment["output_column"] in names:
            raise ValueError("Enrichment output column already exists")
        if enrichment["source_column"] not in reference_tables[reference_number].column_names:
            raise ValueError("Enrichment source column is missing")
        additions.append(pa.field(enrichment["output_column"], pa.string()))
        names.add(enrichment["output_column"])
    output_schema = pa.schema(list(schema) + additions)
    output = destination.with_name(destination.name + ".tmp-" + uuid4().hex)
    writer = None
    counts: dict[str, int] = {}
    evidence: list[dict[str, Any]] = []
    evidence_limit = alignment.get("max_evidence_rows", 10000)
    evidence_omitted = 0
    input_rows = 0
    try:
        parquet = pq.ParquetFile(source)
        for batch in parquet.iter_batches(batch_size=configuration.get("batch_size", 65536)):
            records = batch.to_pylist()
            input_rows += len(records)
            for record_offset, record in enumerate(records):
                for rule in alignment["rules"]:
                    reference_number = rule["reference_index"]
                    if not 0 <= reference_number < len(references):
                        raise ValueError("Alignment rule references an unknown dataset")
                    specification = references[reference_number]
                    method = rule["method"]
                    source_value_list = [
                        str(record.get(column) or "") for column in rule["source_columns"]
                    ]
                    has_source_values = all(source_value_list)
                    source_values = tuple(source_value_list) if has_source_values else ()
                    key = source_values
                    if method in {"label", "alias"} and has_source_values:
                        key = (unicodedata.normalize("NFKC", source_value_list[0]).casefold(),)
                    if method in {"crosswalk", "composite"} and has_source_values:
                        key_columns = rule.get("reference_key_columns") or specification.get(
                            "key_columns", [specification["id_column"]]
                        )
                        if len(key_columns) != len(source_values):
                            raise ValueError("Reference key column count does not match source key")
                        key = source_values
                    index_method = "composite" if method == "composite" else method
                    candidates = indexes[reference_number][index_method].get(key, [])
                    if method == "crosswalk":
                        predicate_column = specification.get("mapping_predicate_column")
                        if not predicate_column:
                            raise ValueError(
                                "Crosswalk matching requires an explicit predicate column"
                            )
                        candidates = [
                            item
                            for item in candidates
                            if item.get(predicate_column) in {"exact", "equivalent"}
                        ]
                    if method in {"label", "alias"}:
                        lookup_value = key[0] if key else ""
                        candidates = [
                            row
                            for row in candidates
                            if (
                                method == "label"
                                and unicodedata.normalize(
                                    "NFKC", str(row.get(specification["label_column"]) or "")
                                ).casefold()
                                == lookup_value
                            )
                            or (
                                method == "alias"
                                and any(
                                    unicodedata.normalize("NFKC", str(alias)).casefold()
                                    == lookup_value
                                    for alias in (
                                        row.get(specification.get("aliases_column", "")) or []
                                        if isinstance(
                                            row.get(specification.get("aliases_column", "")), list
                                        )
                                        else str(
                                            row.get(specification.get("aliases_column", "")) or ""
                                        ).split("|")
                                    )
                                )
                            )
                        ]
                    # Exact duplicate rows are one reference fact; distinct rows sharing a
                    # key remain distinct candidates even when their canonical IDs agree.
                    unique = {
                        json.dumps(item, sort_keys=True, default=str): item for item in candidates
                    }
                    candidates = [unique[key] for key in sorted(unique)]
                    scope = rule.get("scope", specification.get("scope"))
                    if scope and specification.get("scope_column"):
                        candidates = [
                            item
                            for item in candidates
                            if item.get(specification["scope_column"]) == scope
                        ]
                    canonical_ids = {
                        str(item.get(specification["id_column"])) for item in candidates
                    }
                    conflicting_identity = len(canonical_ids) > 1 and method in {
                        "identifier",
                        "crosswalk",
                        "composite",
                    }
                    candidates = candidates[
                        : rule.get("candidate_limit", alignment.get("max_candidates", 100))
                    ]
                    status = "ambiguous match" if conflicting_identity else "unmatched"
                    matched = None
                    if status == "ambiguous match":
                        matched = None
                    elif len(candidates) == 1:
                        matched = candidates[0]
                        status = (
                            "exact match"
                            if method in {"identifier", "crosswalk", "composite"}
                            else "candidate match"
                        )
                    elif len(candidates) > 1:
                        status = "ambiguous match"
                    record[rule["output_column"]] = (
                        matched.get(specification["id_column"])
                        if matched is not None and status == "exact match"
                        else None
                    )
                    record[rule.get("outcome_column", rule["output_column"] + "_outcome")] = status
                    if matched is not None and status == "exact match":
                        for enrichment in alignment.get("enrichment_columns", []):
                            if enrichment["reference_index"] == reference_number:
                                record[enrichment["output_column"]] = (
                                    str(
                                        matched.get(enrichment["source_column"])
                                        if matched.get(enrichment["source_column"]) is not None
                                        else ""
                                    )
                                    or None
                                )
                    counts[status] = counts.get(status, 0) + 1
                    if (
                        status in {"unmatched", "ambiguous match", "candidate match"}
                        and len(evidence) < evidence_limit
                    ):
                        evidence_record = {
                            "record_ordinal": input_rows - len(records) + record_offset + 1,
                            "source_record_kind": "parquet_row",
                            "rule_id": rule["rule_id"],
                            "status": status,
                            "source_values": list(source_values),
                            "candidate_ids": [
                                str(item.get(specification["id_column"]))
                                for item in sorted(
                                    candidates,
                                    key=lambda candidate: str(
                                        candidate.get(specification["id_column"])
                                    ),
                                )
                            ],
                        }
                        if _SOURCE_RECORD_ORDINAL in record:
                            evidence_record.update(
                                {
                                    "record_ordinal": record[_SOURCE_RECORD_ORDINAL],
                                    "source_record_kind": "csv_data_record",
                                    "source_line_start": record[_SOURCE_LINE_START],
                                    "source_line_end": record[_SOURCE_LINE_END],
                                }
                            )
                        evidence.append(evidence_record)
                    elif status in {"unmatched", "ambiguous match", "candidate match"}:
                        evidence_omitted += 1
                    policy = (
                        limits["ambiguous"]
                        if status == "ambiguous match"
                        else limits["unmatched"]
                        if status == "unmatched"
                        else "preserve"
                    )
                    if policy == "fail":
                        raise ValueError("Reference alignment policy failed")
                    if policy == "reject":
                        record[rule["output_column"]] = None
            table = pa.Table.from_pylist(records, schema=output_schema)
            if writer is None:
                writer = pq.ParquetWriter(output, output_schema, compression="zstd")
            writer.write_table(table)
        if writer is None:
            writer = pq.ParquetWriter(output, output_schema, compression="zstd")
        writer.close()
        writer = None
        if inspect_file(source).observed_sha256 != before.observed_sha256:
            raise StorageAccessError("Source bytes changed during alignment")
        after = inspect_file(output)
        os.link(output, destination)
        output.unlink()
        return {
            "input_sha256": before.observed_sha256,
            "input_byte_size": before.observed_byte_size,
            "output_sha256": after.observed_sha256,
            "output_byte_size": after.observed_byte_size,
            "input_rows": input_rows,
            "output_rows": input_rows,
            "alignment_counts": counts,
            "alignment_evidence": evidence,
            "alignment_evidence_omitted": evidence_omitted,
            "reference_index_bytes": index_bytes,
            "schema": [
                {"name": field.name, "type": str(field.type), "nullable": field.nullable}
                for field in output_schema
            ],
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
    operation_id: UUID | None = None,
    attempt: int | None = None,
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
    remote_output = target.storage_type == "object_storage"
    if target.storage_type not in {"local_filesystem", "object_storage"}:
        raise RegistryError("Silver output requires a direct writable storage root")
    alignment = (
        configuration.get("alignment")
        if configuration.get("kind") == "silver_reference_alignment"
        else None
    )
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
        try:
            resolved = open_registered_asset(
                registry, connection_factory, asset_id=asset_id, location_id=location.id
            )
            if resolved.root.id != root.id:
                continue
            observed = (
                resolved.backend.inspect(location.relative_path)
                if resolved.backend
                else inspect_file(resolve_local_path(root, location.relative_path))
            )
            path = (
                resolve_local_path(root, location.relative_path)
                if resolved.backend is None
                else None
            )
        except (OSError, StorageAccessError):
            continue
        if (
            observed.observed_sha256 == asset.integrity.get("observed_sha256")
            and observed.observed_byte_size == asset.byte_size
        ):
            selected = (path, resolved)
            break
    if selected is None:
        raise StorageAccessError("No intact readable input location")
    structural_context = None
    selected_path, selected_resolved = selected
    materialization_owners: list[Any] = []
    materialization_stack = ExitStack()
    if selected_path is None:
        import tempfile

        from dataris.configuration import materialization_settings

        temp_root, max_bytes = materialization_settings()
        owner = tempfile.TemporaryDirectory(prefix="dataris-silver-input-", dir=temp_root)
        materialization_owners.append(owner)
        materialized_input = materialization_stack.enter_context(
            selected_resolved.materialize(
                temporary_root=Path(owner.name), max_bytes=max_bytes, max_disk_bytes=max_bytes
            )
        )
    else:
        materialized_input = selected_path
    selected_path = materialized_input
    alignment_source = selected_path
    if alignment:
        if asset.media_type != "text/csv":
            raise RegistryError("Reference alignment requires the original registered CSV asset")
        if asset.integrity.get("status") != "verified":
            raise RegistryError("Reference alignment requires a fully verified original CSV asset")
        structural_id = UUID(alignment["structural_asset_id"])
        with connection_factory() as connection:
            structural_asset = registry.get_asset(connection, structural_id)
            structural_locations = registry.list_locations(connection, structural_id)
        if (
            structural_asset is None
            or structural_asset.state != "finalized"
            or structural_asset.role != "derived"
            or structural_asset.media_type != "application/vnd.apache.parquet"
            or structural_asset.dataset_id != asset.dataset_id
            or structural_asset.integrity.get("status") != "verified"
            or not structural_asset.integrity.get("observed_sha256")
        ):
            raise RegistryError(
                "Structural Silver artifact is not a verified same-dataset Parquet asset"
            )
        if not all(
            any(
                relationship.get("type") == kind and relationship.get("asset_ref") == str(asset_id)
                for relationship in structural_asset.relationships
            )
            for kind in ("parent", "input")
        ):
            raise RegistryError(
                "Structural Silver artifact does not identify this source as parent and input"
            )
        execution_refs = [
            reference.removeprefix("processing:")
            for reference in structural_asset.provenance_refs
            if reference.startswith("processing:")
        ]
        if len(execution_refs) != 1:
            raise RegistryError(
                "Structural Silver artifact has no unique processing execution lineage"
            )
        with connection_factory() as connection:
            structural_execution = registry.get_processing_execution(
                connection, UUID(execution_refs[0])
            )
        if (
            structural_execution is None
            or structural_execution["status"] != "succeeded"
            or structural_execution["asset_id"] != asset_id
            or structural_execution["result"].get("input_sha256")
            != asset.integrity["observed_sha256"]
            or structural_execution["result"].get("output_sha256")
            != structural_asset.integrity["observed_sha256"]
            or structural_execution["result"].get("output_byte_size") != structural_asset.byte_size
        ):
            raise RegistryError("Structural Silver processing evidence is inconsistent")
        structural_configuration = structural_execution["result"].get("configuration")
        structural_configuration_identity = (
            hashlib.sha256(
                json.dumps(structural_configuration, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            if isinstance(structural_configuration, dict)
            else None
        )
        if (
            not isinstance(structural_configuration, dict)
            or structural_configuration.get("kind")
            not in {"silver_transformation", "silver_semantic_transformation"}
            or structural_execution["result"].get("configuration_identity")
            != structural_configuration_identity
        ):
            raise RegistryError(
                "Structural Silver configuration evidence is missing or inconsistent"
            )
        structural_fingerprint_payload = {
            "operation": "silver-semantic-v3"
            if structural_configuration.get("kind") == "silver_semantic_transformation"
            else "silver-structural-v3",
            "input_asset": str(asset_id),
            "input_sha256": asset.integrity["observed_sha256"],
            "references": structural_execution["result"].get("reference_assets", []),
            "configuration": structural_configuration,
            "pyarrow": structural_execution["result"].get("tool", {}).get("pyarrow"),
        }
        expected_structural_fingerprint = hashlib.sha256(
            json.dumps(
                structural_fingerprint_payload, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        if (
            structural_execution["fingerprint"] != expected_structural_fingerprint
            or structural_execution["result"].get("fingerprint") != expected_structural_fingerprint
        ):
            raise RegistryError("Structural Silver fingerprint does not match its effective inputs")
        with connection_factory() as connection:
            structural_roots = {
                str(location.storage_id): registry.get_storage_root(connection, location.storage_id)
                for location in structural_locations
            }
        structural_path = None
        for location in structural_locations:
            root = structural_roots[str(location.storage_id)]
            if (
                root is None
                or root.configuration.get("access", {}).get("read") != "allowed"
                or location.availability != "available"
                or location.integrity_status != "verified"
            ):
                continue
            candidate = resolve_local_path(root, location.relative_path)
            inspected = inspect_file(candidate)
            if (
                inspected.observed_sha256 == structural_asset.integrity["observed_sha256"]
                and inspected.observed_byte_size == structural_asset.byte_size
            ):
                structural_path = candidate
                break
        if structural_path is None:
            raise StorageAccessError("No intact registered structural Silver location")
        structural_schema = pq.read_schema(structural_path)
        source_identity_fields = {
            _SOURCE_RECORD_ORDINAL: pa.int64(),
            _SOURCE_LINE_START: pa.int64(),
            _SOURCE_LINE_END: pa.int64(),
        }
        if any(
            structural_schema.get_field_index(name) < 0
            or structural_schema.field(name).type != field_type
            for name, field_type in source_identity_fields.items()
        ):
            raise RegistryError("Structural Silver artifact lacks original CSV record identity")
        alignment_source = structural_path
        structural_context = {
            "asset_id": str(structural_id),
            "sha256": structural_asset.integrity["observed_sha256"],
            "byte_size": structural_asset.byte_size,
            "processing_execution_id": str(structural_execution["id"]),
            "fingerprint": structural_execution["fingerprint"],
            "configuration_identity": structural_configuration_identity,
            "configuration": structural_configuration,
        }
    reference_contexts = []
    reference_files: list[Path] = []
    if alignment:
        for reference in alignment["references"]:
            reference_id = UUID(reference["asset_id"])
            with connection_factory() as connection:
                ref_asset = registry.get_asset(connection, reference_id)
                ref_locations = registry.list_locations(connection, reference_id)
                ref_roots = {
                    str(loc.storage_id): registry.get_storage_root(connection, loc.storage_id)
                    for loc in ref_locations
                }
            if (
                ref_asset is None
                or ref_asset.state != "finalized"
                or ref_asset.media_type != "application/vnd.apache.parquet"
                or ref_asset.integrity.get("status") != "verified"
                or not ref_asset.integrity.get("observed_sha256")
            ):
                raise RegistryError("Reference dataset is not a finalized integrity-verified asset")
            ref_path = None
            for location in ref_locations:
                root = ref_roots[str(location.storage_id)]
                if (
                    root is None
                    or root.configuration.get("access", {}).get("read") != "allowed"
                    or location.integrity_status != "verified"
                ):
                    continue
                candidate = resolve_local_path(root, location.relative_path)
                inspected = inspect_file(candidate)
                if (
                    inspected.observed_sha256 == ref_asset.integrity["observed_sha256"]
                    and inspected.observed_byte_size == ref_asset.byte_size
                ):
                    ref_path = candidate
                    break
            if ref_path is None:
                raise StorageAccessError("No intact readable reference location")
            reference_files.append(ref_path)
            reference_contexts.append(
                {
                    "asset_id": str(reference_id),
                    "sha256": ref_asset.integrity["observed_sha256"],
                    "byte_size": ref_asset.byte_size,
                    "version": reference["version"],
                    "namespace": reference["namespace"],
                    "asset_version": ref_asset.metadata.get("version"),
                }
            )
    if not remote_output:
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
        "operation": "silver-reference-alignment-v2"
        if alignment
        else "silver-semantic-v3"
        if configuration.get("kind") == "silver_semantic_transformation"
        else "silver-structural-v3",
        "input_asset": str(asset_id),
        "input_sha256": asset.integrity["observed_sha256"],
        **({"structural_asset": structural_context} if structural_context else {}),
        "references": reference_contexts,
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
    if reusable is not None and operation_id is None:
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
    if operation_id is None:
        registry.start_processing_execution(
            connection_factory,
            execution_id=execution_id,
            asset_id=asset_id,
            configuration_identity=config_identity,
            fingerprint=fingerprint,
            started_at=started,
        )
    elif attempt is None:
        raise ValueError("Managed Silver execution requires an attempt identity")
    else:
        registry.start_owned_processing_execution(
            connection_factory,
            execution_id=execution_id,
            asset_id=asset_id,
            configuration_identity=config_identity,
            fingerprint=fingerprint,
            started_at=started,
            operation_id=operation_id,
            attempt=attempt,
            expected_kind="silver",
        )
    rel = f"silver/{fingerprint}.parquet"
    if remote_output:
        import tempfile

        from dataris.configuration import materialization_settings

        temp_root, _ = materialization_settings()
        temp_root.mkdir(parents=True, exist_ok=True)
        output_owner = tempfile.TemporaryDirectory(
            prefix=f"dataris-silver-{execution_id.hex}-", dir=temp_root
        )
        if output_owner is None:
            raise RuntimeError("Remote Silver output requires an owned temporary directory")
        output_directory: Path | None = Path(output_owner.name)
        destination = output_directory / Path(rel).name
        destination.touch(exist_ok=False)
    else:
        output_owner = None
        output_directory = None
        destination = resolve_local_path(target, rel, allow_missing=True)
        destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".stage-" + execution_id.hex)
    evidence_rel = f"silver/{execution_id}.json"
    evidence_path = (
        output_directory / Path(evidence_rel).name
        if output_directory is not None
        else resolve_local_path(target, evidence_rel, allow_missing=True)
    )
    evidence_tmp: Path | None = None
    committed = False
    try:
        if alignment:
            result = align_reference(
                alignment_source,
                temporary,
                configuration,
                [pq.read_table(path) for path in reference_files],
            )
            if structural_context is not None:
                result.update(
                    {
                        "input_sha256": asset.integrity["observed_sha256"],
                        "input_byte_size": asset.byte_size,
                        "alignment_input_sha256": structural_context["sha256"],
                        "alignment_input_byte_size": structural_context["byte_size"],
                    }
                )
        else:
            result = transform_csv(selected_path, temporary, configuration)
        if not remote_output and destination.exists():
            raise StorageAccessError(
                "Immutable Silver destination already exists without reusable evidence"
            )
        result.update(
            {
                "fingerprint": fingerprint,
                "configuration": configuration,
                "configuration_identity": config_identity,
                "tool": {"dataris": "0.1.0", "pyarrow": pa.__version__},
                "input_asset_id": str(asset_id),
                "output_asset_id": None,
                "output_sha256": result["output_sha256"],
                "structural_asset": structural_context,
                "structural_configuration_identity": (
                    structural_context["configuration_identity"] if structural_context else None
                ),
                "reference_assets": reference_contexts,
            }
        )
        if operation_id is not None:
            from sqlalchemy import select

            from dataris.registry import application_operations

            with connection_factory() as connection:
                owner = connection.execute(
                    select(
                        application_operations.c.kind,
                        application_operations.c.status,
                        application_operations.c.attempt,
                        application_operations.c.cancellation_requested_at,
                    ).where(application_operations.c.id == operation_id)
                ).one_or_none()
            if (
                owner is None
                or owner.kind != "silver"
                or owner.status != "running"
                or owner.attempt != attempt
                or owner.cancellation_requested_at is not None
            ):
                raise RegistryError(
                    "Silver operation attempt lost ownership before output publication"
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
        if remote_output:
            from dataris.storage_backends import S3StorageBackend

            backend = S3StorageBackend(target)
            with temporary.open("rb") as stream:
                output_inspection = backend.write_staged(
                    rel,
                    stream,
                    max_bytes=max(output_inspection.observed_byte_size, 1),
                    expected_sha256=result["output_sha256"],
                )
            with evidence_tmp.open("rb") as stream:
                evidence_inspection = backend.write_staged(
                    evidence_rel,
                    stream,
                    max_bytes=max(evidence_inspection.observed_byte_size, 1),
                    expected_sha256=evidence_inspection.observed_sha256,
                )
        else:
            os.link(temporary, destination)
            try:
                os.link(evidence_tmp, evidence_path)
            except Exception:
                destination.unlink(missing_ok=True)
                raise
        output_asset_id, location_id = uuid4(), uuid4()
        result["output_asset_id"] = str(output_asset_id)
        completed = datetime.now(UTC)
        with connection_factory() as connection, connection.begin():
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(output_asset_id),
                    "dataset_ref": str(asset.dataset_id) if asset.dataset_id else None,
                    "role": "derived",
                    "original_filename": Path(rel).name,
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
                        {"type": "parent", "asset_ref": str(identity)}
                        for identity in (
                            [asset_id, UUID(structural_context["asset_id"])]
                            if structural_context
                            else [asset_id]
                        )
                    ]
                    + [
                        {"type": "input", "asset_ref": str(identity)}
                        for identity in (
                            [asset_id, UUID(structural_context["asset_id"])]
                            if structural_context
                            else [asset_id]
                        )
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
                    "original_filename": Path(evidence_rel).name,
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
                    "relationships": [
                        {"type": "parent", "asset_ref": str(identity)}
                        for identity in (
                            [asset_id, UUID(structural_context["asset_id"])]
                            if structural_context
                            else [asset_id]
                        )
                    ],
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
                allow_cancelled_attempt=operation_id is not None,
            )
            if operation_id is not None:
                from sqlalchemy import update

                from dataris.registry import application_operations, project_storage_reservations

                owned = connection.execute(
                    update(application_operations)
                    .where(
                        application_operations.c.id == operation_id,
                        application_operations.c.kind == "silver",
                        application_operations.c.status == "running",
                        application_operations.c.attempt == attempt,
                        application_operations.c.cancellation_requested_at.is_(None),
                    )
                    .values(
                        status="succeeded",
                        execution_id=execution_id,
                        output_asset_ids=[str(output_asset_id)],
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
                if owned.rowcount != 1:
                    raise RegistryError("Silver operation attempt lost ownership before settlement")
                settled = connection.execute(
                    update(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.purpose == "silver_outputs",
                        project_storage_reservations.c.state == "active",
                    )
                    .values(
                        state="committed",
                        actual_bytes=result["output_byte_size"],
                        asset_id=output_asset_id,
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
                if settled.rowcount != 1:
                    raise RegistryError(
                        "Silver quota reservation could not be settled exactly once"
                    )
        committed = True
        temporary.unlink(missing_ok=True)
        evidence_tmp.unlink(missing_ok=True)
        if output_owner is not None:
            output_owner.cleanup()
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
        if not committed and not remote_output and destination.exists():
            destination.unlink(missing_ok=True)
        if not committed and not remote_output and evidence_path.exists():
            evidence_path.unlink(missing_ok=True)
        if operation_id is None:
            registry.finish_processing_execution(
                connection_factory,
                execution_id,
                status="failed",
                stage_outcomes={"transformation": {"outcome": "failed"}},
                evidence_refs=[],
                result={"error_category": type(error).__name__},
                completed_at=datetime.now(UTC),
            )
        else:
            from sqlalchemy import update

            from dataris.registry import application_operations, project_storage_reservations

            with connection_factory() as connection, connection.begin():
                registry.finish_processing_execution_in_transaction(
                    connection,
                    execution_id,
                    status="failed",
                    stage_outcomes={"transformation": {"outcome": "failed"}},
                    evidence_refs=[],
                    result={"error_category": type(error).__name__},
                    completed_at=datetime.now(UTC),
                    allow_cancelled_attempt=True,
                )
                connection.execute(
                    update(application_operations)
                    .where(
                        application_operations.c.id == operation_id,
                        application_operations.c.kind == "silver",
                        application_operations.c.status == "running",
                        application_operations.c.attempt == attempt,
                    )
                    .values(
                        status="failed",
                        failure={"category": "silver_execution_failed"},
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
                connection.execute(
                    update(project_storage_reservations)
                    .where(
                        project_storage_reservations.c.operation_id == str(operation_id),
                        project_storage_reservations.c.purpose == "silver_outputs",
                        project_storage_reservations.c.state == "active",
                    )
                    .values(
                        state="released",
                        actual_bytes=None,
                        asset_id=None,
                        updated_at=__import__("sqlalchemy").func.now(),
                    )
                )
        raise
    finally:
        materialization_stack.close()
        if output_owner is not None:
            output_owner.cleanup()
        for owner in materialization_owners:
            owner.cleanup()
