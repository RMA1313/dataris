from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from dataris.gold import (
    IntegrationError,
    _acceptance_applies,
    _run_duckdb,
    _validate_configuration,
)

if TYPE_CHECKING:
    from pathlib import Path


def _configuration(cardinality: str = "many_to_one") -> dict:
    return {
        "contract_version": "1.0",
        "kind": "gold_integration",
        "definition_id": "e72c4343-498e-4b70-96ca-89917fecb877",
        "operation": "join",
        "inputs": [
            {
                "asset_id": "e72c4343-498e-4b70-96ca-89917fecb878",
                "alias": "global_data",
                "acceptance_scope": {"scope": "intrinsic"},
                "schema": {"year": {"name": "year", "type": "int64"}},
            },
            {
                "asset_id": "e72c4343-498e-4b70-96ca-89917fecb879",
                "alias": "regional_data",
                "acceptance_scope": {"scope": "intrinsic"},
                "schema": {
                    "year": {"name": "year", "type": "int64"},
                    "region_code": {"name": "region_code", "type": "string"},
                },
            },
        ],
        "join": {
            "type": "inner",
            "keys": [{"left": "year", "right": "year"}],
            "cardinality": cardinality,
            "null_keys": "reject",
            "unmatched": "report",
            "record_loss": "report",
        },
        "columns": [
            {
                "name": "year",
                "expression": {"op": "column", "input": "global_data", "name": "year"},
            },
            {
                "name": "region_code",
                "expression": {
                    "op": "column",
                    "input": "regional_data",
                    "name": "region_code",
                },
            },
        ],
        "output_schema": [
            {"name": "year", "type": "int64", "nullable": False},
            {"name": "region_code", "type": "string", "nullable": False},
        ],
        "limits": {
            "memory_limit": "128MB",
            "threads": 1,
            "max_temp_bytes": 1048576,
            "max_output_rows": 100,
            "max_execution_seconds": 30,
        },
    }


def _inputs(directory: Path, *, duplicate: bool = False) -> list[dict]:
    global_path = directory / "global.parquet"
    regional_path = directory / "regional.parquet"
    pq.write_table(pa.table({"year": [2000, 2001]}), global_path)
    pq.write_table(
        pa.table(
            {
                "year": [2000, 2000 if duplicate else 2001, 2002],
                "region_code": ["01", "02", "03"],
            }
        ),
        regional_path,
    )
    return [
        {"alias": "global_data", "path": global_path},
        {"alias": "regional_data", "path": regional_path},
    ]


def test_join_keeps_leading_zero_identifier_and_reports_unmatched(tmp_path: Path) -> None:
    config = _configuration()
    inputs = _inputs(tmp_path)
    result = _run_duckdb(inputs, tmp_path / "output.parquet", config)
    output = pq.read_table(tmp_path / "output.parquet")
    assert output.to_pylist() == [
        {"year": 2000, "region_code": "01"},
        {"year": 2001, "region_code": "02"},
    ]
    assert result["output_record_count"] == 2
    assert result["right_unmatched_record_count"] == 1


def test_cardinality_rejects_duplicate_many_side_keys(tmp_path: Path) -> None:
    config = _configuration("many_to_one")
    inputs = _inputs(tmp_path, duplicate=True)
    with pytest.raises(IntegrationError, match="cardinality"):
        _run_duckdb(inputs, tmp_path / "output.parquet", config)


def test_configuration_rejects_unsafe_alias(tmp_path: Path) -> None:
    config = _configuration()
    config["inputs"][0]["alias"] = "global_data; COPY"
    with pytest.raises(IntegrationError, match="SQL identifiers"):
        _validate_configuration(config)


def test_composite_key_and_null_semantics_are_reported(tmp_path: Path) -> None:
    config = _configuration("one_to_one")
    config["inputs"][0]["schema"]["zone"] = {"name": "zone", "type": "string"}
    config["inputs"][1]["schema"]["zone"] = {"name": "zone", "type": "string"}
    config["join"]["keys"].append({"left": "zone", "right": "zone"})
    paths = [tmp_path / "global.parquet", tmp_path / "regional.parquet"]
    pq.write_table(pa.table({"year": [2000, 2000], "zone": ["A", "B"]}), paths[0])
    pq.write_table(
        pa.table({"year": [2000, 2000], "zone": ["A", "B"], "region_code": ["01", "02"]}),
        paths[1],
    )
    inputs = [
        {"alias": "global_data", "path": paths[0]},
        {"alias": "regional_data", "path": paths[1]},
    ]
    _run_duckdb(inputs, tmp_path / "composite.parquet", config)
    assert pq.read_table(tmp_path / "composite.parquet").num_rows == 2
    pq.write_table(pa.table({"year": [2000, 2001], "zone": [None, "B"]}), paths[0])
    config["join"]["null_keys"] = "report"
    result = _run_duckdb(inputs, tmp_path / "nulls.parquet", config)
    assert result["null_join_key_count"] == 1


