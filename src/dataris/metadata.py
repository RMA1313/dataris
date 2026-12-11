"""Metadata projections from reusable Dataris discovery evidence."""

from __future__ import annotations

from typing import Any


def extract_metadata(
    discovery: dict[str, Any], *, publisher_metadata: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Project discovery into a portable metadata summary without rereading source bytes."""
    input_info = discovery.get("input", {})
    structures = []
    for observed in discovery.get("structures", []):
        fields = []
        for field in observed.get("fields", []):
            item: dict[str, Any] = {
                "name": field["name"],
                "position": field["position"],
                "metadata_authority": field.get("authority", "observed"),
                "declared_type": field.get("declared_type"),
                "observed_types": field.get("observed_types"),
                "nullability": field.get("nullability", "unavailable"),
                "missing": field.get("missing"),
                "distinct": field.get("distinct"),
            }
            fields.append({key: value for key, value in item.items() if value is not None})
        structures.append(
            {
                "name": observed.get("name"),
                "kind": observed.get("kind"),
                "row_count": observed.get("row_count", {"value": None, "status": "unavailable"}),
                "fields": fields,
                "format_metadata": {
                    key: observed[key]
                    for key in ("delimiter", "encoding", "header", "capability", "entries")
                    if key in observed
                },
                "profile": observed.get("profile", {}),
            }
        )
    result: dict[str, Any] = {
        "source": {
            "name": input_info.get("name"),
            "byte_size": input_info.get("byte_size"),
            "sha256": input_info.get("sha256"),
        },
        "detected_format": discovery.get("detected_format"),
        "discovery_outcome": discovery.get("outcome"),
        "structures": structures,
        "limitations": [warning.get("message", "") for warning in discovery.get("warnings", [])],
        "publisher_metadata": publisher_metadata if publisher_metadata is not None else None,
        "publisher_metadata_authority": "publisher-declared"
        if publisher_metadata is not None
        else "unavailable",
        "evidence_ref": "discovery:" + str(input_info.get("sha256", "unknown")),
    }
    return result
