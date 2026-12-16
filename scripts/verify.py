"""Run reproducible offline and PostgreSQL verification with owned resources."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parents[1]
# Keep every nested `uv run` in the maintained, locked application environment.
os.environ["UV_PROJECT_ENVIRONMENT"] = str(ROOT / ".venv-app")
VERIFY_TEMP_ROOT = ROOT / ".cache" / "verify"
OWNER_LABEL = "org.dataris.verify.execution"
PROCESS_LABEL = "org.dataris.verify.process"
RCLONE_VERSION = "1.76.1"
DOCKER_TIMEOUT_SECONDS = 30
READINESS_TIMEOUT_SECONDS = 90


def verification_temporary_directory() -> tempfile.TemporaryDirectory[str]:
    """Keep disposable verification files inside the ignored generated-artifact area."""
    VERIFY_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    return tempfile.TemporaryDirectory(prefix="run-", dir=VERIFY_TEMP_ROOT)


def docker_command(
    docker: str, arguments: list[str], *, check: bool = False, capture_output: bool = True
) -> subprocess.CompletedProcess[str]:
    """Run a Docker operation with a bounded deadline and a useful phase label."""
    try:
        return subprocess.run(
            [docker, *arguments],
            cwd=ROOT,
            capture_output=capture_output,
            text=True,
            check=check,
            timeout=DOCKER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        phase = arguments[0] if arguments else "command"
        raise RuntimeError(f"Docker {phase} exceeded {DOCKER_TIMEOUT_SECONDS} seconds") from error


def remove_owned_container(docker: str, container_id: str, execution_id: str) -> bool:
    try:
        inspected = docker_command(
            docker,
            [
                "inspect",
                "--format",
                f'{{{{ index .Config.Labels "{OWNER_LABEL}" }}}}',
                container_id,
            ],
        )
    except RuntimeError as error:
        print(f"Could not verify ownership during cleanup: {error}", file=sys.stderr)
        return False
    if inspected.returncode or inspected.stdout.strip() != execution_id:
        return False
    try:
        removed = docker_command(docker, ["rm", "--force", container_id])
    except RuntimeError as error:
        print(f"Could not clean up owned PostgreSQL container: {error}", file=sys.stderr)
        return False
    if removed.returncode:
        print("Could not clean up an owned PostgreSQL container.", file=sys.stderr)
        return False
    print(f"Removed owned PostgreSQL container {container_id}.")
    return True


def process_is_running(process_id: int) -> bool:
    try:
        os.kill(process_id, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def run(command: list[str], *, env: dict[str, str] | None = None) -> int:
    label = Path(command[0]).name
    print(f"Starting {label}: {' '.join(command[1:4])}", flush=True)
    try:
        return subprocess.run(command, cwd=ROOT, env=env, check=False, timeout=900).returncode
    except subprocess.TimeoutExpired:
        print("Verification command exceeded its 15 minute timeout.", file=sys.stderr)
        return 124


def stop_process_tree(process: subprocess.Popen[str], phase: str) -> bool:
    """Stop a timed-out verifier process and the subprocesses it owns."""
    if process.poll() is not None:
        return True
    try:
        if os.name == "nt":
            taskkill = shutil.which("taskkill")
            if taskkill is None:
                raise OSError("taskkill is unavailable")
            stopped = subprocess.run(
                [taskkill, "/PID", str(process.pid), "/T", "/F"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
            if stopped.returncode:
                print(
                    f"Could not terminate the {phase} process tree: {stopped.stderr.strip()}",
                    file=sys.stderr,
                )
        else:
            os.killpg(process.pid, signal.SIGTERM)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"Could not terminate the {phase} process tree: {error}", file=sys.stderr)
    try:
        process.wait(timeout=15)
        return True
    except subprocess.TimeoutExpired:
        try:
            process.kill()
            process.wait(timeout=5)
            print(
                f"The {phase} parent required a forced kill after tree termination.",
                file=sys.stderr,
            )
            return True
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f"The {phase} process did not terminate: {error}", file=sys.stderr)
            return False


def docker_database(execution_id: str) -> tuple[str, str, str]:
    docker = shutil.which("docker")
    if docker is None:
        raise RuntimeError("Docker is required when DATARIS_TEST_DSN is unset")
    name = f"dataris-verify-{uuid.uuid4().hex[:16]}"
    password = secrets.token_urlsafe(32)
    command = [
        docker,
        "run",
        "--detach",
        "--name",
        name,
        "--label",
        f"{OWNER_LABEL}={execution_id}",
        "--label",
        f"{PROCESS_LABEL}={os.getpid()}",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        f"POSTGRES_USER=dataris_verify_{uuid.uuid4().hex[:8]}",
        "--env",
        "POSTGRES_DB=dataris_verify",
        "--env",
        f"POSTGRES_PASSWORD={password}",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "postgres:17.12-bookworm",
    ]
    user = command[command.index("--env") + 1].split("=", 1)[1]
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=DOCKER_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Docker run exceeded 30 seconds while creating PostgreSQL") from error
    if result.returncode:
        candidates = docker_command(
            docker, ["ps", "-aq", "--filter", f"label={OWNER_LABEL}={execution_id}"]
        )
        if candidates.returncode == 0:
            for candidate in candidates.stdout.splitlines():
                remove_owned_container(docker, candidate, execution_id)
        raise RuntimeError("Could not start owned PostgreSQL 17 container")
    container_id = result.stdout.strip()
    try:
        published = docker_command(
            docker, ["port", container_id, "5432/tcp"], check=True
        ).stdout.strip()
        port = int(published.rsplit(":", 1)[1])
        dsn = f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/dataris_verify"
        deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
        engine = create_engine(dsn, connect_args={"connect_timeout": 2})
        print(
            f"Waiting up to {READINESS_TIMEOUT_SECONDS} seconds for owned PostgreSQL readiness.",
            flush=True,
        )
        while time.monotonic() < deadline:
            try:
                with engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                engine.dispose()
                return docker, container_id, dsn
            except SQLAlchemyError:
                pass
            time.sleep(1)
        engine.dispose()
        raise RuntimeError(
            f"Owned PostgreSQL readiness exceeded {READINESS_TIMEOUT_SECONDS} seconds"
        )
    except Exception:
        remove_owned_container(docker, container_id, execution_id)
        raise


def postgres_environment(dsn: str) -> dict[str, str]:
    environment = os.environ.copy()
    environment["DATARIS_TEST_DSN"] = dsn
    environment["DATARIS_RUN_POSTGRES_TESTS"] = "1"
    return environment


def configure_rclone() -> None:
    """Resolve and validate the approved native transfer executable once per run."""
    configured = os.environ.get("DATARIS_RCLONE")
    candidates = [configured] if configured else []
    if os.name == "nt":
        candidates.append(r"C:\tools\rclone-v1.76.1\rclone-v1.76.1-windows-amd64\rclone.exe")
    path_executable = shutil.which("rclone")
    if path_executable:
        candidates.append(path_executable)
    for candidate in candidates:
        if not candidate:
            continue
        executable = str(Path(candidate).expanduser().resolve())
        try:
            result = subprocess.run(
                [executable, "version"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        first_line = result.stdout.splitlines()[0] if result.stdout.splitlines() else ""
        if result.returncode == 0 and first_line == f"rclone v{RCLONE_VERSION}":
            os.environ["DATARIS_RCLONE"] = executable
            print(f"Verified native rclone {RCLONE_VERSION}: {executable}")
            return
    raise RuntimeError(
        f"Native rclone {RCLONE_VERSION} is required; set DATARIS_RCLONE to its verified executable"
    )


def require_postgres_17(dsn: str) -> None:
    engine = None
    try:
        engine = create_engine(dsn, connect_args={"connect_timeout": 5})
        with engine.connect() as connection:
            version_number = int(connection.execute(text("SHOW server_version_num")).scalar_one())
        if version_number // 10000 != 17:
            raise RuntimeError("DATARIS_TEST_DSN must point to PostgreSQL 17")
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError("DATARIS_TEST_DSN is not an accessible PostgreSQL 17 database") from None
    finally:
        if engine is not None:
            engine.dispose()


def pytest_run(
    marker: str,
    *,
    pytest_args: list[str] | None = None,
    env: dict[str, str] | None = None,
    coverage: str | None = None,
    require_no_skips: bool = False,
    allowed_skip_pattern: str | None = None,
) -> int:
    selected = (env or os.environ).copy()
    if coverage:
        selected["COVERAGE_FILE"] = coverage
        command = [
            "uv",
            "run",
            "--locked",
            "--group",
            "test",
            "coverage",
            "run",
            "-m",
            "pytest",
            "-vv",
            "-m",
            marker,
        ]
    else:
        command = ["uv", "run", "--locked", "--group", "test", "pytest", "-vv", "-m", marker]
    command.extend(pytest_args or [])
    output: list[str] = []
    try:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=selected,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0),
            start_new_session=os.name != "nt",
        )
    except OSError as error:
        print(f"Could not start pytest: {error}", file=sys.stderr)
        return 127

    def forward_output() -> None:
        if process.stdout is None:
            return
        for line in process.stdout:
            output.append(line)
            print(line, end="", flush=True)

    output_thread = threading.Thread(target=forward_output, daemon=True)
    output_thread.start()
    try:
        return_code = process.wait(timeout=900)
    except subprocess.TimeoutExpired:
        stopped = stop_process_tree(process, "pytest")
        output_thread.join(timeout=15)
        print(
            "pytest phase exceeded 15 minutes; "
            "the last verbose test line identifies the active node.",
            file=sys.stderr,
        )
        if not stopped:
            print("pytest process cleanup failed.", file=sys.stderr)
        return 124
    output_thread.join(timeout=15)
    if output_thread.is_alive():
        print("Could not drain pytest output after process completion.", file=sys.stderr)
        return 3
    stdout = "".join(output)
    if require_no_skips:
        skipped = re.search(r"\b(\d+) skipped\b", stdout)
        if skipped:
            skip_summaries = re.findall(r"(?m)^SKIPPED \[\d+\] [^\n]+$", stdout)
            if len(skip_summaries) == 1 and skipped.group(1) == "1" and allowed_skip_pattern:
                allowed = re.search(allowed_skip_pattern, skip_summaries[0])
            else:
                allowed = None
            if allowed:
                print(f"Supported platform limitation: {skip_summaries[0]}")
            else:
                print("Mandatory verification skipped a test.", file=sys.stderr)
                return 1
    if coverage and return_code == 0:
        report = run(
            [
                "uv",
                "run",
                "--locked",
                "--group",
                "test",
                "coverage",
                "report",
                "--data-file",
                selected["COVERAGE_FILE"],
            ],
            env=selected,
        )
        if report:
            return report
    return return_code


def integration(pytest_args: list[str] | None = None) -> int:
    docker = None
    container = None
    result = 2
    dsn = os.environ.get("DATARIS_TEST_DSN")
    execution_id = os.environ["DATARIS_VERIFY_RUN_ID"]
    try:
        if not dsn:
            docker, container, dsn = docker_database(execution_id)
        require_postgres_17(dsn)
        environment = postgres_environment(dsn)
        environment["DATARIS_VERIFY_RUN_ID"] = execution_id
        coverage_path = os.environ.get("DATARIS_VERIFY_COVERAGE")
        result = pytest_run(
            "postgres",
            pytest_args=pytest_args,
            env=environment,
            coverage=coverage_path,
            require_no_skips=True,
            allowed_skip_pattern=(
                r"test_registry\.py:\d+: Windows symlinks are unavailable; "
                r"Linux verification is required$"
                if os.name == "nt"
                else None
            ),
        )
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError) as error:
        print(f"PostgreSQL verification setup failed: {error}", file=sys.stderr)
    except subprocess.TimeoutExpired:
        print("PostgreSQL verification exceeded its timeout.", file=sys.stderr)
        result = 124
    if docker and container and not remove_owned_container(docker, container, execution_id):
        print(
            "Verification failed because owned PostgreSQL cleanup did not complete.",
            file=sys.stderr,
        )
        return 3
    return result


def recover_abandoned_resources() -> int:
    """Remove only stopped containers bearing the verifier's ownership label."""
    docker = shutil.which("docker")
    if docker is None:
        print("Docker is required to inspect verifier resources.", file=sys.stderr)
        return 2
    try:
        listed = docker_command(docker, ["ps", "-aq", "--filter", f"label={OWNER_LABEL}"])
        if listed.returncode:
            raise RuntimeError("Docker could not list verifier-owned containers")
        removed_count = 0
        for container_id in listed.stdout.splitlines():
            details = docker_command(
                docker,
                [
                    "inspect",
                    "--format",
                    (
                        f'{{{{.State.Running}}}}|{{{{index .Config.Labels "{OWNER_LABEL}"}}}}'
                        f'|{{{{index .Config.Labels "{PROCESS_LABEL}"}}}}'
                    ),
                    container_id,
                ],
            )
            if details.returncode:
                raise RuntimeError(f"Could not inspect verifier container {container_id}")
            running, execution_id, process_id = details.stdout.strip().split("|", 2)
            abandoned = running == "false" or (
                process_id.isdigit() and not process_is_running(int(process_id))
            )
            if abandoned and execution_id:
                if not remove_owned_container(docker, container_id, execution_id):
                    return 3
                removed_count += 1
        print(f"Removed {removed_count} confirmed stopped verifier container(s).")
        return 0
    except RuntimeError as error:
        print(f"Verifier resource recovery failed: {error}", file=sys.stderr)
        return 2


