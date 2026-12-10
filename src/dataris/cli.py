"""Command-line interface for Dataris."""

import argparse
import json
import logging
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from dataris.configuration import ConfigurationError, load_yaml
from dataris.database import (
    DatabaseSettings,
    check_connection,
    create_postgres_engine,
    dispose_engine,
)
from dataris.execution import ExecutionContext, operation_boundary
from dataris.logging import configure_logging
from dataris.validation import ContractError, SchemaRegistry


def _package_version() -> str:
    try:
        return version("dataris")
    except PackageNotFoundError:
        return "0+unknown"


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dataris",
        description="Reusable data engineering tools for acquiring and preparing data.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {_package_version()}")
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        default="WARNING",
    )
    parser.add_argument(
        "--log-json", action="store_true", help="write diagnostic logs as JSON to stderr"
    )
    commands = parser.add_subparsers(dest="command")
    validate = commands.add_parser("validate", help="validate a document against a contract")
    validate.add_argument("--schema", required=True, help="explicit JSON Schema identifier")
    validate.add_argument("--file", required=True, type=Path, help="JSON or YAML document")
    database = commands.add_parser("db", help="PostgreSQL connectivity operations")
    database_commands = database.add_subparsers(dest="database_command", required=True)
    check = database_commands.add_parser("check", help="check PostgreSQL connectivity")
    check.add_argument("--config", required=True, type=Path, help="YAML database configuration")
    return parser


def main() -> int:
    try:
        arguments = create_parser().parse_args()
    except SystemExit:
        raise
    configure_logging(level=arguments.log_level, json_output=arguments.log_json)
    if arguments.command == "validate":
        try:
            with operation_boundary(
                ExecutionContext(operation="validate", metadata={"schema": arguments.schema}),
                logger=logging.getLogger("dataris.cli"),
            ):
                document = _load_document(arguments.file)
                SchemaRegistry().validate(arguments.schema, document)
        except (ConfigurationError, ContractError, OSError, json.JSONDecodeError):
            # The operation boundary already emitted one sanitized failure event.
            return 1
        print(f"Valid: {arguments.schema}")
    elif arguments.command == "db" and arguments.database_command == "check":
        engine = None
        try:
            document = load_yaml(arguments.config)
            values = document.get("database")
            settings = DatabaseSettings.from_mapping(values)
            engine = create_postgres_engine(settings)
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
