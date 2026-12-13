"""Deterministic processing fingerprints for the dataris-processing-v2 contract."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

FINGERPRINT_SPECIFICATION = "dataris-processing-v2"
_NON_SEMANTIC_KEYS = frozenset(
    {
        "attempt_id",
        "execution_id",
        "log_path",
        "schedule_time",
        "storage_location",
        "temporary_path",
        "unrelated_project_settings",
    }
)


def processing_fingerprint(payload: Mapping[str, Any]) -> str:
    """Return a SHA-256 fingerprint for supported, semantic processing inputs.

    Decimal values are type-tagged exact decimal strings. Datetimes must be timezone-aware
    and are normalized to UTC; dates are separately tagged. Lists preserve order. Sets and
    frozensets are rejected; callers must explicitly sort semantically unordered collections.
    Floats, bytes, non-string mapping keys, and unsupported objects are rejected.
    """
    semantic_payload = {
        key: value for key, value in payload.items() if key not in _NON_SEMANTIC_KEYS
    }
    encoded = json.dumps(
        _normalize(semantic_payload), ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    return hashlib.sha256(FINGERPRINT_SPECIFICATION.encode("ascii") + b"\0" + encoded).hexdigest()


def unordered_dependencies(items: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Return a canonical order for dependencies whose order is explicitly immaterial."""
    return sorted(
        items,
        key=lambda item: json.dumps(_normalize(item), ensure_ascii=False, sort_keys=True),
    )


def _normalize(value: Any) -> Any:
    if value is None:
        return ["null"]
    if isinstance(value, bool):
        return ["boolean", value]
    if isinstance(value, str):
        return ["string", value]
    if isinstance(value, int):
        return ["integer", str(value)]
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Decimal values must be finite")
        return ["decimal", str(value)]
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Datetime values must include a timezone")
        utc_value = value.astimezone(UTC).isoformat(timespec="microseconds")
        return ["datetime", utc_value.replace("+00:00", "Z")]
    if isinstance(value, date):
        return ["date", value.isoformat()]
    if isinstance(value, float):
        raise TypeError("Float values are unsupported; use Decimal or an explicitly typed string")
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("Mapping keys must be strings")
        return ["object", [[key, _normalize(value[key])] for key in sorted(value)]]
    if isinstance(value, list):
        return ["list", [_normalize(item) for item in value]]
    if isinstance(value, tuple):
        return ["tuple", [_normalize(item) for item in value]]
    raise TypeError(f"Unsupported fingerprint value: {type(value).__name__}")
