"""Metadata, quality, and official profile validation behavior."""

import hashlib
import json

import pytest
from frictionless import Package
from jsonschema import Draft7Validator
from langcodes import Language
from langcodes.tag_parser import LanguageTagError

PROFILE_HASHES = {
    "datapackage-profile-2.0.json": (
        "A9EF0FC168B3402AE7AA7D22BBCB798E0DB6B639E7EE15FF4AA177463CEA7112"
    ),
    "tableschema-profile-2.0.json": (
        "A67779642ACC7F51031D2E881166D31EF8DD90CD8A92C9FF8821D7A8821D0490"
    ),
}


def test_data_package_with_native_frictionless_validation(metadata_fixture_directory):
    descriptor_path = metadata_fixture_directory / "datapackage.json"
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    profile_path = metadata_fixture_directory / "datapackage-profile-2.0.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert (
        hashlib.sha256(profile_path.read_bytes()).hexdigest().upper()
        == PROFILE_HASHES[profile_path.name]
    )
    Draft7Validator.check_schema(profile)
    Draft7Validator(profile).validate(descriptor)
    assert Package.validate_descriptor(descriptor).valid
    assert Package(descriptor, basepath=str(metadata_fixture_directory)).validate().valid


def test_missing_resources_rejected_by_frictionless(examples):
    descriptor = {"name": "missing-resources"}
    assert not Package.validate_descriptor(descriptor).valid


def test_empty_resources_limitation_is_explicit():
    assert Package.validate_descriptor({"name": "empty-resources", "resources": []}).valid


def test_frictionless_evaluates_synthetic_table_constraints(tmp_path):
    data_path = tmp_path / "observations.csv"
    data_path.write_text(
        "id,age,code\n1,25,A\n1,not-an-integer,Z\n",
        encoding="utf-8",
    )
    package = Package(
        {
            "resources": [
                {
                    "name": "observations",
                    "path": data_path.name,
                    "schema": {
                        "fields": [
                            {"name": "id", "type": "integer", "constraints": {"unique": True}},
                            {"name": "age", "type": "integer", "constraints": {"required": True}},
                            {"name": "code", "type": "string", "constraints": {"enum": ["A", "B"]}},
                        ]
                    },
                }
            ]
        },
        basepath=str(tmp_path),
    )
    report = package.validate()
    assert not report.valid
    assert report.stats["errors"] > 0


@pytest.mark.parametrize(
    "label, candidate",
    [
        ("missing", {"name": "missing-resources"}),
        ("empty", {"name": "empty-resources", "resources": []}),
    ],
)
def test_pinned_official_profile_resource_requirement(metadata_fixture_directory, label, candidate):
    profile = json.loads(
        (metadata_fixture_directory / "datapackage-profile-2.0.json").read_text(encoding="utf-8")
    )
    Draft7Validator.check_schema(profile)
    assert not Draft7Validator(profile).is_valid(candidate), label
    # Frictionless 5.21.0 currently accepts empty but present resources.
    assert Package.validate_descriptor(candidate).valid is (label == "empty")


def test_data_package_and_table_schema_official_profiles(metadata_fixture_directory):
    descriptor = json.loads(
        (metadata_fixture_directory / "datapackage.json").read_text(encoding="utf-8")
    )
    table_schema = json.loads(
        (metadata_fixture_directory / "tableschema-profile-2.0.json").read_text(encoding="utf-8")
    )
    table_schema_path = metadata_fixture_directory / "tableschema-profile-2.0.json"
    assert (
        hashlib.sha256(table_schema_path.read_bytes()).hexdigest().upper()
        == PROFILE_HASHES[table_schema_path.name]
    )
    Draft7Validator.check_schema(table_schema)
    Draft7Validator(table_schema).validate(descriptor["resources"][0]["schema"])


def test_portable_bronze_bag_is_validated_by_bagit_and_frictionless(tmp_path):
    import bagit

    payload = tmp_path / "payload-source"
    payload.mkdir()
    resource_path = payload / "observations.csv"
    resource_path.write_bytes(b"id,value\n1,42\n")
    descriptor = {
        "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
        "name": "synthetic-bronze-snapshot",
        "id": "urn:dataris:dataset:synthetic-1",
        "version": "snapshot:synthetic-1",
        "licenses": [
            {"name": "CC0-1.0", "path": "https://creativecommons.org/publicdomain/zero/1.0/"}
        ],
        "resources": [
            {
                "name": "observations",
                "path": "data/observations.csv",
                "format": "csv",
                "mediatype": "text/csv",
                "bytes": resource_path.stat().st_size,
            }
        ],
        "dataris:delivery": {
            "layer": "Bronze",
            "acceptance_ref": "urn:dataris:acceptance:synthetic-1",
            "source_refs": ["urn:dataris:acquisition:synthetic-1"],
            "limitations": ["Public license metadata alone does not grant redistribution rights."],
        },
    }
    (tmp_path / "datapackage.json").write_text(json.dumps(descriptor), encoding="utf-8")
    bag = bagit.make_bag(str(payload), checksums=["sha256"])
    # Keep the descriptor as a tag file at the bag root, where consumers expect it.
    (payload / "datapackage.json").write_text(json.dumps(descriptor), encoding="utf-8")
    bag = bagit.Bag(str(payload))
    assert bag.is_valid()
    assert Package.validate_descriptor(descriptor).valid

    bag_resource_path = payload / "data" / "observations.csv"
    original = bag_resource_path.read_bytes()
    bag_resource_path.write_bytes(b"id,value\n1,99\n")
    assert not bagit.Bag(str(payload)).is_valid()
    bag_resource_path.write_bytes(original)
    bag_resource_path.unlink()
    assert not bagit.Bag(str(payload)).is_valid()


