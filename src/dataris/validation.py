"""Offline validation against packaged Dataris JSON Schema contracts."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from jsonschema.validators import validator_for
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable

SCHEMA_PACKAGE = "dataris.schemas"
_DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"


@dataclass(frozen=True)
class ValidationDiagnostic:
    """Sanitized details about one structural validation failure."""

    contract_id: str
    contract_version: str | None
    instance_path: tuple[str | int, ...]
    schema_path: tuple[str | int, ...]
    category: str
    message: str


class ContractError(ValueError):
    """Base error for contract registry setup and selection failures."""


class RegistryError(ContractError):
    """The packaged schema registry is invalid or could not be initialized."""


class UnknownContractError(ContractError):
    """No packaged contract has the requested schema identifier."""


class InstanceValidationError(ContractError):
    """A document did not satisfy its selected contract."""

    def __init__(self, diagnostic: ValidationDiagnostic) -> None:
        self.diagnostic = diagnostic
        super().__init__(
            f"{diagnostic.contract_id} (version {diagnostic.contract_version or 'unspecified'}): "
            f"{diagnostic.category} at {format_path(diagnostic.instance_path)} "
            f"({diagnostic.message})"
        )


def format_path(path: tuple[str | int, ...]) -> str:
    """Format a JSON instance or schema path without revealing document values."""
    if not path:
        return "$"
    result = "$"
    for part in path:
        result += f"[{part}]" if isinstance(part, int) else f".{part}"
    return result


class SchemaRegistry:
    """An independently initialized registry of packaged authoritative schemas."""

    def __init__(self, schemas: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        loaded = (
            {name: dict(schema) for name, schema in schemas.items()}
            if schemas is not None
            else _load_packaged_schemas()
        )
        registry = Registry()
        validators: dict[str, Draft202012Validator] = {}
        sources: dict[str, str] = {}
        for source, schema in loaded.items():
            if not isinstance(schema, Mapping):
                raise RegistryError(f"Schema {source} must be a JSON object")
            identifier = schema.get("$id")
            identifier = identifier or source
            if not isinstance(identifier, str) or not identifier:
                raise RegistryError(f"Schema {source} has no valid $id")
            if schema.get("$schema") != _DRAFT_2020_12:
                raise RegistryError(f"Unsupported schema dialect in {source}")
            if validator_for(schema) is not Draft202012Validator:
                raise RegistryError(f"Unsupported schema dialect in {source}")
            if identifier in sources:
                raise RegistryError(f"Duplicate schema identifier {identifier}")
            try:
                Draft202012Validator.check_schema(schema)
                resource = Resource.from_contents(dict(schema))
                registry = registry.with_resource(identifier, resource)
                sources[identifier] = source
            except RegistryError:
                raise
            except Exception as error:
                raise RegistryError(
                    f"Invalid schema or registry configuration in {source}: {type(error).__name__}"
                ) from error
        if not sources:
            raise RegistryError("Schema registry contains no authoritative contracts")
        for identifier, source in sources.items():
            validators[identifier] = Draft202012Validator(
                loaded[source], registry=registry, format_checker=FormatChecker()
            )
        self._registry = registry
        self._schemas = {identifier: loaded[source] for identifier, source in sources.items()}
        self._validators = validators

    @property
    def identifiers(self) -> tuple[str, ...]:
        """Return the registered contract identifiers in stable order."""
        return tuple(sorted(self._validators))

    def validate(self, contract_id: str, instance: Any) -> None:
        """Validate an instance against the explicitly selected schema ID."""
        validator = self._validators.get(contract_id)
        if validator is None:
            raise UnknownContractError(f"Unknown contract identifier: {contract_id}")
        try:
            validator.validate(instance)
        except Unresolvable:
            raise RegistryError("Schema reference is unresolved in the offline registry") from None
        except ValidationError as error:
            schema = self._schemas[contract_id]
            version = _contract_version(schema)
            category = str(error.validator or "schema")
            diagnostic = ValidationDiagnostic(
                contract_id=contract_id,
                contract_version=version,
                instance_path=tuple(error.absolute_path),
                schema_path=tuple(error.absolute_schema_path),
                category=category,
                message=_safe_message(category),
            )
            raise InstanceValidationError(diagnostic) from None

    def validator(self, contract_id: str) -> Draft202012Validator:
        """Return the initialized validator for integration with existing checks."""
        try:
            return self._validators[contract_id]
        except KeyError:
            raise UnknownContractError(f"Unknown contract identifier: {contract_id}") from None


def validate_instance(
    contract_id: str, instance: Any, *, registry: SchemaRegistry | None = None
) -> None:
    """Validate a document using a supplied registry or a fresh packaged registry."""
    selected_registry = registry if registry is not None else SchemaRegistry()
    selected_registry.validate(contract_id, instance)


def _load_packaged_schemas() -> dict[str, dict[str, Any]]:
    schemas: dict[str, dict[str, Any]] = {}
    try:
        files = sorted(resources.files(SCHEMA_PACKAGE).iterdir(), key=lambda item: item.name)
        for resource in files:
            if resource.name.endswith(".schema.json"):
                schema = json.loads(resource.read_text(encoding="utf-8"))
                if not isinstance(schema, dict):
                    raise RegistryError(f"Packaged schema {resource.name} must be a JSON object")
                schema.setdefault("$id", resource.name)
                schemas[resource.name] = schema
    except RegistryError:
        raise
    except Exception as error:
        raise RegistryError("Unable to load packaged authoritative schemas") from error
    return schemas


def _contract_version(schema: Mapping[str, Any]) -> str | None:
    version = schema.get("x-dataris-contract-version")
    if isinstance(version, str):
        return version
    properties = schema.get("properties")
    if isinstance(properties, Mapping):
        version = properties.get("contract_version")
        if isinstance(version, Mapping):
            const = version.get("const")
            if isinstance(const, str):
                return const
    return "1.0" if schema.get("$id", "").startswith("https://dataris.invalid/schemas/") else None


def _safe_message(category: str) -> str:
    return {
        "required": "required property is missing",
        "type": "value has the wrong JSON type",
        "enum": "value is not an allowed option",
        "const": "value does not match the required constant",
        "format": "value does not match the required format",
        "additionalProperties": "unexpected property is present",
        "pattern": "value does not match the required pattern",
        "minimum": "number is below the allowed minimum",
        "maximum": "number exceeds the allowed maximum",
        "minLength": "text is shorter than allowed",
        "maxLength": "text is longer than allowed",
        "minItems": "array has fewer items than allowed",
        "maxItems": "array has more items than allowed",
        "uniqueItems": "array contains duplicate items",
        "oneOf": "value does not match exactly one allowed shape",
        "anyOf": "value does not match any allowed shape",
        "allOf": "value does not satisfy all required constraints",
        "schema": "value does not satisfy the schema",
    }.get(category, "value does not satisfy the schema constraint")
