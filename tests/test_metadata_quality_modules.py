"""Focused tests for reusable metadata projection and quality evidence."""

import hashlib
import tracemalloc
import uuid

from dataris.bronze import process_bronze
from dataris.discovery import discover
from dataris.metadata import extract_metadata
from dataris.quality import AssessmentContext, QualityRule, assess
from dataris.validation import SchemaRegistry


def _context() -> AssessmentContext:
    return AssessmentContext("snapshot", str(uuid.uuid4()), "snapshot:1", "policy://test", "1")


def test_metadata_projects_discovery_without_reading_source_again(tmp_path):
    path = tmp_path / "metrics.csv"
    path.write_text("id,value\n001,2\n002,4\n", encoding="utf-8")
    found = discover(path, sample_size=1)
    metadata = extract_metadata(found, publisher_metadata={"title": "Metrics"})
    assert metadata["source"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert metadata["publisher_metadata_authority"] == "publisher-declared"
    assert metadata["structures"][0]["fields"][0]["metadata_authority"] == "observed"
    assert metadata["structures"][0]["profile"]["scope"] == "prefix_sample"


def test_quality_success_failure_schema_and_original_bytes(tmp_path):
    path = tmp_path / "metrics.csv"
    raw = b"id,age\n1,21\n1,not-a-number\n"
    path.write_bytes(raw)
    found = discover(path, sample_size=1)
    results = assess(
        path,
        [
            QualityRule("rule://required-age", "required", "age"),
            QualityRule("rule://unique-id", "unique", "id"),
            QualityRule("rule://age-range", "numeric_range", "age", {"minimum": 0, "maximum": 100}),
            QualityRule("rule://not-supported", "foreign_key"),
        ],
        _context(),
        discovery_result=found,
    )
    assert [result["result"] for result in results] == ["pass", "fail", "fail", "unknown"]
    assert results[1]["scope"]["violation_count"] == 1
    registry = SchemaRegistry()
    contract_id = "https://dataris.invalid/schemas/quality-assessment.schema.json"
    for result in results:
        registry.validate(contract_id, result)
    assert path.read_bytes() == raw


def test_quality_assesses_single_column_csv(tmp_path):
    path = tmp_path / "codes.csv"
    path.write_text("code\ninvalid\nbad\n", encoding="utf-8")
    results = assess(
        path,
        [QualityRule("rule://code-pattern", "pattern", "code", {"pattern": "^[A-Z]+$"})],
        _context(),
    )
    assert results[0]["result"] == "fail"
    assert results[0]["scope"]["evaluated_count"] == 2
    assert results[0]["scope"]["violation_count"] == 2
    assert results[0]["scope"]["measurement_basis"] == "exact"


def test_sampled_unique_check_is_unknown_and_inapplicable_rule_is_skipped(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text('{"id":1}\n{"id":1}\n{"id":2}\n', encoding="utf-8")
    found = discover(path, sample_size=1)
    results = assess(
        path,
        [
            QualityRule("rule://unique", "unique", "id"),
            QualityRule("rule://required", "required", "absent"),
        ],
        _context(),
        discovery_result=found,
    )
    assert results[0]["result"] == "fail"
    assert results[0]["scope"]["population"] == "sampled"
    assert results[1]["applicability"] == "not_applicable"
    for result in results:
        SchemaRegistry().validate(
            "https://dataris.invalid/schemas/quality-assessment.schema.json", result
        )


def test_metadata_extension_shape_remains_contract_compatible():
    assert (
        SchemaRegistry()
        .validator("https://dataris.invalid/schemas/dataris-metadata-extension.schema.json")
        .is_valid(
            {
                "assertions": [
                    {
                        "property": "title",
                        "authority": "publisher-declared",
                        "value": "Example",
                        "evidence_ref": "urn:publisher:metadata",
                    }
                ]
            }
        )
    )


def test_bronze_complete_and_bounded_processing_evidence(tmp_path):
    path = tmp_path / "observations.csv"
    raw = b"id,value\n1,2\n2,3\n"
    path.write_bytes(raw)
    rules = [QualityRule("rule://required", "required", "id")]
    complete = process_bronze(path, rules, _context())
    assert complete["processing"]["outcome"] == "succeeded"
    assert complete["integrity"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert complete["metadata"]["structures"][0]["fields"]
    assert complete["quality_assessments"][0]["result"] == "pass"
    bounded = process_bronze(path, rules, _context(), max_scan_rows=1)
    assert bounded["quality_assessments"][0]["result"] == "unknown"
    assert bounded["quality_assessments"][0]["scope"]["population"] == "sampled"
    assert bounded["stages"]["quality"]["outcome"] == "partial"
    assert bounded["processing"]["outcome"] == "succeeded"
    assert (
        bounded["processing"]["fingerprint"]["value"]
        != complete["processing"]["fingerprint"]["value"]
    )
    assert path.read_bytes() == raw


def test_bronze_skips_publisher_preamble_before_header_and_assessment(tmp_path):
    path = tmp_path / "global-means.csv"
    path.write_text(
        "Land-Ocean: Global Means\nYear,Jan,Feb\n1880,-.19,-.25\n1881,-.20,-.15\n",
        encoding="utf-8",
    )
    result = process_bronze(
        path,
        [QualityRule("rule://year-present", "required", "Year")],
        _context(),
        discovery_options={"header": True, "skip_rows": 1},
    )
    table = result["discovery"]["structures"][0]
    assessment = result["quality_assessments"][0]
    assert table["skipped_rows"] == 1
    assert [field["name"] for field in table["fields"]] == ["Year", "Jan", "Feb"]
    assert table["row_count"] == {"value": 2, "status": "exact"}
    assert assessment["execution"] == "succeeded"
    assert assessment["result"] == "pass"
    assert assessment["scope"]["evaluated_count"] == 2


def test_bronze_malformed_and_unsupported_inputs_report_stage_outcomes(tmp_path):
    malformed = tmp_path / "broken.csv"
    malformed.write_text('a,b\n"broken,2\n', encoding="utf-8")
    broken = process_bronze(malformed, [], _context())
    assert broken["stages"]["discovery"]["outcome"] == "failed"
    assert broken["processing"]["outcome"] == "failed"
    unsupported = tmp_path / "opaque.bin"
    unsupported.write_bytes(b"opaque")
    result = process_bronze(unsupported, [], _context())
    assert result["discovery"]["outcome"] == "unsupported"
    assert result["stages"]["profiling"]["outcome"] == "unavailable"


def test_quality_streams_multiple_rules_once_and_bounds_violations(tmp_path, monkeypatch):
    path = tmp_path / "rows.csv"
    path.write_text("id,value\n" + "".join(f"{i},bad\n" for i in range(5000)), encoding="utf-8")
    import dataris.quality as quality

    original = quality._iter_records
    scans = 0

    def counted(*args, **kwargs):
        nonlocal scans
        scans += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(quality, "_iter_records", counted)
    violations = []
    tracemalloc.start()
    assessments = assess(
        path,
        [
            QualityRule("rule://required", "required", "id"),
            QualityRule("rule://pattern", "pattern", "value", {"pattern": "^ok$"}),
        ],
        _context(),
        max_violations=3,
        violation_sink=violations,
    )
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert scans == 1
    assert assessments[0]["result"] == "pass"
    assert assessments[1]["scope"]["violation_count"] == 5000
    assert len(violations[0]["violations"]) == 3
    assert peak < 8_000_000


def test_unique_state_exhaustion_is_unknown_unless_duplicate_proves_failure(tmp_path):
    path = tmp_path / "rows.jsonl"
    path.write_text('{"id":1}\n{"id":2}\n{"id":3}\n', encoding="utf-8")
    result = assess(
        path, [QualityRule("rule://unique", "unique", "id")], _context(), max_unique_values=1
    )[0]
    assert result["result"] == "unknown"
    assert "state limit" in result["reason"]
    duplicate = tmp_path / "duplicates.jsonl"
    duplicate.write_text('{"id":1}\n{"id":1}\n{"id":3}\n', encoding="utf-8")
    result = assess(
        duplicate, [QualityRule("rule://unique", "unique", "id")], _context(), max_unique_values=1
    )[0]
    assert result["result"] == "fail"
    SchemaRegistry().validate(
        "https://dataris.invalid/schemas/quality-assessment.schema.json", result
    )


def test_scan_byte_limit_returns_unknown_without_losing_execution_success(tmp_path):
    path = tmp_path / "rows.csv"
    path.write_text("id\n123456789\n", encoding="utf-8")
    result = process_bronze(
        path,
        [QualityRule("rule://required", "required", "id")],
        _context(),
        max_scan_bytes=2,
    )
    assert result["quality_assessments"][0]["result"] == "unknown"
    assert result["quality_assessments"][0]["scope"]["evaluated_count"] == 0
    assert result["processing"]["outcome"] == "succeeded"
    assert result["integrity"]["outcome"] == "pass"
