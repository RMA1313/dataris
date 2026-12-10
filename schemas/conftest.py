"""Shared validators and synthetic contract fixtures."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

SCHEMA_DIRECTORY = Path(__file__).resolve().parent
FORMAT_CHECKER = FormatChecker()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def schemas() -> dict[str, dict]:
    return {path.name: read_json(path) for path in SCHEMA_DIRECTORY.glob("*.schema.json")}


@pytest.fixture(scope="session")
def schema_registry(schemas: dict[str, dict]) -> Registry:
    resources = [
        (schema["$id"], Resource.from_contents(schema))
        for schema in schemas.values()
        if schema.get("$id")
    ]
    return Registry().with_resources(resources)


@pytest.fixture(scope="session")
def validator_factory(schemas: dict[str, dict], schema_registry: Registry):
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
