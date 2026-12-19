from __future__ import annotations

import pytest

from dataris.recovery_manifest import build_recovery_manifest, validate_recovery_manifest


@pytest.fixture
def compatibility() -> dict[str, object]:
    return {
        "application_image_id": "sha256:application",
        "identity_image_id": "sha256:keycloak",
        "execution_image_ids": {"airflow-api-server": "sha256:airflow"},
        "registry_revision": "0026_processing_cancellation",
        "postgresql_version": "PostgreSQL 17.12",
        "airflow_version": "3.4.0",
        "application_configuration_version": "0.1.0",
        "identity_configuration_version": "realm-dataris-v1",
        "prerequisites": ["PostgreSQL 17", "CPython 3.12"],
        "consistency_method": "application writers quiesced; PostgreSQL custom dumps",
        "backup_scope": [
            "registry database",
            "Airflow metadata",
            "managed storage",
            "identity config",
        ],
    }


def test_manifest_generation_records_compatibility_and_preserves_legacy_inventory(
    compatibility: dict[str, object],
) -> None:
    original = {"captured_at_utc": "2026-12-19T00:00:00Z", "files": [{"path": "db.dump"}]}

    generated = build_recovery_manifest(original, compatibility)

    assert generated["recovery_format_version"] == 1
    assert generated["compatibility"] == compatibility
    assert generated["files"] == original["files"]
    assert "compatibility" not in original
    validate_recovery_manifest(generated)


def test_manifest_compatibility_uses_database_revision_and_runtime_image_ids(
    compatibility: dict[str, object],
) -> None:
    compatibility["registry_revision"] = "0026_processing_cancellation"
    compatibility["application_image_id"] = "sha256:runtime-application-image"
    generated = build_recovery_manifest({"files": []}, compatibility)

    assert generated["compatibility"]["registry_revision"] == "0026_processing_cancellation"
    assert generated["compatibility"]["application_image_id"] == "sha256:runtime-application-image"


def test_old_manifest_without_compatibility_remains_accepted() -> None:
    validate_recovery_manifest({"captured_at_utc": "2026-12-17", "files": []})


def test_manifest_validation_rejects_missing_compatibility_fields(
    compatibility: dict[str, object],
) -> None:
    generated = build_recovery_manifest({"files": []}, compatibility)
    del generated["compatibility"]["registry_revision"]  # type: ignore[index]

    with pytest.raises(ValueError, match="registry_revision"):
        validate_recovery_manifest(generated)


def test_manifest_generation_rejects_unset_image_ids(compatibility: dict[str, object]) -> None:
    compatibility["application_image_id"] = None

    with pytest.raises(ValueError, match="image identities"):
        build_recovery_manifest({"files": []}, compatibility)
