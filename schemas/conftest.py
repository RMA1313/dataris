"""Shared validators and synthetic contract fixtures."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from dataris.validation import SchemaRegistry

SCHEMA_DIRECTORY = Path(__file__).resolve().parent
AUTHORITATIVE_SCHEMA_DIRECTORY = Path(__file__).resolve().parents[1] / "src" / "dataris" / "schemas"


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schemas() -> dict[str, dict[str, Any]]:
    return {
        path.name: read_json(path) for path in AUTHORITATIVE_SCHEMA_DIRECTORY.glob("*.schema.json")
    }


@pytest.fixture(scope="session")
def schema_registry(schemas: dict[str, dict[str, Any]]) -> SchemaRegistry:
    return SchemaRegistry(schemas)


@pytest.fixture(scope="session")
def validator_factory(
    schemas: dict[str, dict[str, Any]], schema_registry: SchemaRegistry
) -> Callable[[str], Draft202012Validator]:
    def create_validator(schema_name: str) -> Draft202012Validator:
        return schema_registry.validator(schemas[schema_name]["$id"])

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
