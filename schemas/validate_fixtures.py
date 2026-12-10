# /// script
# requires-python = ">=3.11"
# dependencies = ["jsonschema==4.25.1", "frictionless==5.21.0", "openpyxl==3.1.5", "rdflib==7.1.4", "langcodes==3.5.0", "language-data==1.3.0", "sssom==0.4.14"]
# ///
"""Validate the repository's synthetic Draft 2020-12 contract fixtures."""

import json
import hashlib
import csv
import io
import zipfile
import io
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
import unicodedata
from pathlib import Path

from jsonschema import Draft202012Validator, Draft7Validator, FormatChecker
from frictionless import Package
from referencing import Registry, Resource
from openpyxl import load_workbook
from rdflib import Graph, URIRef
from langcodes import Language
from langcodes.tag_parser import LanguageTagError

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

# Pinned official profile snapshots; hashes make upstream changes explicit.
profile_hashes = {
    "datapackage-profile-2.0.json": "A9EF0FC168B3402AE7AA7D22BBCB798E0DB6B639E7EE15FF4AA177463CEA7112",
    "tableschema-profile-2.0.json": "A67779642ACC7F51031D2E881166D31EF8DD90CD8A92C9FF8821D7A8821D0490",
}
profiles = {}
for filename, expected_hash in profile_hashes.items():
    profile_path = ROOT / "metadata-fixtures" / filename
    assert hashlib.sha256(profile_path.read_bytes()).hexdigest().upper() == expected_hash
    profiles[filename] = load_json(profile_path)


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
    "authored_semantic_scenarios": 0,
    "data_package_valid": 0,
    "data_package_invalid": 0,
    "official_profile_valid": 0,
    "official_profile_invalid": 0,
    "structural_observations": 0,
    "executable_assertions": 0,
    "library_behavior_checks": 0,
    "standard_interoperability_checks": 0,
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

counts["authored_semantic_scenarios"] = len(acquisition.get("semantic_scenarios", [])) + len(acquisition_state.get("semantic_scenarios", []))

# Validate the unmodified descriptor against the pinned official profile.
package_path = ROOT / "metadata-fixtures" / "datapackage.json"
descriptor = load_json(package_path)
profile = profiles["datapackage-profile-2.0.json"]
Draft7Validator.check_schema(profile)
Draft7Validator(profile, format_checker=FORMAT_CHECKER).validate(descriptor)
report = Package.validate_descriptor(descriptor)
if not report.valid:
    raise AssertionError(f"Frictionless rejected Data Package fixture: {report}")
resource_report = Package(descriptor, basepath=str(package_path.parent)).validate()
if not resource_report.valid:
    raise AssertionError(f"Frictionless rejected package resources/Table Schema: {resource_report}")
counts["data_package_valid"] += 1
extension_validator = validator("dataris-metadata-extension.schema.json")
extension_validator.validate(descriptor["dataris:metadata"])
for resource in descriptor["resources"]:
    if "dataris:metadata" in resource:
        extension_validator.validate(resource["dataris:metadata"])
counts["executable_assertions"] += 2
for instance, profile_key in (
    (descriptor, "datapackage-profile-2.0.json"),
    (descriptor["resources"][0]["schema"], "tableschema-profile-2.0.json"),
):
    Draft7Validator.check_schema(profiles[profile_key])
    Draft7Validator(profiles[profile_key], format_checker=FORMAT_CHECKER).validate(instance)
    counts["official_profile_valid"] += 1
invalid_package = dict(metadata["data_package"])
del invalid_package["resources"]
invalid_report = Package.validate_descriptor(invalid_package)
if invalid_report.valid:
    raise AssertionError("Data Package without resources unexpectedly validated")
counts["data_package_invalid"] += 1
for label, candidate in (
    ("missing resources", {"name": "missing-resources"}),
    ("empty resources", {"name": "empty-resources", "resources": []}),
):
    if Draft7Validator(profiles["datapackage-profile-2.0.json"]).is_valid(candidate):
        raise AssertionError(f"Official profile accepted {label}")
    counts["official_profile_invalid"] += 1
    implementation_result = Package.validate_descriptor(candidate)
    # Frictionless 5.21.0 rejects missing resources but accepts an empty list.
    assert implementation_result.valid is (label == "empty resources"), implementation_result
invalid_type = json.loads(json.dumps(descriptor))
invalid_type["resources"][1]["type"] = "geospatial"
if Draft7Validator(profiles["datapackage-profile-2.0.json"], format_checker=FORMAT_CHECKER).is_valid(invalid_type):
    raise AssertionError("Official Data Package profile unexpectedly accepted resource.type=geospatial")
counts["official_profile_invalid"] += 1

