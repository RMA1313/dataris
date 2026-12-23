"""Read-only, bounded structural discovery and profiling for local data files."""

from __future__ import annotations

import csv
import gzip
import hashlib
import importlib.metadata
import itertools
import json
import zipfile
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import os


DEFAULT_LIMITS = {
    "max_input_bytes": 256 * 1024 * 1024,
    "sample_size": 1000,
    "max_record_bytes": 1024 * 1024,
    "max_fields": 1000,
    "max_archive_members": 1000,
    "max_decompressed_bytes": 512 * 1024 * 1024,
    "max_depth": 32,
}

_SIGNATURES = (
    (b"PAR1", "parquet"),
    (b"ARROW1", "arrow_ipc"),
    (b"\x1f\x8b", "gzip"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "xls"),
)


def detect_format(path: str | os.PathLike[str], *, declared: str | None = None) -> str | None:
    """Detect a format from signatures and content, with extension as a fallback."""
    source = Path(path)
    try:
        with source.open("rb") as stream:
            prefix = stream.read(8192)
    except OSError:
        return None
    if prefix.startswith(b"PK") and source.suffix.lower() == ".xlsx":
        return "xlsx"
    for signature, format_name in _SIGNATURES:
        if prefix.startswith(signature):
            return format_name
    if prefix.startswith(b"PK\x03\x04"):
        return "zip"
    text = prefix.decode("utf-8-sig", errors="ignore").lstrip()
    if source.suffix.lower() in {".jsonl", ".ndjson"}:
        return "jsonl"
    if text.startswith(("{", "[")):
        return "json"
    if text.startswith(("<?xml", "<")):
        return "xml"
    if text.startswith(("@prefix", "PREFIX ")):
        return "turtle"
    extension = source.suffix.lower()
    if extension in {".csv", ".tsv"}:
        if not text:
            return extension[1:]
        if extension == ".tsv" or any(
            len(line.split(separator)) > 1
            for separator in ",;\t|"
            for line in text.splitlines()[:5]
        ):
            return "tsv" if extension == ".tsv" else "csv"
        return "csv"
    by_extension = {
        ".csv": "csv",
        ".tsv": "tsv",
        ".json": "json",
        ".jsonl": "jsonl",
        ".ndjson": "jsonl",
        ".xml": "xml",
        ".xlsx": "xlsx",
        ".xls": "xls",
        ".ods": "ods",
        ".parquet": "parquet",
        ".feather": "feather",
        ".arrow": "arrow_ipc",
        ".ttl": "turtle",
        ".nt": "ntriples",
        ".rdf": "rdf_xml",
        ".gz": "gzip",
        ".zip": "zip",
    }
    return declared if declared in by_extension.values() else by_extension.get(extension)


