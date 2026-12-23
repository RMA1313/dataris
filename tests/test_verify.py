from __future__ import annotations

import json
import subprocess
from pathlib import Path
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


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["probe"], frozenset({"probe"})),
        (["orphan-recovery"], frozenset({"orphan-recovery"})),
        (["managed-url-acquisition"], frozenset({"managed-url-acquisition"})),
        (["managed-api-acquisition"], frozenset({"managed-api-acquisition"})),
        (["crawl-acquisition-handoff"], frozenset({"crawl-acquisition-handoff"})),
        (["acquisition-recovery"], frozenset({"acquisition-recovery"})),
        (["acquisition-cancellation"], frozenset({"acquisition-cancellation"})),
        (["acquisition-retry"], frozenset({"acquisition-retry"})),
        (["acquisition-duplicate"], frozenset({"acquisition-duplicate"})),
        (["acquisition-stale-owner"], frozenset({"acquisition-stale-owner"})),
        (["acquisition-quota"], frozenset({"acquisition-quota"})),
        (None, verify.AIRFLOW_SCENARIOS),
    ],
)
def test_airflow_scenario_selection_is_explicit(
    values: list[str] | None, expected: frozenset[str]
) -> None:
    assert verify.parse_airflow_scenarios(values) == expected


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


def test_scenario_accounting_dispatch_and_missing_detection() -> None:
    calls: list[str] = []
    accounting = verify.ScenarioAccounting(frozenset({"first", "second"}))
    accounting.run("first", lambda: calls.append("first"))
    accounting.run("unrequested", lambda: calls.append("unrequested"))
    assert calls == ["first"]
    assert accounting.executed == {"first"}
    assert accounting.passed == {"first"}
    assert accounting.missing == {"second"}
    with pytest.raises(RuntimeError, match="Scenario accounting failed"):
        accounting.verify()


def test_scenario_accounting_rejects_failure() -> None:
    accounting = verify.ScenarioAccounting(frozenset({"lifecycle"}))
    accounting.run("lifecycle", lambda: (_ for _ in ()).throw(RuntimeError("controlled")))
    assert accounting.failed == {"lifecycle": "controlled"}
    with pytest.raises(RuntimeError, match="controlled"):
        accounting.verify()


def test_scenario_accounting_accepts_success() -> None:
    accounting = verify.ScenarioAccounting(frozenset({"lifecycle"}))
    accounting.run("lifecycle", lambda: None)
    accounting.verify()


def test_transfer_fixture_control_requires_execution_secret(tmp_path: Path) -> None:
    env_file = tmp_path / "compose.env"
    env_file.write_text("OTHER=value\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="credential is missing"):
        verify.control_transfer_fixture("docker", "project", env_file=env_file)


def test_transfer_fixture_control_reads_injected_secret_inside_container(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / "compose.env"
    env_file.write_text("VERIFY_FIXTURE_CONTROL_TOKEN=private-token\n", encoding="utf-8")
    calls: list[list[str]] = []

    def run(_docker: str, arguments: list[str], **_: object) -> SimpleNamespace:
        calls.append(arguments)
        script = arguments[-1]
        assert "os.environ['VERIFY_FIXTURE_CONTROL_TOKEN']" in script
        assert "private-token" not in script
        return SimpleNamespace(returncode=0, stdout='{"reset": true}', stderr="")

    monkeypatch.setattr(verify, "docker_command", run)
    assert verify.control_transfer_fixture(
        "docker", "project", action="reset", env_file=env_file
    ) == {"reset": True}
    assert "VERIFY_FIXTURE_CONTROL_TOKEN=private-token" in calls[0]


def test_transfer_fixture_control_reports_timeout_and_service_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / "compose.env"
    env_file.write_text("VERIFY_FIXTURE_CONTROL_TOKEN=secret\n", encoding="utf-8")

    def timeout(*_args: object, **_kwargs: object) -> SimpleNamespace:
        raise subprocess.TimeoutExpired("docker", 15)

    monkeypatch.setattr(verify, "docker_command", timeout)
    with pytest.raises(subprocess.TimeoutExpired):
        verify.control_transfer_fixture("docker", "project", action="history", env_file=env_file)
    monkeypatch.setattr(
        verify,
        "docker_command",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stderr="fixture unavailable"),
    )
    with pytest.raises(RuntimeError, match="fixture unavailable"):
        verify.control_transfer_fixture("docker", "project", action="reset", env_file=env_file)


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


def test_airflow_scenario_selector_defaults_to_comprehensive_suite() -> None:
    assert verify.parse_airflow_scenarios(None) == verify.AIRFLOW_SCENARIOS
    assert verify.parse_airflow_scenarios([]) == verify.AIRFLOW_SCENARIOS


def test_airflow_scenario_selector_accepts_independent_selection() -> None:
    assert verify.parse_airflow_scenarios(["orphan-recovery"]) == {"orphan-recovery"}
    assert verify.parse_airflow_scenarios(["probe"]) == {"probe"}
    for scenario in (
        "managed-url-acquisition",
        "managed-api-acquisition",
        "crawl-acquisition-handoff",
    ):
        assert verify.parse_airflow_scenarios([scenario]) == {scenario}
    assert verify.parse_airflow_scenarios(["cooperative-cancellation"]) == {
        "cooperative-cancellation"
    }
    assert verify.parse_airflow_scenarios(["forced-cancellation"]) == {"forced-cancellation"}


def test_airflow_scenario_selector_rejects_unknown_scenario() -> None:
    with pytest.raises(ValueError, match="Unknown Airflow scenario"):
        verify.parse_airflow_scenarios(["orphan-recovery", "unknown"])


def test_airflow_probe_selection_does_not_initialize_bronze_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected = verify.parse_airflow_scenarios(["probe"])
    calls: list[str] = []

    def initialize(name: str) -> None:
        calls.append(name)

    for scenario in (
        "probe",
        "orphan-recovery",
        "cooperative-cancellation",
        "forced-cancellation",
    ):
        if verify.airflow_scenario_requested(selected, scenario):
            initialize(scenario)
    assert calls == ["probe"]


def test_airflow_default_selection_remains_comprehensive() -> None:
    assert verify.parse_airflow_scenarios(None) == verify.AIRFLOW_SCENARIOS


def test_airflow_image_source_identity_detects_stale_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    package = tmp_path / "dataris"
    package.mkdir()
    (package / "__init__.py").write_text("VERSION = 'image'\n", encoding="utf-8")
    monkeypatch.setattr(verify, "ROOT", tmp_path)
    source_package = tmp_path / "src" / "dataris"
    source_package.mkdir(parents=True)
    (source_package / "__init__.py").write_text("VERSION = 'source'\n", encoding="utf-8")
    monkeypatch.setattr(
        verify,
        "docker_command",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout=__import__("hashlib").sha256(b"__init__.py\0VERSION = 'image'\n\0").hexdigest(),
            stderr="",
        ),
    )
    assert not verify.airflow_image_matches_source("docker")