def test_invalid_resource_type_rejected_by_official_profile(metadata_fixture_directory):
    descriptor = json.loads(
        (metadata_fixture_directory / "datapackage.json").read_text(encoding="utf-8")
    )
    descriptor["resources"][1]["type"] = "geospatial"
    profile = json.loads(
        (metadata_fixture_directory / "datapackage-profile-2.0.json").read_text(encoding="utf-8")
    )
    assert not Draft7Validator(profile).is_valid(descriptor)


@pytest.mark.parametrize("extension", [{}, {"assertions": []}, {"dataset_ref": "  "}])
def test_metadata_extension_requires_meaningful_content(validator_factory, extension):
    assert not validator_factory("dataris-metadata-extension.schema.json").is_valid(extension)


@pytest.mark.parametrize(
    "assertion",
    [
        {"property": " ", "authority": "publisher-declared", "value": "x", "evidence_ref": "urn:e"},
        {
            "property": "title",
            "authority": "directly-observed",
            "value": "x",
            "evidence_ref": " ",
            "scope": {"kind": "field", "field": "amount"},
        },
        {
            "property": "title",
            "authority": "translated",
            "value": "x",
            "evidence_ref": "urn:e",
            "language": "en",
        },
        {
            "property": "title",
            "authority": "transliterated",
            "value": "x",
            "evidence_ref": "urn:e",
            "language": "en",
            "method": " ",
        },
    ],
)
def test_metadata_assertion_rejects_blank_or_incomplete_fields(validator_factory, assertion):
    assert not validator_factory("dataris-metadata-extension.schema.json").is_valid(
        {"assertions": [assertion]}
    )


@pytest.mark.parametrize("language_tag", ["en-INVALIDTAG", "en-abc$def"])
def test_language_tags_are_validated_by_langcodes(language_tag):
    with pytest.raises(LanguageTagError):
        Language.get(language_tag)


def assertion_languages_are_valid(extension: dict) -> bool:
    for assertion in extension.get("assertions", []):
        if "language" not in assertion:
            continue
        try:
            if not Language.get(assertion["language"]).is_valid():
                return False
        except LanguageTagError:
            return False
    return True


def test_extension_language_tags_use_langcodes(metadata_fixture_directory):
    descriptor = json.loads(
        (metadata_fixture_directory / "datapackage.json").read_text(encoding="utf-8")
    )
    assert assertion_languages_are_valid(descriptor["resources"][0]["dataris:metadata"])
    malformed_extension = {
        "assertions": [
            {
                "property": "title",
                "authority": "translated",
                "value": "x",
                "evidence_ref": "urn:e",
                "language": "en-INVALIDTAG",
                "method": "human translation",
            }
        ]
    }
    assert not assertion_languages_are_valid(malformed_extension)


@pytest.mark.parametrize(
    "scope",
    [
        {"kind": "field"},
        {"kind": "resource"},
        {"kind": "series"},
        {"kind": "dimension"},
        {"kind": "observation"},
    ],
)
def test_scoped_metadata_assertions_require_scope_identifiers(validator_factory, scope):
    assertion = {
        "property": "title",
        "authority": "directly-observed",
        "value": "x",
        "evidence_ref": "urn:e",
        "scope": scope,
    }
    assert not validator_factory("dataris-metadata-extension.schema.json").is_valid(
        {"assertions": [assertion]}
    )


def test_dataset_scope_and_unknown_authority_remain_valid(validator_factory):
    extension = {
        "assertions": [
            {
                "property": "methodology",
                "authority": "unknown",
                "value": None,
                "scope": {"kind": "dataset"},
            }
        ]
    }
    validator_factory("dataris-metadata-extension.schema.json").validate(extension)


def test_package_extension_uses_single_assertion_representation(metadata_fixture_directory):
    descriptor = json.loads(
        (metadata_fixture_directory / "datapackage.json").read_text(encoding="utf-8")
    )
    assert "assertions" in descriptor["dataris:metadata"]
    assert "claims" not in descriptor["dataris:metadata"]
