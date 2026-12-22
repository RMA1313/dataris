from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from dataris.gold import (
    IntegrationError,
    _acceptance_applies,
    _run_duckdb,
    _validate_configuration,
)
from dataris.gold_quality import _integrated_rule
from dataris.quality import AssessmentContext, QualityRule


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


def test_explicit_filter_reports_input_loss_and_reconciles_counts(tmp_path: Path) -> None:
    config = _configuration()
    config["inputs"][0]["schema"]["include"] = {"name": "include", "type": "boolean"}
    config["filters"] = [{"op": "column", "input": "global_data", "name": "include"}]
    paths = [tmp_path / "global.parquet", tmp_path / "regional.parquet"]
    pq.write_table(pa.table({"year": [2000, 2001], "include": [True, False]}), paths[0])
    pq.write_table(
        pa.table({"year": [2000, 2001, 2002], "region_code": ["01", "02", "03"]}), paths[1]
    )
    inputs = [
        {"alias": "global_data", "path": paths[0]},
        {"alias": "regional_data", "path": paths[1]},
    ]
    result = _run_duckdb(inputs, tmp_path / "filtered.parquet", config)
    assert result["matched_record_count"] == 2
    assert result["unmatched_record_count"] == 1
    assert result["filter_input_record_count"] == 2
    assert result["filtered_record_count"] == 1
    assert result["output_record_count"] == 1


def test_cardinality_rejects_duplicate_many_side_keys(tmp_path: Path) -> None:
    config = _configuration("many_to_one")
    inputs = _inputs(tmp_path, duplicate=True)
    with pytest.raises(IntegrationError, match="cardinality"):
        _run_duckdb(inputs, tmp_path / "output.parquet", config)


def test_decimal_rounding_requires_explicit_permission_and_keeps_declared_scale(
    tmp_path: Path,
) -> None:
    config = _configuration()
    config["inputs"][0]["schema"]["amount"] = {
        "name": "amount",
        "type": "decimal",
        "precision": 6,
        "scale": 3,
    }
    config["columns"][1] = {
        "name": "amount",
        "expression": {
            "op": "cast",
            "input": {"op": "column", "input": "global_data", "name": "amount"},
            "type": "decimal",
            "precision": 6,
            "scale": 2,
        },
    }
    config["output_schema"][1] = {
        "name": "amount",
        "type": "decimal",
        "precision": 6,
        "scale": 2,
        "nullable": False,
    }
    paths = [tmp_path / "global.parquet", tmp_path / "regional.parquet"]
    pq.write_table(
        pa.table(
            {
                "year": [2000, 2001],
                "amount": pa.array([Decimal("1.235"), Decimal("10.999")], pa.decimal128(6, 3)),
            }
        ),
        paths[0],
    )
    pq.write_table(pa.table({"year": [2000, 2001], "region_code": ["01", "02"]}), paths[1])
    inputs = [
        {"alias": "global_data", "path": paths[0]},
        {"alias": "regional_data", "path": paths[1]},
    ]
    with pytest.raises(IntegrationError, match="lossy"):
        _run_duckdb(inputs, tmp_path / "disallowed.parquet", config)
    config["allow_lossy_casts"] = True
    _run_duckdb(inputs, tmp_path / "rounded.parquet", config)
    output = pq.read_table(tmp_path / "rounded.parquet")
    assert output.schema.field("amount").type == pa.decimal128(6, 2)
    assert output.column("amount").to_pylist() == [Decimal("1.24"), Decimal("11.00")]


def test_decimal_overflow_fails_even_when_lossy_casts_are_permitted(tmp_path: Path) -> None:
    config = _configuration()
    config["inputs"][0]["schema"]["amount"] = {
        "name": "amount",
        "type": "decimal",
        "precision": 8,
        "scale": 3,
    }
    config["columns"][1] = {
        "name": "amount",
        "expression": {
            "op": "cast",
            "input": {"op": "column", "input": "global_data", "name": "amount"},
            "type": "decimal",
            "precision": 5,
            "scale": 2,
        },
    }
    config["output_schema"][1] = {
        "name": "amount",
        "type": "decimal",
        "precision": 5,
        "scale": 2,
        "nullable": False,
    }
    config["allow_lossy_casts"] = True
    paths = [tmp_path / "global.parquet", tmp_path / "regional.parquet"]
    pq.write_table(
        pa.table(
            {
                "year": [2000, 2001],
                "amount": pa.array([Decimal("99999.999"), Decimal("1.000")], pa.decimal128(8, 3)),
            }
        ),
        paths[0],
    )
    pq.write_table(pa.table({"year": [2000, 2001], "region_code": ["01", "02"]}), paths[1])
    inputs = [
        {"alias": "global_data", "path": paths[0]},
        {"alias": "regional_data", "path": paths[1]},
    ]
    with pytest.raises(duckdb.Error):
        _run_duckdb(inputs, tmp_path / "overflow.parquet", config)
    assert not (tmp_path / "overflow.parquet").exists()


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
    config["inputs"][0]["columns"] = {"year": "year"}
    config["inputs"][1]["columns"] = {"year": "year"}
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
    config["inputs"][0]["columns"] = {
        "year": "year",
        "source_series": {"literal": "global"},
        "geographic_grain": {"literal": "global"},
    }
    config["inputs"][1]["columns"] = {
        "year": "year",
        "source_series": {"literal": "zonal_global"},
        "geographic_grain": {"literal": "global"},
    }
    config["output_schema"] = [
        {"name": "year", "type": "int64", "nullable": False},
        {"name": "source_series", "type": "string", "nullable": True},
        {"name": "geographic_grain", "type": "string", "nullable": False},
    ]
    _validate_configuration(config)