def discover(
    path: str | os.PathLike[str],
    *,
    delimiter: str | None = None,
    sample_size: int | None = None,
    header: bool | None = None,
    skip_rows: int = 0,
    limits: dict[str, int] | None = None,
    declared_format: str | None = None,
    max_bytes: int | None = None,
    max_archive_entries: int | None = None,
) -> dict[str, Any]:
    """Return deterministic evidence for a bounded inspection of a local file."""
    source = Path(path)
    config = {**DEFAULT_LIMITS, **(limits or {})}
    if any(value < 1 for value in config.values()):
        raise ValueError("inspection limits must be positive")
    if isinstance(skip_rows, bool) or not isinstance(skip_rows, int) or not 0 <= skip_rows <= 100:
        raise ValueError("delimited row skip limit must be between 0 and 100")
    if sample_size is not None:
        config["sample_size"] = sample_size
    if max_bytes is not None:
        config["max_input_bytes"] = max_bytes
    if max_archive_entries is not None:
        config["max_archive_members"] = max_archive_entries
    if any(value < 1 for value in config.values()):
        raise ValueError("inspection limits must be positive")
    if not source.is_file():
        raise FileNotFoundError(source)
    size = source.stat().st_size
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    fmt = detect_format(source, declared=declared_format)
    result: dict[str, Any] = {
        "contract_version": "1.0",
        "input": {"name": source.name, "byte_size": size, "sha256": digest.hexdigest()},
        "detected_format": fmt,
        "structures": [],
        "inspection": {"limits": config, "sample_size": config["sample_size"], "read_only": True},
        "outcome": "unsupported",
        "warnings": [],
        "errors": [],
        "tools": {"dataris": _version("dataris")},
    }
    if size > config["max_input_bytes"]:
        result["outcome"] = "incomplete"
        result["inspection"]["outcome"] = "incomplete"
        result["warnings"].append(
            {"kind": "resource_limit", "message": "Input exceeds configured byte limit"}
        )
        return result
    try:
        if fmt in {"csv", "tsv"}:
            table = _delimited(source, fmt, delimiter, header, skip_rows, config)
            result["structures"].append(table)
            result["outcome"] = "complete" if table["row_count"]["status"] == "exact" else "partial"
        elif fmt in {"json", "jsonl"}:
            structures = _json(source, fmt, config)
            result["structures"].extend(structures)
            result["outcome"] = (
                "partial"
                if structures and structures[0]["row_count"]["status"] != "exact"
                else "complete"
                if structures
                else "failed"
            )
        elif fmt == "zip":
            entries = _zip_inventory(source, config)
            result["structures"].append(
                {
                    "name": source.name,
                    "kind": "container",
                    "capability": "inventory_only",
                    "entries": entries,
                    "profile": {"scope": "inventory_only"},
                }
            )
            result["outcome"] = "complete"
        elif fmt == "gzip":
            result["container"] = _gzip_inspect(source, config)
            result["outcome"] = "complete"
        elif fmt == "xml":
            if size > config["max_input_bytes"]:
                raise ValueError("XML input limit exceeded")
            result["outcome"] = "unsupported"
            result["warnings"].append(
                {"kind": "unsupported_capability", "message": "Safe XML parser is unavailable"}
            )
        elif fmt in {"xlsx", "parquet", "feather", "arrow_ipc"}:
            structures = _optional_format(source, fmt, config)
            if structures is None:
                result["outcome"] = "unsupported"
                result["warnings"].append(
                    {
                        "kind": "unsupported_capability",
                        "message": f"Reader for {fmt} is unavailable",
                    }
                )
            else:
                result["structures"].extend(structures)
                result["outcome"] = (
                    "partial"
                    if any(
                        structure.get("row_count", {}).get("status") == "unavailable"
                        for structure in structures
                    )
                    else "complete"
                )
        elif fmt in {"turtle", "ntriples", "rdf_xml"}:
            result["outcome"] = "unsupported"
            result["warnings"].append(
                {
                    "kind": "unsupported_capability",
                    "message": "RDF parsing requires an optional maintained parser",
                }
            )
        else:
            result["warnings"].append(
                {"kind": "unsupported_format", "message": "No safe structural reader is available"}
            )
    except (
        OSError,
        ValueError,
        csv.Error,
        json.JSONDecodeError,
        zipfile.BadZipFile,
    ) as error:
        limited = any(
            marker in str(error).lower()
            for marker in ("limit exceeded", "limit", "field limit", "record size")
        )
        result["outcome"] = (
            "partial" if limited and result["structures"] else "incomplete" if limited else "failed"
        )
        if limited:
            result["warnings"].append({"kind": "resource_limit", "message": str(error)[:300]})
        else:
            result["warnings"].append({"kind": "parse_error", "message": str(error)[:300]})
    except Exception as error:
        result["outcome"] = "failed"
        result["warnings"].append({"kind": "parse_error", "message": str(error)[:300]})
    result["inspection"]["outcome"] = result["outcome"]
    return result


def discover_registered_asset(
    registry: Any,
    connection_factory: Any,
    *,
    asset_id: Any,
    location_id: Any = None,
    allowed_storage_ids: set[Any] | None = None,
    temporary_root: Path,
    max_bytes: int = DEFAULT_LIMITS["max_input_bytes"],
    max_disk_bytes: int | None = None,
    **options: Any,
) -> dict[str, Any]:
    """Discover one authorized registered asset using a verified bounded local copy."""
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
        return discover(path, **options)


