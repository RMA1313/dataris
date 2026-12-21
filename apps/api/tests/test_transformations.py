from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import pyarrow as pa
import pyarrow.parquet as pq
from dataris_api.transformations import _execution_configuration, _fingerprint, _validate

from dataris.silver import align_reference, transform_csv

if TYPE_CHECKING:
    from pathlib import Path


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


def test_mapping_preview_engine_handles_exact_unmatched_ambiguous_and_composite_keys(
    tmp_path: Path,
) -> None:
    source = tmp_path / "input.csv"
    source.write_text("code,region\nA,west\nmissing,west\nD,west\n", encoding="utf-8")
    structural = tmp_path / "structural.parquet"
    transform_csv(
        source,
        structural,
        {
            "contract_version": "1.0",
            "kind": "silver_transformation",
            "columns": [
                {"source": "code", "name": "code", "type": "string"},
                {"source": "region", "name": "region", "type": "string"},
            ],
        },
    )
    reference = pa.Table.from_pylist(
        [
            {"id": "one", "label": "Alpha", "code": "A", "region": "west"},
            {"id": "two", "label": "Delta", "code": "D", "region": "west"},
            {"id": "three", "label": "Delta", "code": "D", "region": "west"},
        ]
    )
    configuration = {
        "contract_version": "1.0",
        "kind": "silver_reference_alignment",
        "columns": [],
        "alignment": {
            "rule_id": "map",
            "authority": "synthetic",
            "provenance": "fixture",
            "structural_asset_id": str(UUID(int=1)),
            "references": [
                {
                    "asset_id": str(UUID(int=2)),
                    "version": "1",
                    "namespace": "default",
                    "id_column": "id",
                    "label_column": "label",
                    "key_columns": ["code", "region"],
                }
            ],
            "rules": [
                {
                    "rule_id": "composite",
                    "method": "composite",
                    "source_columns": ["code", "region"],
                    "reference_key_columns": ["code", "region"],
                    "reference_index": 0,
                    "output_column": "canonical_id",
                }
            ],
        },
    }
    output = tmp_path / "aligned.parquet"
    result = align_reference(structural, output, configuration, [reference])
    table = pq.read_table(output)
    assert result["input_rows"] == result["output_rows"] == 3
    assert result["alignment_counts"] == {"exact match": 1, "unmatched": 1, "ambiguous match": 1}
    assert table["canonical_id"].to_pylist() == ["one", None, None]
    assert source.read_text(encoding="utf-8") == "code,region\nA,west\nmissing,west\nD,west\n"