def test_union_projects_explicit_source_and_geography_literals(tmp_path: Path) -> None:
    config = _configuration()
    config["operation"] = "union"
    config.pop("join")
    config.pop("columns")
    config["inputs"][0]["schema"]["ignored"] = {"name": "ignored", "type": "string"}
    config["inputs"][0]["columns"] = {
        "year": "year",
        "source_series": {"literal": "global"},
        "geographic_grain": {"literal": "global"},
    }
    config["inputs"][1]["columns"] = {
        "year": "year",
        "source_series": {"literal": "zonal_global"},
        "geographic_grain": {"literal": "global"},
    }
    config["output_schema"] = [
        {"name": "year", "type": "int64", "nullable": False},
        {"name": "source_series", "type": "string", "nullable": True},
        {"name": "geographic_grain", "type": "string", "nullable": False},
    ]
    inputs = _inputs(tmp_path)
    result = _run_duckdb(inputs, tmp_path / "union.parquet", config)
    rows = pq.read_table(tmp_path / "union.parquet").to_pylist()
    assert rows == [
        {"year": 2000, "source_series": "global", "geographic_grain": "global"},
        {"year": 2001, "source_series": "global", "geographic_grain": "global"},
        {"year": 2000, "source_series": "zonal_global", "geographic_grain": "global"},
        {"year": 2001, "source_series": "zonal_global", "geographic_grain": "global"},
        {"year": 2002, "source_series": "zonal_global", "geographic_grain": "global"},
    ]
    assert result["output_record_count"] == 5


def test_acceptance_requires_integrity_bound_policy_evidence() -> None:
    asset_id = "e72c4343-498e-4b70-96ca-89917fecb878"
    checksum = "a" * 64
    quality_id = "e72c4343-498e-4b70-96ca-89917fecb877"
    policy = {
        "layer": "Silver",
        "policy_ref": "urn:quality",
        "policy_version": "1",
        "required_quality_rules": ["schema"],
        "reference_dependencies": [],
    }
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
            "quality_evidence_id": quality_id,
            "quality_evidence_sha256": "d" * 64,
            "quality_assessment_fingerprint": "e" * 64,
            "quality_assessments": {
                "schema": {
                    "execution": "succeeded",
                    "applicability": "applicable",
                    "result": "pass",
                }
            },
            "reference_dependencies": [],
            "policy": policy,
        },
        "assessment_refs": [quality_id],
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


@pytest.mark.parametrize(
    ("change", "scope"),
    [
        ({"assessment_refs": []}, {"scope": "intrinsic"}),
        ({"evidence": {"quality_evidence_sha256": "invalid"}}, {"scope": "intrinsic"}),
        (
            {
                "evidence": {
                    "reference_dependencies": ["asset:changed"],
                    "policy": {"reference_dependencies": ["asset:original"]},
                }
            },
            {"scope": "intrinsic", "reference_dependencies": ["asset:changed"]},
        ),
    ],
)
def test_acceptance_rejects_invalid_or_stale_supporting_evidence(change, scope) -> None:
    asset_id = UUID("e72c4343-498e-4b70-96ca-89917fecb878")
    checksum = "a" * 64
    quality_id = "e72c4343-498e-4b70-96ca-89917fecb877"
    policy = {
        "layer": "Silver",
        "policy_ref": "urn:quality",
        "policy_version": "1",
        "required_quality_rules": ["schema"],
        "reference_dependencies": [],
    }
    decision = {
        "layer": "Silver",
        "scope": "intrinsic",
        "decision": "accepted",
        "subject": {"id": str(asset_id), "version": f"sha256:{checksum}"},
        "fingerprint": "b" * 64,
        "policy_ref": "urn:quality",
        "policy_version": "1",
        "assessment_refs": [quality_id],
        "evidence": {
            "asset_id": str(asset_id),
            "asset_sha256": checksum,
            "execution_fingerprint": "c" * 64,
            "quality_evidence_id": quality_id,
            "quality_evidence_sha256": "d" * 64,
            "quality_assessment_fingerprint": "e" * 64,
            "quality_assessments": {
                "schema": {
                    "execution": "succeeded",
                    "applicability": "applicable",
                    "result": "pass",
                }
            },
            "reference_dependencies": [],
            "policy": policy,
        },
    }
    decision = {**decision, **change}
    if "evidence" in change:
        decision["evidence"] = {**decision["evidence"], **change["evidence"]}
        decision["evidence"]["policy"] = {
            **policy,
            **change["evidence"].get("policy", {}),
        }
    assert not _acceptance_applies(decision, asset_id, {"observed_sha256": checksum}, scope)