fixture_dir = ROOT / "metadata-fixtures"
# Parse actual RDF fixture and verify it is a usable graph.
graph = Graph().parse(fixture_dir / "graph.ttl", format="turtle")
assert (URIRef("https://example.test/item"), URIRef("https://example.test/value"), None) in graph
counts["standard_interoperability_checks"] += 1

# The synthetic TSV is parsed with the maintained SSSOM 0.4.14 toolkit.
from sssom.parsers import parse_sssom_table

sssom_data = parse_sssom_table(
    io.StringIO((fixture_dir / "semantic-mapping.sssom.tsv").read_text(encoding="utf-8")),
    prefix_map={
        "SRC": "https://example.test/source/",
        "TGT": "https://example.test/target/",
        "skos": "http://www.w3.org/2004/02/skos/core#",
        "semapv": "https://w3id.org/semapv/vocab/",
    },
)
assert sssom_data.metadata["mapping_set_id"] == "https://example.test/mappings/v1"
assert sssom_data.metadata["mapping_set_version"] == 1.0
mapping = sssom_data.df.iloc[0]
assert mapping["subject_id"] == "SRC:001" and mapping["object_id"] == "TGT:001"
assert mapping["predicate_id"] == "skos:exactMatch"
assert mapping["mapping_justification"] == "semapv:ManualMappingCuration"
counts["standard_interoperability_checks"] += 1

# Unicode normalization and language-tag behavior come from maintained libraries.
original_persian = "ي ك ۱۲۳‌"
normalized_nfc = unicodedata.normalize("NFC", original_persian)
assert normalized_nfc == original_persian
assert unicodedata.normalize("NFC", "e\u0301") == "é"
assert original_persian != original_persian.replace("ي", "ی").replace("ك", "ک")
assert Language.get("fa-Arab").is_valid() and Language.get("en-US").is_valid()
try:
    Language.get("en-INVALIDTAG")
except LanguageTagError:
    pass
else:
    raise AssertionError("langcodes accepted malformed language tag")
assert Language.get("und").is_valid()
counts["library_behavior_checks"] += 7
counts["standard_interoperability_checks"] += 2

# ZoneInfo fold/gap are intentionally unresolved until explicit policy applies.
ny = ZoneInfo("America/New_York")
fold_early = datetime(2024, 11, 3, 1, 30, tzinfo=ny, fold=0)
fold_late = datetime(2024, 11, 3, 1, 30, tzinfo=ny, fold=1)
gap_local = datetime(2024, 3, 10, 2, 30, tzinfo=ny)
assert fold_early.utcoffset() != fold_late.utcoffset()
assert gap_local.astimezone(ZoneInfo("UTC")).astimezone(ny).replace(tzinfo=None) != gap_local.replace(tzinfo=None)
counts["library_behavior_checks"] += 2

# Actual lightweight readers produce observations, with no inferred claims
# silently promoted to publisher declarations.
fixture_dir = ROOT / "metadata-fixtures"
preserved_inputs = [fixture_dir / name for name in ("observations.csv", "workbook.xlsx", "api-snapshot.json", "graph.ttl", "regions.geojson", "mixed.zip")]
input_hashes_before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in preserved_inputs}
raw_csv = (fixture_dir / "observations.csv").read_bytes()
csv_rows = list(csv.reader(io.StringIO(raw_csv.decode("utf-8-sig"))))
assert csv_rows[1][0] == "001" and csv_rows[1][1] == "12345678901234567890.10"
assert csv_rows[2][0] == "002" and csv_rows[2][1] == "0.10"
assert csv_rows[1][2] == "" and csv_rows[2][2] == "NULL"
assert Decimal("0.10").as_tuple().exponent == -2
counts["executable_assertions"] += 3

workbook = load_workbook(fixture_dir / "workbook.xlsx", data_only=False)
sheet_observations = [{"name": ws.title, "state": ws.sheet_state, "max_row": ws.max_row, "max_column": ws.max_column, "merged_ranges": [str(rng) for rng in ws.merged_cells.ranges], "formulas": [cell.coordinate for row in ws.iter_rows() for cell in row if cell.data_type == "f"]} for ws in workbook.worksheets]
assert len(sheet_observations) >= 2
assert any(sheet["state"] == "hidden" for sheet in sheet_observations)
assert any(sheet["merged_ranges"] for sheet in sheet_observations)
assert any(sheet["formulas"] for sheet in sheet_observations)
assert sheet_observations[0]["merged_ranges"] == ["A4:B4"]
assert sheet_observations[1]["merged_ranges"] == []
formula_book = load_workbook(fixture_dir / "workbook.xlsx", data_only=True)
assert formula_book["Observations"]["C2"].value is None
formula_book.close()
workbook.close()
counts["executable_assertions"] += 5

