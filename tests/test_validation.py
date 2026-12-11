"""Runtime contract registry and configuration JSON-compatibility checks."""

import json
from pathlib import Path

import pytest

from dataris.configuration import ConfigurationError, load_validated_yaml
from dataris.validation import (
    InstanceValidationError,
    RegistryError,
    SchemaRegistry,
    UnknownContractError,
)

IDENTITY = "https://dataris.invalid/schemas/identity.schema.json"
SOURCE = "https://dataris.invalid/schemas/source.schema.json"


def test_loads_packaged_authoritative_contracts() -> None:
    registry = SchemaRegistry()
    assert IDENTITY in registry.identifiers
    registry.validate(
        IDENTITY,
        {
            "contract_version": "1.0",
            "id": "01890f3e-7b2c-7abc-8def-0123456789ab",
            "kind": "dataset",
        },
    )


def test_disabled_catalog_reference_can_defer_collector_selection() -> None:
    source = {
        "contract_version": "1.0",
        "id": "01890f3e-7b2c-7abc-8def-0123456789c1",
        "kind": "source",
        "name": "Official portal reference",
        "access_locations": ["https://example.org/catalog"],
        "access_method": "web",
        "collector_discovery_hint": {
            "name": "Source-specific collector",
            "version_constraint": "not-selected",
        },
        "refresh": {"policy": "manual"},
        "acquisition_strategy": "full",
        "enabled": False,
    }
    validator = SchemaRegistry()
    validator.validate(SOURCE, source)
    source["enabled"] = True
    with pytest.raises(InstanceValidationError):
        validator.validate(SOURCE, source)


def test_reports_safe_actionable_validation_path() -> None:
    registry = SchemaRegistry()
    with pytest.raises(InstanceValidationError) as error:
        registry.validate(
            IDENTITY,
            {
                "contract_version": "1.0",
                "id": "not-a-uuid",
                "kind": "dataset",
                "secret": "do-not-print",
            },
        )
    diagnostic = error.value.diagnostic
    assert diagnostic.contract_id == IDENTITY
    assert diagnostic.contract_version == "1.0"
    assert diagnostic.instance_path == ("id",)
    assert diagnostic.category in {"format", "minLength", "pattern"}
    assert "do-not-print" not in str(error.value)


def test_unknown_contract_is_explicit() -> None:
    with pytest.raises(UnknownContractError, match="Unknown contract identifier"):
        SchemaRegistry().validate("urn:unknown", {})


def test_duplicate_schema_and_unresolved_reference_are_rejected() -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:test",
        "type": "string",
    }
    with pytest.raises(RegistryError, match="Duplicate schema identifier"):
        SchemaRegistry({"a.schema.json": schema, "b.schema.json": schema})
    broken = {**schema, "$id": "urn:broken", "$ref": "https://example.invalid/missing"}
    registry = SchemaRegistry({"broken.schema.json": broken})
    with pytest.raises(RegistryError, match="unresolved"):
        registry.validate("urn:broken", "x")


def test_invalid_schema_errors_do_not_include_schema_values() -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:invalid",
        "type": "not-a-json-type",
        "description": "synthetic-secret",
    }
    with pytest.raises(RegistryError) as error:
        SchemaRegistry({"invalid.schema.json": schema})
    assert "synthetic-secret" not in str(error.value)


def test_format_assertion_rejects_invalid_uuid_datetime_and_uri() -> None:
    registry = SchemaRegistry()
    identity = {
        "contract_version": "1.0",
        "id": "01890f3e-7b2c-7abc-8def-0123456789ab",
        "kind": "dataset",
    }
    with pytest.raises(InstanceValidationError):
        registry.validate(IDENTITY, {**identity, "id": "not-a-uuid"})
    with pytest.raises(InstanceValidationError):
        registry.validate(
            IDENTITY,
            {
                **identity,
                "external_ids": [{"scheme": "relative/path", "value": "synthetic"}],
            },
        )
    source_schema = "https://dataris.invalid/schemas/source.schema.json"
    source = {
        "contract_version": "1.0",
        "id": "01890f3e-7b2c-7abc-8def-0123456789ab",
        "name": "synthetic",
        "access_locations": ["https://example.invalid/data"],
    }
    # Exercise the actual format assertions used by packaged contracts.
    with pytest.raises(InstanceValidationError):
        registry.validate(source_schema, {**source, "access_locations": ["http://[bad"]})

    acquisition_schema = "https://dataris.invalid/schemas/acquisition.schema.json"
    acquisition = {
        "contract_version": "1.0",
        "acquisition_id": identity["id"],
        "source_ref": identity["id"],
        "collector": {"id": identity["id"], "version": "1"},
        "configuration_ref": "synthetic",
        "access_boundary_ref": "synthetic",
        "strategy": "full",
        "requested_scope": {"synthetic": True},
        "started_at": "2024-01-01T00:00:00Z",
        "outcome": "failed",
        "completed_at": "not-a-date-time",
        "failure_category": "other",
        "failure_reason": "synthetic",
        "evidence_refs": [],
    }
    with pytest.raises(InstanceValidationError):
        registry.validate(acquisition_schema, acquisition)


def test_yaml_contract_validation_preserves_json_scalars(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text('code: "0012"\nyes_value: "yes"\ncount: 12\nempty: null\n', encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_validated_yaml(path, IDENTITY)


@pytest.mark.parametrize(
    "contents",
    [
        "value: .nan\n",
        "? [complex, key]\n: value\n",
        "value: 2024-01-02\n",
        "value: !!binary YWJj\n",
        "value: &loop [*loop]\n",
    ],
)
def test_rejects_values_without_safe_json_semantics(tmp_path: Path, contents: str) -> None:
    path = tmp_path / "config.yaml"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_validated_yaml(path, IDENTITY)


def test_cli_validates_json_document(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from dataris.cli import main

    path = tmp_path / "identity.json"
    path.write_text(
        json.dumps(
            {
                "contract_version": "1.0",
                "id": "01890f3e-7b2c-7abc-8def-0123456789ab",
                "kind": "dataset",
            }
        ),
        encoding="utf-8",
    )
    assert main_args(main, ["validate", "--schema", IDENTITY, "--file", str(path)]) == 0
    assert capsys.readouterr().out == f"Valid: {IDENTITY}\n"


def main_args(main, arguments: list[str]) -> int:
    import sys

    old = sys.argv
    sys.argv = ["dataris", *arguments]
    try:
        return main()
    finally:
        sys.argv = old