def test_gold_delivery_requires_affirmative_scoped_authorization() -> None:
    from types import SimpleNamespace

    from dataris.cli import _delivery_authorization

    project_id = "7bff65d4-c8b9-4e15-ae5c-d857379c96ff"
    destination_id = UUID("d0c7bb98-d68e-46b2-a8b3-6f9b8f4d019a")
    asset_id = "e72c4343-498e-4b70-96ca-89917fecb878"
    acceptance_id = "e72c4343-498e-4b70-96ca-89917fecb877"
    subject = {
        "kind": "data_product",
        "id": "a28ff8bc-9d2d-48a1-9c07-9a85c819dd99",
        "version": "sha256:" + "a" * 64,
        "layer": "Gold",
        "acceptance_ref": acceptance_id,
    }
    package = {
        "project_id": project_id,
        "subject": subject,
        "asset_ids": [asset_id],
    }
    destination = {
        "project_id": project_id,
        "redistribution_policy": {
            "policy_id": "urn:test:delivery",
            "project_ref": project_id,
            "destination_ref": str(destination_id),
            "authorization_ref": "urn:test:authorization",
            "redistribution_evidence_ref": "urn:test:rights-evidence",
            "redistribution_decision": "unknown",
            "acceptance_policy_ref": "urn:test:gold-acceptance",
            "acceptance_policy_version": "1",
            "scope": {
                "data_products": [subject["id"]],
                "layers": ["Gold"],
                "versions": [subject["version"]],
            },
        },
    }
    acceptance = {
        "acceptance_id": acceptance_id,
        "decision": "accepted",
        "layer": "Gold",
        "scope": "project_fitness",
        "project_ref": project_id,
        "policy_ref": "urn:test:gold-acceptance",
        "policy_version": "1",
        "fingerprint": "b" * 64,
        "subject": {"id": asset_id, "version": "sha256:" + "a" * 64},
    }
    accepted_asset = SimpleNamespace(
        id=UUID(asset_id),
        dataset_id=None,
        state="finalized",
        role="derived",
        integrity={"observed_sha256": "a" * 64},
    )
    product_version = {
        "project_ref": project_id,
        "version": subject["version"],
        "asset_id": asset_id,
        "asset_sha256": "a" * 64,
        "acceptance_id": acceptance_id,
    }
    assert (
        _delivery_authorization(
            subject=subject,
            package=package,
            destination=destination,
            destination_id=destination_id,
            acceptance=acceptance,
            accepted_asset=accepted_asset,
            product_version=product_version,
        )
        is None
    )
    destination["redistribution_policy"]["redistribution_decision"] = "permitted"
    assert (
        _delivery_authorization(
            subject=subject,
            package=package,
            destination=destination,
            destination_id=destination_id,
            acceptance=acceptance,
            accepted_asset=accepted_asset,
            product_version=product_version,
        )
        is not None
    )
    product_version["asset_sha256"] = "c" * 64
    assert (
        _delivery_authorization(
            subject=subject,
            package=package,
            destination=destination,
            destination_id=destination_id,
            acceptance=acceptance,
            accepted_asset=accepted_asset,
            product_version=product_version,
        )
        is None
    )
    acceptance["decision"] = "rejected"
    assert (
        _delivery_authorization(
            subject=subject,
            package=package,
            destination=destination,
            destination_id=destination_id,
            acceptance=acceptance,
            accepted_asset=accepted_asset,
            product_version=product_version,
        )
        is None
    )


def test_silver_delivery_rejects_acceptance_for_a_different_subject_version() -> None:
    from types import SimpleNamespace

    from dataris.cli import _delivery_authorization

    project_id, dataset_id, asset_id, destination_id = (
        str(UUID(int=value)) for value in range(1, 5)
    )
    subject = {
        "kind": "dataset",
        "id": dataset_id,
        "version": "sha256:" + "a" * 64,
        "layer": "Silver",
        "acceptance_ref": str(UUID(int=5)),
    }
    package = {"project_id": project_id, "subject": subject, "asset_ids": [asset_id]}
    destination = {
        "project_id": project_id,
        "redistribution_policy": {
            "policy_id": str(UUID(int=6)),
            "project_ref": project_id,
            "destination_ref": destination_id,
            "authorization_ref": "urn:test:authorization",
            "redistribution_evidence_ref": "urn:test:rights",
            "redistribution_decision": "permitted",
            "acceptance_policy_ref": "urn:test:silver-acceptance",
            "acceptance_policy_version": "1",
            "scope": {"datasets": [dataset_id], "layers": ["Silver"]},
        },
    }
    acceptance = {
        "acceptance_id": str(UUID(int=5)),
        "decision": "accepted",
        "layer": "Silver",
        "scope": "project_fitness",
        "project_ref": project_id,
        "policy_ref": "urn:test:silver-acceptance",
        "policy_version": "1",
        "fingerprint": "b" * 64,
        "subject": {"id": asset_id, "version": "sha256:" + "a" * 64},
    }
    accepted_asset = SimpleNamespace(
        id=UUID(asset_id),
        dataset_id=UUID(dataset_id),
        state="finalized",
        role="derived",
        integrity={"observed_sha256": "a" * 64},
    )
    subject["version"] = "sha256:" + "c" * 64
    assert (
        _delivery_authorization(
            subject=subject,
            package=package,
            destination=destination,
            destination_id=UUID(destination_id),
            acceptance=acceptance,
            accepted_asset=accepted_asset,
            product_version=None,
        )
        is None
    )
    subject["version"] = "sha256:" + "a" * 64
    assert (
        _delivery_authorization(
            subject=subject,
            package=package,
            destination=destination,
            destination_id=UUID(destination_id),
            acceptance=acceptance,
            accepted_asset=accepted_asset,
            product_version=None,
        )
        is not None
    )
    accepted_asset.dataset_id = UUID(int=9)
    assert (
        _delivery_authorization(
            subject=subject,
            package=package,
            destination=destination,
            destination_id=UUID(destination_id),
            acceptance=acceptance,
            accepted_asset=accepted_asset,
            product_version=None,
        )
        is None
    )


def test_duckdb_rejects_unregistered_external_file_access(tmp_path: Path, monkeypatch) -> None:
    config = _configuration()
    inputs = _inputs(tmp_path)
    monkeypatch.setattr(
        "dataris.gold._build_query",
        lambda _: "SELECT * FROM read_csv('/private/unregistered.csv')",
    )
    output = tmp_path / "output.parquet"
    with pytest.raises(duckdb.Error):
        _run_duckdb(inputs, output, config)
    assert not output.exists()
    assert not (tmp_path.parent / "output.parquet.tmpdir").exists()


