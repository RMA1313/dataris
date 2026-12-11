from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from scripts import verify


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
