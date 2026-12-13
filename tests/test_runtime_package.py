"""Tests for package import and command behavior."""

import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from dataris import cli


def test_package_import_has_no_command_output(capsys: pytest.CaptureFixture[str]) -> None:
    import dataris  # noqa: F401

    assert capsys.readouterr() == ("", "")


def test_help_exits_successfully() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "dataris.cli", "--help"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0
    assert "usage: dataris" in result.stdout


def test_registry_commands_are_available_in_subprocess() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "dataris.cli", "registry", "--help"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0
    assert all(command in result.stdout for command in ("plan", "apply", "list", "show", "resolve"))


def test_bronze_commands_are_available_in_subprocess() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "dataris.cli", "bronze", "--help"],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0
    assert "run" in result.stdout and "result" in result.stdout


def test_validate_json_reports_success(tmp_path) -> None:
    document = {
        "contract_version": "1.0",
        "id": "550e8400-e29b-41d4-a716-4466554400a2",
        "kind": "project",
        "name": "Supply",
        "processing_target": "Bronze",
        "enabled": True,
    }
    path = tmp_path / "project.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "dataris.cli",
            "validate",
            "--kind",
            "project",
            "--file",
            str(path),
            "--json",
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"valid": True, "kind": "project", "schema": None}
    assert result.stderr == ""


def test_version_reports_distribution_metadata(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "version", lambda _: "2.3.4")
    with pytest.raises(SystemExit) as result:
        cli.create_parser().parse_args(["--version"])
    assert result.value.code == 0
    assert capsys.readouterr().out == "dataris 2.3.4\n"


def test_unknown_argument_exits_with_usage_error() -> None:
    with pytest.raises(SystemExit) as result:
        cli.create_parser().parse_args(["--unknown"])
    assert result.value.code == 2


def test_cli_refuses_unsupported_python_runtime(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli.sys, "version_info", (3, 13, 0, "final", 0))

    assert cli.main() == 2
    assert "requires CPython 3.12" in capsys.readouterr().err


def test_cli_refuses_unsupported_python_implementation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli.sys, "implementation", SimpleNamespace(name="pypy"))

    assert cli.main() == 2
    assert "requires CPython 3.12" in capsys.readouterr().err


def test_version_without_installed_metadata_uses_development_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_package_not_found(_: str) -> str:
        raise cli.PackageNotFoundError

    monkeypatch.setattr(cli, "version", raise_package_not_found)
    assert cli._package_version() == "0+unknown"