def test_gold_integrated_rules_cover_composite_contributions_and_cross_series(
    tmp_path: Path,
) -> None:
    path = tmp_path / "series.parquet"
    table = pa.table(
        {
            "year": [1880, 1880, 1881, 1881],
            "source_series": ["global", "zonal", "global", "zonal"],
            "anomaly_f": [Decimal("-0.200"), Decimal("-0.190"), Decimal("0.100"), Decimal("0.110")],
        }
    )
    pq.write_table(table, path)
    parquet = pq.ParquetFile(path)
    context = AssessmentContext(
        "asset", "e72c4343-498e-4b70-96ca-89917fecb877", "sha256:" + "a" * 64, "urn:test", "1"
    )
    unique = _integrated_rule(
        parquet,
        table.schema,
        4,
        QualityRule("key", "composite_unique", parameters={"columns": ["year", "source_series"]}),
        context,
    )
    contributions = _integrated_rule(
        parquet,
        table.schema,
        4,
        QualityRule(
            "contribution",
            "contribution_counts",
            parameters={"series_column": "source_series", "expected": {"global": 2, "zonal": 2}},
        ),
        context,
    )
    comparison = _integrated_rule(
        parquet,
        table.schema,
        4,
        QualityRule(
            "comparison",
            "cross_series_delta",
            parameters={
                "year_column": "year",
                "series_column": "source_series",
                "value_column": "anomaly_f",
                "maximum_absolute_delta": 0.02,
            },
        ),
        context,
    )
    integration_metrics = _integrated_rule(
        parquet,
        table.schema,
        4,
        QualityRule(
            "integration-metrics",
            "integration_metrics",
            parameters={
                "integration_metrics": {
                    "matched_record_count": 4,
                    "unmatched_record_count": 0,
                    "rejected_record_count": 0,
                    "filtered_record_count": 0,
                    "joined_pair_excess": 0,
                    "row_multiplication": False,
                },
                "minimum_matched_record_count": 4,
                "max_unmatched_record_count": 0,
                "max_rejected_record_count": 0,
                "max_filtered_record_count": 0,
                "max_joined_pair_excess": 0,
                "allow_row_multiplication": False,
            },
        ),
        context,
    )
    assert (
        unique["result"],
        contributions["result"],
        comparison["result"],
        integration_metrics["result"],
    ) == (
        "pass",
        "pass",
        "pass",
        "pass",
    )
    failed_metrics = _integrated_rule(
        parquet,
        table.schema,
        4,
        QualityRule(
            "integration-metrics",
            "integration_metrics",
            parameters={
                "integration_metrics": {
                    "matched_record_count": 3,
                    "unmatched_record_count": 1,
                    "rejected_record_count": 0,
                    "filtered_record_count": 1,
                    "joined_pair_excess": 1,
                    "row_multiplication": True,
                },
                "minimum_matched_record_count": 4,
                "max_unmatched_record_count": 0,
                "max_filtered_record_count": 0,
                "max_joined_pair_excess": 0,
                "allow_row_multiplication": False,
            },
        ),
        context,
    )
    assert failed_metrics["result"] == "fail"
    duplicate = _integrated_rule(
        parquet,
        table.schema,
        4,
        QualityRule("key", "composite_unique", parameters={"columns": ["year", "source_series"]}),
        context,
    )
    assert duplicate["scope"]["measurement_basis"] == "exact"


def _registered_accepted_gold_inputs(tmp_path: Path, engine):
    from test_silver import _registered_input

    from dataris.acceptance import evaluate_silver_acceptance
    from dataris.silver import execute_silver
    from dataris.silver_quality import assess_registered_silver

    records = []
    registry = None
    for name in ("global", "zonal"):
        directory = tmp_path / name
        directory.mkdir()
        (
            current_registry,
            input_id,
            _source_storage_id,
            output_storage_id,
            source_path,
            original,
            silver_configuration,
        ) = _registered_input(directory, engine)
        registry = current_registry
        silver_result = execute_silver(
            registry,
            engine.connect,
            asset_id=input_id,
            output_storage_id=output_storage_id,
            configuration=silver_configuration,
        )
        quality_result = assess_registered_silver(
            registry,
            engine.connect,
            asset_id=silver_result["output_asset_id"],
            evidence_storage_id=output_storage_id,
            configuration={
                "contract_version": "1.0",
                "kind": "silver_quality",
                "policy_ref": "urn:test:gold-quality",
                "policy_version": "1",
                "rules": [
                    {
                        "rule_ref": "identifier-string",
                        "kind": "type",
                        "target": "code",
                        "parameters": {"type": "string"},
                    }
                ],
            },
        )
        acceptance_policy = {
            "layer": "Silver",
            "policy_ref": "urn:test:gold-acceptance",
            "policy_version": "1",
            "scope": "intrinsic",
            "required_quality_rules": ["identifier-string"],
            "reference_dependencies": [],
        }
        acceptance = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=silver_result["output_asset_id"],
            execution_id=silver_result["execution_id"],
            quality_evidence_id=UUID(quality_result["assessment_asset_id"]),
            policy=acceptance_policy,
        )
        assert acceptance["decision"] == "accepted"
        with engine.connect() as connection:
            output_asset = registry.get_asset(
                connection, UUID(str(silver_result["output_asset_id"]))
            )
        assert output_asset is not None
        records.append(
            {
                "asset_id": silver_result["output_asset_id"],
                "sha256": output_asset.integrity["observed_sha256"],
                "project_id": None,
                "workspace_id": None,
                "execution_id": silver_result["execution_id"],
                "acceptance": acceptance,
                "output_storage_id": output_storage_id,
                "source_path": source_path,
                "original": original,
            }
        )
    assert registry is not None
    return registry, records


