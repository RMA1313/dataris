"""Tests for package import and command behavior."""

import subprocess
import sys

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


def test_version_without_installed_metadata_uses_development_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_package_not_found(_: str) -> str:
        raise cli.PackageNotFoundError

    monkeypatch.setattr(cli, "version", raise_package_not_found)
    assert cli._package_version() == "0+unknown"