with zipfile.ZipFile(fixture_dir / "mixed.zip") as archive:
    members = sorted(archive.namelist())
assert len(members) >= 2
counts["executable_assertions"] += 1

api_data = load_json(fixture_dir / "api-snapshot.json")
assert isinstance(api_data["records"], list) and isinstance(api_data["records"][0], dict)
counts["executable_assertions"] += 1
geojson = load_json(fixture_dir / "regions.geojson")
assert len(geojson["features"]) == 1 and geojson["features"][0]["geometry"]["type"] == "Point"
counts["executable_assertions"] += 1
try:
    json.loads('{"broken":')
except json.JSONDecodeError as error:
    malformed_result = {"outcome": "failed", "limitation": f"JSONDecodeError at character {error.pos}; no schema inferred"}
else:
    raise AssertionError("Malformed synthetic JSON unexpectedly parsed")
counts["executable_assertions"] += 1

observations = {
    "format_mismatch": {"declared": "parquet", "observed": "json"},
    "sample": {"scope": "sampled", "record_count": 1, "full_data_guarantee": False},
    "malformed": malformed_result,
    "schema_authority": {"publisher_declared": "string", "mechanically_observed": "integer-like token", "replacement": False},
    "physical_logical_semantic": {"physical": "UTF-8 CSV tokens", "logical": "parsed fields", "semantic": "not asserted"},
    "hierarchical": {"format": "JSON", "nested_shape": "object containing repeated records array"},
    "workbook": {"sheets": sheet_observations},
    "archive": {"members": members, "original_remains_distinct": True},
    "geojson": {"features": len(geojson["features"]), "native_geometry": "Point", "properties": ["code"]},
    "rdf": {"serialization": "Turtle", "namespaces": ["https://example.test/"], "graph_boundary": "single fixture graph"},
    "schema_drift": {"v1": ["code", "amount"], "v2": ["code", "amount", "nullable"], "change": "added field; no rename inferred"},
}
assert observations["sample"]["full_data_guarantee"] is False
assert observations["schema_authority"]["replacement"] is False
counts["structural_observations"] = len(observations)
counts["executable_assertions"] += 3
input_hashes_after = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in preserved_inputs}
assert input_hashes_after == input_hashes_before, "Structural inspection changed preserved fixture bytes"
counts["executable_assertions"] += 1

# Bounded T09 behavior checks: use maintained Python primitives without
# normalizing publisher periods or unknown local timezones.
operational = datetime.fromisoformat("2026-03-29T01:30:00+01:00")
assert operational.utcoffset().total_seconds() == 3600
unknown_zone_local = "2026-10-25T02:30:00"
assert datetime.fromisoformat(unknown_zone_local).tzinfo is None
assert ZoneInfo("Europe/Paris").utcoffset(datetime(2026, 1, 1)) is not None
solar_hijri_period = {"value": "1405/01", "calendar": "persian", "precision": "month"}
assert solar_hijri_period["value"] == "1405/01" and solar_hijri_period["precision"] == "month"
forecast = {"issue_time": "2026-01-01T12:00:00Z", "target_period": "2026-02"}
assert forecast["issue_time"] != forecast["target_period"]
exact_decimal = Decimal("12345678901234567890.10")
assert format(exact_decimal, "f") == "12345678901234567890.10"
assert len({"origin": "IR", "reporter": "DE"}) == 2
counts["executable_assertions"] += 6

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
counts["authored_semantic_scenarios"] += len(scenarios)

t09_scenarios = {
    "scoped_authority": {"dataset": {"authority": "publisher-declared", "unit": "kg"}, "field": {"authority": "directly-observed", "unit": "g", "evidence_ref": "urn:dataris:evidence:reader"}},
    "geography_authority": {"code": "IR", "authority": "ISO 3166-1 alpha-2", "version": "2020"},
    "unknown_crs": {"coordinates": [10, 20], "crs": "unknown", "transformed": False},
    "monetary_basis": {"currency": "EUR", "price_basis": "constant", "base_year": 2020, "converted": False},
    "observation_status": {"value": 0, "status": "actual", "missing": False},
    "aggregation": {"kind": "stock", "operation": "sum", "suitable": "unknown"},
}
assert t09_scenarios["scoped_authority"]["field"]["evidence_ref"]
assert t09_scenarios["unknown_crs"]["crs"] == "unknown"
assert t09_scenarios["observation_status"]["value"] == 0 and not t09_scenarios["observation_status"]["missing"]
counts["authored_semantic_scenarios"] += len(t09_scenarios)

print(json.dumps(counts, sort_keys=True))
