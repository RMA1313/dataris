"""Command-line interface for Dataris."""

import argparse
import json
import logging
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from uuid import UUID

from dataris.acquisition import acquire_distribution
from dataris.api_acquisition import acquire_api
from dataris.asset_registry import AssetRegistry
from dataris.bronze_operations import execute_registered_asset, retrieve_processing_execution
from dataris.configuration import ConfigurationError, load_validated_yaml, load_yaml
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
from dataris.reconciliation import (
    apply_configuration,
    preview_configuration,
    validate_configuration,
)
from dataris.registry import EntityKind, Registry, RegistryError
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
    bronze = commands.add_parser("bronze", help="process registered finalized assets")
    bronze.add_argument("--database-config", required=True, type=Path)
    bronze_commands = bronze.add_subparsers(dest="bronze_command", required=True)
    bronze_run = bronze_commands.add_parser("run", help="execute Bronze processing")
    bronze_run.add_argument("asset_id", type=UUID)
    bronze_run.add_argument("--configuration", required=True, type=Path)
    bronze_run.add_argument("--evidence-storage-id", required=True, type=UUID)
    add_json_option(bronze_run)
    bronze_result = bronze_commands.add_parser("result", help="retrieve a processing execution")
    bronze_result.add_argument("execution_id", type=UUID)
    add_json_option(bronze_result)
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
    engine = None
    try:
        engine = _database_engine(arguments.database_config)
        registry = AssetRegistry()
        if arguments.bronze_command == "run":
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
            )
            status = payload["status"]
        else:
            payload = retrieve_processing_execution(
                registry, engine.connect, arguments.execution_id
            )
            status = payload["status"]
        print(json.dumps(payload, default=_json_default, sort_keys=True))
        return 1 if status == "failed" else 0
    except (ConfigurationError, OSError, RegistryError, RuntimeError, ValueError, ContractError):
        logging.getLogger("dataris.cli").error("Bronze operation failed; diagnostics sanitized")
        print(
            "Bronze operation failed; review identifiers, configuration, storage, and database.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            dispose_engine(engine)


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