def _delimited(
    path: Path,
    fmt: str,
    delimiter: str | None,
    header: bool | None,
    skip_rows: int,
    limits: dict[str, int],
) -> dict[str, Any]:
    encoding = "utf-8-sig"
    chosen = delimiter or ("\t" if fmt == "tsv" else None)
    with path.open("r", encoding=encoding, newline="") as stream:
        if chosen is None:
            try:
                chosen = csv.Sniffer().sniff(stream.read(8192), delimiters=",;\t|").delimiter
            except csv.Error:
                chosen = ","
            stream.seek(0)
        csv.field_size_limit(limits["max_record_bytes"])
        reader = csv.reader(stream, delimiter=chosen, strict=True)
        for _ in range(skip_rows):
            if next(reader, None) is None:
                raise ValueError("Skipped rows exceed the delimited file length")
        first = next(reader, [])
        inferred_header = header if header is not None else _looks_like_header(first)
        names = first if inferred_header else [f"column_{i + 1}" for i in range(len(first))]
        if len(names) > limits["max_fields"]:
            raise ValueError("field limit exceeded")
        if len(set(names)) != len(names) or not all(name.strip() for name in names):
            names = [f"column_{i + 1}" for i in range(len(first))]
        rows = [] if inferred_header else ([first] if first else [])
        total_rows = len(rows)
        sampled_rows = len(rows)
        for row in reader:
            total_rows += 1
            if sum(map(len, row)) > limits["max_record_bytes"]:
                raise ValueError("record size limit exceeded")
            if sampled_rows < limits["sample_size"]:
                rows.append(row)
                sampled_rows += 1
        has_more = total_rows > len(rows)
    fields = []
    for index, name in enumerate(names):
        values = [row[index] for row in rows if index < len(row)]
        fields.append(_profile_field(name, index, values, len(rows)))
    return {
        "name": path.stem,
        "kind": "table",
        "delimiter": chosen,
        "encoding": encoding,
        "header": inferred_header,
        "skipped_rows": skip_rows,
        "row_count": {"value": total_rows, "status": "exact"},
        "fields": fields,
        "profile": {
            "sampled_rows": len(rows),
            "coverage": {
                "status": "complete" if not has_more else "sampled",
                "population": "full" if not has_more else "sampled",
                "observed_rows": len(rows),
                "total_rows": total_rows,
                "sampling_method": "full_scan" if not has_more else "sequential_prefix",
            },
            "sampling": "prefix" if has_more else "full_scan",
            "sampling_method": "sequential_prefix" if has_more else "full_scan",
            "scope": "prefix_sample" if has_more else "complete",
            "representative": False,
        },
    }


def _looks_like_header(row: list[str]) -> bool:
    """Treat unique mixed/text rows as labels, including labels containing digits."""
    if not row or len(set(row)) != len(row) or not all(value.strip() for value in row):
        return False
    return not all(_is_numeric(value.strip()) for value in row)


def _profile_field(name: str, position: int, values: list[Any], rows: int) -> dict[str, Any]:
    types = Counter(_kind(value) for value in values if value is not None and value != "")
    strings = [str(value) for value in values if value is not None and value != ""]
    numeric = [float(value) for value in strings if _is_numeric(value)]
    missing = rows - len(strings)
    applicability = "applicable" if strings else "unknown"
    return {
        "name": name,
        "position": position,
        "authority": "observed",
        "applicability": applicability,
        "applicability_reason": None if strings else "No non-null observations are available",
        "observed_types": dict(sorted(types.items())),
        "nullability": "observed_nullable" if missing else "observed_non_null",
        "missing": {
            "value": missing,
            "ratio": missing / rows if rows else None,
            "status": "sampled",
        },
        "distinct": {"value": len(set(strings)), "status": "sampled"},
        "duplicate_observations": len(strings) - len(set(strings)),
        "representative_values": list(dict.fromkeys(strings))[:5],
        "string_length": {
            "min": min(map(len, strings), default=None),
            "max": max(map(len, strings), default=None),
        },
        "numeric": {
            "min": min(numeric, default=None),
            "max": max(numeric, default=None),
            "mean": sum(numeric) / len(numeric) if numeric else None,
        },
    }