def _gold_union_configuration(records: list[dict]) -> dict:
    provenance_schema = {
        "code": {"name": "code", "type": "string"},
        "__dataris_source_record_ordinal": {
            "name": "__dataris_source_record_ordinal",
            "type": "int64",
        },
        "__dataris_source_line_start": {"name": "__dataris_source_line_start", "type": "int64"},
        "__dataris_source_line_end": {"name": "__dataris_source_line_end", "type": "int64"},
    }
    return {
        "contract_version": "1.0",
        "kind": "gold_integration",
        "definition_id": "e72c4343-498e-4b70-96ca-89917fecb800",
        "operation": "union",
        "inputs": [
            {
                "asset_id": str(record["asset_id"]),
                "alias": alias,
                "acceptance_scope": {"scope": "intrinsic"},
                "schema": provenance_schema,
                "columns": {
                    "code": "code",
                    "source_series": {"literal": series},
                },
            }
            for record, alias, series in zip(
                records,
                ("global_data", "zonal_data"),
                ("global", "zonal_global"),
                strict=True,
            )
        ],
        "output_schema": [
            {"name": "code", "type": "string", "nullable": False},
            {"name": "source_series", "type": "string", "nullable": False},
        ],
        "limits": {
            "memory_limit": "128MB",
            "threads": 1,
            "max_temp_bytes": 1048576,
            "max_output_rows": 100,
            "max_execution_seconds": 30,
        },
    }


def _managed_gold_locations(registry, engine, asset_id: UUID) -> list[dict[str, str]]:
    with engine.connect() as connection:
        return [
            {"location_id": str(location.id), "storage_id": str(location.storage_id)}
            for location in registry.list_locations(connection, asset_id)
        ]


