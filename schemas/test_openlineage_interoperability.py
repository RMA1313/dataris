"""Offline validation against the pinned OpenLineage exchange schema."""

import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

SCHEMA_PATH = Path(__file__).parent / "openlineage-2.0.2.schema.json"
PROVENANCE_PATH = Path(__file__).parent / "openlineage-2.0.2.provenance.json"
RUN_EVENT_REF = "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent"


@pytest.fixture(scope="module")
def run_event_validator():
    schema_bytes = SCHEMA_PATH.read_bytes()
    provenance = json.loads(PROVENANCE_PATH.read_text(encoding="utf-8"))
    assert hashlib.sha256(schema_bytes).hexdigest() == provenance["sha256"]
    schema = json.loads(schema_bytes)
    Draft202012Validator.check_schema(schema)
    references = []

    def collect_references(value):
        if isinstance(value, dict):
            if "$ref" in value:
                references.append(value["$ref"])
            for child in value.values():
                collect_references(child)
        elif isinstance(value, list):
            for child in value:
                collect_references(child)

    collect_references(schema)
    assert all(reference.startswith("#/$defs/") for reference in references)
    registry = Registry().with_resource(schema["$id"], Resource.from_contents(schema))
    return Draft202012Validator(
        {"$ref": RUN_EVENT_REF}, registry=registry, format_checker=FormatChecker()
    )


def test_pinned_openlineage_run_event_validates_offline(run_event_validator):
    event = {
        "eventTime": "2026-01-01T00:05:00Z",
        "producer": "https://dataris.invalid/experiments/lineage",
        "schemaURL": RUN_EVENT_REF,
        "run": {"runId": "01890f3e-7b2c-7abc-8def-0123456789e3"},
        "job": {"namespace": "dataris.synthetic", "name": "acquire-population"},
        "inputs": [
            {"namespace": "urn:dataris:dataset", "name": "01890f3e-7b2c-7abc-8def-0123456789d1"}
        ],
        "outputs": [
            {"namespace": "urn:dataris:asset", "name": "01890f3e-7b2c-7abc-7def-0123456789a5"}
        ],
        "eventType": "COMPLETE",
    }
    run_event_validator.validate(event)


@pytest.mark.parametrize(
    "change",
    [
        {"eventType": "FINISHED"},
        {"run": {"runId": "not-a-uuid"}},
        {"job": {"name": "missing-namespace"}},
        {"eventTime": "not-a-date"},
    ],
)
def test_openlineage_rejects_invalid_run_event_fields(run_event_validator, change):
    event = {
        "eventTime": "2026-01-01T00:05:00Z",
        "producer": "https://dataris.invalid/experiments/lineage",
        "schemaURL": RUN_EVENT_REF,
        "run": {"runId": "01890f3e-7b2c-7abc-8def-0123456789e3"},
        "job": {"namespace": "dataris.synthetic", "name": "acquire-population"},
        "eventType": "COMPLETE",
    }
    event.update(change)
    assert not run_event_validator.is_valid(event)
