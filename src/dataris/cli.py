"""Command-line interface for Dataris."""

import argparse
import hashlib
import json
import logging
import os
import re
import sys
from collections.abc import Mapping
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from dataris.acceptance import evaluate_silver_acceptance, get_acceptance_decision
from dataris.acquisition import acquire_distribution
from dataris.api_acquisition import acquire_api
from dataris.asset_registry import AssetRegistry
from dataris.bronze_operations import (
    BronzeCancellationRequestedError,
    execute_registered_asset,
    retrieve_processing_execution,
)
from dataris.configuration import (
    ConfigurationError,
    load_validated_yaml,
    load_yaml,
    resolve_secret,
)
from dataris.database import (
    DatabaseSettings,
    check_connection,
    create_postgres_engine,
    dispose_engine,
    transaction,
)
from dataris.execution import ExecutionContext, operation_boundary
from dataris.local_storage import (
    inspect_location,
    inspect_registered_file,
    reconcile_locations,
    register_existing_file,
)
from dataris.logging import configure_logging
from dataris.packaging import build_package, validate_package
from dataris.products import get_product_version, register_product_version
from dataris.publication import PublicationError, publish_package
from dataris.reconciliation import (
    apply_configuration,
    preview_configuration,
    validate_configuration,
)
from dataris.registry import EntityKind, Registry, RegistryError
from dataris.transfer import RcloneTransfer, TransferError
from dataris.validation import ContractError, SchemaRegistry
from dataris.web_acquisition import (
    WebCrawlLimits,
    acquire_selected_candidate,
    close_web_crawl,
    discover_web_resources,
    discovered_downloads,
)


