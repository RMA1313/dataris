from __future__ import annotations

from dataris_api.transformations import _execution_configuration, _fingerprint, _validate


def _configuration() -> dict:
    return {
        "contract_version": "1.0",
        "kind": "silver_transformation",
        "columns": [
            {
                "source": "year",
                "name": "year",
                "type": "int64",
                "trim_whitespace": True,
            }
        ],
    }


def test_silver_configuration_validates_against_authoritative_contract() -> None:
    assert _validate(_configuration()) == []


def test_invalid_and_unsupported_configuration_has_step_diagnostics() -> None:
    invalid = _configuration()
    invalid["columns"][0]["type"] = "unsupported"
    assert _validate(invalid)

    unsupported = _configuration()
    unsupported["columns"][0]["semantic"] = {}
    assert _validate(unsupported)[0]["step"] == 0


def test_editor_state_is_adapted_to_persisted_execution_contract() -> None:
    configuration = _configuration()
    configuration["columns"].append(
        {"source": "ignored", "name": "ignored", "type": "string", "enabled": False}
    )
    canonical = _execution_configuration(configuration)
    assert canonical["columns"] == [configuration["columns"][0]]
    assert _fingerprint(canonical) == _fingerprint(dict(canonical))
