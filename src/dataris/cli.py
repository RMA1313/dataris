"""Command-line interface for Dataris."""

import argparse
import json
import logging
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from uuid import UUID

from dataris.configuration import ConfigurationError, load_yaml
from dataris.database import (
    DatabaseSettings,
    check_connection,
    create_postgres_engine,
    dispose_engine,
    transaction,
)
from dataris.execution import ExecutionContext, operation_boundary
from dataris.logging import configure_logging
from dataris.reconciliation import (
    apply_configuration,
    preview_configuration,
    validate_configuration,
)
from dataris.registry import EntityKind, Registry, RegistryError
from dataris.validation import ContractError, SchemaRegistry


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