def test_airflow_image_source_identity_accepts_matching_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    package = tmp_path / "dataris"
    package.mkdir()
    source_package = tmp_path / "src" / "dataris"
    source_package.mkdir(parents=True)
    content = "VERSION = 'same'\n"
    (package / "__init__.py").write_text(content, encoding="utf-8")
    (source_package / "__init__.py").write_text(content, encoding="utf-8")
    monkeypatch.setattr(verify, "ROOT", tmp_path)
    image_digest = __import__("hashlib").sha256()
    image_digest.update(b"__init__.py\0")
    image_digest.update((package / "__init__.py").read_bytes())
    image_digest.update(b"\0")
    monkeypatch.setattr(
        verify,
        "docker_command",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout=image_digest.hexdigest(),
            stderr="",
        ),
    )
    assert verify.airflow_image_matches_source("docker")


def test_selected_scenario_failure_is_not_converted_to_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        verify,
        "application_api_request",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("selected failure")),
    )
    with pytest.raises(RuntimeError, match="selected failure"):
        verify.run_cooperative_cancellation(
            "docker",
            "owned-project",
            "owned-scheduler",
            Path("C:/verify"),
            {"asset_id": "asset"},
            "/operations",
        )


def test_cooperative_scenario_initializes_gate_before_waiting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    docker_calls: list[list[str]] = []
    app_calls: list[str] = []
    cancellation_calls = 0

    def application_request(
        _docker: str,
        _project: str,
        method: str,
        path: str,
        _fixture: dict[str, str],
        payload: dict[str, str] | None = None,
    ) -> dict[str, str | bool]:
        nonlocal cancellation_calls
        app_calls.append(method + " " + path)
        if method == "POST" and path.endswith("/bronze"):
            return {"operation_id": "operation", "airflow_run_id": "run"}
        if method == "POST" and path.endswith("/cancel"):
            cancellation_calls += 1
            if cancellation_calls == 1:
                return {"status": "running"}
            return {"cancellation_pending": True}
        return {"status": "cancelled"}

    monkeypatch.setattr(
        verify,
        "application_api_request",
        application_request,
    )

    def docker_request(_docker: str, arguments: list[str], **_kwargs: object) -> SimpleNamespace:
        docker_calls.append(arguments)
        output = ""
        if arguments[2:4] == ["test", "-s"]:
            output = "present"
        elif arguments[2:4] == ["cat", "/var/lib/dataris/bronze-gate"]:
            output = json.dumps({"execution_id": "execution", "pid": 101, "parent_pid": 100})
        elif arguments[2:4] == ["python", "-c"]:
            output = json.dumps(
                {
                    "operation": {
                        "status": "cancelled",
                        "attempt": 1,
                        "cancellation_requested_at": "now",
                        "output_asset_ids": [],
                    },
                    "executions": [{"id": "execution", "status": "cancelled"}],
                    "reservations": [{"id": "reservation", "state": "released"}],
                }
            )
        elif "psql" in arguments:
            output = "failed:failed:1"
        elif arguments[0] == "logs":
            output = "Traceback (most recent call last): BronzeCancellationRequestedError"
        return SimpleNamespace(returncode=0, stdout=output, stderr="")

    monkeypatch.setattr(verify, "docker_command", docker_request)
    result = verify.run_cooperative_cancellation(
        "docker",
        "owned-project",
        "owned-scheduler",
        tmp_path,
        {"asset_id": "asset"},
        "/operations",
    )
    assert result["operation_id"] == "operation"
    assert result["airflow_run_id"] == "run"
    assert result["worker_pid"] == "101"
    assert (tmp_path / "storage" / "bronze-gate-operation").read_text() == "operation"
    assert (tmp_path / "storage" / "bronze-gate-mode").exists() is False
    assert len(docker_calls) == 5
    assert len(app_calls) == 4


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
    assert calls[0][-2:] == ["-ec", "rm -rf /verify/logs /verify/storage"]
    scratch_mount = str(scratch.resolve()).replace("\\", "/") + ":/verify"
    assert scratch_mount in calls[0]
