"""Command-line interface for Dataris."""

import argparse
from importlib.metadata import PackageNotFoundError, version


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
    return parser


def main() -> int:
    create_parser().parse_args()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
