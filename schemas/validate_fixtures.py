# /// script
# requires-python = ">=3.11"
# dependencies = ["jsonschema==4.25.1", "frictionless==5.21.0"]
# ///
"""Validate the repository's synthetic Draft 2020-12 contract fixtures."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from frictionless import Package
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent
FORMAT_CHECKER = FormatChecker()


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


schemas = {path.name: load_json(path) for path in ROOT.glob("*.schema.json")}
resources = []
for schema in schemas.values():
    Draft202012Validator.check_schema(schema)
    if schema.get("$id"):
        resources.append((schema["$id"], Resource.from_contents(schema)))
registry = Registry().with_resources(resources)


def validator(schema_name):
    return Draft202012Validator(
        schemas[schema_name], registry=registry, format_checker=FORMAT_CHECKER
    )


identity = load_json(ROOT / "identity.examples.json")
contracts = load_json(ROOT / "contracts.examples.json")
lifecycle = load_json(ROOT / "lifecycle-assessment.examples.json")
acceptance = load_json(ROOT / "layer-acceptance.examples.json")
storage_assets = load_json(ROOT / "storage-assets.examples.json")
acquisition = load_json(ROOT / "acquisition.examples.json")
acquisition_state = load_json(ROOT / "acquisition-state.examples.json")
metadata = load_json(ROOT / "metadata.examples.json")
counts = {
    "schema_checks": len(schemas),
    "identity_valid": 0,
    "identity_invalid": 0,
    "contract_valid": 0,
    "contract_invalid": 0,
    "collector_config_valid": 0,
    "collector_config_invalid": 0,
    "lifecycle_valid": 0,
    "lifecycle_invalid": 0,
    "acceptance_valid": 0,
    "acceptance_invalid": 0,
    "identity_composition_valid": 0,
    "storage_asset_valid": 0,
    "storage_asset_invalid": 0,
    "acquisition_valid": 0,
    "acquisition_invalid": 0,
    "acquisition_state_valid": 0,
    "acquisition_state_invalid": 0,
    "semantic_scenarios": 0,
    "data_package_valid": 0,
    "data_package_invalid": 0,
}

identity_validator = Draft202012Validator(
    schemas["identity.schema.json"], registry=registry, format_checker=FORMAT_CHECKER
)
for item in identity["valid"]:
    identity_validator.validate(item)
    counts["identity_valid"] += 1
for case in identity["invalid"]:
    if identity_validator.is_valid(case["instance"]):
        raise AssertionError(f"Identity negative fixture unexpectedly valid: {case['name']}")
    counts["identity_invalid"] += 1

composition_validator = Draft202012Validator(
    identity["synthetic_entity_schema"], registry=registry, format_checker=FORMAT_CHECKER
)
composition_validator.validate(identity["synthetic_entity_valid"])
counts["identity_composition_valid"] += 1

collection_keys = {
    "collector.schema.json": "collectors",
    "source.schema.json": "sources",
    "project.schema.json": "projects",
}
for schema_name, key in collection_keys.items():
    v = validator(schema_name)
    for item in contracts["valid"][key]:
        v.validate(item)
        counts["contract_valid"] += 1
for case in contracts["invalid"] + contracts["required_rejections"]:
    if validator(case["schema"] + ".schema.json").is_valid(case["instance"]):
        raise AssertionError(f"Contract negative fixture unexpectedly valid: {case['name']}")
    counts["contract_invalid"] += 1

config_validator = validator("synthetic-http-config.schema.json")
config = contracts["collector_config"]
config_validator.validate(config["valid"])
counts["collector_config_valid"] += 1
for invalid_config in (config["invalid"], config["source_invalid"]):
    if config_validator.is_valid(invalid_config):
        raise AssertionError("Invalid collector-specific configuration unexpectedly valid")
    counts["collector_config_invalid"] += 1

lifecycle_validator = validator("lifecycle-assessment.schema.json")
for item in lifecycle["valid"]:
    lifecycle_validator.validate(item)
    counts["lifecycle_valid"] += 1
for case in lifecycle["invalid"]:
    if lifecycle_validator.is_valid(case["instance"]):
        raise AssertionError(f"Lifecycle negative fixture unexpectedly valid: {case['name']}")
    counts["lifecycle_invalid"] += 1

acceptance_validator = validator("layer-acceptance.schema.json")
for item in acceptance["valid"]:
    acceptance_validator.validate(item)
    counts["acceptance_valid"] += 1
for case in acceptance["invalid"]:
    if acceptance_validator.is_valid(case["instance"]):
        raise AssertionError(f"Layer acceptance negative fixture unexpectedly valid: {case['name']}")
    counts["acceptance_invalid"] += 1

for group, schema_name in (("storage_valid", "storage.schema.json"), ("asset_valid", "asset.schema.json"), ("location_valid", "asset-location.schema.json")):
    v = validator(schema_name)
    for item in storage_assets[group]:
        v.validate(item)
        counts["storage_asset_valid"] += 1
for group, schema_name in (("storage_invalid", "storage.schema.json"), ("asset_invalid", "asset.schema.json"), ("location_invalid", "asset-location.schema.json")):
    v = validator(schema_name)
    for case in storage_assets[group]:
        if v.is_valid(case["instance"]):
            raise AssertionError(f"Storage/asset negative fixture unexpectedly valid: {case['name']}")
        counts["storage_asset_invalid"] += 1

for examples, schema_name, valid_key, invalid_key, label in (
    (acquisition, "acquisition.schema.json", "acquisition_valid", "acquisition_invalid", "Acquisition"),
    (acquisition_state, "acquisition-state.schema.json", "acquisition_state_valid", "acquisition_state_invalid", "Acquisition state"),
):
    v = validator(schema_name)
    for item in examples["valid"]:
        v.validate(item)
        counts[valid_key] += 1
    for case in examples["invalid"]:
        if v.is_valid(case["instance"]):
            raise AssertionError(f"{label} negative fixture unexpectedly valid: {case['name']}")
        counts[invalid_key] += 1

counts["semantic_scenarios"] = len(acquisition.get("semantic_scenarios", [])) + len(acquisition_state.get("semantic_scenarios", []))

# Validate the standard descriptor and its resources with Frictionless; keep
# Dataris identity/evidence links outside the upstream structural contract.
package_path = ROOT / "metadata-fixtures" / "datapackage.json"
report = Package.validate_descriptor(str(package_path))
if not report.valid:
    raise AssertionError(f"Frictionless rejected Data Package fixture: {report}")
resource_report = Package(str(package_path)).validate()
if not resource_report.valid:
    raise AssertionError(f"Frictionless rejected package resources/Table Schema: {resource_report}")
counts["data_package_valid"] += 1
invalid_package = dict(metadata["data_package"])
del invalid_package["resources"]
invalid_report = Package.validate_descriptor(invalid_package)
if invalid_report.valid:
    raise AssertionError("Data Package without resources unexpectedly validated")
counts["data_package_invalid"] += 1

# Scenario assertions demonstrate authority, portability, and honest unknowns;
# these are semantic requirements, not properties invented for the DP schema.
scenarios = metadata["scenarios"]
assert scenarios["missing_publisher_metadata"]["publisher"] is None
assert scenarios["observed_vs_declared"]["publisher_declared"]["value"] != scenarios["observed_vs_declared"]["directly_observed"]["value"]
assert scenarios["language_and_translation"]["original_language"] == "fa"
assert scenarios["language_and_translation"]["original_title"] != scenarios["language_and_translation"]["translation"]
assert scenarios["unknown_redistribution"]["rights"] == "unknown"
assert scenarios["unknown_redistribution"]["delivery_authorized"] is False
assert scenarios["relocation"]["evidence_ref"] == scenarios["relocation"]["evidence_ref_after_relocation"]
assert len(scenarios["multiple_distributions"]["resource_refs"]) == 2
counts["semantic_scenarios"] += len(scenarios)

print(json.dumps(counts, sort_keys=True))