def engineering(*, collect_coverage: bool = False, pytest_args: list[str] | None = None) -> int:
    execution_id = uuid.uuid4().hex
    os.environ["DATARIS_VERIFY_RUN_ID"] = execution_id
    temporary_directory = verification_temporary_directory() if collect_coverage else None
    try:
        for command in (
            ["uv", "lock", "--check"],
            ["uv", "run", "--locked", "--group", "test", "ruff", "check", "."],
            ["uv", "run", "--locked", "--group", "test", "ruff", "format", "--check", "."],
            ["uv", "run", "--locked", "--group", "test", "pyright"],
        ):
            if run(command):
                return 1
        if not collect_coverage:
            if pytest_run(
                "not postgres",
                pytest_args=pytest_args,
                require_no_skips=True,
                allowed_skip_pattern=(
                    r"test_local_storage\.py:\d+: symlinks are unavailable$"
                    if os.name == "nt"
                    else None
                ),
            ):
                return 1
            return integration(pytest_args)

        if temporary_directory is None:
            raise RuntimeError("Coverage collection requires a temporary data directory")
        data_directory = Path(temporary_directory.name)
        offline_coverage = data_directory / ".coverage.offline"
        integration_coverage = data_directory / ".coverage.integration"
        if pytest_run(
            "not postgres",
            pytest_args=pytest_args,
            coverage=str(offline_coverage),
            require_no_skips=True,
            allowed_skip_pattern=(
                r"test_local_storage\.py:\d+: symlinks are unavailable$"
                if os.name == "nt"
                else None
            ),
        ):
            return 1
        os.environ["DATARIS_VERIFY_COVERAGE"] = str(integration_coverage)
        os.environ["DATARIS_VERIFY_RUN_ID"] = execution_id
        if integration(pytest_args):
            return 1
        combined_coverage = data_directory / ".coverage"
        if run(
            [
                "uv",
                "run",
                "--locked",
                "--group",
                "test",
                "coverage",
                "combine",
                "--data-file",
                str(combined_coverage),
                str(data_directory),
            ]
        ):
            return 1
        if run(
            [
                "uv",
                "run",
                "--locked",
                "--group",
                "test",
                "coverage",
                "report",
                "--data-file",
                str(combined_coverage),
            ]
        ):
            return 1
        coverage_json = data_directory / "coverage.json"
        if run(
            [
                "uv",
                "run",
                "--locked",
                "--group",
                "test",
                "coverage",
                "json",
                "--data-file",
                str(combined_coverage),
                "-o",
                str(coverage_json),
            ]
        ):
            return 1
        totals = json.loads(coverage_json.read_text(encoding="utf-8"))["totals"]
        print(
            "Coverage detail: "
            f"statements {totals['covered_lines']}/{totals['num_statements']} "
            f"({totals['percent_statements_covered']:.1f}%), "
            f"branches {totals['covered_branches']}/{totals['num_branches']} "
            f"({totals['percent_branches_covered']:.1f}%)."
        )
        return 0
    finally:
        if temporary_directory is not None:
            temporary_directory.cleanup()


