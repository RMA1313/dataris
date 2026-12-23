"""Behavioral checks for read-only file discovery and bounded profiling."""

import builtins
import hashlib
import json
import zipfile
from pathlib import Path

import jsonschema
import pyarrow as pa
import pyarrow.parquet as pq
from openpyxl import Workbook
from referencing import Registry, Resource

from dataris.discovery import detect_format, discover


def test_detect_formats_and_csv_profile_preserves_identifier_and_source(tmp_path):
    path = tmp_path / "sample.csv"
    raw = b"id;amount;note\n001;12.5;\n002;7.0;ok\n"
    path.write_bytes(raw)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    assert detect_format(path) == "csv"
    result = discover(path, delimiter=";", sample_size=1, header=True)
    table = result["structures"][0]
    assert table["row_count"] == {"value": 2, "status": "exact"}
    assert table["profile"]["sampled_rows"] == 1
    assert table["fields"][0]["representative_values"] == ["001"]
    assert table["fields"][2]["missing"]["status"] == "sampled"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert result["input"]["sha256"] == before


def test_scb_header_detection_and_profile_coverage_fixture(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "scb_header_coverage.csv"
    path = tmp_path / fixture.name
    path.write_bytes(fixture.read_bytes())
    sampled = discover(path, sample_size=1)
    table = sampled["structures"][0]
    assert table["header"] is True
    assert [field["name"] for field in table["fields"]] == ["Year 2024", "station_id", "value"]
    assert table["profile"]["coverage"] == {
        "status": "sampled",
        "population": "sampled",
        "observed_rows": 1,
        "total_rows": 2,
        "sampling_method": "sequential_prefix",
    }
    assert table["fields"][0]["applicability"] == "applicable"
    blank = tmp_path / "blank.csv"
    blank.write_text("value\n\n", encoding="utf-8")
    field = discover(blank)["structures"][0]["fields"][0]
    assert field["applicability"] == "unknown"
    assert field["applicability_reason"]


def test_ambiguous_header_uses_positional_names_and_reports_malformed_json(tmp_path):
    csv_path = tmp_path / "ambiguous.csv"
    csv_path.write_text("x,x\n1,2\n", encoding="utf-8")
    table = discover(csv_path)["structures"][0]
    assert [f["name"] for f in table["fields"]] == ["column_1", "column_2"]
    json_path = tmp_path / "bad.json"
    json_path.write_text('{"bad":', encoding="utf-8")
    result = discover(json_path)
    assert result["structures"] == []
    assert result["warnings"][0]["kind"] == "parse_error"


def test_json_lines_types_and_empty_input(tmp_path):
    path = tmp_path / "records.jsonl"
    path.write_text('{"id":"001","value":2}\n{"id":"002","value":"mixed"}\n', encoding="utf-8")
    table = discover(path)["structures"][0]
    assert table["row_count"]["value"] == 2
    assert table["fields"][1]["observed_types"] == {"integer": 1, "string": 1}
    empty = tmp_path / "empty.tsv"
    empty.write_bytes(b"")
    assert discover(empty)["structures"][0]["row_count"]["value"] == 0


def test_xlsx_reports_multiple_worksheets_and_parquet_declared_schema(tmp_path):
    workbook_path = tmp_path / "book.xlsx"
    book = Workbook()
    book.active.title = "First"
    book.active.append(["code", "value"])
    book.active.append(["001", 4])
    second = book.create_sheet("Second")
    second.append(["name"])
    second.append(["row"])
    book.save(workbook_path)
    workbook = discover(workbook_path)
    assert [t["name"] for t in workbook["structures"]] == ["First", "Second"]
    assert workbook["structures"][0]["fields"][0]["representative_values"] == ["001"]

    parquet_path = tmp_path / "records.parquet"
    pq.write_table(pa.table({"id": pa.array(["001", "002"]), "value": [1, 2]}), parquet_path)
    observed = discover(parquet_path)["structures"][0]
    assert observed["row_count"]["value"] == 2
    assert observed["fields"][0]["authority"] == "declared"
    assert observed["fields"][0]["declared_type"] == "string"
    assert detect_format(tmp_path / "fake.parquet") is None


def test_content_detection_and_malformed_delimited_records(tmp_path):
    mislabeled = tmp_path / "data.bin"
    mislabeled.write_text("a,b\n1,2\n", encoding="utf-8")
    assert detect_format(mislabeled) is None
    malformed = tmp_path / "bad.csv"
    malformed.write_text('a,b\n"broken,2\n', encoding="utf-8")
    result = discover(malformed, delimiter=",")
    assert result["inspection"]["outcome"] == "failed"
    assert result["warnings"][0]["kind"] == "parse_error"


def test_json_limits_and_jsonl_prefix_scope(tmp_path):
    document = tmp_path / "large.json"
    document.write_text('[{"v":1},{"v":2}]', encoding="utf-8")
    limited = discover(document, max_bytes=4)
    assert limited["inspection"]["outcome"] == "incomplete"
    assert limited["warnings"][0]["kind"] == "resource_limit"

    lines = tmp_path / "records.jsonl"
    lines.write_text('{"v":1}\n{"v":2}\n{"v":3}\n', encoding="utf-8")
    table = discover(lines, sample_size=2)["structures"][0]
    assert table["profile"]["scope"] == "prefix_sample"
    assert table["row_count"] == {"value": None, "status": "unavailable"}
    assert table["fields"][0]["distinct"]["status"] == "sampled"


def test_archive_inventory_never_extracts_and_respects_entry_limit(tmp_path):
    archive_path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../outside.csv", "x\n1\n")
        archive.writestr("data.csv", "x\n2\n")
    result = discover(archive_path)
    assert result["structures"][0]["capability"] == "inventory_only"
    assert result["structures"][0]["entries"][0]["unsafe_path"] is True
    limited = discover(archive_path, max_archive_entries=1)
    assert limited["inspection"]["outcome"] == "incomplete"
    assert not (tmp_path.parent / "outside.csv").exists()


def test_jsonl_boundary_exact_count_requires_complete_scan(tmp_path):
    path = tmp_path / "exact.jsonl"
    path.write_text('{"v":1}\n{"v":2}\n', encoding="utf-8")
    exact = discover(path, sample_size=2)
    assert exact["outcome"] == "complete"
    assert exact["structures"][0]["row_count"] == {"value": 2, "status": "exact"}
    path.write_text('{"v":1}\n{"v":2}\n{"v":3}\n', encoding="utf-8")
    sampled = discover(path, sample_size=2)
    assert sampled["outcome"] == "partial"
    assert sampled["structures"][0]["row_count"] == {"value": None, "status": "unavailable"}


def test_supported_formats_limits_and_failure_outcomes(tmp_path):
    arrow_path = tmp_path / "records.arrow"
    sink = pa.BufferOutputStream()
    with pa.ipc.new_file(sink, pa.table({"id": [1, 2, 3]}).schema) as writer:
        writer.write_table(pa.table({"id": [1, 2, 3]}))
    arrow_path.write_bytes(sink.getvalue().to_pybytes())
    arrow = discover(arrow_path, sample_size=1)
    assert arrow["structures"][0]["row_count"] == {"value": 3, "status": "exact"}

    multi_batch_path = tmp_path / "multi.arrow"
    multi_sink = pa.BufferOutputStream()
    with pa.ipc.new_file(multi_sink, pa.table({"id": [1]}).schema) as writer:
        writer.write_table(pa.table({"id": [1]}))
        writer.write_table(pa.table({"id": [2]}))
    multi_batch_path.write_bytes(multi_sink.getvalue().to_pybytes())
    sampled_arrow = discover(multi_batch_path, sample_size=1)
    assert sampled_arrow["outcome"] == "partial"
    assert sampled_arrow["structures"][0]["row_count"] == {
        "value": None,
        "status": "unavailable",
    }

    malformed = tmp_path / "broken.zip"
    malformed.write_bytes(b"PK\x03\x04bad")
    assert discover(malformed)["outcome"] == "failed"

    compressed = tmp_path / "large.gz"
    import gzip

    compressed.write_bytes(gzip.compress(b"x" * 100))
    limited = discover(compressed, limits={"max_decompressed_bytes": 32})
    assert limited["outcome"] == "incomplete"
    assert limited["warnings"][0]["kind"] == "resource_limit"


def test_optional_reader_import_failure_is_reported_as_unsupported(tmp_path, monkeypatch):
    path = tmp_path / "unavailable.parquet"
    path.write_bytes(b"PAR1" + b"synthetic")
    original_import = builtins.__import__

    def without_pyarrow(name, *args, **kwargs):
        if name == "pyarrow" or name.startswith("pyarrow."):
            raise ImportError("reader intentionally unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_pyarrow)
    evidence = discover(path)
    assert evidence["outcome"] == "unsupported"
    assert evidence["warnings"] == [
        {"kind": "unsupported_capability", "message": "Reader for parquet is unavailable"}
    ]


def test_discovery_evidence_matches_standalone_contract(tmp_path):
    source = tmp_path / "records.csv"
    source.write_text("id,value\n001,2\n", encoding="utf-8")
    evidence = discover(source)
    schema_directory = Path(__file__).parents[1] / "src/dataris/schemas"
    schema = json.loads((schema_directory / "discovery.schema.json").read_text())
    asset = json.loads((schema_directory / "asset.schema.json").read_text())
    registry = Registry().with_resource(asset["$id"], Resource.from_contents(asset))
    validator = jsonschema.Draft202012Validator(schema, registry=registry)
    validator.validate(evidence)