def _package_version() -> str:
    try:
        return version("dataris")
    except PackageNotFoundError:
        return "0+unknown"


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dataris", description="Reusable data engineering tools.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {_package_version()}")
    parser.add_argument(
        "--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"), default="WARNING"
    )
    parser.add_argument(
        "--log-json", action="store_true", help="write diagnostic logs as JSON to stderr"
    )
    commands = parser.add_subparsers(dest="command")
    validate = commands.add_parser(
        "validate", help="validate a schema document or registry configuration"
    )
    validate.add_argument("--schema", help="JSON Schema identifier")
    validate.add_argument("--file", required=True, type=Path)
    validate.add_argument(
        "--kind", choices=("project", "registry"), help="validate a registry configuration"
    )
    validate.add_argument("--json", action="store_true", help="write machine-readable output")
    database = commands.add_parser("db", help="PostgreSQL connectivity operations")
    db_commands = database.add_subparsers(dest="database_command", required=True)
    check = db_commands.add_parser("check", help="check PostgreSQL connectivity")
    check.add_argument("--config", required=True, type=Path)
    registry = commands.add_parser("registry", help="inspect and reconcile the registry")
    registry.add_argument("--database-config", required=True, type=Path)
    registry_commands = registry.add_subparsers(dest="registry_command", required=True)
    for action in ("plan", "apply"):
        item = registry_commands.add_parser(
            action, help=f"{'preview' if action == 'plan' else 'apply'} project configuration"
        )
        item.add_argument("--file", required=True, type=Path)
        item.add_argument("--json", action="store_true")
    listing = registry_commands.add_parser("list", help="list registry entities")
    listing.add_argument("kind", choices=EntityKind.__args__)
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--offset", type=int, default=0)
    listing.add_argument("--json", action="store_true")
    show = registry_commands.add_parser("show", help="show an entity by canonical UUID")
    show.add_argument("kind", choices=EntityKind.__args__)
    show.add_argument("id", type=UUID)
    show.add_argument("--json", action="store_true")
    resolve = registry_commands.add_parser("resolve", help="resolve identity from evidence")
    resolve.add_argument("kind", choices=EntityKind.__args__)
    resolve.add_argument("--id", type=UUID)
    resolve.add_argument("--external-id", action="append", default=[], metavar="SCHEME=VALUE")
    resolve.add_argument("--name")
    resolve.add_argument("--json", action="store_true")
    storage = commands.add_parser("storage", help="register and inspect local assets")
    storage.add_argument("--database-config", required=True, type=Path)
    storage_commands = storage.add_subparsers(dest="storage_command", required=True)
    root = storage_commands.add_parser("register-root", help="register a local storage root")
    root.add_argument("--file", required=True, type=Path)
    add_json_option(root)
    register = storage_commands.add_parser("register-file", help="register an existing file")
    register.add_argument("--asset-id", required=True, type=UUID)
    register.add_argument("--dataset-id", required=True, type=UUID)
    register.add_argument("--storage-id", required=True, type=UUID)
    register.add_argument("--file", required=True, type=Path)
    register.add_argument("--relative-path", required=True)
    register.add_argument("--provenance-ref", required=True)
    add_json_option(register)
    file_check = storage_commands.add_parser(
        "file-check", help="hash a file under a registered root"
    )
    file_check.add_argument("--storage-id", required=True, type=UUID)
    file_check.add_argument("--relative-path", required=True)
    add_json_option(file_check)
    asset = storage_commands.add_parser("show", help="inspect a registered asset")
    asset.add_argument("asset_id", type=UUID)
    add_json_option(asset)
    inspect = storage_commands.add_parser("verify", help="hash and verify a registered location")
    inspect.add_argument("location_id", type=UUID)
    add_json_option(inspect)
    find = storage_commands.add_parser("find", help="find assets by canonical ID or SHA-256")
    find.add_argument("--asset-id", type=UUID)
    find.add_argument("--sha256")
    find.add_argument("--dataset-id", type=UUID)
    add_json_option(find)
    roots = storage_commands.add_parser("roots", help="list registered storage roots")
    add_json_option(roots)
    locations = storage_commands.add_parser("check", help="check registered file locations")
    locations.add_argument("--apply", action="store_true", help="persist assessed metadata")
    add_json_option(locations)
    dataset_assets = storage_commands.add_parser(
        "dataset", help="list dataset assets and locations"
    )
    dataset_assets.add_argument("dataset_id", type=UUID)
    add_json_option(dataset_assets)
    acquire = storage_commands.add_parser("acquire", help="download a registered distribution")
    acquire.add_argument("distribution_id", type=UUID)
    acquire.add_argument("--storage-id", required=True, type=UUID)
    acquire.add_argument("--max-bytes", type=int, default=100_000_000)
    add_json_option(acquire)
    acquisition = storage_commands.add_parser(
        "acquisition", help="inspect a recorded acquisition attempt"
    )
    acquisition.add_argument("acquisition_id", type=UUID)
    add_json_option(acquisition)
    api = storage_commands.add_parser("acquire-api", help="acquire original API response pages")
    api.add_argument("source_id", type=UUID)
    api.add_argument("dataset_id", type=UUID)
    api.add_argument("--storage-id", required=True, type=UUID)
    api.add_argument("--query", required=True, type=Path)
    api.add_argument("--max-pages", type=int, default=100)
    add_json_option(api)
    preflight = storage_commands.add_parser("s3-preflight", help="check a registered S3 root")
    preflight.add_argument("--storage-id", required=True, type=UUID)
    preflight.add_argument("--max-read-bytes", type=int, default=1024 * 1024)
    preflight.add_argument(
        "--verify-write", action="store_true", help="explicitly authorize a unique temporary write"
    )
    add_json_option(preflight)
    bronze = commands.add_parser("bronze", help="process registered finalized assets")
    bronze.add_argument("--database-config", required=True, type=Path)
    bronze_commands = bronze.add_subparsers(dest="bronze_command", required=True)
    bronze_run = bronze_commands.add_parser("run", help="execute Bronze processing")
    bronze_run.add_argument("asset_id", type=UUID)
    bronze_run.add_argument("--configuration", required=True, type=Path)
    bronze_run.add_argument("--evidence-storage-id", required=True, type=UUID)
    bronze_run.add_argument(
        "--checkpoint-execution-id",
        type=UUID,
        help="validate and reuse this execution as an operation checkpoint",
    )
    bronze_run.add_argument("--operation-id", type=UUID)
    bronze_run.add_argument("--operation-attempt", type=int)
    add_json_option(bronze_run)
    bronze_result = bronze_commands.add_parser("result", help="retrieve a processing execution")
    bronze_result.add_argument("execution_id", type=UUID)
    add_json_option(bronze_result)
    silver = commands.add_parser(
        "silver", help="standardize registered CSVs and align through verified Silver artifacts"
    )
    silver.add_argument("--database-config", required=True, type=Path)
    silver_commands = silver.add_subparsers(dest="silver_command", required=True)
    silver_run = silver_commands.add_parser("run", help="write a derived Parquet asset")
    silver_run.add_argument("asset_id", type=UUID)
    silver_run.add_argument("--configuration", required=True, type=Path)
    silver_run.add_argument("--output-storage-id", required=True, type=UUID)
    silver_run.add_argument("--operation-id", type=UUID)
    silver_run.add_argument("--operation-attempt", type=int)
    add_json_option(silver_run)
    silver_result = silver_commands.add_parser("result", help="retrieve Silver processing")
    silver_result.add_argument("execution_id", type=UUID)
    add_json_option(silver_result)
    silver_quality = silver_commands.add_parser("quality", help="assess registered Silver Parquet")
    silver_quality.add_argument("asset_id", type=UUID)
    silver_quality.add_argument("--configuration", required=True, type=Path)
    silver_quality.add_argument("--evidence-storage-id", required=True, type=UUID)
    add_json_option(silver_quality)
    gold = commands.add_parser("gold", help="integrate accepted Silver assets")
    gold.add_argument("--database-config", required=True, type=Path)
    gold_commands = gold.add_subparsers(dest="gold_command", required=True)
    gold_run = gold_commands.add_parser("integrate", help="create a registered Gold asset")
    gold_run.add_argument("--configuration", required=True, type=Path)
    gold_run.add_argument("--output-storage-id", required=True, type=UUID)
    add_json_option(gold_run)
    gold_quality = gold_commands.add_parser("quality", help="assess registered Gold Parquet")
    gold_quality.add_argument("asset_id", type=UUID)
    gold_quality.add_argument("--configuration", required=True, type=Path)
    gold_quality.add_argument("--evidence-storage-id", required=True, type=UUID)
    gold_quality.add_argument("--integration-execution-id", required=True, type=UUID)
    gold_quality.add_argument("--integration-configuration", required=True, type=Path)
    add_json_option(gold_quality)
    product = commands.add_parser(
        "product", help="register and retrieve immutable Gold product versions"
    )
    product.add_argument("--database-config", required=True, type=Path)
    product_commands = product.add_subparsers(dest="product_command", required=True)
    product_register = product_commands.add_parser(
        "register", help="register an accepted product version"
    )
    product_register.add_argument("--configuration", required=True, type=Path)
    product_register.add_argument("--asset-id", required=True, type=UUID)
    product_register.add_argument("--acceptance-id", required=True, type=UUID)
    add_json_option(product_register)
    product_show = product_commands.add_parser("show", help="retrieve immutable product versions")
    product_show.add_argument("product_ref", type=UUID)
    product_show.add_argument("--version")
    add_json_option(product_show)
    acceptance = commands.add_parser("acceptance", help="evaluate and retrieve layer acceptance")
    acceptance.add_argument("--database-config", required=True, type=Path)
    acceptance_commands = acceptance.add_subparsers(dest="acceptance_command", required=True)
    evaluate = acceptance_commands.add_parser(
        "evaluate", help="persist a Silver acceptance decision"
    )
    evaluate.add_argument("asset_id", type=UUID)
    evaluate.add_argument("execution_id", type=UUID)
    evaluate.add_argument("--quality-evidence-id", required=True, type=UUID)
    evaluate.add_argument("--policy", required=True, type=Path)
    add_json_option(evaluate)
    acceptance_show = acceptance_commands.add_parser("show", help="retrieve persisted acceptance")
    acceptance_show.add_argument("acceptance_id", type=UUID)
    add_json_option(acceptance_show)
    package = commands.add_parser("package", help="construct and inspect immutable packages")
    package.add_argument("--database-config", required=True, type=Path)
    package_commands = package.add_subparsers(dest="package_command", required=True)
    package_build = package_commands.add_parser("build", help="build and register a package")
    package_build.add_argument("--project-id", required=True, type=UUID)
    package_build.add_argument("--subject", required=True, type=Path)
    package_build.add_argument("--asset-id", required=True, action="append", type=UUID)
    package_build.add_argument("--destination-root", required=True, type=Path)
    add_json_option(package_build)
    package_inspect = package_commands.add_parser("inspect", help="inspect a registered package")
    package_inspect.add_argument("package_id", type=UUID)
    add_json_option(package_inspect)
    package_validate = package_commands.add_parser("validate", help="validate package fixity")
    package_validate.add_argument("path", type=Path)
    add_json_option(package_validate)
    delivery = commands.add_parser("delivery", help="publish packages to configured destinations")
    delivery.add_argument("--database-config", required=True, type=Path)
    delivery_commands = delivery.add_subparsers(dest="delivery_command", required=True)
    destination = delivery_commands.add_parser(
        "destination", help="register a destination and policy"
    )
    destination.add_argument("--file", required=True, type=Path)
    add_json_option(destination)
    delivery_publish = delivery_commands.add_parser("publish", help="publish a registered package")
    delivery_publish.add_argument("package_id", type=UUID)
    delivery_publish.add_argument("destination_id", type=UUID)
    delivery_publish.add_argument("--subject", required=True, type=Path)
    add_json_option(delivery_publish)
    delivery_show = delivery_commands.add_parser("show", help="retrieve publication and attempts")
    delivery_show.add_argument("publication_id", type=UUID)
    add_json_option(delivery_show)
    web = commands.add_parser("web", help="discover public web resources")
    web_commands = web.add_subparsers(dest="web_command", required=True)
    discover = web_commands.add_parser("discover", help="crawl an explicit allowed web scope")
    discover.add_argument("--seed", action="append", required=True)
    discover.add_argument("--allowed-domain", action="append", required=True)
    discover.add_argument("--max-depth", type=int, default=2)
    discover.add_argument("--max-requests", type=int, default=20)
    discover.add_argument("--max-attempts", type=int, default=100)
    discover.add_argument("--concurrency", type=int, default=2)
    discover.add_argument("--delay", type=float, default=1.0)
    discover.add_argument("--timeout", type=float, default=20.0)
    discover.add_argument("--retries", type=int, default=2)
    discover.add_argument("--max-response-bytes", type=int, default=20_000_000)
    discover.add_argument("--obey-robots", action=argparse.BooleanOptionalAction, default=True)
    discover.add_argument("--database-config", type=Path)
    discover.add_argument("--source-id", type=UUID)
    discover.add_argument("--dataset-id", type=UUID)
    discover.add_argument("--distribution-id", type=UUID)
    discover.add_argument("--storage-id", type=UUID)
    discover.add_argument("--select-url", help="explicitly select one returned download candidate")
    return parser


