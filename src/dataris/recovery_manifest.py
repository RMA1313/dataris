"""Versioned recovery manifest compatibility metadata."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

RECOVERY_FORMAT_VERSION = 1


def build_recovery_manifest(
    manifest: Mapping[str, Any], compatibility: Mapping[str, Any]
) -> dict[str, Any]:
    """Return a new-format manifest while retaining existing file inventory fields."""
    if not isinstance(manifest.get("files"), list):
        raise ValueError("Recovery manifest must contain a files list")
    required = {
        "application_image_id",
        "identity_image_id",
        "execution_image_ids",
        "registry_revision",
        "postgresql_version",
        "airflow_version",
        "application_configuration_version",
        "identity_configuration_version",
        "prerequisites",
        "consistency_method",
        "backup_scope",
    }
    missing = required - compatibility.keys()
    if missing:
        raise ValueError(f"Recovery compatibility metadata is missing: {sorted(missing)}")
    if (
        not compatibility["application_image_id"]
        or not compatibility["identity_image_id"]
        or not compatibility["execution_image_ids"]
    ):
        raise ValueError("Recovery image identities must be present")
    if any(not value for value in compatibility["execution_image_ids"].values()):
        raise ValueError("Recovery execution image identities must not be empty")
    result = dict(manifest)
    result["recovery_format_version"] = RECOVERY_FORMAT_VERSION
    result["compatibility"] = dict(compatibility)
    return result


def validate_recovery_manifest(manifest: Mapping[str, Any]) -> None:
    """Validate new metadata and accept older manifests without compatibility fields."""
    if not isinstance(manifest.get("files"), list):
        raise ValueError("Recovery manifest must contain a files list")
    version = manifest.get("recovery_format_version")
    if version is None:
        return
    if version != RECOVERY_FORMAT_VERSION:
        raise ValueError(f"Unsupported recovery format version: {version}")
    compatibility = manifest.get("compatibility")
    if not isinstance(compatibility, Mapping):
        raise ValueError("Versioned recovery manifest has no compatibility declaration")
    required = {
        "application_image_id",
        "identity_image_id",
        "execution_image_ids",
        "registry_revision",
        "postgresql_version",
        "airflow_version",
        "application_configuration_version",
        "identity_configuration_version",
        "prerequisites",
        "consistency_method",
        "backup_scope",
    }
    missing = required - compatibility.keys()
    if missing:
        raise ValueError(f"Recovery compatibility metadata is missing: {sorted(missing)}")
    if (
        not compatibility["application_image_id"]
        or not compatibility["identity_image_id"]
        or not compatibility["execution_image_ids"]
    ):
        raise ValueError("Recovery image identities must be present")
    if any(not value for value in compatibility["execution_image_ids"].values()):
        raise ValueError("Recovery execution image identities must not be empty")


def main() -> None:
    """Read compatibility JSON from stdin and enrich the manifest path argument."""
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m dataris.recovery_manifest MANIFEST_PATH")
    path = Path(sys.argv[1])
    manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    compatibility = json.load(sys.stdin)
    updated = build_recovery_manifest(manifest, compatibility)
    path.write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
