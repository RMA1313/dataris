"""Configuration-driven integration of accepted Silver assets."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4, uuid5

import duckdb

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
except ImportError as error:
    raise ImportError(
        "Gold integration requires PyArrow. Install Dataris with `pip install dataris[columnar]`."
    ) from error
from sqlalchemy import select

from dataris.local_storage import (
    create_staging_file,
    discard_staged_file,
    finalize_staged_asset,
    inspect_file,
    resolve_local_path,
)
from dataris.processing_identity import processing_fingerprint
from dataris.registry import layer_acceptance_decisions
from dataris.storage_backends import S3StorageBackend, open_registered_asset

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.engine import Connection

    from dataris.asset_registry import AssetRegistry

_GOLD_CONFIG = "https://dataris.invalid/schemas/gold-integration.schema.json"
_ENGINE_VERSION = duckdb.__version__
_SQL_QUERY = re.compile(r"^[A-Za-z0-9_\s,.*()=<>+/'\"?:\\-]+$")
_SQL_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SIZE_LIMIT = re.compile(r"^([1-9][0-9]*)(KB|MB|GB)$")


class IntegrationError(RuntimeError):
    """An integration configuration, dependency, or execution is invalid."""


def execute_integration(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    *,
    output_storage_id: UUID,
    configuration: dict[str, Any],
    operation_id: UUID | None = None,
    attempt: int | None = None,
) -> dict[str, Any]:
    """Execute a constrained integration and register its immutable Gold output."""
    from dataris.validation import SchemaRegistry

    SchemaRegistry().validate(_GOLD_CONFIG, configuration)
    _validate_configuration(configuration)
    config_digest = hashlib.sha256(_canonical(configuration)).hexdigest()
    from contextlib import ExitStack

    with ExitStack() as materializations:
        inputs, output_root = _load_dependencies(
            registry, connection_factory, configuration, output_storage_id, materializations
        )
        return _execute_loaded_integration(
            registry,
            connection_factory,
            output_storage_id,
            configuration,
            config_digest,
            inputs,
            output_root,
            operation_id,
            attempt,
        )


def _execute_loaded_integration(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    output_storage_id: UUID,
    configuration: dict[str, Any],
    config_digest: str,
    inputs: list[dict[str, Any]],
    output_root,
    application_operation_id: UUID | None = None,
    application_attempt: int | None = None,
) -> dict[str, Any]:
    dependency_payload = [
        {
            "position": position,
            "alias": item["alias"],
            "asset_id": str(item["asset"].id),
            "sha256": item["sha256"],
            "acceptance_id": item["acceptance"]["acceptance_id"],
            "acceptance_fingerprint": item["acceptance"]["fingerprint"],
        }
        for position, item in enumerate(inputs)
    ]
    fingerprint = processing_fingerprint(
        {
            "operation": "gold_integration",
            "configuration": configuration,
            "configuration_sha256": config_digest,
            "dependencies": dependency_payload,
            "engine": {"name": "duckdb", "version": _ENGINE_VERSION},
            "implementation": "dataris-gold-integration-v1",
        }
    )
    with connection_factory() as connection:
        reusable = registry.find_reusable_processing_execution(
            connection,
            fingerprint=fingerprint,
            configuration_identity=config_digest,
        )
    if reusable is not None:
        logical_output_id = UUID(str(reusable["asset_id"]))
        with connection_factory() as connection:
            output_asset = registry.get_asset(connection, logical_output_id)
            output_locations = registry.list_locations(connection, logical_output_id)
            output_roots = {
                location.storage_id: registry.get_storage_root(connection, location.storage_id)
                for location in output_locations
            }
        if (
            output_asset is None
            or output_asset.state != "finalized"
            or output_asset.integrity.get("observed_sha256") != reusable["result"].get("sha256")
        ):
            raise IntegrationError("Prior Gold output is no longer intact for reuse")
        _validate_reuse_dependencies(reusable, inputs)
        intact = False
        for location in output_locations:
            root = output_roots[location.storage_id]
            if (
                location.availability == "available"
                and location.integrity_status == "verified"
                and root is not None
            ):
                resolved = open_registered_asset(
                    registry,
                    connection_factory,
                    asset_id=logical_output_id,
                    location_id=location.id,
                )
                if resolved.backend is not None:
                    from dataris.configuration import materialization_settings

                    temp_root, limit = materialization_settings()
                    observed = resolved.backend.inspect(location.relative_path)
                else:
                    observed = inspect_file(resolve_local_path(root, location.relative_path))
                if observed.observed_sha256 == output_asset.integrity.get("observed_sha256"):
                    intact = True
                    break
        if not intact:
            raise IntegrationError("Prior Gold output has no intact registered location")
        return {
            **reusable["result"],
            "configuration_sha256": config_digest,
            "status": "succeeded",
            "disposition": "reused",
        }

    logical_output_id, run_id, internal_operation_id = uuid4(), uuid4(), uuid4()
    if application_operation_id is not None:
        if application_attempt is None or application_attempt < 1:
            raise IntegrationError("Managed Gold attempt identity is invalid")
        run_id = uuid5(
            UUID("d2ae6c5a-d0fa-45f6-a6b8-d1d628a34010"),
            f"{application_operation_id}:{application_attempt}",
        )
        internal_operation_id = application_operation_id
    remote_output = output_root.storage_type == "object_storage"
    if remote_output:
        import tempfile

        from dataris.configuration import materialization_settings

        temp_root, _ = materialization_settings()
        temp_root.mkdir(parents=True, exist_ok=True)
        owned_output = tempfile.TemporaryDirectory(
            prefix=f"dataris-gold-{internal_operation_id.hex}-", dir=temp_root
        )
        staged_path = Path(owned_output.name) / "output.parquet"
        staged_path.touch(exist_ok=False)
        staged = None
    else:
        owned_output = None
        staged = create_staging_file(output_root, operation_id=internal_operation_id)
        staged_path = staged.path
    if not remote_output and staged is None:
        raise IntegrationError("Local Gold staging could not be created")
    if remote_output and owned_output is None:
        raise IntegrationError("Remote Gold workspace could not be created")
    started_at = datetime.now(UTC)
    started_clock = time.perf_counter()
    execution_recorded = False
    asset_registered = False
    try:
        worker_payload = {
            "inputs": [
                {
                    "alias": item["alias"],
                    "path": str(item["path"]),
                    "input_rows": item.get("input_rows"),
                }
                for item in inputs
            ],
            "destination": str(staged_path),
            "configuration": configuration,
        }
        try:
            worker_environment = {
                key: os.environ[key]
                for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")
                if key in os.environ
            }
            worker = subprocess.run(
                [sys.executable, "-m", "dataris.gold", "--worker"],
                input=_canonical(worker_payload),
                capture_output=True,
                check=False,
                timeout=configuration["limits"]["max_execution_seconds"],
                cwd=Path(__file__).resolve().parents[2],
                env=worker_environment,
            )
        except subprocess.TimeoutExpired as error:
            raise IntegrationError("Integration exceeded configured execution time") from error
        if worker.returncode != 0:
            raise IntegrationError("DuckDB integration worker failed")
        try:
            metrics = json.loads(worker.stdout)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise IntegrationError("DuckDB integration worker returned invalid evidence") from error
        for item in inputs:
            item["input_rows"] = metrics["input_record_counts"][item["alias"]]
        if configuration["operation"] == "join":
            join = configuration["join"]
            left, right = configuration["inputs"]
            counts = metrics["duplicate_join_key_counts"]
            if metrics["null_join_key_count"] and join["null_keys"] == "reject":
                raise IntegrationError("Null join keys violate configuration")
            if metrics["unmatched_record_count"] and join["unmatched"] == "reject":
                raise IntegrationError("Join produced unmatched input records")
            if join["cardinality"] in {"one_to_one", "one_to_many"} and counts[left["alias"]]:
                raise IntegrationError("Left join keys violate declared cardinality")
            if join["cardinality"] in {"one_to_one", "many_to_one"} and counts[right["alias"]]:
                raise IntegrationError("Right join keys violate declared cardinality")
            if metrics["row_multiplication"] and join["cardinality"] != "many_to_many":
                raise IntegrationError("Join produced unexpected row multiplication")
            if metrics["filtered_record_count"] and join["record_loss"] == "reject":
                raise IntegrationError("Explicit filter discarded records while loss is rejected")
            if (
                join["type"] == "inner"
                and join["record_loss"] == "reject"
                and metrics["unmatched_record_count"]
            ):
                raise IntegrationError("Inner join discarded records while record loss is rejected")
        elif metrics["output_record_count"] != sum(metrics["input_record_counts"].values()):
            raise IntegrationError("Union did not preserve every input record")
        for item in inputs:
            observed = inspect_file(item["path"])
            if observed.observed_sha256 != item["sha256"]:
                raise IntegrationError("Input changed during integration execution")
        inspection = inspect_file(staged_path)
        schema = pq.read_schema(staged_path)
        _enforce_output_schema(schema, configuration["output_schema"], staged_path)
        relationships = [
            {"type": kind, "asset_ref": str(item["asset"].id)}
            for item in inputs
            for kind in ("parent", "input")
        ]
        input_dataset_ids = {item["asset"].dataset_id for item in inputs}
        output_dataset_id = next(iter(input_dataset_ids)) if len(input_dataset_ids) == 1 else None
        output_document = {
            "contract_version": "1.0",
            "asset_id": str(logical_output_id),
            **({"dataset_ref": str(output_dataset_id)} if output_dataset_id else {}),
            "role": "derived",
            "original_filename": f"{configuration['definition_id']}.parquet",
            "media_type": "application/vnd.apache.parquet",
            "byte_size": inspection.observed_byte_size,
            "integrity": {"status": "unverified", "verification_scope": "none"},
            "provenance_refs": [f"processing://{run_id}"],
            "relationships": relationships,
            "state": "staging",
        }
        location_document = {
            "contract_version": "1.0",
            "location_id": str(uuid4()),
            "asset_ref": str(logical_output_id),
            "storage_ref": str(output_storage_id),
            "relative_path": f"gold/{logical_output_id}.parquet",
            "availability": "available",
            "integrity_status": "unverified",
        }
        location_document["relative_path"] = f"gold/{run_id}.parquet"
        with connection_factory() as connection, connection.begin():
            registry.register_asset(connection, output_document)
            registry.register_location(connection, location_document)
        asset_registered = True
        execution_arguments = {
            "execution_id": run_id,
            "asset_id": logical_output_id,
            "configuration_identity": config_digest,
            "fingerprint": fingerprint,
            "started_at": started_at,
        }
        if application_operation_id is not None and application_attempt is not None:
            registry.start_owned_processing_execution(
                connection_factory,
                **execution_arguments,
                operation_id=application_operation_id,
                attempt=application_attempt,
                expected_kind="gold",
            )
        else:
            registry.start_processing_execution(connection_factory, **execution_arguments)
        execution_recorded = True
        if remote_output:
            backend = S3StorageBackend(output_root)
            with staged_path.open("rb") as stream:
                remote_inspection = backend.write_staged(
                    location_document["relative_path"],
                    stream,
                    max_bytes=configuration["limits"]["max_temp_bytes"],
                    expected_sha256=inspection.observed_sha256,
                )
            if remote_inspection.observed_byte_size != inspection.observed_byte_size:
                raise IntegrationError("Remote Gold output size differs from staged output")
            from dataris.local_storage import FinalizationResult

            finalization = FinalizationResult(
                logical_output_id,
                UUID(location_document["location_id"]),
                "finalized",
                "verified",
                remote_inspection.observed_sha256,
                remote_inspection.observed_byte_size,
            )
            registry.transition_asset(
                connection_factory,
                logical_output_id,
                expected_state="staging",
                state="finalized",
                byte_size=remote_inspection.observed_byte_size,
                integrity={
                    **output_document["integrity"],
                    "status": "verified",
                    "verification_scope": "full_content",
                    "observed_sha256": remote_inspection.observed_sha256,
                    "observed_byte_size": remote_inspection.observed_byte_size,
                    "verified_at": remote_inspection.inspected_at.isoformat(),
                    "verification_evidence_ref": f"processing:{run_id}",
                },
            )
            registry.record_location_publication(
                connection_factory,
                location_id=UUID(location_document["location_id"]),
                asset_id=logical_output_id,
                storage_id=output_storage_id,
                relative_path=location_document["relative_path"],
                verification={
                    "observed_sha256": remote_inspection.observed_sha256,
                    "observed_byte_size": remote_inspection.observed_byte_size,
                    "verified_at": remote_inspection.inspected_at.isoformat(),
                    "evidence_ref": f"processing:{run_id}",
                },
                integrity_status="verified",
            )
        else:
            if staged is None:
                raise IntegrationError("Local Gold staging is missing")
            finalization = finalize_staged_asset(
                registry,
                connection_factory,
                asset_id=logical_output_id,
                location_id=UUID(location_document["location_id"]),
                staged=staged,
                cleanup_staging=False,
            )
        result = {
            "status": "succeeded",
            "disposition": "produced",
            "execution_id": str(run_id),
            "asset_id": str(logical_output_id),
            "sha256": finalization.observed_sha256,
            "byte_size": finalization.observed_byte_size,
            "fingerprint": fingerprint,
            "configuration_sha256": config_digest,
            "input_dependencies": dependency_payload,
            "source_lineage": dependency_payload,
            **metrics,
            "output_schema": schema.to_string(),
            "engine": {"name": "duckdb", "version": _ENGINE_VERSION},
            "elapsed_seconds": time.perf_counter() - started_clock,
            "output_file_size": finalization.observed_byte_size,
            "resource_measurements": {
                "peak_memory_bytes": metrics["peak_memory_bytes"],
                "temporary_storage_limit_bytes": metrics["temporary_storage_limit_bytes"],
                "elapsed_seconds": time.perf_counter() - started_clock,
            },
        }
        with connection_factory() as connection, connection.begin():
            registry.finish_processing_execution_in_transaction(
                connection,
                run_id,
                status="succeeded",
                stage_outcomes={"integration": "succeeded", "acceptance": "not_evaluated"},
                evidence_refs=[
                    {
                        "asset_id": str(item["asset"].id),
                        "sha256": item["sha256"],
                        "acceptance_id": item["acceptance"]["acceptance_id"],
                        "integrity_status": "verified",
                    }
                    for item in inputs
                ],
                result=result,
                completed_at=datetime.now(UTC),
            )
        with connection_factory() as connection:
            published_root = registry.get_storage_root(connection, output_storage_id)
        if published_root is None:
            raise IntegrationError("Output storage root disappeared during publication")
        if remote_output:
            if owned_output is None:
                raise IntegrationError("Remote Gold workspace is missing")
            owned_output.cleanup()
        else:
            if staged is None:
                raise IntegrationError("Local Gold staging is missing")
            published_path = resolve_local_path(published_root, location_document["relative_path"])
            discard_staged_file(output_root, staged)
            os.chmod(published_path, 0o444)
        return result
    except Exception as error:
        if execution_recorded:
            from contextlib import suppress

            with suppress(Exception):
                registry.finish_processing_execution(
                    connection_factory,
                    run_id,
                    status="failed",
                    stage_outcomes={"integration": "failed"},
                    evidence_refs=[],
                    result={"error": type(error).__name__},
                    completed_at=datetime.now(UTC),
                )
        if staged is not None and staged.path.exists():
            discard_staged_file(output_root, staged)
        if owned_output is not None:
            owned_output.cleanup()
        if asset_registered:
            from contextlib import suppress

            with suppress(Exception):
                with connection_factory() as connection:
                    cleanup_root = registry.get_storage_root(connection, output_storage_id)
                    cleanup_locations = registry.list_locations(connection, logical_output_id)
                    cleanup_asset = registry.get_asset(connection, logical_output_id)
                if cleanup_root is not None:
                    for location in cleanup_locations:
                        if location.storage_id == output_storage_id:
                            if cleanup_root.storage_type == "object_storage":
                                with suppress(Exception):
                                    S3StorageBackend(cleanup_root).client.delete_object(
                                        Bucket=cleanup_root.configuration["root"]["bucket"],
                                        Key=S3StorageBackend(cleanup_root).key(
                                            location.relative_path
                                        ),
                                    )
                            else:
                                published = resolve_local_path(
                                    cleanup_root, location.relative_path, allow_missing=True
                                )
                                if published.exists():
                                    os.chmod(published, 0o600)
                                    published.unlink()
                if cleanup_asset is not None and cleanup_asset.state == "staging":
                    registry.transition_asset(
                        connection_factory,
                        logical_output_id,
                        expected_state="staging",
                        state="incomplete",
                    )
        if asset_registered:
            from contextlib import suppress

            with suppress(Exception):
                with connection_factory() as connection:
                    registered_root = registry.get_storage_root(connection, output_storage_id)
                    locations = registry.list_locations(connection, logical_output_id)
                if registered_root is not None:
                    published = any(
                        (
                            S3StorageBackend(registered_root).exists(location.relative_path)
                            if registered_root.storage_type == "object_storage"
                            else resolve_local_path(
                                registered_root, location.relative_path, allow_missing=True
                            ).exists()
                        )
                        for location in locations
                        if location.storage_id == output_storage_id
                    )
                    if not published:
                        registry.transition_asset(
                            connection_factory,
                            logical_output_id,
                            expected_state="staging",
                            state="incomplete",
                        )
        raise


def _load_dependencies(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    configuration: Mapping[str, Any],
    output_storage_id: UUID,
    materializations,
) -> tuple[list[dict[str, Any]], Any]:
    with connection_factory() as connection:
        output_root = registry.get_storage_root(connection, output_storage_id)
        if output_root is None or output_root.role != "derived_outputs":
            raise IntegrationError("Output storage root is not registered for derived outputs")
        if output_root.storage_type not in {"local_filesystem", "object_storage"}:
            raise IntegrationError("Gold integration requires a direct writable storage root")
        if output_root.configuration["access"]["write"] != "allowed":
            raise IntegrationError("Gold output root does not permit writes")
        dependencies = []
        aliases = set()
        for specification in configuration["inputs"]:
            asset_id = UUID(specification["asset_id"])
            if specification["alias"] in aliases:
                raise IntegrationError("Input aliases must be unique")
            aliases.add(specification["alias"])
            asset = registry.get_asset(connection, asset_id)
            if asset is None or asset.role != "derived" or asset.state != "finalized":
                raise IntegrationError("Input must be a finalized registered derived asset")
            if asset.media_type != "application/vnd.apache.parquet":
                raise IntegrationError("Gold inputs must be registered Parquet assets")
            scope = specification["acceptance_scope"]
            decisions = connection.execute(
                select(layer_acceptance_decisions.c.decision)
                .where(layer_acceptance_decisions.c.asset_id == asset_id)
                .order_by(layer_acceptance_decisions.c.created_at.desc())
            ).scalars()
            all_decisions = list(decisions)
            scoped_decisions = [
                decision
                for decision in all_decisions
                if decision.get("layer") == "Silver"
                and decision.get("scope") == scope["scope"]
                and (
                    scope.get("scope") != "project_fitness"
                    or decision.get("project_ref") == scope.get("project_ref")
                )
            ]
            if not scoped_decisions or scoped_decisions[0].get("decision") != "accepted":
                raise IntegrationError("Latest applicable Silver acceptance is not accepted")
            matches = [
                decision
                for decision in scoped_decisions[:1]
                if _acceptance_applies(decision, asset_id, asset.integrity, scope)
            ]
            if not matches:
                raise IntegrationError("Input lacks applicable accepted Silver evidence")
            acceptance = matches[0]
            _verify_acceptance_evidence(registry, connection, acceptance, connection_factory)
            expected_sha = asset.integrity.get("observed_sha256")
            locations = registry.list_locations(connection, asset_id)
            root_by_id = {
                location.storage_id: registry.get_storage_root(connection, location.storage_id)
                for location in locations
            }
            verified_path = None
            for location in locations:
                source_root = root_by_id[location.storage_id]
                if (
                    location.availability != "available"
                    or location.integrity_status != "verified"
                    or source_root is None
                    or source_root.configuration["access"]["read"] != "allowed"
                ):
                    continue
                try:
                    resolved = open_registered_asset(
                        registry,
                        connection_factory,
                        asset_id=asset_id,
                        location_id=location.id,
                    )
                    if resolved.backend is not None:
                        from dataris.configuration import materialization_settings

                        temp_root, limit = materialization_settings()
                        materialized = resolved.materialize(
                            temporary_root=temp_root, max_bytes=limit, max_disk_bytes=limit
                        )
                        path = materializations.enter_context(materialized)
                        verified_path = path
                    else:
                        path = resolve_local_path(source_root, location.relative_path)
                        observed = inspect_file(path)
                        if (
                            observed.observed_sha256 == expected_sha
                            and observed.observed_byte_size == asset.byte_size
                        ):
                            verified_path = path
                except (OSError, RuntimeError):
                    continue
                if verified_path is not None:
                    break
            if verified_path is None:
                raise IntegrationError("Input has no intact, verified registered location")
            physical_schema = pq.read_schema(verified_path)
            if specification.get("schema") and set(physical_schema.names) != set(
                specification["schema"]
            ):
                raise IntegrationError("Registered Silver schema fields differ from configuration")
            for name, field in specification.get("schema", {}).items():
                index = physical_schema.get_field_index(name)
                if index < 0 or not _arrow_type_matches(physical_schema.field(index).type, field):
                    raise IntegrationError("Registered Silver schema conflicts with configuration")
            dependencies.append(
                {
                    "alias": specification["alias"],
                    "asset": asset,
                    "path": verified_path,
                    "sha256": expected_sha,
                    "acceptance": acceptance,
                }
            )
        return dependencies, output_root


def _validate_reuse_dependencies(
    execution: Mapping[str, Any], inputs: list[dict[str, Any]]
) -> None:
    expected = execution.get("result", {}).get("source_lineage", [])
    current = [
        {
            "position": position,
            "alias": item["alias"],
            "asset_id": str(item["asset"].id),
            "sha256": item["sha256"],
            "acceptance_id": item["acceptance"]["acceptance_id"],
            "acceptance_fingerprint": item["acceptance"]["fingerprint"],
        }
        for position, item in enumerate(inputs)
    ]
    if expected != current:
        raise IntegrationError("Reusable output lineage differs from current accepted inputs")


def _run_duckdb(
    inputs: list[dict[str, Any]],
    destination: Path,
    configuration: Mapping[str, Any],
) -> dict[str, Any]:
    limits = configuration["limits"]
    started = time.perf_counter()
    database_path = ":memory:"
    temp_directory = destination.parent.parent / (destination.name + ".tmpdir")
    connection = duckdb.connect(
        database=database_path, config={"allow_unsigned_extensions": "false"}
    )
    try:
        connection.execute(f"SET memory_limit = '{limits['memory_limit']}';")
        connection.execute(f"SET threads = {int(limits['threads'])};")
        connection.execute(f"SET max_temp_directory_size = '{int(limits['max_temp_bytes'])}B'")
        temp_directory.mkdir(parents=True, exist_ok=True)
        connection.execute(f"SET temp_directory = '{_literal(str(temp_directory))}';")
        allowed_directories = sorted(
            {str(Path(item["path"]).parent.resolve()) for item in inputs}
            | {str(destination.parent.resolve()), str(temp_directory.resolve())}
        )
        directories_sql = ", ".join(f"'{_literal(path)}'" for path in allowed_directories)
        connection.execute(f"SET allowed_directories = [{directories_sql}]")
        connection.execute("SET enable_external_access = false")
        for item in inputs:
            alias = item["alias"]
            input_path = item["path"]
            if not isinstance(input_path, Path):
                raise IntegrationError("Registered input path is invalid")
            _execute(
                connection,
                _compose_sql(
                    "CREATE VIEW ",
                    _ident(alias),
                    " AS SELECT * FROM read_parquet('",
                    _literal(str(input_path)),
                    "')",
                ),
            )
        query = _build_query(configuration)
        if configuration["operation"] == "union":
            for item in inputs:
                count_result = _execute(
                    connection, _compose_sql("SELECT count(*) FROM ", _ident(item["alias"]))
                ).fetchone()
                if count_result is None:
                    raise IntegrationError("Engine returned no input row count")
                item["input_rows"] = count_result[0]
        else:
            for item in inputs:
                count_result = _execute(
                    connection, _compose_sql("SELECT count(*) FROM ", _ident(item["alias"]))
                ).fetchone()
                if count_result is None:
                    raise IntegrationError("Engine returned no input row count")
                item["input_rows"] = count_result[0]
        explain = _execute(connection, _compose_sql("EXPLAIN ", query)).fetchall()
        del explain
        copy_query = _compose_sql(
            "COPY (",
            query,
            ") TO '",
            _literal(str(destination)),
            "' (FORMAT PARQUET, COMPRESSION ZSTD)",
        )
        _execute(connection, copy_query)
        output_metadata = pq.ParquetFile(destination).metadata
        if output_metadata is None:
            raise IntegrationError("Parquet output metadata is missing")
        output_count = output_metadata.num_rows
        input_counts = {item["alias"]: item["input_rows"] for item in inputs}
        metrics = _integration_metrics(connection, inputs, configuration, output_count)
        if output_count > limits["max_output_rows"]:
            raise IntegrationError("Output exceeds configured record limit")
        if configuration["operation"] == "join" and not configuration.get("group_by"):
            join_output_rows = metrics["joined_record_count"] + (
                metrics["left_unmatched_record_count"]
                if configuration["join"]["type"] == "left"
                else 0
            )
            metrics["row_multiplication"] = output_count > join_output_rows
            if (
                metrics["row_multiplication"]
                and configuration["join"]["cardinality"] != "many_to_many"
            ):
                raise IntegrationError("Join projection produced unexpected row multiplication")
        metrics["input_record_counts"] = input_counts
        metrics["output_record_count"] = output_count
        metrics["engine_elapsed_seconds"] = time.perf_counter() - started
        metrics["peak_memory_bytes"] = _peak_memory_bytes()
        metrics["temporary_storage_limit_bytes"] = limits["max_temp_bytes"]
        if configuration["operation"] == "join":
            join = configuration["join"]
            if join["type"] == "inner":
                pre_filter_output_count = metrics["matched_record_count"]
            else:
                pre_filter_output_count = (
                    metrics["matched_record_count"] + metrics["left_unmatched_record_count"]
                )
            if configuration.get("filters") and not configuration.get("group_by"):
                metrics["filter_input_record_count"] = pre_filter_output_count
                metrics["filtered_record_count"] = max(0, pre_filter_output_count - output_count)
            else:
                metrics["filter_input_record_count"] = None
                metrics["filtered_record_count"] = 0
        else:
            metrics["filter_input_record_count"] = None
            metrics["filtered_record_count"] = 0
        return metrics
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    finally:
        connection.close()
        shutil.rmtree(temp_directory, ignore_errors=True)


def _worker() -> int:
    payload = json.loads(sys.stdin.buffer.read())
    inputs = payload["inputs"]
    for item in inputs:
        item["path"] = Path(item["path"])
    result = _run_duckdb(
        inputs,
        Path(payload["destination"]),
        payload["configuration"],
    )
    sys.stdout.write(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


def _build_query(configuration: Mapping[str, Any]) -> str:
    if configuration["operation"] == "union":
        branches = []
        target_fields = configuration["output_schema"]
        for item in configuration["inputs"]:
            alias = item["alias"]
            columns = item["columns"]
            expressions = []
            for field in target_fields:
                source = columns.get(field["name"])
                expressions.append(
                    (
                        f"CAST({_ident(alias)}.{_ident(source)} AS {_sql_type(field)}) "
                        f"AS {_ident(field['name'])}"
                    )
                    if isinstance(source, str)
                    else (
                        "CAST("
                        + _expression({"op": "literal", "value": source["literal"]}, [])
                        + f" AS {_sql_type(field)}) AS {_ident(field['name'])}"
                    )
                    if source is not None
                    else f"CAST(NULL AS {_sql_type(field)}) AS {_ident(field['name'])}"
                )
            branches.append(
                _compose_sql("SELECT ", ", ".join(expressions), " FROM ", _ident(alias))
            )
        return " UNION ALL ".join(branches)

    left, right = configuration["inputs"][:2]
    join = configuration["join"]
    predicates = []
    for pair in join["keys"]:
        lcol, rcol = pair["left"], pair["right"]
        predicates.append(
            f"{_ident(left['alias'])}.{_ident(lcol)} = {_ident(right['alias'])}.{_ident(rcol)}"
        )
    source = _join_source(configuration)
    allow_lossy_casts = configuration.get("allow_lossy_casts", False)
    selected = []
    for item in configuration["columns"]:
        expression = _expression(item["expression"], configuration["inputs"], allow_lossy_casts)
        selected.append(f"{expression} AS {_ident(item['name'])}")
    where = ""
    if configuration.get("filters"):
        where = " WHERE " + " AND ".join(
            _expression(
                item, configuration["inputs"], configuration.get("allow_lossy_casts", False)
            )
            for item in configuration["filters"]
        )
    if configuration.get("group_by"):
        group = ", ".join(
            _expression(
                item, configuration["inputs"], configuration.get("allow_lossy_casts", False)
            )
            for item in configuration["group_by"]
        )
        select = _compose_sql(
            "SELECT ", ", ".join(selected), " FROM ", source, where, " GROUP BY ", group
        )
    else:
        select = _compose_sql("SELECT ", ", ".join(selected), " FROM ", source, where)
    return _query(select)


def _join_source(configuration: Mapping[str, Any]) -> str:
    left, right = configuration["inputs"][:2]
    join = configuration["join"]
    predicates = [
        f"{_ident(left['alias'])}.{_ident(pair['left'])} = "
        f"{_ident(right['alias'])}.{_ident(pair['right'])}"
        for pair in join["keys"]
    ]
    return (
        f"{_ident(left['alias'])} "
        f"{join['type'].upper()} JOIN {_ident(right['alias'])} ON {' AND '.join(predicates)}"
    )


def _integration_metrics(
    connection: Any,
    inputs: list[dict[str, Any]],
    configuration: Mapping[str, Any],
    output_count: int,
) -> dict[str, Any]:
    if configuration["operation"] == "union":
        total = sum(item["input_rows"] for item in inputs)
        specifications = {item["alias"]: item for item in configuration["inputs"]}
        if output_count != total:
            raise IntegrationError("Union did not preserve every input record")
        compatible_fields: dict[str, str] = {}
        field_presence: dict[str, int] = {}
        for field in configuration["output_schema"]:
            for item in inputs:
                specification = specifications[item["alias"]]
                source = specification["columns"].get(field["name"])
                source_field = (
                    specification["schema"][source]
                    if isinstance(source, str)
                    else {"type": _literal_type(source["literal"])}
                    if source is not None
                    else None
                )
                if (
                    source_field is not None
                    and source_field["type"] != field["type"]
                    and not _cast_is_safe(source_field, field)
                    and not configuration.get("allow_lossy_casts", False)
                ):
                    raise IntegrationError("Union source types differ from declared output type")
            compatible_fields[field["name"]] = field["type"]
            field_presence[field["name"]] = sum(
                item["input_rows"]
                for item in inputs
                if field["name"] in specifications[item["alias"]]["columns"]
            )
        return {
            "matched_record_count": total,
            "unmatched_record_count": 0,
            "rejected_record_count": 0,
            "filtered_record_count": 0,
            "left_unmatched_record_count": 0,
            "right_unmatched_record_count": 0,
            "left_unmatched_input_record_count": 0,
            "right_unmatched_input_record_count": 0,
            "joined_pair_excess": 0,
            "null_join_key_count": 0,
            "duplicate_join_key_counts": {},
            "row_multiplication": False,
            "union_schema": compatible_fields,
            "union_field_nonnull_record_counts": field_presence,
            "aggregations": {},
        }
    left, right = configuration["inputs"][:2]
    input_counts = {item["alias"]: item["input_rows"] for item in inputs}
    join = configuration["join"]
    predicates = " AND ".join(
        _compose_sql("l.", _ident(pair["left"]), " = r.", _ident(pair["right"]))
        for pair in join["keys"]
    )
    from_clause = _compose_sql(
        _ident(left["alias"]),
        " l ",
        join["type"].upper(),
        " JOIN ",
        _ident(right["alias"]),
        " r ON ",
        predicates,
    )
    matched = _execute(connection, _compose_sql("SELECT count(*) FROM ", from_clause)).fetchone()[0]
    left_nulls = " OR ".join(
        _compose_sql(_ident(pair["left"]), " IS NULL") for pair in join["keys"]
    )
    right_nulls = " OR ".join(
        _compose_sql(_ident(pair["right"]), " IS NULL") for pair in join["keys"]
    )
    nulls = _execute(
        connection,
        _compose_sql(
            "SELECT (SELECT count(*) FROM ",
            _ident(left["alias"]),
            " WHERE ",
            left_nulls,
            ") + (SELECT count(*) FROM ",
            _ident(right["alias"]),
            " WHERE ",
            right_nulls,
            ")",
        ),
    ).fetchone()[0]
    duplicate_counts = {}
    for item, side in ((left, "left"), (right, "right")):
        keys = [pair[side] for pair in join["keys"]]
        grouping = ", ".join(_ident(key) for key in keys)
        not_null = " AND ".join(_compose_sql(_ident(key), " IS NOT NULL") for key in keys)
        duplicate_query = _compose_sql(
            "SELECT count(*) FROM (SELECT 1 FROM ",
            _ident(item["alias"]),
            " WHERE ",
            not_null,
            " GROUP BY ",
            grouping,
            " HAVING count(*) > 1)",
        )
        duplicate_counts[item["alias"]] = _execute(connection, duplicate_query).fetchone()[0]
    cardinality = join["cardinality"]
    if cardinality in {"one_to_one", "one_to_many"} and duplicate_counts[left["alias"]]:
        raise IntegrationError("Left join keys violate declared cardinality")
    if cardinality in {"one_to_one", "many_to_one"} and duplicate_counts[right["alias"]]:
        raise IntegrationError("Right join keys violate declared cardinality")
    left_count = input_counts[left["alias"]]
    right_count = input_counts[right["alias"]]
    if nulls and join["null_keys"] == "reject":
        raise IntegrationError("Null join keys violate configuration")
    left_unmatched_input = _execute(
        connection,
        _compose_sql(
            "SELECT count(*) FROM ",
            _ident(left["alias"]),
            " l WHERE NOT EXISTS (SELECT 1 FROM ",
            _ident(right["alias"]),
            " r WHERE ",
            predicates,
            ")",
        ),
    ).fetchone()[0]
    right_unmatched_input = _execute(
        connection,
        _compose_sql(
            "SELECT count(*) FROM ",
            _ident(right["alias"]),
            " r WHERE NOT EXISTS (SELECT 1 FROM ",
            _ident(left["alias"]),
            " l WHERE ",
            predicates,
            ")",
        ),
    ).fetchone()[0]
    unmatched = left_unmatched_input + right_unmatched_input
    if unmatched and join["unmatched"] == "reject":
        raise IntegrationError("Inner join produced unmatched input records")
    if configuration.get("group_by") and join["record_loss"] == "reject":
        pre_aggregation = _execute(
            connection, _compose_sql("SELECT count(*) FROM ", from_clause)
        ).fetchone()[0]
        if output_count < pre_aggregation:
            raise IntegrationError("Aggregation reduced records while record loss is rejected")
    return {
        "matched_record_count": matched,
        "joined_record_count": matched,
        "output_record_count": output_count,
        "unmatched_record_count": unmatched,
        "rejected_record_count": 0,
        "left_unmatched_record_count": left_unmatched_input,
        "right_unmatched_record_count": right_unmatched_input,
        "left_unmatched_input_record_count": left_unmatched_input,
        "right_unmatched_input_record_count": right_unmatched_input,
        "aggregation_input_rows": matched,
        "aggregation_output_rows": output_count,
        "filter_input_record_count": None,
        "filtered_record_count": 0,
        "null_join_key_count": nulls,
        "duplicate_join_key_counts": duplicate_counts,
        "row_multiplication": (
            matched > left_count
            if cardinality in {"many_to_one", "one_to_one"}
            else matched > right_count
            if cardinality == "one_to_many"
            else False
        ),
        "joined_pair_excess": max(0, matched - min(left_count, right_count)),
        "aggregations": {
            item["name"]: item["function"] for item in configuration.get("aggregations", [])
        },
    }


def _independent_join_metrics(
    inputs: list[dict[str, Any]], configuration: Mapping[str, Any]
) -> dict[str, Any]:
    connection = duckdb.connect(database=":memory:")
    try:
        directories = sorted({str(Path(item["path"]).parent.resolve()) for item in inputs})
        directory_list = ", ".join(f"'{_literal(path)}'" for path in directories)
        connection.execute(f"SET allowed_directories = [{directory_list}]")
        connection.execute("SET enable_external_access = false")
        for item in inputs:
            _execute(
                connection,
                _compose_sql(
                    "CREATE VIEW ",
                    _ident(item["alias"]),
                    " AS SELECT * FROM read_parquet('",
                    _literal(str(item["path"])),
                    "')",
                ),
            )
        for item in inputs:
            row_count = _execute(
                connection, _compose_sql("SELECT count(*) FROM ", _ident(item["alias"]))
            ).fetchone()
            if row_count is None:
                raise IntegrationError("Engine returned no input row count")
            item["input_rows"] = row_count[0]
        return _integration_metrics(connection, inputs, configuration, 0)
    finally:
        connection.close()


def _validate_configuration(configuration: Mapping[str, Any]) -> None:
    if configuration.get("operation") not in {"join", "union"}:
        raise IntegrationError("Unsupported integration operation")
    if len(configuration["inputs"]) < 2:
        raise IntegrationError("Integration requires multiple inputs")
    if configuration["limits"]["max_temp_bytes"] < 1:
        raise IntegrationError("Temporary storage limit must be positive")
    memory_match = _SIZE_LIMIT.fullmatch(configuration["limits"]["memory_limit"])
    if memory_match is None:
        raise IntegrationError("Memory limit is invalid")
    memory_bytes = (
        int(memory_match[1]) * {"KB": 1024, "MB": 1024**2, "GB": 1024**3}[memory_match[2]]
    )
    if memory_bytes > 2**63 - 1:
        raise IntegrationError("Memory limit is out of range")
    if "allow_lossy_casts" in configuration and not isinstance(
        configuration["allow_lossy_casts"], bool
    ):
        raise IntegrationError("Lossy cast permission must be boolean")
    aliases = [item["alias"] for item in configuration["inputs"]]
    if any(not _SQL_NAME.fullmatch(alias) for alias in aliases) or len(set(aliases)) != len(
        aliases
    ):
        raise IntegrationError("Input aliases must be unique SQL identifiers")
    if configuration["operation"] == "join":
        if len(configuration["inputs"]) != 2:
            raise IntegrationError("This operation currently joins exactly two inputs")
        if not configuration.get("join", {}).get("keys"):
            raise IntegrationError("Join keys must be explicit")
        for pair in configuration["join"]["keys"]:
            left_schema = configuration["inputs"][0].get("schema", {})
            right_schema = configuration["inputs"][1].get("schema", {})
            if pair["left"] not in left_schema or pair["right"] not in right_schema:
                raise IntegrationError("Join key is absent from declared input schema")
            if left_schema[pair["left"]]["type"] != right_schema[pair["right"]]["type"]:
                raise IntegrationError("Join key types are incompatible")
        key_pairs = {(pair["left"], pair["right"]) for pair in configuration["join"]["keys"]}
        if len(key_pairs) != len(configuration["join"]["keys"]):
            raise IntegrationError("Join key pairs must be unique")
        fields = {field["name"]: field["type"] for field in configuration["output_schema"]}
        for item in configuration["columns"]:
            expression = item["expression"]
            if (
                expression.get("op") == "cast"
                and expression["type"] == "decimal"
                and expression["scale"] > expression["precision"]
            ):
                raise IntegrationError("Decimal scale cannot exceed precision")
            if expression.get("op") == "column":
                input_item = next(
                    (x for x in configuration["inputs"] if x["alias"] == expression["input"]),
                    None,
                )
                if input_item is None or expression["name"] not in input_item.get("schema", {}):
                    raise IntegrationError("Projection references an undeclared input field")
            source_type = _expression_type(expression, configuration["inputs"])
            if source_type and source_type != fields[item["name"]]:
                if expression.get("op") != "cast":
                    raise IntegrationError("Output cast is required for incompatible types")
                target = next(
                    field
                    for field in configuration["output_schema"]
                    if field["name"] == item["name"]
                )
                source = _expression_type(expression["input"], configuration["inputs"])
                source_field = (
                    next(
                        value["schema"][expression["input"]["name"]]
                        for value in configuration["inputs"]
                        if value["alias"] == expression["input"]["input"]
                    )
                    if expression["input"].get("op") == "column"
                    else {"type": source}
                )
                cast_field = {
                    "type": expression["type"],
                    "precision": expression.get("precision"),
                    "scale": expression.get("scale"),
                }
                if (
                    not configuration.get("allow_lossy_casts", False)
                    and not expression.get("allow_lossy", False)
                    and not _cast_is_safe(source_field, cast_field)
                ):
                    raise IntegrationError("Output conversion may be lossy")
                if target["type"] != cast_field["type"] or (
                    target["type"] == "decimal"
                    and (target.get("precision"), target.get("scale"))
                    != (cast_field.get("precision"), cast_field.get("scale"))
                ):
                    raise IntegrationError("Explicit cast differs from declared output field")
    for item in configuration["inputs"]:
        if any(not _SQL_NAME.fullmatch(name) for name in item.get("schema", {})):
            raise IntegrationError("Input schema field names must be simple identifiers")
        if configuration["operation"] == "union" and not item.get("columns"):
            raise IntegrationError("Union inputs require explicit field mappings")
        declared_schema = item.get("schema", {})
        if configuration["operation"] == "join" and not declared_schema:
            raise IntegrationError("Join inputs require declared schemas")
        if configuration["operation"] == "union":
            for output_name, input_name in item["columns"].items():
                if output_name not in {field["name"] for field in configuration["output_schema"]}:
                    raise IntegrationError("Union mapping references an undeclared output field")
                if isinstance(input_name, str) and input_name not in declared_schema:
                    raise IntegrationError("Union mapping references an undeclared input field")
    if configuration["operation"] == "union":
        names = [field["name"] for field in configuration["output_schema"]]
        if len(names) != len(set(names)):
            raise IntegrationError("Output schema field names must be unique")
        for item in configuration["inputs"]:
            if set(item["columns"]) - set(names):
                raise IntegrationError("Union mapping references undeclared output fields")
            mapped_output = set(item["columns"])
            target_nonnull = {
                field["name"]
                for field in configuration["output_schema"]
                if field.get("nullable") is False
            }
            if target_nonnull - mapped_output:
                raise IntegrationError("Union mapping leaves a required output field null")
            if target_nonnull.intersection(mapped_output) != target_nonnull:
                raise IntegrationError("Union mapping omits required output fields")
            for output_name, input_name in item["columns"].items():
                source_field = (
                    item["schema"][input_name]
                    if isinstance(input_name, str)
                    else {"type": _literal_type(input_name["literal"])}
                )
                source_type = source_field["type"]
                output_type = next(
                    field["type"]
                    for field in configuration["output_schema"]
                    if field["name"] == output_name
                )
                if source_type != output_type:
                    target_field = next(
                        field
                        for field in configuration["output_schema"]
                        if field["name"] == output_name
                    )
                    if not _cast_is_safe(source_field, target_field):
                        if not configuration.get("allow_lossy_casts", False):
                            raise IntegrationError(
                                "Union field type changes require explicit permission"
                            )
                        if source_type == "decimal" and target_field["type"] == "decimal":
                            if target_field["scale"] < source_field.get("scale", 0):
                                raise IntegrationError("Union conversion may round decimal values")
                            if target_field["precision"] < source_field.get("precision", 38):
                                raise IntegrationError("Union decimal conversion may overflow")
    if configuration["operation"] == "join":
        names = [column["name"] for column in configuration["columns"]]
        schema_names = [field["name"] for field in configuration["output_schema"]]
        if len(names) != len(set(names)) or set(names) != set(schema_names):
            raise IntegrationError("Projection must exactly match the declared output schema")
        for field in configuration["output_schema"]:
            if field["type"] == "decimal" and field["scale"] > field["precision"]:
                raise IntegrationError("Decimal scale cannot exceed precision")
        if bool(configuration.get("group_by")) != any(
            _contains_aggregate(item["expression"]) for item in configuration["columns"]
        ):
            raise IntegrationError("Aggregation projections require explicit grouping")
        if configuration.get("group_by") and any(
            _contains_aggregate(item) for item in configuration["group_by"]
        ):
            raise IntegrationError("Group expressions cannot contain aggregates")
        selected_group = {
            json.dumps(_normalize_group_expression(item["expression"]), sort_keys=True)
            for item in configuration["columns"]
            if not _contains_aggregate(item["expression"])
        }
        declared_group = {
            json.dumps(_normalize_group_expression(item), sort_keys=True)
            for item in configuration.get("group_by", [])
        }
        if declared_group and selected_group != declared_group:
            raise IntegrationError("Non-aggregate output expressions must match group expressions")


def _acceptance_applies(
    decision: Mapping[str, Any],
    asset_id: UUID,
    integrity: Mapping[str, Any],
    scope: Mapping[str, Any],
) -> bool:
    asset_sha = integrity.get("observed_sha256")
    evidence = decision.get("evidence")
    subject = decision.get("subject")
    if not isinstance(evidence, Mapping) or not isinstance(subject, Mapping):
        return False
    if (
        decision.get("layer") != "Silver"
        or decision.get("scope") != scope["scope"]
        or decision.get("decision") != "accepted"
        or subject.get("id") != str(asset_id)
        or subject.get("version") != f"sha256:{asset_sha}"
        or evidence.get("asset_id") != str(asset_id)
        or evidence.get("asset_sha256") != asset_sha
        or not isinstance(decision.get("fingerprint"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", decision["fingerprint"])
        or evidence.get("asset_sha256") != asset_sha
        or not isinstance(evidence.get("execution_fingerprint"), str)
        or not re.fullmatch(r"[a-f0-9]{64}", evidence["execution_fingerprint"])
        or evidence.get("policy") is None
    ):
        return False
    policy = evidence["policy"]
    if (
        not isinstance(policy, Mapping)
        or policy.get("layer") != "Silver"
        or policy.get("policy_ref") != decision.get("policy_ref")
        or policy.get("policy_version") != decision.get("policy_version")
        or policy.get("scope", "intrinsic") != scope["scope"]
    ):
        return False
    expected_policy_ref = scope.get("policy_ref")
    expected_policy_version = scope.get("policy_version")
    expected_dependencies = sorted(scope.get("reference_dependencies", []))
    policy_dependencies = sorted(policy.get("reference_dependencies", []))
    if (
        (expected_policy_ref is not None and decision.get("policy_ref") != expected_policy_ref)
        or (
            expected_policy_version is not None
            and decision.get("policy_version") != expected_policy_version
        )
        or evidence.get("reference_dependencies") != policy_dependencies
        or (
            scope.get("reference_dependencies") is not None
            and policy_dependencies != expected_dependencies
        )
    ):
        return False
    quality_id = evidence.get("quality_evidence_id")
    quality_sha = evidence.get("quality_evidence_sha256")
    quality_fingerprint = evidence.get("quality_assessment_fingerprint")
    assessments = evidence.get("quality_assessments")
    if (
        not isinstance(quality_id, str)
        or decision.get("assessment_refs") != [quality_id]
        or not isinstance(quality_sha, str)
        or not re.fullmatch(r"[a-f0-9]{64}", quality_sha)
        or not isinstance(quality_fingerprint, str)
        or not re.fullmatch(r"[a-f0-9]{64}", quality_fingerprint)
        or not isinstance(assessments, Mapping)
    ):
        return False
    required = policy.get("required_quality_rules", [])
    if (
        not isinstance(required, list)
        or not required
        or any(
            not isinstance(assessments.get(rule), Mapping)
            or assessments[rule].get("execution") != "succeeded"
            or assessments[rule].get("applicability") != "applicable"
            or assessments[rule].get("result") != "pass"
            for rule in required
        )
    ):
        return False
    if scope["scope"] == "project_fitness":
        project_ref = scope.get("project_ref")
        return (
            decision.get("project_ref") == project_ref
            and bool(evidence.get("policy_authorization_ref"))
            and evidence.get("policy_authorization_ref") == policy.get("authorization_ref")
            and evidence.get("project_ref") == project_ref
        )
    return decision.get("project_ref") is None


def _verify_acceptance_evidence(
    registry: Any,
    connection: Any,
    decision: Mapping[str, Any],
    connection_factory: Callable[[], Connection],
) -> None:
    evidence = decision["evidence"]
    evidence_id = UUID(evidence["quality_evidence_id"])
    quality_asset = registry.get_asset(connection, evidence_id)
    if (
        quality_asset is None
        or quality_asset.role != "supporting_evidence"
        or quality_asset.state != "finalized"
        or quality_asset.integrity.get("observed_sha256") != evidence["quality_evidence_sha256"]
    ):
        raise IntegrationError("Accepted Silver quality evidence is missing or stale")
    for location in registry.list_locations(connection, evidence_id):
        if location.availability != "available" or location.integrity_status != "verified":
            continue
        root = registry.get_storage_root(connection, location.storage_id)
        if root is None or root.configuration["access"]["read"] != "allowed":
            continue
        try:
            resolved = open_registered_asset(
                registry,
                connection_factory,
                asset_id=evidence_id,
                location_id=location.id,
            )
            observed = (
                resolved.backend.inspect(location.relative_path)
                if resolved.backend is not None
                else inspect_file(resolve_local_path(root, location.relative_path))
            )
        except (OSError, RuntimeError):
            continue
        if (
            observed.observed_sha256 == evidence["quality_evidence_sha256"]
            and observed.observed_byte_size == quality_asset.byte_size
        ):
            return
    raise IntegrationError("Accepted Silver quality evidence has no intact registered location")


def _contains_aggregate(expression: Mapping[str, Any]) -> bool:
    if expression.get("op") == "aggregate":
        return True
    return any(
        _contains_aggregate(value)
        for key, value in expression.items()
        if key in {"input", "left", "right"} and isinstance(value, Mapping)
    )


def _normalize_group_expression(expression: Mapping[str, Any]) -> Mapping[str, Any]:
    if expression.get("op") == "cast":
        return _normalize_group_expression(expression["input"])
    return expression


def _expression_type(expression: Mapping[str, Any], inputs: list[Mapping[str, Any]]) -> str | None:
    operation = expression["op"]
    if operation == "column":
        item = next((value for value in inputs if value["alias"] == expression["input"]), None)
        if item is None or expression["name"] not in item.get("schema", {}):
            raise IntegrationError("Expression references an undeclared input field")
        return item["schema"][expression["name"]]["type"]
    if operation == "cast":
        return expression["type"]
    if operation == "literal":
        value = expression["value"]
        if value is None:
            return None
        if isinstance(value, bool):
            return "boolean"
        if isinstance(value, int):
            return "int64"
        if isinstance(value, (float, Decimal)):
            return "float64" if isinstance(value, float) else "decimal"
        return "string"
    if operation == "aggregate":
        function = expression["function"]
        if function == "count":
            return "int64"
        return _expression_type(expression["input"], inputs)
    if operation == "arithmetic":
        left = _expression_type(expression["left"], inputs)
        right = _expression_type(expression["right"], inputs)
        if left == right:
            return left
        if {left, right} <= {"int64", "decimal"}:
            return "decimal"
        return None
    return None


def _literal_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "int64"
    if isinstance(value, float):
        return "float64"
    if isinstance(value, Decimal):
        return "decimal"
    if isinstance(value, str):
        return "string"
    raise IntegrationError("Unsupported union literal")


def _cast_is_safe(source: Mapping[str, Any], target: Mapping[str, Any]) -> bool:
    source_type, target_type = source["type"], target["type"]
    if source_type == "null":
        return True
    if source_type == target_type:
        if source_type != "decimal":
            return True
        return target.get("scale", 0) >= source.get("scale", 0) and target.get(
            "precision", 0
        ) - target.get("scale", 0) >= source.get("precision", 0) - source.get("scale", 0)
    if source_type in {"int64", "int32"} and target_type == "decimal":
        required_digits = 19 if source_type == "int64" else 10
        return target.get("precision", 0) - target.get("scale", 0) >= required_digits
    if source_type == "int32" and target_type == "int64":
        return True
    if source_type == "date" and target_type == "timestamp":
        return True
    return source_type == "int32" and target_type == "int64"


def _expression(
    expression: Mapping[str, Any],
    inputs: list[Mapping[str, Any]],
    allow_lossy_casts: bool = False,
) -> str:
    operation = expression["op"]
    if operation == "column":
        alias = expression["input"]
        if alias not in {item["alias"] for item in inputs}:
            raise IntegrationError("Expression references an undeclared input")
        return f"{_ident(alias)}.{_ident(expression['name'])}"
    if operation == "literal":
        value = expression["value"]
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        if value is None:
            return "NULL"
        if isinstance(value, (int, Decimal)):
            return str(value)
        return "'" + str(value).replace("'", "''") + "'"
    if operation == "aggregate":
        function = expression["function"]
        if function not in {"count", "sum", "avg", "min", "max"}:
            raise IntegrationError("Unsupported aggregation function")
        if function == "avg" and expression.get("input", {}).get("op") == "column":
            input_expression = expression["input"]
            source_schema = next(
                item["schema"][input_expression["name"]]
                for item in inputs
                if item["alias"] == input_expression["input"]
            )
            if source_schema["type"] == "decimal":
                raise IntegrationError("Decimal AVG requires an explicit cast and output type")
        argument = (
            "*"
            if function == "count" and expression.get("input") is None
            else _expression(expression["input"], inputs, allow_lossy_casts)
        )
        return f"{function.upper()}({argument})"
    if operation == "arithmetic":
        operator = expression["operator"]
        if operator not in {"+", "-", "*", "/"}:
            raise IntegrationError("Unsupported derived expression operator")
        left = _expression(expression["left"], inputs, allow_lossy_casts)
        right = _expression(expression["right"], inputs, allow_lossy_casts)
        return f"({left} {operator} {right})"
    if operation == "cast":
        source_type = _expression_type(expression["input"], inputs)
        source_field: Mapping[str, Any] = {"type": source_type}
        if expression["input"].get("op") == "column":
            column = expression["input"]
            source_item = next(item for item in inputs if item["alias"] == column["input"])
            source_field = source_item["schema"][column["name"]]
        target_field = {
            "type": expression["type"],
            "precision": expression.get("precision"),
            "scale": expression.get("scale"),
        }
        if (
            not _cast_is_safe(source_field, target_field)
            and not expression.get("allow_lossy", False)
            and not allow_lossy_casts
        ):
            raise IntegrationError("Expression cast may be lossy")
        cast_type = _sql_type(
            {
                "type": expression["type"],
                "precision": expression.get("precision"),
                "scale": expression.get("scale"),
            }
        )
        return f"CAST({_expression(expression['input'], inputs, allow_lossy_casts)} AS {cast_type})"
    raise IntegrationError("Unsupported expression")


def _sql_type(field: Mapping[str, Any]) -> str:
    types = {
        "string": "VARCHAR",
        "boolean": "BOOLEAN",
        "int64": "BIGINT",
        "float64": "DOUBLE",
        "date": "DATE",
        "timestamp": "TIMESTAMPTZ",
    }
    if field["type"] == "decimal":
        return f"DECIMAL({field['precision']},{field['scale']})"
    return types[field["type"]]


def _arrow_type_matches(actual: pa.DataType, field: Mapping[str, Any]) -> bool:
    expected = field["type"]
    if expected == "string":
        return pa.types.is_string(actual) or pa.types.is_large_string(actual)
    if expected == "boolean":
        return pa.types.is_boolean(actual)
    if expected == "int64":
        return pa.types.is_int64(actual)
    if expected == "float64":
        return pa.types.is_float64(actual)
    if expected == "decimal":
        return (
            pa.types.is_decimal(actual)
            and actual.precision == field["precision"]
            and actual.scale == field["scale"]
        )
    if expected == "date":
        return pa.types.is_date(actual)
    if expected == "timestamp":
        return pa.types.is_timestamp(actual) and actual.tz is not None
    return False


def _enforce_output_schema(
    actual: pa.Schema, expected: list[Mapping[str, Any]], output_path: Path
) -> None:
    if actual.names != [field["name"] for field in expected]:
        raise IntegrationError("Engine output fields differ from declared output schema")
    for actual_field, expected_field in zip(actual, expected, strict=True):
        if not _arrow_type_matches(actual_field.type, expected_field):
            raise IntegrationError("Engine output type differs from declared output schema")
    required_fields = [field["name"] for field in expected if field.get("nullable") is False]
    if required_fields:
        for batch in pq.ParquetFile(output_path).iter_batches(columns=required_fields):
            if any(batch.column(index).null_count for index in range(batch.num_columns)):
                raise IntegrationError("Gold output contains nulls in required fields")


def _ident(value: str) -> str:
    if not _SQL_NAME.fullmatch(value):
        raise IntegrationError("Unsafe SQL identifier")
    return '"' + value + '"'


def _query(value: str) -> str:
    if not _SQL_QUERY.fullmatch(value):
        raise IntegrationError("Generated SQL contains an unsupported token")
    return value


def _execute(connection: Any, query: str, parameters: list[Any] | None = None) -> Any:
    safe_query = _query(query)
    if parameters is None:
        return connection.execute(safe_query)
    return connection.execute(safe_query, parameters)


def _compose_sql(*fragments: str) -> str:
    return _query("".join(fragments))


def _literal(value: str) -> str:
    if "\x00" in value:
        raise IntegrationError("Invalid path")
    return value.replace("'", "''")


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _peak_memory_bytes() -> int | None:
    try:
        if os.name != "nt":
            import resource

            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            return int(peak * 1024)
        import ctypes
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        if ctypes.windll.psapi.GetProcessMemoryInfo(
            ctypes.windll.kernel32.GetCurrentProcess(),
            ctypes.byref(counters),
            counters.cb,
        ):
            return int(counters.PeakWorkingSetSize)
        return None
    except (AttributeError, OSError):
        return None


if __name__ == "__main__" and "--worker" in sys.argv:
    raise SystemExit(_worker())
