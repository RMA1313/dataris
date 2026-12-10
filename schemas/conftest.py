"""Shared validators and synthetic contract fixtures."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.validators import validator_for
from referencing import Registry, Resource

SCHEMA_DIRECTORY = Path(__file__).resolve().parent
FORMAT_CHECKER = FormatChecker()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schemas() -> dict[str, dict[str, Any]]:
    return {path.name: read_json(path) for path in SCHEMA_DIRECTORY.glob("*.schema.json")}


@pytest.fixture(scope="session")
def schema_registry(schemas: dict[str, dict[str, Any]]) -> Registry:
    return build_schema_registry(schemas)


def build_schema_registry(schemas: dict[str, dict[str, Any]]) -> Registry:
    """Build a local registry while rejecting repeated IDs and other dialects."""
    registry = Registry()
    identifiers: set[str] = set()
    for name, schema in schemas.items():
        schema_id = schema.get("$id")
        if not schema_id:
            continue
        if validator_for(schema) is not Draft202012Validator:
            raise ValueError(f"Unsupported schema dialect in {name}: {schema.get('$schema')!r}")
        if schema_id in identifiers:
            raise ValueError(f"Duplicate schema identifier {schema_id!r} in {name}")
        identifiers.add(schema_id)
        registry = registry.with_resource(schema_id, Resource.from_contents(schema))
    return registry


@pytest.fixture(scope="session")
def validator_factory(
    schemas: dict[str, dict[str, Any]], schema_registry: Registry
) -> Callable[[str], Draft202012Validator]:
    def create_validator(schema_name: str) -> Draft202012Validator:
        return Draft202012Validator(
            schemas[schema_name], registry=schema_registry, format_checker=FORMAT_CHECKER
        )

    return create_validator


@pytest.fixture(scope="session")
def examples() -> dict[str, dict]:
    filenames = (
        "identity.examples.json",
        "contracts.examples.json",
        "lifecycle-assessment.examples.json",
        "layer-acceptance.examples.json",
        "storage-assets.examples.json",
        "acquisition.examples.json",
        "acquisition-state.examples.json",
        "metadata.examples.json",
        "quality-assessment.examples.json",
        "processing.examples.json",
        "delivery.examples.json",
    )
    return {
        Path(filename).name.removesuffix(".examples.json"): read_json(SCHEMA_DIRECTORY / filename)
        for filename in filenames
    }


@pytest.fixture(scope="session")
def metadata_fixture_directory() -> Path:
    return SCHEMA_DIRECTORY / "metadata-fixtures"