@pytest.mark.postgres
def test_registered_gold_union_lineage_reuse_and_dependency_change(tmp_path: Path) -> None:
    from sqlalchemy import text
    from test_silver import _postgres_engine

    from dataris.acceptance import evaluate_silver_acceptance
    from dataris.asset_registry import AssetRegistry
    from dataris.bronze_operations import retrieve_processing_execution
    from dataris.gold import execute_integration

    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        registry, records = _registered_accepted_gold_inputs(tmp_path, engine)
        configuration = _gold_union_configuration(records)
        output_storage_id = records[0]["output_storage_id"]
        result = execute_integration(
            AssetRegistry(),
            engine.connect,
            output_storage_id=output_storage_id,
            configuration=configuration,
        )
        assert result["status"] == "succeeded"
        assert result["output_record_count"] == 2
        assert {item["asset_id"] for item in result["source_lineage"]} == {
            str(item["asset_id"]) for item in records
        }
        assert {item["acceptance_id"] for item in result["source_lineage"]} == {
            item["acceptance"]["acceptance_id"] for item in records
        }
        repeated = execute_integration(
            AssetRegistry(),
            engine.connect,
            output_storage_id=output_storage_id,
            configuration=configuration,
        )
        assert repeated["disposition"] == "reused"
        execution = retrieve_processing_execution(
            AssetRegistry(), engine.connect, UUID(result["execution_id"])
        )
        assert execution["status"] == "succeeded"
        assert execution["result"]["sha256"] == result["sha256"]
        changed = evaluate_silver_acceptance(
            AssetRegistry(),
            engine.connect,
            asset_id=records[1]["asset_id"],
            execution_id=records[1]["execution_id"],
            quality_evidence_id=UUID(records[1]["acceptance"]["assessment_refs"][0]),
            policy={
                "layer": "Silver",
                "policy_ref": "urn:test:gold-acceptance",
                "policy_version": "2",
                "scope": "intrinsic",
                "required_quality_rules": ["identifier-string"],
                "reference_dependencies": [],
            },
        )
        assert changed["decision"] == "accepted"
        changed_result = execute_integration(
            AssetRegistry(),
            engine.connect,
            output_storage_id=output_storage_id,
            configuration=configuration,
        )
        assert changed_result["disposition"] == "produced"
        assert changed_result["asset_id"] != result["asset_id"]
        with engine.connect() as connection:
            output_asset = AssetRegistry().get_asset(connection, UUID(result["asset_id"]))
            assert output_asset is not None
            assert {entry["asset_ref"] for entry in output_asset.relationships} == {
                str(item["asset_id"]) for item in records
            }
        assert all(item["source_path"].read_bytes() == item["original"] for item in records)
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.postgres
def test_managed_gold_worker_persists_output_and_settles_once(tmp_path: Path) -> None:
    from sqlalchemy import select, text
    from test_silver import _postgres_engine

    from dataris.asset_registry import AssetRegistry
    from dataris.gold_worker import execute_managed_gold
    from dataris.registry import (
        application_operations,
        gold_recipe_revisions,
        processing_executions,
        project_datasets,
        project_storage_locations,
        project_storage_policies,
        project_storage_reservations,
        projects,
        registry_identities,
    )

    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        _registry, records = _registered_accepted_gold_inputs(tmp_path, engine)
        configuration = _gold_union_configuration(records)
        operation_id = uuid4()
        actor_id = uuid4()
        project_id, workspace_id = uuid4(), uuid4()
        recipe_id = uuid4()
        from dataris_api.identity import recipes, workspaces

        now = datetime.now(UTC)

        with engine.begin() as connection:
            connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
            connection.execute(
                projects.insert().values(id=project_id, name="Gold worker", configuration={})
            )
            connection.execute(
                workspaces.insert().values(
                    id=workspace_id,
                    name="Gold worker",
                    status="active",
                    created_at=now,
                    updated_at=now,
                )
            )
            for record in records:
                asset = AssetRegistry().get_asset(connection, record["asset_id"])
                connection.execute(
                    project_datasets.insert().values(
                        project_id=project_id, dataset_id=asset.dataset_id, enabled=True
                    )
                )
                connection.execute(
                    project_storage_locations.insert().values(
                        project_id=project_id, storage_id=record["output_storage_id"]
                    )
                )
            connection.execute(
                project_storage_policies.insert().values(
                    project_id=project_id,
                    purpose="gold_outputs",
                    storage_id=records[0]["output_storage_id"],
                )
            )
            from dataris.registry import project_storage_quotas

            connection.execute(
                project_storage_quotas.insert().values(
                    project_id=project_id,
                    quota_bytes=10_000_000,
                    operation_limit_bytes=1_000_000,
                    temporary_limit_bytes=1_000_000,
                )
            )
            fingerprint = hashlib.sha256(
                json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            connection.execute(
                recipes.insert().values(
                    id=recipe_id,
                    workspace_id=workspace_id,
                    project_id=project_id,
                    name="Managed Gold",
                    description="synthetic",
                    configuration=configuration,
                    fingerprint=fingerprint,
                    revision=1,
                    created_by=actor_id,
                    updated_by=actor_id,
                    created_at=now,
                    updated_at=now,
                )
            )
            connection.execute(
                gold_recipe_revisions.insert().values(
                    id=uuid4(),
                    recipe_id=recipe_id,
                    revision=1,
                    configuration=configuration,
                    fingerprint=fingerprint,
                    input_dependencies=[
                        {"asset_id": str(item["asset_id"]), "alias": spec["alias"]}
                        for item, spec in zip(records, configuration["inputs"], strict=True)
                    ],
                    created_by=actor_id,
                    created_at=now,
                )
            )
            bindings = [
                {
                    "asset_id": str(item["asset_id"]),
                    "sha256": item["sha256"],
                    "acceptance": item["acceptance"],
                    "locations": _managed_gold_locations(
                        _registry, engine, UUID(str(item["asset_id"]))
                    ),
                }
                for item in records
            ]
            connection.execute(
                application_operations.insert().values(
                    id=operation_id,
                    project_id=project_id,
                    submitted_by=actor_id,
                    kind="gold",
                    input_asset_id=records[0]["asset_id"],
                    output_storage_id=records[0]["output_storage_id"],
                    recipe_id=recipe_id,
                    recipe_revision=1,
                    request_configuration={"configuration": configuration, "bindings": bindings},
                    configuration_fingerprint=hashlib.sha256(
                        json.dumps(configuration, sort_keys=True, separators=(",", ":")).encode()
                    ).hexdigest(),
                    airflow_run_id=f"dataris_{operation_id.hex}_attempt_1",
                    status="queued",
                    attempt=0,
                )
            )
            reservation_id = uuid4()
            connection.execute(
                project_storage_reservations.insert().values(
                    id=reservation_id,
                    project_id=project_id,
                    operation_id=str(operation_id),
                    purpose="gold_outputs",
                    reserved_bytes=1_000_000,
                    state="active",
                )
            )
        result = execute_managed_gold(engine.connect, operation_id=operation_id, attempt=1)
        with engine.connect() as connection:
            operation = (
                connection.execute(
                    select(application_operations).where(
                        application_operations.c.id == operation_id
                    )
                )
                .mappings()
                .one()
            )
            execution = (
                connection.execute(
                    select(processing_executions).where(
                        processing_executions.c.id == operation["execution_id"]
                    )
                )
                .mappings()
                .one()
            )
            reservation = (
                connection.execute(
                    select(project_storage_reservations).where(
                        project_storage_reservations.c.id == reservation_id
                    )
                )
                .mappings()
                .one()
            )
        assert operation["status"] == "succeeded"
        assert (
            execution["application_operation_id"] == operation_id
            and execution["application_attempt"] == 1
        )
        assert (
            reservation["state"] == "committed"
            and reservation["actual_bytes"] == result["byte_size"]
        )
        with pytest.raises(RuntimeError, match="identity or ownership"):
            execute_managed_gold(engine.connect, operation_id=operation_id, attempt=1)
        assert result["output_record_count"] == 2
        assert result["source_lineage"] and len(result["source_lineage"]) == len(records)
        with engine.connect() as connection:
            output = AssetRegistry().get_asset(connection, UUID(result["asset_id"]))
            locations = AssetRegistry().list_locations(connection, UUID(result["asset_id"]))
        assert output is not None
        assert {item["asset_ref"] for item in output.relationships} == {
            str(record["asset_id"]) for record in records
        }
        import pyarrow.parquet as pq

        output_path = (
            Path(records[0]["source_path"]).parents[1] / "derived" / locations[0].relative_path
        )
        values = pq.read_table(output_path).to_pylist()
        assert {item["source_series"] for item in values} == {"global", "zonal_global"}
        assert len(values) == 2
        invalid_operation_id = uuid4()
        invalid_bound = {
            "configuration": configuration,
            "bindings": [
                {
                    "asset_id": str(item["asset_id"]),
                    "sha256": "0" * 64,
                    "acceptance": item["acceptance"],
                    "locations": _managed_gold_locations(
                        _registry, engine, UUID(str(item["asset_id"]))
                    ),
                }
                for item in records
            ],
        }
        with engine.begin() as connection:
            connection.execute(
                application_operations.insert().values(
                    id=invalid_operation_id,
                    project_id=project_id,
                    submitted_by=actor_id,
                    kind="gold",
                    input_asset_id=records[0]["asset_id"],
                    output_storage_id=records[0]["output_storage_id"],
                    recipe_id=recipe_id,
                    recipe_revision=1,
                    request_configuration=invalid_bound,
                    configuration_fingerprint=fingerprint,
                    airflow_run_id=f"dataris_{invalid_operation_id.hex}_attempt_1",
                    status="queued",
                    attempt=0,
                )
            )
        with pytest.raises(RuntimeError, match="checksum or project registration"):
            execute_managed_gold(engine.connect, operation_id=invalid_operation_id, attempt=1)
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.postgres
def test_gold_quality_acceptance_and_product_version_registration(tmp_path: Path) -> None:
    from sqlalchemy import select, text
    from test_silver import _postgres_engine

    from dataris.acceptance import evaluate_silver_acceptance
    from dataris.gold import execute_integration
    from dataris.gold_quality import assess_registered_gold
    from dataris.products import get_product_version, register_product_version
    from dataris.registry import data_product_versions

    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        registry, records = _registered_accepted_gold_inputs(tmp_path, engine)
        configuration = _gold_union_configuration(records)
        integrated = execute_integration(
            registry,
            engine.connect,
            output_storage_id=records[0]["output_storage_id"],
            configuration=configuration,
        )
        quality_config = {
            "contract_version": "1.0",
            "kind": "gold_quality",
            "policy_ref": "urn:test:gold-quality",
            "policy_version": "1",
            "exact_schema": True,
            "output_schema": {
                "fields": [
                    {"name": "code", "type": "string", "nullable": True},
                    {"name": "source_series", "type": "string", "nullable": True},
                ]
            },
            "rules": [
                {
                    "rule_ref": "schema",
                    "kind": "schema_conformity",
                    "parameters": {
                        "schema": {
                            "fields": [
                                {"name": "code", "type": "string", "nullable": True},
                                {"name": "source_series", "type": "string", "nullable": True},
                            ]
                        }
                    },
                },
                {
                    "rule_ref": "key",
                    "kind": "composite_unique",
                    "parameters": {"columns": ["code", "source_series"]},
                },
                {
                    "rule_ref": "contribution",
                    "kind": "contribution_counts",
                    "parameters": {
                        "series_column": "source_series",
                        "expected": {"global": 1, "zonal_global": 1},
                    },
                },
                {"rule_ref": "reconciliation", "kind": "record_reconciliation"},
            ],
        }
        quality = assess_registered_gold(
            registry,
            engine.connect,
            asset_id=UUID(integrated["asset_id"]),
            evidence_storage_id=records[0]["output_storage_id"],
            configuration=quality_config,
            integration_execution_id=UUID(integrated["execution_id"]),
            integration_configuration_sha256=integrated["configuration_sha256"],
        )
        assert quality["result"] == "pass"
        acceptance = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=UUID(integrated["asset_id"]),
            execution_id=UUID(integrated["execution_id"]),
            quality_evidence_id=UUID(quality["assessment_asset_id"]),
            policy={
                "layer": "Gold",
                "policy_ref": "urn:test:gold-acceptance",
                "policy_version": "1",
                "scope": "project_fitness",
                "project_ref": str(__import__("uuid").uuid4()),
                "required_quality_rules": ["schema", "key", "contribution", "reconciliation"],
                "reference_dependencies": [],
            },
        )
        assert acceptance["decision"] == "accepted"
        product = {
            "contract_version": "1.0",
            "kind": "data_product",
            "product_ref": str(__import__("uuid").uuid4()),
            "project_ref": acceptance["project_ref"],
            "purpose": "Synthetic comparison",
            "intended_use": "Regression test",
            "output_schema": [{"name": "code", "type": "string", "nullable": False}],
            "grain": "one code by source series",
            "input_dependencies": [
                {
                    "asset_id": str(records[0]["asset_id"]),
                    "acceptance_id": records[0]["acceptance"]["acceptance_id"],
                }
            ],
            "integration_policy": {"definition_id": configuration["definition_id"]},
            "quality_policy": {"policy_ref": "urn:test:gold-quality", "policy_version": "1"},
            "access_limitations": ["test only"],
        }
        with engine.begin() as connection:
            from dataris.registry import projects, registry_identities

            connection.execute(
                registry_identities.insert().values(id=UUID(product["project_ref"]), kind="project")
            )
            connection.execute(
                projects.insert().values(
                    id=UUID(product["project_ref"]),
                    name="Gold product test",
                    configuration={"enabled": True},
                )
            )
        registered = register_product_version(
            registry,
            engine.connect,
            product=product,
            asset_id=UUID(integrated["asset_id"]),
            acceptance_id=UUID(acceptance["acceptance_id"]),
        )
        repeated = register_product_version(
            registry,
            engine.connect,
            product=product,
            asset_id=UUID(integrated["asset_id"]),
            acceptance_id=UUID(acceptance["acceptance_id"]),
        )
        assert registered["version"] == repeated["version"]
        assert repeated["disposition"] == "reused"
        revised_acceptance = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=UUID(integrated["asset_id"]),
            execution_id=UUID(integrated["execution_id"]),
            quality_evidence_id=UUID(quality["assessment_asset_id"]),
            policy={
                "layer": "Gold",
                "policy_ref": "urn:test:gold-acceptance",
                "policy_version": "2",
                "scope": "project_fitness",
                "project_ref": product["project_ref"],
                "required_quality_rules": ["schema", "key", "contribution", "reconciliation"],
                "reference_dependencies": [],
            },
        )
        assert revised_acceptance["decision"] == "accepted"
        revised_reuse = register_product_version(
            registry,
            engine.connect,
            product=product,
            asset_id=UUID(integrated["asset_id"]),
            acceptance_id=UUID(revised_acceptance["acceptance_id"]),
        )
        assert revised_reuse["version"] == registered["version"]
        assert revised_reuse["disposition"] == "reused"
        with pytest.raises(ValueError, match="different product descriptor"):
            register_product_version(
                registry,
                engine.connect,
                product={**product, "purpose": "changed"},
                asset_id=UUID(integrated["asset_id"]),
                acceptance_id=UUID(revised_acceptance["acceptance_id"]),
            )
        with engine.connect() as connection:
            retrieved = get_product_version(connection, UUID(product["product_ref"]))
            assert len(retrieved) == 1
            assert connection.execute(select(data_product_versions.c.id)).scalar_one()
        failed_quality = assess_registered_gold(
            registry,
            engine.connect,
            asset_id=UUID(integrated["asset_id"]),
            evidence_storage_id=records[0]["output_storage_id"],
            configuration={
                **quality_config,
                "rules": [
                    {
                        "rule_ref": "minimum-output",
                        "kind": "record_count",
                        "parameters": {"minimum": 3},
                    }
                ],
            },
            integration_execution_id=UUID(integrated["execution_id"]),
            integration_configuration_sha256=integrated["configuration_sha256"],
        )
        assert failed_quality["result"] == "fail"
        rejected_for_quality = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=UUID(integrated["asset_id"]),
            execution_id=UUID(integrated["execution_id"]),
            quality_evidence_id=UUID(failed_quality["assessment_asset_id"]),
            policy={
                "layer": "Gold",
                "policy_ref": "urn:test:gold-acceptance",
                "policy_version": "3",
                "scope": "project_fitness",
                "project_ref": product["project_ref"],
                "required_quality_rules": ["minimum-output"],
                "reference_dependencies": [],
            },
        )
        assert rejected_for_quality["decision"] == "rejected"
        with pytest.raises(ValueError, match="accepted Gold asset"):
            register_product_version(
                registry,
                engine.connect,
                product=product,
                asset_id=UUID(integrated["asset_id"]),
                acceptance_id=UUID(rejected_for_quality["acceptance_id"]),
            )
        rejected = evaluate_silver_acceptance(
            registry,
            engine.connect,
            asset_id=UUID(integrated["asset_id"]),
            execution_id=UUID(integrated["execution_id"]),
            quality_evidence_id=None,
            policy={
                "layer": "Gold",
                "policy_ref": "urn:test:gold-acceptance",
                "policy_version": "4",
                "scope": "project_fitness",
                "project_ref": product["project_ref"],
                "required_quality_rules": ["schema"],
                "reference_dependencies": [],
            },
        )
        assert rejected["decision"] == "not_assessed"
        with pytest.raises(ValueError, match="accepted Gold asset"):
            register_product_version(
                registry,
                engine.connect,
                product={**product, "purpose": "changed"},
                asset_id=UUID(integrated["asset_id"]),
                acceptance_id=UUID(rejected["acceptance_id"]),
            )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.postgres
