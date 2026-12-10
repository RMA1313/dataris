"""Command-line interface for Dataris."""

import argparse
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from dataris.configuration import ConfigurationError, load_yaml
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
    commands = parser.add_subparsers(dest="command")
    validate = commands.add_parser("validate", help="validate a document against a contract")
    validate.add_argument("--schema", required=True, help="explicit JSON Schema identifier")
    validate.add_argument("--file", required=True, type=Path, help="JSON or YAML document")
    return parser


def main() -> int:
    arguments = create_parser().parse_args()
    if arguments.command == "validate":
        try:
            document = _load_document(arguments.file)
            SchemaRegistry().validate(arguments.schema, document)
        except (ConfigurationError, ContractError, OSError, json.JSONDecodeError) as error:
            print(f"Validation failed: {error}")
            return 1
        print(f"Valid: {arguments.schema}")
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
