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
