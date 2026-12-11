"""Validation of declarative registry bundle semantics."""

import pytest

from dataris.reconciliation import validate_configuration
from dataris.registry import RegistryError


def test_release_supersession_cycles_are_rejected_before_application() -> None:
    document = {
        "contract_version": "1.0",
        "kind": "registry_configuration",
        "releases": [
            {
                "id": "01890f3e-7b2c-7abc-8def-0123456789d1",
                "dataset_id": "01890f3e-7b2c-7abc-8def-0123456789b1",
                "version": None,
                "supersedes_id": "01890f3e-7b2c-7abc-8def-0123456789d2",
            },
            {
                "id": "01890f3e-7b2c-7abc-8def-0123456789d2",
                "dataset_id": "01890f3e-7b2c-7abc-8def-0123456789b1",
                "version": None,
                "supersedes_id": "01890f3e-7b2c-7abc-8def-0123456789d1",
            },
        ],
    }
    with pytest.raises(RegistryError, match="supersession references contain a cycle"):
        validate_configuration(document)
