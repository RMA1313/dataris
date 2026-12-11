"""Focused tests for reusable metadata projection and quality evidence."""

import hashlib
import uuid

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
    assert results[0]["result"] == "unknown"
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