def _is_numeric(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True


def _kind(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    if value is None:
        return "null"
    return "string"


def _json(path: Path, fmt: str, limits: dict[str, int]) -> list[dict[str, Any]]:
    if fmt == "json":
        if path.stat().st_size > limits["max_input_bytes"]:
            raise ValueError(
                "JSON input limit exceeded; whole-document parser requires bounded input"
            )
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        records = data if isinstance(data, list) else [data]
        total_records = len(records)
        exhausted = True
    else:
        records = []
        exhausted = True
        total_records = 0
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                if len(line.encode("utf-8")) > limits["max_record_bytes"]:
                    raise ValueError("record size limit exceeded")
                if line.strip():
                    total_records += 1
                    if len(records) < limits["sample_size"]:
                        records.append(json.loads(line))
                    elif total_records > limits["sample_size"]:
                        exhausted = False
                        break
    if not records:
        return [
            {
                "name": path.stem,
                "kind": "records",
                "row_count": {"value": 0, "status": "exact"},
                "fields": [],
            }
        ]
    records = records[: limits["sample_size"]]
    keys = sorted({key for row in records if isinstance(row, dict) for key in row})
    fields = [
        _profile_field(
            key,
            i,
            [row.get(key) if isinstance(row, dict) else None for row in records],
            len(records),
        )
        for i, key in enumerate(keys)
    ]
    return [
        {
            "name": path.stem,
            "kind": "records",
            "row_count": {
                "value": total_records if fmt == "json" or exhausted else None,
                "status": "exact" if fmt == "json" or exhausted else "unavailable",
            },
            "fields": fields,
            "profile": {
                "sampled_rows": len(records),
                "sampling": "prefix",
                "scope": "complete" if fmt == "json" or exhausted else "prefix_sample",
                "representative": False,
            },
        }
    ]


def _zip_inventory(path: Path, limits: dict[str, int]) -> list[dict[str, Any]]:
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > limits["max_archive_members"]:
            raise ValueError("archive member limit exceeded")
        if sum(item.file_size for item in entries) > limits["max_decompressed_bytes"]:
            raise ValueError("decompressed size limit exceeded")
        return [
            {
                "name": item.filename,
                "byte_size": item.file_size,
                "compressed_size": item.compress_size,
                "is_directory": item.is_dir(),
                "safe_path": not item.filename.startswith(("/", "\\"))
                and ".." not in item.filename.replace("\\", "/").split("/"),
                "unsafe_path": item.filename.startswith(("/", "\\"))
                or ".." in item.filename.replace("\\", "/").split("/"),
            }
            for item in entries
        ]


def _gzip_inspect(path: Path, limits: dict[str, int]) -> dict[str, Any]:
    count = 0
    with gzip.open(path, "rb") as stream:
        while block := stream.read(min(1024 * 1024, limits["max_decompressed_bytes"] - count + 1)):
            count += len(block)
            if count > limits["max_decompressed_bytes"]:
                raise ValueError("decompressed size limit exceeded")
    return {"decompressed_bytes": count, "status": "complete"}


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def _optional_format(path: Path, fmt: str, limits: dict[str, int]) -> list[dict[str, Any]] | None:
    try:
        if fmt == "xlsx":
            from openpyxl import load_workbook

            book = load_workbook(path, read_only=True, data_only=False)
            output = []
            try:
                for sheet in book.worksheets:
                    if sheet.max_column > limits["max_fields"]:
                        raise ValueError("field limit exceeded")
                    rows = list(
                        sheet.iter_rows(values_only=True, max_row=limits["sample_size"] + 1)
                    )
                    if not rows:
                        continue
                    header = [
                        str(value) if value is not None else f"column_{i + 1}"
                        for i, value in enumerate(rows[0])
                    ]
                    output.append(
                        {
                            "name": sheet.title,
                            "kind": "worksheet",
                            "row_count": {"value": sheet.max_row, "status": "declared"},
                            "fields": [
                                _profile_field(
                                    name,
                                    i,
                                    [r[i] for r in rows[1:] if i < len(r)],
                                    len(rows) - 1,
                                )
                                for i, name in enumerate(header)
                            ],
                            "profile": {
                                "sampled_rows": len(rows) - 1,
                                "scope": "prefix_sample"
                                if sheet.max_row > len(rows)
                                else "complete",
                            },
                        }
                    )
            finally:
                book.close()
            return output
        import pyarrow as pa
        import pyarrow.parquet as pq

        if fmt == "parquet":
            parquet = pq.ParquetFile(path)
            batches = itertools.islice(parquet.iter_batches(batch_size=limits["sample_size"]), 1)
            table = pa.Table.from_batches(list(batches), schema=parquet.schema_arrow)
            row_count = parquet.metadata.num_rows
        elif fmt == "feather":
            import pyarrow.feather as feather

            table = feather.read_table(path, memory_map=True).slice(0, limits["sample_size"])
            row_count = table.num_rows
        else:
            reader = pa.ipc.open_file(path)
            batches = [
                reader.get_batch(i)
                for i in range(min(reader.num_record_batches, limits["sample_size"]))
            ]
            table = pa.Table.from_batches(batches, schema=reader.schema).slice(
                0, limits["sample_size"]
            )
            row_count = (
                sum(batch.num_rows for batch in batches)
                if len(batches) == reader.num_record_batches
                else None
            )
        return [
            {
                "name": path.stem,
                "kind": "table",
                "row_count": {
                    "value": row_count,
                    "status": "exact" if row_count is not None else "unavailable",
                },
                "fields": [
                    {
                        "name": field.name,
                        "position": i,
                        "authority": "declared",
                        "declared_type": str(field.type),
                    }
                    for i, field in enumerate(table.schema)
                ],
            }
        ]
    except ImportError:
        return None
