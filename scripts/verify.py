"""Run reproducible offline and PostgreSQL verification with owned resources."""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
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
OWNER_LABEL = "org.dataris.verify.execution"


def remove_owned_container(docker: str, container_id: str, execution_id: str) -> bool:
    inspected = subprocess.run(
        [
            docker,
            "inspect",
            "--format",
            f'{{{{ index .Config.Labels "{OWNER_LABEL}" }}}}',
            container_id,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if inspected.returncode or inspected.stdout.strip() != execution_id:
        return False
    removed = subprocess.run(
        [docker, "rm", "--force", container_id],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if removed.returncode:
        print("Could not clean up an owned PostgreSQL container.", file=sys.stderr)
        return False
    return True


def run(command: list[str], *, env: dict[str, str] | None = None) -> int:
    try:
        return subprocess.run(command, cwd=ROOT, env=env, check=False, timeout=900).returncode
    except subprocess.TimeoutExpired:
        print("Verification command exceeded its 15 minute timeout.", file=sys.stderr)
        return 124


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
        "--rm",
        "--name",
        name,
        "--label",
        f"{OWNER_LABEL}={execution_id}",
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
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    if result.returncode:
        candidates = subprocess.run(
            [docker, "ps", "-aq", "--filter", f"label={OWNER_LABEL}={execution_id}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if candidates.returncode == 0:
            for candidate in candidates.stdout.splitlines():
                remove_owned_container(docker, candidate, execution_id)
        raise RuntimeError("Could not start owned PostgreSQL 17 container")
    container_id = result.stdout.strip()
    try:
        published = subprocess.run(
            [docker, "port", container_id, "5432/tcp"],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        ).stdout.strip()
        port = int(published.rsplit(":", 1)[1])
        dsn = f"postgresql+psycopg://{user}:{password}@127.0.0.1:{port}/dataris_verify"
        deadline = time.monotonic() + 90
        engine = create_engine(dsn, connect_args={"connect_timeout": 2})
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
        raise RuntimeError("Owned PostgreSQL did not become ready within 90 seconds")
    except Exception:
        remove_owned_container(docker, container_id, execution_id)
        raise


def postgres_environment(dsn: str) -> dict[str, str]:
    environment = os.environ.copy()
    environment["DATARIS_TEST_DSN"] = dsn
    environment["DATARIS_RUN_POSTGRES_TESTS"] = "1"
    return environment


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
            "-q",
            "-m",
            marker,
        ]
    else:
        command = ["uv", "run", "--locked", "--group", "test", "pytest", "-q", "-m", marker]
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
        process.kill()
        process.wait()
        output_thread.join()
        print("pytest run exceeded its 15 minute timeout.", file=sys.stderr)
        return 124
    output_thread.join()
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
    dsn = os.environ.get("DATARIS_TEST_DSN")
    execution_id = os.environ["DATARIS_VERIFY_RUN_ID"]
    try:
        if not dsn:
            docker, container, dsn = docker_database(execution_id)
        require_postgres_17(dsn)
        environment = postgres_environment(dsn)
        environment["DATARIS_VERIFY_RUN_ID"] = execution_id
        coverage_path = os.environ.get("DATARIS_VERIFY_COVERAGE")
        return pytest_run(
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
        return 2
    except subprocess.TimeoutExpired:
        print("PostgreSQL verification exceeded its timeout.", file=sys.stderr)
        return 124
    finally:
        if docker and container:
            remove_owned_container(docker, container, execution_id)


def engineering(*, collect_coverage: bool = False, pytest_args: list[str] | None = None) -> int:
    execution_id = uuid.uuid4().hex
    os.environ["DATARIS_VERIFY_RUN_ID"] = execution_id
    temporary_directory = (
        tempfile.TemporaryDirectory(prefix="dataris-verify-") if collect_coverage else None
    )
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
    parser.add_argument("mode", choices=("offline", "integration", "full"))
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
    pytest_args = arguments.pytest_args
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]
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
        with tempfile.TemporaryDirectory(prefix="dataris-verify-") as directory:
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
        with tempfile.TemporaryDirectory(prefix="dataris-verify-") as directory:
            os.environ["DATARIS_VERIFY_COVERAGE"] = str(Path(directory) / ".coverage.integration")
            return integration(pytest_args)
    return engineering(collect_coverage=True, pytest_args=pytest_args)


if __name__ == "__main__":
    raise SystemExit(main())
