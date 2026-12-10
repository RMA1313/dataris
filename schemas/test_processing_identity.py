"""Fingerprint semantics and processing provenance contract evidence."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from processing_identity import processing_fingerprint, unordered_dependencies
from rdflib import Graph


@pytest.fixture
def semantic_inputs():
    return {
        "inputs": [
            {"entity_ref": "asset:input-a", "sha256": "a" * 64},
            {"entity_ref": "asset:input-b", "sha256": "b" * 64},
        ],
        "definition": {"id": "transform:monthly", "version": "3.2"},
        "parameters": {"threshold": Decimal("0.1000"), "effective_date": date(2025, 1, 1)},
        "references": [{"id": "mapping:regions", "version": "2025-01"}],
        "contracts": ["contract:schema-v2"],
        "implementation": "git:0123456789abcdef",
        "environment": "lock:uv.lock-sha256-abc123",
    }


def test_identical_effective_inputs_have_identical_fingerprint(semantic_inputs):
    assert processing_fingerprint(semantic_inputs) == processing_fingerprint(semantic_inputs)


def test_object_key_order_does_not_affect_fingerprint(semantic_inputs):
    reverse = dict(reversed(list(semantic_inputs.items())))
    reverse["parameters"] = dict(reversed(list(semantic_inputs["parameters"].items())))
    assert processing_fingerprint(semantic_inputs) == processing_fingerprint(reverse)


def test_meaningful_input_order_changes_fingerprint(semantic_inputs):
    changed = {**semantic_inputs, "inputs": list(reversed(semantic_inputs["inputs"]))}
    assert processing_fingerprint(semantic_inputs) != processing_fingerprint(changed)


def test_unordered_dependencies_are_normalized_explicitly():
    first = [{"id": "ref:b", "version": "2"}, {"id": "ref:a", "version": "1"}]
    second = list(reversed(first))
    first_fingerprint = processing_fingerprint({"refs": unordered_dependencies(first)})
    second_fingerprint = processing_fingerprint({"refs": unordered_dependencies(second)})
    assert first_fingerprint == second_fingerprint


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("inputs", 0, "sha256"), "c" * 64),
        (("parameters", "threshold"), Decimal("0.1001")),
        (("references", 0, "version"), "2025-02"),
        (("contracts", 0), "contract:schema-v3"),
        (("definition", "version"), "3.3"),
        (("implementation",), "git:fedcba9876543210"),
    ],
)
def test_changed_material_dependency_changes_fingerprint(semantic_inputs, path, value):
    changed = {
        key: (
            [dict(item) if isinstance(item, dict) else item for item in value]
            if isinstance(value, list)
            else dict(value)
            if isinstance(value, dict)
            else value
        )
        for key, value in semantic_inputs.items()
    }
    current = changed
    for key in path[:-1]:
        current = current[key]
    current[path[-1]] = value
    assert processing_fingerprint(semantic_inputs) != processing_fingerprint(changed)


def test_storage_location_is_not_a_semantic_fingerprint_input(semantic_inputs):
    relocated = {**semantic_inputs, "storage_location": "s3://another-bucket/path"}
    baseline = {**semantic_inputs, "storage_location": "file:///original/path"}
    assert processing_fingerprint(baseline) == processing_fingerprint(relocated)


def test_execution_attempt_identity_is_not_a_fingerprint_input(semantic_inputs):
    first = {**semantic_inputs, "execution_id": "attempt:one"}
    second = {**semantic_inputs, "execution_id": "attempt:two"}
    assert processing_fingerprint(first) == processing_fingerprint(second)


def test_exact_decimal_values_are_retained(semantic_inputs):
    changed = {**semantic_inputs, "parameters": {"threshold": Decimal("0.10000000000000000001")}}
    assert processing_fingerprint(semantic_inputs) != processing_fingerprint(changed)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (Decimal("1"), {"$decimal": "1"}),
        (date(2025, 1, 1), {"$date": "2025-01-01"}),
        (True, 1),
        (["value"], ("value",)),
        (["a", "b"], {"0": "a", "1": "b"}),
    ],
)
def test_supported_types_and_structures_have_distinct_fingerprints(first, second):
    assert processing_fingerprint({"value": first}) != processing_fingerprint({"value": second})


@pytest.mark.parametrize(
    "value",
    [0.1, float("nan"), {1: "non-string key"}, {"values": {"ambiguous", "set"}}, b"bytes"],
)
def test_ambiguous_or_unsupported_values_are_rejected(value):
    with pytest.raises(TypeError):
        processing_fingerprint({"value": value})


@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")])
def test_non_finite_decimal_values_are_rejected(value):
    with pytest.raises(ValueError, match="finite"):
        processing_fingerprint({"value": value})


@pytest.mark.parametrize("value", [object(), frozenset({"value"}), bytearray(b"bytes")])
def test_unsupported_values_are_rejected(value):
    with pytest.raises(TypeError, match="Unsupported fingerprint value"):
        processing_fingerprint({"value": value})


def test_naive_datetimes_are_rejected():
    with pytest.raises(ValueError, match="timezone"):
        processing_fingerprint({"timestamp": datetime(2025, 1, 1)})


def test_aware_datetimes_are_normalized_to_utc():
    first = datetime(2025, 1, 1, tzinfo=UTC)
    second = datetime.fromisoformat("2025-01-01T03:30:00+03:30")
    assert processing_fingerprint({"timestamp": first}) == processing_fingerprint(
        {"timestamp": second}
    )


def test_processing_schema_covers_multiple_inputs_and_outputs(validator_factory):
    record = {
        "contract_version": "1.0",
        "execution_id": "01890f3e-7b2c-7abc-8def-0123456789b1",
        "definition": {
            "id": "01890f3e-7b2c-7abc-8def-0123456789b2",
            "version": "1.2",
            "operation": "integration",
        },
        "fingerprint": {
            "specification": "dataris-processing-v2",
            "algorithm": "sha-256",
            "value": "a" * 64,
            "reuse_eligibility": "eligible_for_evaluation",
        },
        "started_at": "2025-01-01T00:00:00Z",
        "completed_at": "2025-01-01T00:01:00Z",
        "outcome": "succeeded",
        "inputs": [
            {
                "role": "primary",
                "position": 0,
                "entity_ref": "asset:one",
                "content_sha256": "b" * 64,
            },
            {"role": "mapping", "position": 1, "entity_ref": "asset:two"},
        ],
        "outputs": [
            {
                "logical_ref": "product:joined",
                "asset_ref": "01890f3e-7b2c-7abc-8def-0123456789b3",
                "disposition": "produced",
                "content_sha256": "c" * 64,
            },
            {
                "logical_ref": "documentation:lineage",
                "asset_ref": "01890f3e-7b2c-7abc-8def-0123456789b4",
                "disposition": "produced",
            },
        ],
        "agent_ref": "agent:software:test-transformer",
        "source_revision": "git:0123456789abcdef",
        "configuration_ref": "config:sha256:1234",
        "contract_refs": ["contract:table-v2"],
        "reference_refs": ["mapping:regions@2025-01"],
        "environment_ref": "lock:uv.lock@revision:abc",
        "evidence_refs": ["evidence:run:synthetic"],
    }
    validator_factory("processing.schema.json").validate(record)
    record["outcome"] = "failed"
    record["outputs"] = []
    assert not validator_factory("processing.schema.json").is_valid(record)


def test_processing_record_examples(validator_factory, examples):
    validator = validator_factory("processing.schema.json")
    data = examples["processing"]
    for instance in data["valid"]:
        validator.validate(instance)
    for case in data["invalid"]:
        assert not validator.is_valid(case["instance"]), case["name"]


def test_prov_o_graph_parses_with_rdflib():
    graph = Graph().parse(
        data="""@prefix prov: <http://www.w3.org/ns/prov#> .
@prefix ex: <https://dataris.invalid/example/> .
ex:input a prov:Entity .
ex:run a prov:Activity ; prov:used ex:input ; prov:wasAssociatedWith ex:software .
ex:output a prov:Entity ; prov:wasGeneratedBy ex:run ; prov:wasDerivedFrom ex:input .
ex:software a prov:SoftwareAgent .
""",
        format="turtle",
    )
    assert len(graph) == 8
