"""Structural contract regression cases."""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from dataris.validation import SchemaRegistry


@pytest.mark.parametrize(
    "schema_name",
    [
        "identity.schema.json",
        "dataris-metadata-extension.schema.json",
        "quality-assessment.schema.json",
    ],
)
def test_schema_is_valid_draft_2020_12(schemas, schema_name):
    Draft202012Validator.check_schema(schemas[schema_name])


def test_schema_registry_rejects_duplicate_identifiers():
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "urn:test"}
    with pytest.raises(ValueError, match="Duplicate schema identifier"):
        SchemaRegistry({"first.schema.json": schema, "second.schema.json": schema.copy()})


def test_schema_registry_rejects_unsupported_dialect():
    schema = {"$schema": "https://json-schema.org/draft/2019-09/schema", "$id": "urn:test"}
    with pytest.raises(ValueError, match="Unsupported schema dialect"):
        SchemaRegistry({"legacy": schema})


@pytest.mark.parametrize(
    ("schema_name", "valid_key", "invalid_key"),
    [
        ("lifecycle-assessment.schema.json", "valid", "invalid"),
        ("layer-acceptance.schema.json", "valid", "invalid"),
    ],
)
def test_lifecycle_contract_examples(
    validator_factory, examples, schema_name, valid_key, invalid_key
):
    validator = validator_factory(schema_name)
    example_set = examples[schema_name.removesuffix(".schema.json")]
    for instance in example_set[valid_key]:
        validator.validate(instance)
    for case in example_set[invalid_key]:
        assert not validator.is_valid(case["instance"]), case["name"]


@pytest.mark.parametrize(
    ("schema_name", "valid_group", "invalid_group"),
    [
        ("storage.schema.json", "storage_valid", "storage_invalid"),
        ("asset.schema.json", "asset_valid", "asset_invalid"),
        ("asset-location.schema.json", "location_valid", "location_invalid"),
    ],
)
def test_storage_contract_examples(
    validator_factory, examples, schema_name, valid_group, invalid_group
):
    validator = validator_factory(schema_name)
    data = examples["storage-assets"]
    for instance in data[valid_group]:
        validator.validate(instance)
    for case in data[invalid_group]:
        assert not validator.is_valid(case["instance"]), case["name"]


@pytest.mark.parametrize(
    ("example_name", "schema_name", "valid_key", "invalid_key"),
    [
        ("acquisition", "acquisition.schema.json", "valid", "invalid"),
        ("acquisition-state", "acquisition-state.schema.json", "valid", "invalid"),
    ],
)
def test_acquisition_contract_examples(
    validator_factory, examples, example_name, schema_name, valid_key, invalid_key
):
    validator = validator_factory(schema_name)
    data = examples[example_name]
    for instance in data[valid_key]:
        validator.validate(instance)
    for case in data[invalid_key]:
        assert not validator.is_valid(case["instance"]), case["name"]


@pytest.mark.parametrize(
    "schema_name, valid_key",
    [
        ("collector.schema.json", "collectors"),
        ("source.schema.json", "sources"),
        ("project.schema.json", "projects"),
    ],
)
def test_configuration_contract_examples(validator_factory, examples, schema_name, valid_key):
    validator = validator_factory(schema_name)
    data = examples["contracts"]
    for instance in data["valid"][valid_key]:
        validator.validate(instance)
    for case in data["invalid"] + data["required_rejections"]:
        if case["schema"] == schema_name.removesuffix(".schema.json"):
            assert not validator.is_valid(case["instance"]), case["name"]


def test_synthetic_collector_configuration(validator_factory, examples):
    validator = validator_factory("synthetic-http-config.schema.json")
    config = examples["contracts"]["collector_config"]
    validator.validate(config["valid"])
    assert not validator.is_valid(config["invalid"])
    assert not validator.is_valid(config["source_invalid"])


def test_identity_examples_and_composition(examples):
    data = examples["identity"]
    schema = data["synthetic_entity_schema"]
    identity_schema = json.loads(
        (
            Path(__file__).parents[1] / "src" / "dataris" / "schemas" / "identity.schema.json"
        ).read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    combined = SchemaRegistry(
        {
            "identity.schema.json": identity_schema,
            "https://dataris.invalid/schemas/synthetic-entity.schema.json": schema,
        }
    )
    combined.validator("https://dataris.invalid/schemas/synthetic-entity.schema.json").validate(
        data["synthetic_entity_valid"]
    )


def test_quality_assessment_examples(validator_factory, examples):
    validator = validator_factory("quality-assessment.schema.json")
    data = examples["quality-assessment"]
    for instance in data["valid"]:
        validator.validate(instance)
    for case in data["invalid"]:
        assert not validator.is_valid(case["instance"]), case["name"]


def test_delivery_contract_records_and_rejections(validator_factory, examples):
    validator = validator_factory("delivery.schema.json")
    data = examples["delivery"]
    for key in ("policy", "publication", "attempt", "receipt"):
        validator.validate(data[key])

    invalid_records = {
        "delivery_policy": data["policy"],
        "publication": data["publication"],
        "delivery_attempt": data["attempt"],
    }
    for case in data["invalid"]:
        candidate = deepcopy(invalid_records[case["kind"]])
        if "remove" in case:
            candidate.pop(case["remove"])
        candidate.update(case.get("set", {}))
        assert not validator.is_valid(candidate), case["name"]


def test_delivery_attempt_and_publication_have_distinct_ids(examples):
    delivery = examples["delivery"]
    assert delivery["attempt"]["attempt_id"] != delivery["publication"]["publication_id"]


def test_delivery_receipt_does_not_invent_consumer_acknowledgment(examples):
    assert examples["delivery"]["receipt"]["acknowledgment"]["status"] == "not_requested"
