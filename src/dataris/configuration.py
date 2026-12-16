"""Explicit YAML configuration loading and environment secret resolution."""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from dataris.validation import InstanceValidationError, SchemaRegistry

_MAX_CONFIGURATION_BYTES = 1_048_576
DEFAULT_MAX_MATERIALIZED_BYTES = 104_857_600


def materialization_settings(environ: Mapping[str, str] | None = None) -> tuple[Path, int]:
    """Return canonical temporary-storage settings from the process environment."""
    environment = os.environ if environ is None else environ
    configured_root = environment.get("DATARIS_TEMP_STORAGE_ROOT")
    root = (
        Path(configured_root).expanduser()
        if configured_root
        else Path(os.environ.get("TEMP", ".")) / "dataris"
    )
    raw_limit = environment.get(
        "DATARIS_MAX_MATERIALIZED_BYTES", str(DEFAULT_MAX_MATERIALIZED_BYTES)
    )
    try:
        limit = int(raw_limit)
    except ValueError:
        raise ConfigurationError("DATARIS_MAX_MATERIALIZED_BYTES must be an integer") from None
    if limit < 0:
        raise ConfigurationError("DATARIS_MAX_MATERIALIZED_BYTES must be non-negative")
    return root, limit


class ConfigurationError(ValueError):
    """A configuration document could not be read or parsed safely."""


def load_validated_yaml(
    path: str | Path, contract_id: str, *, registry: SchemaRegistry | None = None
) -> Any:
    """Parse, JSON-normalize, and structurally validate secret-free YAML."""
    document = load_yaml(path)
    try:
        json_document = _as_json_value(document)
    except (TypeError, ValueError, RecursionError) as error:
        raise ConfigurationError(
            "Configuration contains values that cannot be represented as JSON"
        ) from error
    try:
        (registry or SchemaRegistry()).validate(contract_id, json_document)
    except InstanceValidationError as error:
        raise ConfigurationError(str(error)) from error
    return json_document


def _as_json_value(value: Any, active: set[int] | None = None, depth: int = 0) -> Any:
    if depth > 100:
        raise ValueError("excessive nesting")
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        import math

        if not math.isfinite(value):
            raise ValueError("non-finite number")
        return value
    if isinstance(value, list):
        active = set() if active is None else active
        identity = id(value)
        if identity in active:
            raise ValueError("recursive sequence")
        active.add(identity)
        try:
            return [_as_json_value(item, active, depth + 1) for item in value]
        finally:
            active.remove(identity)
    if isinstance(value, Mapping):
        active = set() if active is None else active
        identity = id(value)
        if identity in active:
            raise ValueError("recursive mapping")
        active.add(identity)
        try:
            if not all(isinstance(key, str) for key in value):
                raise ValueError("non-string object key")
            return {key: _as_json_value(item, active, depth + 1) for key, item in value.items()}
        finally:
            active.remove(identity)
    raise TypeError("unsupported YAML value")


class _UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate mapping keys."""


def _construct_unique_mapping(
    loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False
) -> dict[Any, Any]:
    loader.flatten_mapping(node)
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as error:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "found an unhashable mapping key",
                key_node.start_mark,
            ) from error
        if duplicate:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping
)


def load_yaml(path: str | Path, *, mapping_root: bool = True) -> Any:
    """Read one bounded UTF-8 YAML document from an explicit path.

    Relative paths are resolved from the caller's current directory. YAML 1.1
    implicit typing follows PyYAML (for example, unquoted ``yes`` is boolean).
    """
    config_path = Path(path).expanduser().resolve()
    try:
        with config_path.open("rb") as stream:
            contents = stream.read(_MAX_CONFIGURATION_BYTES + 1)
    except OSError as error:
        raise ConfigurationError(f"Cannot read configuration file: {config_path}") from error
    if len(contents) > _MAX_CONFIGURATION_BYTES:
        raise ConfigurationError("Configuration file exceeds the 1 MiB size limit")
    try:
        text = contents.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ConfigurationError(f"Configuration file is not valid UTF-8: {config_path}") from error
    try:
        documents = list(yaml.load_all(text, Loader=_UniqueKeyLoader))
    except yaml.YAMLError as error:
        raise ConfigurationError(
            f"Malformed or unsafe YAML in configuration file: {config_path}"
        ) from error
    if len(documents) != 1:
        raise ConfigurationError("Configuration file must contain exactly one YAML document")
    document = documents[0]
    if mapping_root and not isinstance(document, Mapping):
        raise ConfigurationError("Configuration document root must be a mapping")
    return document


def compose_settings(
    defaults: Mapping[str, Any],
    document: Mapping[str, Any] | None = None,
    environment: Mapping[str, Any] | None = None,
    parameters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Apply shallow precedence: defaults, document, environment, parameters.

    Only explicitly supplied recognized keys should be passed in the override
    mappings. Values, including null and empty strings, replace lower layers.
    """
    settings = dict(defaults)
    for overrides in (document, environment, parameters):
        if overrides is not None:
            settings.update(overrides)
    return settings


def resolve_secret(reference: str, *, environ: Mapping[str, str] | None = None) -> str:
    """Resolve an environment-variable reference without retaining its value."""
    import os

    environment = os.environ if environ is None else environ
    value = environment.get(reference)
    if value is None or value == "":
        raise ConfigurationError(
            f"Required secret environment variable is missing or empty: {reference}"
        )
    return value
