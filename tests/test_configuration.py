"""Tests for bounded YAML loading and secret references."""

from pathlib import Path

import pytest

from dataris.configuration import (
    ConfigurationError,
    compose_settings,
    load_yaml,
    materialization_settings,
    resolve_secret,
)
from dataris.registry import Registry, RegistryValidationError


def test_project_reconciliation_validates_before_resolution() -> None:
    registry = Registry()
    document = {
        "contract_version": "1.0",
        "id": "550e8400-e29b-41d4-a716-4466554400a2",
        "kind": "project",
        "name": "Synthetic supply review",
        "processing_target": "Invalid",
        "enabled": True,
    }
    with pytest.raises(RegistryValidationError):
        registry.preview_project_reconciliation(None, document)  # type: ignore[arg-type]


def test_loads_utf8_mapping_and_yaml_implicit_types(tmp_path: Path) -> None:
    path = tmp_path / "settings.yml"
    path.write_text("name: داده\nenabled: yes\nmissing: null\nempty: ''\n", encoding="utf-8")
    assert load_yaml(path) == {"name": "داده", "enabled": True, "missing": None, "empty": ""}


@pytest.mark.parametrize("contents", ["", "[one, two]", "a: 1\n---\nb: 2\n"])
def test_rejects_empty_non_mapping_and_multiple_documents(tmp_path: Path, contents: str) -> None:
    path = tmp_path / "settings.yml"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_yaml(path)


def test_rejects_duplicate_keys_and_unsafe_tags(tmp_path: Path) -> None:
    path = tmp_path / "settings.yml"
    for contents in ("a: 1\na: 2\n", "value: !!python/object/apply:os.system ['whoami']\n"):
        path.write_text(contents, encoding="utf-8")
        with pytest.raises(ConfigurationError):
            load_yaml(path)


def test_missing_file_has_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="Cannot read configuration"):
        load_yaml(tmp_path / "missing.yml")


def test_relative_and_absolute_paths_are_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "settings.yml"
    path.write_text("value: 4\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert load_yaml(Path("settings.yml")) == load_yaml(path)


def test_non_utf8_and_oversized_documents_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "settings.yml"
    path.write_bytes(b"value: \xff")
    with pytest.raises(ConfigurationError, match="UTF-8"):
        load_yaml(path)
    path.write_bytes(b"x" * (1_048_577))
    with pytest.raises(ConfigurationError, match="1 MiB"):
        load_yaml(path)


def test_resolves_required_secret_only_when_called() -> None:
    assert resolve_secret("TOKEN", environ={"TOKEN": "synthetic"}) == "synthetic"
    for environment in ({}, {"TOKEN": ""}):
        with pytest.raises(ConfigurationError, match="TOKEN") as error:
            resolve_secret("TOKEN", environ=environment)
        assert "synthetic" not in str(error.value)


def test_settings_precedence_is_shallow_and_preserves_null_and_empty() -> None:
    defaults = {"value": "default", "nested": {"base": True}, "nullable": "present"}
    result = compose_settings(
        defaults,
        {"value": "document", "nullable": None},
        {"value": "environment", "empty": ""},
        {"value": "parameter"},
    )
    assert result == {
        "value": "parameter",
        "nested": {"base": True},
        "nullable": None,
        "empty": "",
    }
    assert defaults["value"] == "default"


def test_materialization_settings_use_canonical_environment_and_validate_limits(
    tmp_path: Path,
) -> None:
    root, limit = materialization_settings(
        {"DATARIS_TEMP_STORAGE_ROOT": str(tmp_path), "DATARIS_MAX_MATERIALIZED_BYTES": "4096"}
    )
    assert root == tmp_path
    assert limit == 4096
    with pytest.raises(ConfigurationError, match="integer"):
        materialization_settings({"DATARIS_MAX_MATERIALIZED_BYTES": "unbounded"})
    with pytest.raises(ConfigurationError, match="non-negative"):
        materialization_settings({"DATARIS_MAX_MATERIALIZED_BYTES": "-1"})