@pytest.mark.parametrize("failure", ["database", "publication", "worker_timeout"])
def test_registered_gold_failure_cleanup_preserves_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    import subprocess
    import sys

    from sqlalchemy import select, text
    from test_silver import _postgres_engine

    from dataris.asset_registry import AssetRegistry
    from dataris.gold import IntegrationError, execute_integration
    from dataris.registry import assets, processing_executions

    engine, base_engine, schema = _postgres_engine(tmp_path)
    try:
        registry, records = _registered_accepted_gold_inputs(tmp_path, engine)
        configuration = _gold_union_configuration(records)
        gold_registry = AssetRegistry()
        if failure == "database":
            monkeypatch.setattr(
                gold_registry,
                "register_location",
                lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("database failure")),
            )
        elif failure == "publication":
            monkeypatch.setattr(
                "dataris.gold.finalize_staged_asset",
                lambda *_args, **_kwargs: (_ for _ in ()).throw(
                    RuntimeError("publication failure")
                ),
            )
        else:
            real_run = subprocess.run

            def time_out_worker(command, **kwargs):
                if "dataris.gold" in command:
                    return real_run(
                        [sys.executable, "-c", "import time; time.sleep(30)"],
                        capture_output=True,
                        timeout=0.1,
                    )
                return real_run(command, **kwargs)

            monkeypatch.setattr("dataris.gold.subprocess.run", time_out_worker)

        expected_error = IntegrationError if failure == "worker_timeout" else RuntimeError
        with pytest.raises(expected_error):
            execute_integration(
                gold_registry,
                engine.connect,
                output_storage_id=records[0]["output_storage_id"],
                configuration=configuration,
            )
        assert all(item["source_path"].read_bytes() == item["original"] for item in records)
        staging = tmp_path / "global" / "derived" / ".dataris-staging"
        assert not list(staging.glob("*"))
        with engine.connect() as connection:
            gold_assets = connection.execute(
                select(assets.c.id, assets.c.state).where(
                    assets.c.role == "derived",
                    assets.c.id.not_in([item["asset_id"] for item in records]),
                )
            ).all()
            failed_runs = (
                connection.execute(
                    select(processing_executions.c.status).where(
                        processing_executions.c.status == "failed"
                    )
                )
                .scalars()
                .all()
            )
        if failure == "publication":
            assert [state for _, state in gold_assets] == ["incomplete"]
            assert failed_runs
        else:
            assert gold_assets == []
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()
