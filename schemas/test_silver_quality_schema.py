from __future__ import annotations

import pytest

from dataris.validation import InstanceValidationError, SchemaRegistry

SCHEMA = "https://dataris.invalid/schemas/silver-quality.schema.json"


def test_silver_quality_configuration_requires_versioned_rules():
    registry = SchemaRegistry()
    valid = {
        "contract_version": "1.0",
        "kind": "silver_quality",
        "policy_ref": "urn:test:quality-policy",
        "policy_version": "1",
        "rules": [{"rule_ref": "code-required", "kind": "required", "target": "code"}],
    }
    registry.validate(SCHEMA, valid)
    with pytest.raises(InstanceValidationError):
        registry.validate(SCHEMA, {**valid, "rules": []})
