from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from scripts import verify

if TYPE_CHECKING:
    from pathlib import Path


def test_cleanup_preserves_matching_name_without_ownership(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def run(command: list[str], **_: object) -> SimpleNamespace:
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="another-execution\n")

    monkeypatch.setattr(verify.subprocess, "run", run)
    assert not verify.remove_owned_container("docker", "dataris-verify-old", "current")
    assert calls == [
        [
            "docker",
            "inspect",
            "--format",
            '{{ index .Config.Labels "org.dataris.verify.execution" }}',
            "dataris-verify-old",
        ]
    ]


def test_cleanup_removes_confirmed_owned_container_by_identifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def run(command: list[str], **_: object) -> SimpleNamespace:
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="current\n")

    monkeypatch.setattr(verify.subprocess, "run", run)
    assert verify.remove_owned_container("docker", "container-id", "current")
    assert calls[-1] == ["docker", "rm", "--force", "container-id"]


def test_cleanup_failure_is_reported_without_broadening_target(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[list[str]] = []

    def run(command: list[str], **_: object) -> SimpleNamespace:
        calls.append(command)
        if command[1] == "inspect":
            return SimpleNamespace(returncode=0, stdout="current\n")
        return SimpleNamespace(returncode=1, stdout="", stderr="daemon detail")

    monkeypatch.setattr(verify.subprocess, "run", run)
    assert not verify.remove_owned_container("docker", "container-id", "current")
    assert "Could not clean up an owned PostgreSQL container." in capsys.readouterr().err
    assert calls[-1] == ["docker", "rm", "--force", "container-id"]
    assert all("prune" not in command for command in calls)


def test_database_setup_failure_cleans_up_its_owned_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(verify.shutil, "which", lambda _: "docker")

    def run(command: list[str], **_: object) -> SimpleNamespace:
        calls.append(command)
        if command[1] == "run":
            return SimpleNamespace(returncode=0, stdout="created-container\n")
        if command[1] == "port":
            raise subprocess.CalledProcessError(1, command)
        if command[1] == "inspect":
            return SimpleNamespace(returncode=0, stdout="current-run\n")
        return SimpleNamespace(returncode=0, stdout="created-container\n")

    monkeypatch.setattr(verify.subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        verify.docker_database("current-run")
    assert calls[-1] == ["docker", "rm", "--force", "created-container"]
    assert not any(command[1:] == ["volume", "prune"] for command in calls)


@pytest.mark.parametrize("label_output", ["", "old-run\n"])
def test_matching_container_name_never_authorizes_removal(
    monkeypatch: pytest.MonkeyPatch, label_output: str
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(
        verify.subprocess,
        "run",
        lambda command, **_: (
            calls.append(command) or SimpleNamespace(returncode=0, stdout=label_output)
        ),
    )
    assert not verify.remove_owned_container("docker", "dataris-verify-current", "current")
    assert len(calls) == 1


@pytest.mark.skipif(verify.os.name != "nt", reason="Windows process handles are platform-specific")
def test_process_liveness_uses_windows_kernel_state() -> None:
    import os

    assert verify.process_is_running(os.getpid())
    assert not verify.process_is_running(0xFFFFFFFE)


def test_doctor_s3_reports_owned_fixture_without_printing_secret_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(verify.ROOT / ".venv-app"))
    monkeypatch.setenv("DATARIS_TEST_S3_SECRET", "synthetic-secret-must-not-print")
    monkeypatch.delenv("DATARIS_TEST_S3_ENDPOINT", raising=False)
    monkeypatch.delenv("DATARIS_TEST_S3_ACCESS", raising=False)
    monkeypatch.setattr(verify.shutil, "which", lambda name: "uv" if name == "uv" else None)
    monkeypatch.setattr(
        verify.subprocess,
        "run",
        lambda command, **_: SimpleNamespace(
            returncode=0,
            stdout="cpython 3 12" if "-c" in command else "v24.0.0",
        ),
    )

    assert verify.doctor("s3") == 2
    output = capsys.readouterr().out
    assert "MISSING owned S3 test fixture" in output
    assert "synthetic-secret-must-not-print" not in output


def test_doctor_does_not_require_docker_for_offline_profile(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(verify.ROOT / ".venv-app"))
    monkeypatch.setattr(verify.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        verify.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout="cpython 3 12"),
    )

    assert verify.doctor("offline") == 2
    output = capsys.readouterr().out
    assert "MISSING uv" in output
    assert "Docker CLI" not in output


def test_full_doctor_omits_unselected_airflow_s3_and_browser_services(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(verify.ROOT / ".venv-app"))
    monkeypatch.setattr(verify.shutil, "which", lambda _: None)
    monkeypatch.setattr(
        verify.subprocess,
        "run",
        lambda command, **_: SimpleNamespace(
            returncode=0,
            stdout="cpython 3 12" if "-c" in command else "",
        ),
    )

    verify.doctor("full")
    output = capsys.readouterr().out
    assert "S3 endpoint" not in output
    assert "isolated Airflow profile" not in output
    assert "Chrome" not in output


def test_airflow_environment_uses_synthetic_identity_and_current_dag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    docker_calls: list[list[str]] = []
    monkeypatch.setattr(verify.shutil, "which", lambda _: "docker")
    monkeypatch.setattr(
        verify,
        "docker_command",
        lambda _docker, arguments, **_: (
            docker_calls.append(arguments) or SimpleNamespace(returncode=0, stdout="", stderr="")
        ),
    )

    env_file, config, _ = verify.airflow_environment(tmp_path, "a" * 32)
    variables = dict(
        line.split("=", 1) for line in env_file.read_text(encoding="utf-8").splitlines()
    )
    realm = json.loads((tmp_path / "realm" / "realm-dataris.json").read_text())
    client = realm["clients"][0]
    assert variables["VERIFY_EXECUTION_ID"] == "a" * 32
    assert len(variables["VERIFY_DB_PASSWORD"]) >= 32
    assert "pilot" not in variables["VERIFY_NETWORK"]
    assert client["directAccessGrantsEnabled"] is False
    assert client["redirectUris"] == [f"{variables['VERIFY_API_ORIGIN']}/api/v1/auth/callback"]
    assert realm["users"][0]["username"] == "verify-user"
    assert realm["users"][0]["credentials"][0]["value"]
    assert (tmp_path / "dags" / "registered_dataset.py").read_bytes() == (
        verify.ROOT / "airflow" / "dags" / "registered_dataset.py"
    ).read_bytes()
    assert json.loads((config / "workflow.json").read_text())["workflows"] == []
    assert len(docker_calls) == 2


def test_verification_directory_cleanup_is_contained(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    scratch_root = tmp_path / "verify"
    monkeypatch.setattr(verify, "VERIFY_TEMP_ROOT", scratch_root)
    owned = verify.verification_temporary_directory()
    (owned / "marker").write_text("owned", encoding="utf-8")

    assert verify.remove_verification_directory(owned)
    assert not owned.exists()
    outside = tmp_path / "unowned"
    outside.mkdir()
    assert not verify.remove_verification_directory(outside)
    assert outside.is_dir()


def test_airflow_scratch_cleanup_uses_only_owned_logs_mount(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(verify.os, "name", "nt")
    monkeypatch.setattr(
        verify,
        "docker_command",
        lambda _docker, arguments, **_: (
            calls.append(arguments) or SimpleNamespace(returncode=0, stdout="", stderr="")
        ),
    )

    scratch = tmp_path / "owned-run"
    scratch.mkdir()
    assert verify.clear_airflow_bind_mounts("docker", scratch)
    assert calls[0][-2:] == ["-ec", "rm -rf /verify/logs"]
    scratch_mount = str(scratch.resolve()).replace("\\", "/") + ":/verify"
    assert scratch_mount in calls[0]