def main() -> int:
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
        print(
            "Verification requires CPython 3.12; invoke it through `uv run --locked`.",
            file=sys.stderr,
        )
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("offline", "integration", "full", "recover"))
    parser.add_argument(
        "--coverage", action="store_true", help="collect coverage for offline or integration runs"
    )
    parser.add_argument(
        "pytest_args",
        nargs=argparse.REMAINDER,
        help="optional pytest selection and options after --",
    )
    arguments = parser.parse_args()
    mode = arguments.mode
    if mode == "recover":
        return recover_abandoned_resources()
    pytest_args = arguments.pytest_args
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]
    try:
        configure_rclone()
    except RuntimeError as error:
        print(f"Verification prerequisite failed: {error}", file=sys.stderr)
        return 2
    os.environ["DATARIS_VERIFY_RUN_ID"] = uuid.uuid4().hex
    if mode == "offline":
        if not arguments.coverage:
            return pytest_run(
                "not postgres",
                pytest_args=pytest_args,
                require_no_skips=True,
                allowed_skip_pattern=(
                    r"test_local_storage\.py:\d+: symlinks are unavailable$"
                    if os.name == "nt"
                    else None
                ),
            )
        with verification_temporary_directory() as directory:
            coverage_path = Path(directory) / ".coverage.offline"
            return pytest_run(
                "not postgres",
                pytest_args=pytest_args,
                coverage=str(coverage_path),
                require_no_skips=True,
                allowed_skip_pattern=(
                    r"test_local_storage\.py:\d+: symlinks are unavailable$"
                    if os.name == "nt"
                    else None
                ),
            )
    if mode == "integration":
        if not arguments.coverage:
            return integration(pytest_args)
        with verification_temporary_directory() as directory:
            os.environ["DATARIS_VERIFY_COVERAGE"] = str(Path(directory) / ".coverage.integration")
            return integration(pytest_args)
    return engineering(collect_coverage=True, pytest_args=pytest_args)


if __name__ == "__main__":
    raise SystemExit(main())