def test_casts_and_aggregations_must_be_explicit_and_consistent() -> None:
    config = _configuration()
    config["columns"][0]["expression"] = {
        "op": "cast",
        "input": {"op": "column", "input": "global_data", "name": "year"},
        "type": "decimal",
        "precision": 22,
        "scale": 0,
    }
    config["output_schema"][0] = {
        "name": "year",
        "type": "decimal",
        "precision": 22,
        "scale": 0,
        "nullable": False,
    }
    _validate_configuration(config)
    config["columns"][0]["expression"]["precision"] = 4
    config["output_schema"][0]["precision"] = 4
    config["output_schema"][0]["scale"] = 5
    with pytest.raises(IntegrationError, match="scale"):
        _validate_configuration(config)


def test_rejects_nonmatching_aggregate_schema() -> None:
    config = _configuration()
    config["group_by"] = [{"op": "column", "input": "global_data", "name": "year"}]
    config["columns"] = [
        {
            "name": "region_code",
            "expression": {
                "op": "column",
                "input": "regional_data",
                "name": "region_code",
            },
        }
    ]
    config["output_schema"] = [{"name": "region_code", "type": "string"}]
    with pytest.raises(IntegrationError, match="explicit grouping"):
        _validate_configuration(config)


def test_union_rejects_unapproved_coercion_and_supports_lossless_widening() -> None:
    config = _configuration()
    config["operation"] = "union"
    config.pop("join")
    config.pop("columns")
    config["inputs"][0]["columns"] = {"year": "year", "region_code": "region_code"}
    config["inputs"][1]["columns"] = {"year": "year", "region_code": "region_code"}
    config["inputs"][1]["schema"]["region_code"] = {"name": "region_code", "type": "string"}
    config["inputs"][0]["schema"]["region_code"] = {"name": "region_code", "type": "string"}
    config["output_schema"] = [
        {"name": "year", "type": "int64", "nullable": False},
        {"name": "region_code", "type": "string", "nullable": True},
    ]
    config["inputs"][1]["schema"]["year"]["type"] = "int32"
    _validate_configuration(config)
    config["output_schema"] = [
        {"name": "year", "type": "int64", "nullable": False},
        {"name": "region_code", "type": "string", "nullable": True},
    ]
    config["inputs"][0]["schema"]["region_code"] = {"name": "region_code", "type": "string"}
    config["inputs"][0]["columns"] = {"year": "year", "region_code": "region_code"}
    config["inputs"][0]["columns"].pop("region_code")
    with pytest.raises(IntegrationError, match="omits declared"):
        _validate_configuration(config)


def test_acceptance_requires_integrity_bound_policy_evidence() -> None:
    asset_id = "e72c4343-498e-4b70-96ca-89917fecb878"
    checksum = "a" * 64
    policy = {"layer": "Silver", "policy_ref": "urn:quality", "policy_version": "1"}
    decision = {
        "layer": "Silver",
        "scope": "intrinsic",
        "decision": "accepted",
        "subject": {"id": asset_id, "version": f"sha256:{checksum}"},
        "fingerprint": "b" * 64,
        "evidence": {
            "asset_id": asset_id,
            "asset_sha256": checksum,
            "execution_fingerprint": "c" * 64,
            "policy": policy,
        },
        "policy_ref": "urn:quality",
        "policy_version": "1",
    }
    assert _acceptance_applies(
        decision, UUID(asset_id), {"observed_sha256": checksum}, {"scope": "intrinsic"}
    )
    decision["evidence"]["asset_sha256"] = "d" * 64
    assert not _acceptance_applies(
        decision, UUID(asset_id), {"observed_sha256": checksum}, {"scope": "intrinsic"}
    )