def add_json_option(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument("--json", action="store_true", help="write machine-readable JSON")
    return parser


def _database_engine(path: Path):
    document = load_yaml(path)
    settings = DatabaseSettings.from_mapping(document.get("database"))
    return create_postgres_engine(settings)


def _json_default(value):
    if isinstance(value, UUID):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "__dict__"):
        return value.__dict__
    raise TypeError(f"Unsupported JSON value {type(value).__name__}")


def main() -> int:
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
        print(
            "Dataris requires CPython 3.12; run this command with the locked project runtime.",
            file=sys.stderr,
        )
        return 2
    arguments = create_parser().parse_args()
    if arguments.command == "web":
        return _web_command(arguments)
    configure_logging(level=arguments.log_level, json_output=arguments.log_json)
    if arguments.command == "validate":
        try:
            with operation_boundary(
                ExecutionContext(
                    operation="validate",
                    metadata={"schema": arguments.schema or "project"},
                ),
                logger=logging.getLogger("dataris.cli"),
            ):
                document = _load_document(arguments.file)
                if arguments.kind == "project":
                    SchemaRegistry().validate(
                        "https://dataris.invalid/schemas/project.schema.json", document
                    )
                elif arguments.kind == "registry":
                    validate_configuration(document)
                elif arguments.schema:
                    SchemaRegistry().validate(arguments.schema, document)
                else:
                    raise ConfigurationError("Supply --schema or --kind project")
        except (ConfigurationError, ContractError, OSError, json.JSONDecodeError, ValueError):
            print("Validation failed; review the document and selected contract.", file=sys.stderr)
            return 1
        if arguments.json:
            print(json.dumps({"valid": True, "kind": arguments.kind, "schema": arguments.schema}))
        else:
            print(f"Valid: {arguments.schema or 'project'}")
        return 0
    if arguments.command == "db":
        engine = None
        try:
            engine = _database_engine(arguments.config)
            check_connection(engine)
        except (ConfigurationError, OSError, RuntimeError):
            print("PostgreSQL connectivity check failed; review config and service availability.")
            return 1
        finally:
            if engine is not None:
                dispose_engine(engine)
        print(
            "PostgreSQL connectivity check succeeded. This does not indicate migration readiness."
        )
        return 0
    if arguments.command == "storage":
        return _storage_command(arguments)
    if arguments.command == "bronze":
        return _bronze_command(arguments)
    if arguments.command == "silver":
        return _silver_command(arguments)
    if arguments.command == "gold":
        return _gold_command(arguments)
    if arguments.command == "product":
        return _product_command(arguments)
    if arguments.command == "acceptance":
        return _acceptance_command(arguments)
    if arguments.command == "package":
        return _package_command(arguments)
    if arguments.command == "delivery":
        return _delivery_command(arguments)
    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        registry = Registry()
        with transaction(engine) as connection:
            action = arguments.registry_command
            if action in {"plan", "apply"}:
                document = _load_document(arguments.file)
                if document.get("kind") == "registry_configuration":
                    plan = preview_configuration(registry, connection, document)
                    results = (
                        plan.results
                        if action == "plan"
                        else apply_configuration(registry, connection, plan)
                    )
                    payload = list(results)
                    failed = any(
                        result["outcome"] in {"unresolved", "conflicting"} for result in results
                    )
                else:
                    plan = registry.preview_project_reconciliation(connection, document)
                    results = (
                        plan.results
                        if action == "plan"
                        else registry.apply_project_reconciliation(connection, plan)
                    )
                    payload = [result.__dict__ for result in results]
                    failed = any(
                        result.outcome in {"unresolved", "conflicting"} for result in results
                    )
            elif action == "list":
                payload = [
                    record.__dict__
                    for record in registry.list(
                        connection, arguments.kind, limit=arguments.limit, offset=arguments.offset
                    )
                ]
                failed = False
            elif action == "show":
                record = registry.get(connection, arguments.kind, arguments.id)
                payload = None if record is None else record.__dict__
                failed = record is None
            else:
                external_ids = []
                for item in arguments.external_id:
                    if "=" not in item:
                        raise ConfigurationError("External identifiers must use SCHEME=VALUE")
                    scheme, value = item.split("=", 1)
                    external_ids.append({"scheme": scheme, "value": value})
                result = registry.resolve_identity(
                    connection,
                    arguments.kind,
                    identity=arguments.id,
                    external_ids=external_ids,
                    name=arguments.name,
                )
                payload = result.__dict__
                failed = result.outcome in {"conflict", "none"}
        if getattr(arguments, "json", False) or action in {"plan", "apply"}:
            print(json.dumps(payload, default=_json_default, sort_keys=True))
        else:
            print(json.dumps(payload, default=_json_default, indent=2, sort_keys=True))
        return 1 if failed else 0
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError):
        logging.getLogger("dataris.cli").error("Registry operation failed; diagnostics sanitized")
        print(
            "Registry operation failed; review configuration and database availability.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _storage_command(arguments) -> int:
    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        registry = AssetRegistry()
        action = arguments.storage_command
        check_assessments = ()
        if action == "acquire":
            payload = acquire_distribution(
                registry,
                engine.connect,
                distribution_id=arguments.distribution_id,
                storage_id=arguments.storage_id,
                max_bytes=arguments.max_bytes,
            )
        elif action == "s3-preflight":
            from dataris.storage_backends import S3StorageBackend

            with engine.connect() as connection:
                root = registry.get_storage_root(connection, arguments.storage_id)
            if root is None or root.storage_type != "object_storage":
                raise ValueError("Storage ID is not a registered S3 object-storage root")
            payload = S3StorageBackend(root).preflight(
                max_read_bytes=arguments.max_read_bytes,
                verify_write=arguments.verify_write,
            )
        elif action == "acquire-api":
            query = _load_document(arguments.query)
            payload = acquire_api(
                registry,
                engine.connect,
                source_id=arguments.source_id,
                dataset_id=arguments.dataset_id,
                storage_id=arguments.storage_id,
                query=query,
                max_pages=arguments.max_pages,
            )
        elif action == "acquisition":
            with engine.connect() as connection:
                payload = registry.get_acquisition(connection, arguments.acquisition_id)
            if payload is None:
                raise RegistryError("Unknown acquisition identity")
        elif action == "register-root":
            document = _load_document(arguments.file)
            with transaction(engine) as connection:
                result = registry.register_storage_root(connection, document)
            payload = result
        elif action == "register-file":
            asset, location, inspection, candidates = register_existing_file(
                registry,
                engine.connect,
                asset_id=arguments.asset_id,
                dataset_id=arguments.dataset_id,
                storage_id=arguments.storage_id,
                source_path=arguments.file,
                relative_path=arguments.relative_path,
                provenance_ref=arguments.provenance_ref,
            )
            payload = {
                "asset": asset,
                "location": location,
                "observed_sha256": inspection.observed_sha256,
                "observed_byte_size": inspection.observed_byte_size,
                "reusable_candidates": [
                    candidate.id for candidate in candidates if candidate.id != asset.id
                ],
            }
        elif action == "show":
            with engine.connect() as connection:
                payload = registry.get_asset(connection, arguments.asset_id)
                if payload is None:
                    raise RegistryError("Unknown asset identity")
                payload = {
                    "asset": payload,
                    "locations": registry.list_locations(connection, payload.id),
                }
        elif action == "verify":
            payload = inspect_location(registry, engine.connect, arguments.location_id)
        elif action == "file-check":
            payload = inspect_registered_file(
                registry,
                engine.connect,
                storage_id=arguments.storage_id,
                relative_path=arguments.relative_path,
            )
        elif action == "find":
            if arguments.asset_id is None and arguments.sha256 is None:
                raise ValueError("Supply --asset-id or --sha256")
            with engine.connect() as connection:
                payload = registry.find_reusable_assets(
                    connection,
                    canonical_identity=arguments.asset_id,
                    observed_sha256=arguments.sha256,
                    dataset_id=arguments.dataset_id,
                )
        elif action == "roots":
            with engine.connect() as connection:
                payload = registry.list_storage_roots(connection)
        elif action == "check":
            assessments = reconcile_locations(registry, engine.connect, apply=arguments.apply)
            check_assessments = assessments
            payload = {"applied": arguments.apply, "locations": assessments}
        else:
            with engine.connect() as connection:
                payload = [
                    {"asset": asset, "location": location}
                    for asset, location in registry.list_locations_for_dataset(
                        connection, arguments.dataset_id
                    )
                ]
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        if action == "find" and not payload:
            return 1
        if action == "check" and any(
            item.status in {"missing", "inaccessible", "corrupted", "changed", "conflict"}
            for item in check_assessments
        ):
            return 1
        return 0
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError, ContractError):
        logging.getLogger("dataris.cli").error("Storage operation failed; diagnostics sanitized")
        print(
            "Storage operation failed; review identifiers, paths, and database availability.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _bronze_command(arguments) -> int:
    if arguments.command == "silver" and arguments.silver_command in {"run", "quality"}:
        try:
            if arguments.silver_command == "run":
                from dataris.silver import execute_silver
            else:
                from dataris.silver_quality import assess_registered_silver
        except ImportError as error:
            print(str(error), file=sys.stderr)
            return 2

    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        registry = AssetRegistry()
        if arguments.command == "silver" and arguments.silver_command == "result":
            payload = retrieve_processing_execution(
                AssetRegistry(), engine.connect, arguments.execution_id
            )
            status = payload["status"]
        elif arguments.command == "silver" and arguments.silver_command == "run":
            from dataris.silver import execute_silver

            config = load_validated_yaml(
                arguments.configuration,
                "https://dataris.invalid/schemas/silver-transformation.schema.json",
            )
            payload = execute_silver(
                AssetRegistry(),
                engine.connect,
                asset_id=arguments.asset_id,
                output_storage_id=arguments.output_storage_id,
                configuration=config,
                operation_id=arguments.operation_id,
                attempt=arguments.operation_attempt,
            )
            status = payload["status"]
        elif arguments.command == "silver" and arguments.silver_command == "quality":
            from dataris.silver_quality import assess_registered_silver

            config = load_validated_yaml(
                arguments.configuration,
                "https://dataris.invalid/schemas/silver-quality.schema.json",
            )
            payload = assess_registered_silver(
                AssetRegistry(),
                engine.connect,
                asset_id=arguments.asset_id,
                evidence_storage_id=arguments.evidence_storage_id,
                configuration=config,
            )
            status = payload["result"]
        elif arguments.bronze_command == "run":
            config = load_validated_yaml(
                arguments.configuration,
                "https://dataris.invalid/schemas/bronze-processing.schema.json",
            )
            payload = execute_registered_asset(
                registry,
                engine.connect,
                asset_id=arguments.asset_id,
                evidence_storage_id=arguments.evidence_storage_id,
                configuration=config,
                checkpoint_execution_id=getattr(arguments, "checkpoint_execution_id", None),
                operation_id=getattr(arguments, "operation_id", None),
                operation_attempt=getattr(arguments, "operation_attempt", None),
            )
            status = payload["status"]
        else:
            payload = retrieve_processing_execution(
                registry, engine.connect, arguments.execution_id
            )
            status = payload["status"]
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        return 1 if status == "failed" else 0
    except (
        ConfigurationError,
        OSError,
        RegistryError,
        RuntimeError,
        ValueError,
        ContractError,
    ) as error:
        logger = logging.getLogger("dataris.cli")
        if isinstance(error, BronzeCancellationRequestedError):
            logger.exception("Bronze cancellation observed: %s", type(error).__name__)
        else:
            logger.error("Bronze operation failed; diagnostics sanitized")
        print(
            "Bronze operation failed; review identifiers, configuration, storage, and database.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _silver_command(arguments) -> int:
    try:
        from dataris.silver import execute_silver
        from dataris.silver_quality import assess_registered_silver
    except ImportError as error:
        print(str(error), file=sys.stderr)
        return 2

    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        registry = AssetRegistry()
        if arguments.silver_command == "result":
            payload = retrieve_processing_execution(
                registry, engine.connect, arguments.execution_id
            )
            status = payload["status"]
        elif arguments.silver_command == "quality":
            configuration = load_validated_yaml(
                arguments.configuration,
                "https://dataris.invalid/schemas/silver-quality.schema.json",
            )
            payload = assess_registered_silver(
                registry,
                engine.connect,
                asset_id=arguments.asset_id,
                evidence_storage_id=arguments.evidence_storage_id,
                configuration=configuration,
            )
            status = payload["result"]
        else:
            configuration = load_validated_yaml(
                arguments.configuration,
                "https://dataris.invalid/schemas/silver-transformation.schema.json",
            )
            payload = execute_silver(
                registry,
                engine.connect,
                asset_id=arguments.asset_id,
                output_storage_id=arguments.output_storage_id,
                configuration=configuration,
            )
            status = payload["status"]
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        if arguments.silver_command == "quality":
            return 0 if status == "pass" else 2
        return 1 if status == "failed" else 0
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError, ContractError):
        logging.getLogger("dataris.cli").error("Silver operation failed; diagnostics sanitized")
        print(
            "Silver operation failed; review configuration, storage, asset, and database.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _acceptance_command(arguments) -> int:
    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        registry = AssetRegistry()
        if arguments.acceptance_command == "evaluate":
            with arguments.policy.open(encoding="utf-8") as stream:
                policy = json.load(stream)
            payload = evaluate_silver_acceptance(
                registry,
                engine.connect,
                asset_id=arguments.asset_id,
                execution_id=arguments.execution_id,
                quality_evidence_id=arguments.quality_evidence_id,
                policy=policy,
            )
        else:
            with engine.connect() as connection:
                payload = get_acceptance_decision(connection, arguments.acceptance_id)
            if payload is None:
                raise RegistryError("Unknown acceptance identity")
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        return 0 if payload.get("decision") == "accepted" else 2
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError, ContractError):
        logging.getLogger("dataris.cli").error("Acceptance operation failed; diagnostics sanitized")
        print(
            "Acceptance operation failed; review policy, evidence, identifiers, and database.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _gold_command(arguments) -> int:
    try:
        from dataris.gold import execute_integration
        from dataris.gold_quality import assess_registered_gold
    except ImportError as error:
        print(str(error), file=sys.stderr)
        return 2

    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        if arguments.gold_command == "quality":
            configuration = load_validated_yaml(
                arguments.configuration,
                "https://dataris.invalid/schemas/silver-quality.schema.json",
            )
            integration_configuration = load_validated_yaml(
                arguments.integration_configuration,
                "https://dataris.invalid/schemas/gold-integration.schema.json",
            )
            configuration_sha256 = hashlib.sha256(
                json.dumps(
                    integration_configuration, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest()
            payload = assess_registered_gold(
                AssetRegistry(),
                engine.connect,
                asset_id=arguments.asset_id,
                evidence_storage_id=arguments.evidence_storage_id,
                configuration=configuration,
                integration_execution_id=arguments.integration_execution_id,
                integration_configuration_sha256=configuration_sha256,
            )
            print(json.dumps(payload, default=_json_default, sort_keys=True))
            return 0 if payload["result"] == "pass" else 2
        configuration = load_validated_yaml(
            arguments.configuration,
            "https://dataris.invalid/schemas/gold-integration.schema.json",
        )
        payload = execute_integration(
            AssetRegistry(),
            engine.connect,
            output_storage_id=arguments.output_storage_id,
            configuration=configuration,
        )
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        return 0
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError, ContractError):
        logging.getLogger("dataris.cli").error("Gold integration failed; diagnostics sanitized")
        print(
            "Gold integration failed; review configuration, acceptance, storage, and database.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _product_command(arguments) -> int:
    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        if arguments.product_command == "register":
            product = load_validated_yaml(
                arguments.configuration,
                "https://dataris.invalid/schemas/data-product.schema.json",
            )
            payload = register_product_version(
                AssetRegistry(),
                engine.connect,
                product=product,
                asset_id=arguments.asset_id,
                acceptance_id=arguments.acceptance_id,
            )
        else:
            with engine.connect() as connection:
                payload = get_product_version(connection, arguments.product_ref, arguments.version)
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        return 0
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError, ContractError):
        logging.getLogger("dataris.cli").error("Product operation failed; diagnostics sanitized")
        print(
            "Product operation failed; review descriptor, acceptance, and registry.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _package_command(arguments) -> int:
    engine = None
    try:
        if arguments.package_command == "validate":
            payload = validate_package(arguments.path)
        else:
            engine = _database_engine(arguments.database_config)
            if arguments.package_command == "build":
                subject = _load_document(arguments.subject)
                if not isinstance(subject, dict):
                    raise ValueError("Package subject must be an object")
                with engine.connect() as connection:
                    project = Registry().get_project(connection, arguments.project_id)
                    if (
                        project is None
                        or project.configuration is None
                        or not project.configuration.get("enabled")
                    ):
                        raise RegistryError("Project is unknown or disabled")
                    if subject.get("kind") == "dataset":
                        for asset_id in arguments.asset_id:
                            asset = AssetRegistry().get_asset(connection, asset_id)
                            if asset is None or str(asset.dataset_id) != str(subject.get("id")):
                                raise RegistryError(
                                    "Selected package assets do not belong to the package dataset"
                                )
                    if subject.get("kind") == "data_product":
                        product_ref = subject.get("id")
                        product_version = subject.get("version")
                        acceptance_ref = subject.get("acceptance_ref")
                        if not all(
                            isinstance(value, str) and value.strip()
                            for value in (product_ref, product_version, acceptance_ref)
                        ):
                            raise RegistryError("Gold package subject identity is incomplete")
                        versions = get_product_version(
                            connection, UUID(product_ref), product_version
                        )
                        product = next(
                            (
                                item
                                for item in versions
                                if item.get("acceptance_id") == acceptance_ref
                                and item.get("asset_id")
                                in {str(asset_id) for asset_id in arguments.asset_id}
                            ),
                            None,
                        )
                        acceptance = get_acceptance_decision(connection, UUID(acceptance_ref))
                        accepted_asset = (
                            AssetRegistry().get_asset(connection, UUID(product["asset_id"]))
                            if product is not None
                            else None
                        )
                        if (
                            product is None
                            or product.get("project_ref") != str(arguments.project_id)
                            or acceptance is None
                            or acceptance.get("decision") != "accepted"
                            or acceptance.get("layer") != "Gold"
                            or acceptance.get("subject", {}).get("id")
                            not in {str(asset_id) for asset_id in arguments.asset_id}
                            or accepted_asset is None
                            or acceptance.get("subject", {}).get("version")
                            != f"sha256:{accepted_asset.integrity.get('observed_sha256')}"
                        ):
                            raise RegistryError(
                                "Gold product packages require its accepted Gold asset"
                            )
                built = build_package(
                    AssetRegistry(),
                    engine.connect,
                    asset_ids=arguments.asset_id,
                    destination_root=arguments.destination_root,
                    package_metadata={
                        "dataris:project_ref": str(arguments.project_id),
                        "dataris:subject": subject,
                    },
                )
                validated = validate_package(built.path, expected_fingerprint=built.fingerprint)
                manifest_hash = hashlib.sha256(
                    (built.path / "manifest-sha256.txt").read_bytes()
                ).hexdigest()
                package_id = uuid5(NAMESPACE_URL, f"dataris:package:{built.fingerprint}")
                with transaction(engine) as connection:
                    record = Registry().register_package(
                        connection,
                        identity=package_id,
                        project_id=arguments.project_id,
                        subject=subject,
                        asset_ids=arguments.asset_id,
                        location=str(built.path),
                        fingerprint=built.fingerprint,
                        manifest_sha256=manifest_hash,
                        validation=validated,
                    )
                payload = {
                    "package_id": record["id"],
                    "fingerprint": built.fingerprint,
                    "location": str(built.path),
                    "assets": arguments.asset_id,
                    "validation": validated,
                    "reused": built.reused,
                }
            else:
                with engine.connect() as connection:
                    record = Registry().get_package(connection, arguments.package_id)
                if record is None:
                    raise RegistryError("Unknown package identity")
                payload = {
                    **record,
                    "observed_validation": validate_package(
                        Path(record["location"]), expected_fingerprint=record["fingerprint"]
                    ),
                }
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        return 0
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError):
        logging.getLogger("dataris.cli").error("Package operation failed; diagnostics sanitized")
        print(
            "Package operation failed; review configuration, identifiers, and package files.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _delivery_command(arguments) -> int:
    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        if arguments.delivery_command == "destination":
            document = _load_document(arguments.file)
            required = {"id", "project_id", "name", "type", "uri"}
            if not isinstance(document, dict) or not required.issubset(document):
                raise ValueError("Destination requires id, project_id, name, type, and uri")
            with transaction(engine) as connection:
                project = Registry().get_project(connection, UUID(document["project_id"]))
                if (
                    project is None
                    or project.configuration is None
                    or not project.configuration.get("enabled")
                ):
                    raise RegistryError("Destination project is unknown or disabled")
                payload = Registry().register_delivery_destination(connection, document)
        elif arguments.delivery_command == "show":
            with engine.connect() as connection:
                payload = Registry().get_delivery(connection, arguments.publication_id)
            if payload is None:
                raise RegistryError("Unknown publication identity")
        else:
            subject = _load_document(arguments.subject)
            with engine.connect() as connection:
                package = Registry().get_package(connection, arguments.package_id)
                destination = Registry().get_delivery_destination(
                    connection, arguments.destination_id
                )
                acceptance = None
                accepted_asset = None
                product_version = None
                acceptance_reference = (
                    subject.get("acceptance_ref") if isinstance(subject, dict) else None
                )
                if acceptance_reference:
                    acceptance = get_acceptance_decision(connection, UUID(acceptance_reference))
                    if acceptance is not None:
                        accepted_asset_id = acceptance.get("subject", {}).get("id")
                        if accepted_asset_id:
                            accepted_asset = AssetRegistry().get_asset(
                                connection, UUID(accepted_asset_id)
                            )
                if isinstance(subject, dict) and subject.get("kind") == "data_product":
                    product_ref = subject.get("id")
                    product_version_ref = subject.get("version")
                    if isinstance(product_ref, str) and isinstance(product_version_ref, str):
                        product_version = next(
                            iter(
                                get_product_version(
                                    connection, UUID(product_ref), product_version_ref
                                )
                            ),
                            None,
                        )
            if package is None or destination is None:
                raise RegistryError("Unknown package or destination")
            authorization = _delivery_authorization(
                subject=subject,
                package=package,
                destination=destination,
                destination_id=arguments.destination_id,
                acceptance=acceptance,
                accepted_asset=accepted_asset,
                product_version=product_version,
            )
            if authorization is None:
                with transaction(engine) as connection:
                    publication_id, attempt_id = Registry().start_delivery(
                        connection,
                        package_id=arguments.package_id,
                        project_id=destination["project_id"],
                        destination_id=arguments.destination_id,
                        subject=subject,
                        destination=destination["uri"],
                        destination_configuration=destination["configuration"],
                    )
                    Registry().finish_delivery(
                        connection,
                        publication_id=publication_id,
                        attempt_id=attempt_id,
                        outcome="blocked",
                        evidence={"failure_category": "authorization"},
                        failure="policy_not_permitted_or_out_of_scope",
                    )
                raise PublicationError("Delivery authorization is not affirmative")
            with transaction(engine) as connection:
                publication_id, attempt_id = Registry().start_delivery(
                    connection,
                    package_id=arguments.package_id,
                    project_id=destination["project_id"],
                    destination_id=arguments.destination_id,
                    subject=subject,
                    destination=destination["uri"],
                    destination_configuration=destination["configuration"],
                )
            try:
                config_reference = destination["configuration"].get("rclone_config_env")
                config_file = Path(resolve_secret(config_reference)) if config_reference else None
                transfer = RcloneTransfer(executable=os.environ.get("DATARIS_RCLONE", "rclone"))
                transfer_version = transfer.version()
                result = publish_package(
                    Path(package["location"]),
                    destination["uri"],
                    project_ref=destination["project_id"],
                    destination_ref=arguments.destination_id,
                    subject=subject,
                    authorization=authorization,
                    rclone=transfer,
                    config_file=config_file,
                    publication_id=publication_id,
                    attempt_id=attempt_id,
                )
            except (ConfigurationError, PublicationError, TransferError, OSError) as error:
                with transaction(engine) as connection:
                    Registry().finish_delivery(
                        connection,
                        publication_id=publication_id,
                        attempt_id=attempt_id,
                        outcome="failed",
                        evidence={},
                        failure=type(error).__name__,
                    )
                raise
            evidence = result.evidence | {
                "package_fingerprint": result.package_fingerprint,
                "rclone_version": transfer_version,
                "outcome": result.outcome,
                "transfer_completed": result.transfer_completed,
                "integrity_verified": result.integrity_verified,
                "publication_completed": result.publication_completed,
                "consumer_acknowledgment": result.consumer_acknowledgment,
            }
            with transaction(engine) as connection:
                Registry().finish_delivery(
                    connection,
                    publication_id=publication_id,
                    attempt_id=attempt_id,
                    outcome=result.outcome,
                    evidence=evidence,
                )
            payload = {
                "publication_id": result.publication_id,
                "attempt_id": str(attempt_id),
                **evidence,
            }
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        return 0
    except (
        ConfigurationError,
        OSError,
        PublicationError,
        RegistryError,
        RuntimeError,
        TransferError,
        ValueError,
    ):
        logging.getLogger("dataris.cli").error("Delivery operation failed; diagnostics sanitized")
        print(
            "Delivery operation failed; review policy, identifiers, and destination availability.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


def _delivery_authorization(
    *,
    subject: Mapping[str, Any],
    package: Mapping[str, Any],
    destination: Mapping[str, Any],
    destination_id: UUID,
    acceptance: Mapping[str, Any] | None,
    accepted_asset: Any | None,
    product_version: Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    policy = dict(destination["redistribution_policy"])
    scope = policy.get("scope", {})
    acceptance_allowed = (
        isinstance(acceptance, dict)
        and acceptance.get("decision") == "accepted"
        and acceptance.get("layer") == subject.get("layer")
        and acceptance.get("scope") == "project_fitness"
        and acceptance.get("project_ref") == str(destination["project_id"])
        and acceptance.get("acceptance_id") == subject.get("acceptance_ref")
        and acceptance.get("subject", {}).get("id")
        in {str(identity) for identity in package.get("asset_ids", [])}
        and accepted_asset is not None
        and str(accepted_asset.id) == acceptance.get("subject", {}).get("id")
        and accepted_asset.state == "finalized"
        and accepted_asset.role == "derived"
        and acceptance.get("subject", {}).get("version")
        == f"sha256:{accepted_asset.integrity.get('observed_sha256')}"
        and (
            (
                subject.get("kind") == "dataset"
                and str(accepted_asset.dataset_id) == subject.get("id")
                and acceptance.get("subject", {}).get("version") == subject.get("version")
            )
            or (
                subject.get("kind") == "data_product"
                and product_version is not None
                and product_version.get("project_ref") == str(destination["project_id"])
                and product_version.get("version") == subject.get("version")
                and product_version.get("asset_id") == str(accepted_asset.id)
                and product_version.get("asset_sha256")
                == accepted_asset.integrity.get("observed_sha256")
                and product_version.get("acceptance_id") == subject.get("acceptance_ref")
            )
        )
        and acceptance.get("policy_ref") == policy.get("acceptance_policy_ref")
        and acceptance.get("policy_version") == policy.get("acceptance_policy_version")
        and isinstance(acceptance.get("fingerprint"), str)
        and re.fullmatch(r"[a-f0-9]{64}", acceptance["fingerprint"]) is not None
    )
    policy_allowed = (
        policy.get("redistribution_decision") == "permitted"
        and bool(policy.get("redistribution_evidence_ref"))
        and subject == dict(package["subject"])
        and str(package.get("project_id")) == str(destination["project_id"])
        and str(policy.get("project_ref")) == str(destination["project_id"])
        and str(policy.get("destination_ref")) == str(destination_id)
        and subject.get("kind") in {"dataset", "data_product"}
        and subject.get("id") in scope.get("datasets", []) + scope.get("data_products", [])
        and subject.get("layer") in scope.get("layers", [])
        and (not scope.get("versions") or subject.get("version") in scope["versions"])
        and (subject.get("layer") not in {"Silver", "Gold"} or acceptance_allowed)
    )
    authorization = {
        "redistribution_decision": policy.get("redistribution_decision"),
        "policy_ref": str(policy.get("policy_id", "")),
        "project_ref": str(destination["project_id"]),
        "destination_ref": str(destination_id),
        "authorization_ref": policy.get("authorization_ref"),
        "redistribution_evidence_ref": policy.get("redistribution_evidence_ref"),
        "acceptance_ref": subject.get("acceptance_ref"),
    }
    evidence_present = all(
        isinstance(authorization.get(key), str) and authorization[key].strip()
        for key in (
            "policy_ref",
            "authorization_ref",
            "redistribution_evidence_ref",
            "acceptance_ref",
        )
    )
    return authorization if policy_allowed and evidence_present else None


def _web_command(arguments) -> int:
    try:
        limits = WebCrawlLimits(
            allowed_domains=tuple(arguments.allowed_domain),
            max_depth=arguments.max_depth,
            max_requests=arguments.max_requests,
            max_attempts=arguments.max_attempts,
            concurrency=arguments.concurrency,
            download_delay=arguments.delay,
            timeout_seconds=arguments.timeout,
            retries=arguments.retries,
            obey_robots_txt=arguments.obey_robots,
            max_response_bytes=arguments.max_response_bytes,
        )
        payload = discover_web_resources(arguments.seed, limits=limits)
        try:
            acquisition = None
            if arguments.select_url is not None:
                if not all(
                    (
                        arguments.database_config,
                        arguments.source_id,
                        arguments.dataset_id,
                        arguments.storage_id,
                    )
                ):
                    raise ValueError(
                        "Candidate handoff requires database, source, dataset, and storage IDs"
                    )
                selected = next(
                    (
                        item
                        for item in discovered_downloads(payload)
                        if item["url"] == arguments.select_url
                    ),
                    None,
                )
                if selected is None:
                    raise ValueError("Selected URL is not a discovered download candidate")
                engine = _database_engine(arguments.database_config)
                try:
                    acquisition = acquire_selected_candidate(
                        AssetRegistry(),
                        engine.connect,
                        candidate=selected,
                        source_id=arguments.source_id,
                        dataset_id=arguments.dataset_id,
                        storage_id=arguments.storage_id,
                        distribution_id=arguments.distribution_id,
                    )
                finally:
                    dispose_engine(engine)
            output = {
                "outcome": payload["outcome"],
                "request_count": payload["request_count"],
                "resources": [
                    {key: value for key, value in item.items() if key != "response_body"}
                    for item in payload["resources"]
                ],
                "acquisition": acquisition,
            }
            print(json.dumps(output, default=_json_default, indent=2))
        finally:
            close_web_crawl(payload)
        return 0 if payload["outcome"] == "succeeded" else 1
    except (RuntimeError, TimeoutError, ValueError):
        logging.getLogger("dataris.cli").error("Web discovery failed; diagnostics sanitized")
        print("Web discovery failed; review crawl scope and source availability.", file=sys.stderr)
        return 1


def _load_document(path: Path):
    suffix = path.suffix.lower()
    if suffix in {".yaml", ".yml"}:
        return load_yaml(path, mapping_root=False)
    if suffix == ".json":
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeError, OSError) as error:
            raise ConfigurationError(f"Cannot read JSON document: {path}") from error
        except json.JSONDecodeError as error:
            raise ConfigurationError(f"Malformed JSON document: {path}") from error
    raise ConfigurationError("Document file must use .json, .yaml, or .yml")


if __name__ == "__main__":
    raise SystemExit(main())
