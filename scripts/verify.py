"""Run reproducible offline and PostgreSQL verification with owned resources."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import secrets
import shutil
import signal
import socket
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
RUSTFS_IMAGE = (
    "rustfs/rustfs@sha256:168cf82c53ace52c5de9670b75074736c4ed6451e6395ae6d51fb3c6cd5fa425"
)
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


def remove_owned_container(
    docker: str, container_id: str, execution_id: str, *, resource: str = "PostgreSQL"
) -> bool:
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
        print(f"Could not clean up owned {resource} container: {error}", file=sys.stderr)
        return False
    if removed.returncode:
        print(f"Could not clean up an owned {resource} container.", file=sys.stderr)
        return False
    print(f"Removed owned {resource} container {container_id}.")
    return True


def remove_owned_container_by_name(
    docker: str, name: str, execution_id: str, *, resource: str
) -> bool:
    """Resolve a known execution-created name, then verify its label before removal."""
    listed = docker_command(docker, ["ps", "-aq", "--filter", f"name=^/{name}$"])
    if listed.returncode:
        return False
    containers = listed.stdout.splitlines()
    if not containers:
        return True
    return all(
        remove_owned_container(docker, container, execution_id, resource=resource)
        for container in containers
    )


def process_is_running(process_id: int) -> bool:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        process = kernel.OpenProcess(0x00100000, False, process_id)
        if not process:
            # ERROR_INVALID_PARAMETER means the PID no longer exists. Access denied
            # and other errors remain conservatively classified as possibly active.
            return ctypes.get_last_error() != 87
        try:
            return kernel.WaitForSingleObject(process, 0) != 0
        finally:
            kernel.CloseHandle(process)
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
        remove_owned_container_by_name(docker, name, execution_id, resource="PostgreSQL")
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


def docker_s3(execution_id: str) -> tuple[str, str, str, str, str]:
    """Start an owned disposable RustFS endpoint and wait for authenticated S3 readiness."""
    docker = shutil.which("docker")
    if docker is None:
        raise RuntimeError("Docker is required to provision the disposable S3 fixture")
    name = f"dataris-s3-verify-{uuid.uuid4().hex[:12]}"
    access = f"dataris{secrets.token_urlsafe(12)}"
    secret = secrets.token_urlsafe(32)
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
        "127.0.0.1::9000",
        "--tmpfs",
        "/data:rw,uid=10001,gid=10001",
        "--env",
        f"RUSTFS_ACCESS_KEY={access}",
        "--env",
        f"RUSTFS_SECRET_KEY={secret}",
        "--env",
        "RUSTFS_ADDRESS=:9000",
        "--env",
        "RUSTFS_VOLUMES=/data",
        RUSTFS_IMAGE,
    ]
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
        remove_owned_container_by_name(docker, name, execution_id, resource="RustFS")
        raise RuntimeError("Docker run exceeded 30 seconds while creating RustFS") from error
    if result.returncode:
        remove_owned_container_by_name(docker, name, execution_id, resource="RustFS")
        raise RuntimeError("Could not start the owned RustFS test service")
    container_id = result.stdout.strip()
    try:
        published = docker_command(
            docker, ["port", container_id, "9000/tcp"], check=True
        ).stdout.strip()
        port = int(published.rsplit(":", 1)[1])
        endpoint = f"http://127.0.0.1:{port}"
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            region_name="us-east-1",
            aws_access_key_id=access,
            aws_secret_access_key=secret,
            config=Config(s3={"addressing_style": "path"}, connect_timeout=2, read_timeout=3),
        )
        deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
        print(
            "Waiting up to "
            f"{READINESS_TIMEOUT_SECONDS} seconds for authenticated RustFS readiness.",
            flush=True,
        )
        while time.monotonic() < deadline:
            try:
                client.list_buckets()
                return docker, container_id, endpoint, access, secret
            except Exception:
                time.sleep(1)
        raise RuntimeError("Owned RustFS readiness exceeded 90 seconds")
    except Exception:
        remove_owned_container(docker, container_id, execution_id, resource="RustFS")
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


def doctor(profile: str) -> int:
    """Report profile-specific prerequisites without exposing configuration values."""
    failures = 0
    environment = Path(os.environ["UV_PROJECT_ENVIRONMENT"])

    def inspect_python() -> tuple[str, bool]:
        executable = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not executable.is_file():
            return "locked interpreter is missing", False
        try:
            result = subprocess.run(
                [
                    str(executable),
                    "-c",
                    "import sys; print(sys.implementation.name, *sys.version_info[:2])",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "locked interpreter could not start", False
        return (
            result.stdout.strip(),
            result.returncode == 0 and result.stdout.strip() == "cpython 3 12",
        )

    def report(name: str, available: bool, detail: str, *, required: bool = True) -> None:
        nonlocal failures
        status = "READY" if available else ("MISSING" if required else "OPTIONAL")
        print(f"{status} {name}: {detail}")
        if not available and required:
            failures += 1

    python_detail, python_available = inspect_python()
    report("Python", python_available, f"{python_detail}; requires CPython 3.12")
    report("uv", shutil.which("uv") is not None, shutil.which("uv") or "uv not found")
    report("locked environment", environment.is_dir(), str(environment))
    for package in ("pytest", "ruff", "pyright", "sqlalchemy", "psycopg", "dataris"):
        try:
            available = importlib.util.find_spec(package) is not None
        except (ImportError, ValueError):
            available = False
        report(
            f"Python package {package}", available, "importable" if available else "not importable"
        )
    uv = shutil.which("uv")
    if uv:
        lock_result = subprocess.run(
            [uv, "lock", "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        report(
            "Python lockfile",
            lock_result.returncode == 0,
            "consistent" if lock_result.returncode == 0 else "uv lock --check failed",
        )

    if profile in {"integration", "airflow", "s3", "browser", "full"}:
        docker = shutil.which("docker")
        report("Docker CLI", docker is not None, docker or "docker not found")
        if docker:
            result = docker_command(docker, ["info", "--format", "{{.ServerVersion}}"])
            report(
                "Docker Engine",
                result.returncode == 0,
                result.stdout.strip() or "daemon unavailable",
            )
            compose = docker_command(docker, ["compose", "version", "--short"])
            report(
                "Docker Compose", compose.returncode == 0, compose.stdout.strip() or "unavailable"
            )

    if profile in {"integration", "airflow", "s3", "full"}:
        report(
            "PostgreSQL 17 test endpoint",
            True,
            "owned disposable service will be provisioned when DATARIS_TEST_DSN is unset",
        )
        if os.environ.get("DATARIS_TEST_DSN"):
            try:
                require_postgres_17(os.environ["DATARIS_TEST_DSN"])
            except RuntimeError as error:
                report("DATARIS_TEST_DSN", False, str(error))
            else:
                report("DATARIS_TEST_DSN", True, "connected PostgreSQL 17")

    if profile in {"integration", "full"}:
        certificate = os.environ.get("DATARIS_TEST_CA_CERT")
        if certificate:
            try:
                with Path(certificate).open("rb") as certificate_file:
                    readable = bool(certificate_file.read(1))
            except OSError:
                readable = False
            report(
                "test CA certificate",
                readable,
                "readable" if readable else "configured path is unreadable",
            )
        else:
            report(
                "test CA certificate",
                True,
                "TLS fixture creates an execution-owned certificate",
                required=False,
            )
        for port in (55432, 55433):
            with socket.socket() as listener:
                try:
                    listener.bind(("127.0.0.1", port))
                except OSError:
                    free = False
                else:
                    free = True
            report(
                f"test port {port}", free, "available" if free else "already in use", required=False
            )

    if profile in {"integration", "s3", "airflow", "browser", "full"}:
        try:
            with verification_temporary_directory() as directory:
                probe = Path(directory) / "write-check"
                probe.write_text("verification", encoding="utf-8")
                writable = probe.read_text(encoding="utf-8") == "verification"
        except OSError:
            writable = False
        report(
            "verification scratch directory",
            writable,
            ".cache/verify is writable" if writable else ".cache/verify is not writable",
        )

    if profile in {"full", "packaging"}:
        rclone_candidates = [os.environ.get("DATARIS_RCLONE"), shutil.which("rclone")]
        if os.name == "nt":
            rclone_candidates.append(
                r"C:\tools\rclone-v1.76.1\rclone-v1.76.1-windows-amd64\rclone.exe"
            )
        version = ""
        for candidate in rclone_candidates:
            if not candidate or not Path(candidate).is_file():
                continue
            try:
                result = subprocess.run(
                    [candidate, "version"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                continue
            if result.returncode == 0 and result.stdout.splitlines():
                version = result.stdout.splitlines()[0]
                break
        report(
            "native rclone",
            version == f"rclone v{RCLONE_VERSION}",
            version or "rclone executable not found or unavailable",
            required=True,
        )

    if profile in {"frontend", "browser"}:
        node = shutil.which("node")
        npm = shutil.which("npm")
        report("Node.js", node is not None, node or "node not found")
        report("npm", npm is not None, npm or "npm not found")
        if node:
            version = subprocess.run(
                [node, "--version"], capture_output=True, text=True, timeout=10
            )
            major = (
                int(version.stdout.strip().lstrip("v").split(".")[0])
                if version.returncode == 0
                else 0
            )
            report(
                "Node.js version",
                major >= 22,
                version.stdout.strip() or "version unavailable",
            )
        web_root = ROOT / "apps" / "web"
        report(
            "frontend lockfile",
            (web_root / "package-lock.json").is_file(),
            "package-lock.json available"
            if (web_root / "package-lock.json").is_file()
            else "package-lock.json missing",
        )
        report(
            "frontend dependencies",
            (web_root / "node_modules").is_dir(),
            "node_modules available; use npm ci --include=dev when preparing; "
            "production NODE_ENV omits dev dependencies",
            required=False,
        )

    if profile == "s3":
        report(
            "owned S3 test fixture",
            shutil.which("docker") is not None,
            "RustFS and synthetic credentials are provisioned for this profile",
        )

    if profile == "airflow":
        report(
            "canonical Airflow config",
            (ROOT / "airflow" / ".env").is_file(),
            "airflow/.env available"
            if (ROOT / "airflow" / ".env").is_file()
            else "airflow/.env unavailable",
            required=False,
        )
        report(
            "isolated Airflow profile",
            False,
            "not implemented; canonical deployment is not used as a substitute",
            required=True,
        )

    if profile == "browser":
        chrome_candidates = [shutil.which("chrome.exe")]
        if os.name == "nt":
            chrome_candidates.extend(
                str(Path(program_files) / "Google/Chrome/Application/chrome.exe")
                for program_files in (
                    os.environ.get("PROGRAMFILES"),
                    os.environ.get("PROGRAMFILES(X86)"),
                )
                if program_files
            )
        chrome = next(
            (
                candidate
                for candidate in chrome_candidates
                if candidate and Path(candidate).is_file()
            ),
            None,
        )
        report(
            "browser identity config",
            (ROOT / "airflow" / ".identity" / "credentials.json").is_file(),
            "local identity available"
            if (ROOT / "airflow" / ".identity" / "credentials.json").is_file()
            else "run setup for local identity",
            required=True,
        )
        report(
            "Chrome",
            chrome is not None,
            chrome or "Chrome executable not found",
            required=True,
        )

    try:
        disk = shutil.disk_usage(ROOT)
        report(
            "free disk space",
            disk.free >= 5 * 1024**3,
            f"{disk.free // 1024**3} GiB free; 5 GiB minimum",
            required=False,
        )
    except OSError:
        report("free disk space", False, "could not inspect workspace volume", required=False)

    return 0 if failures == 0 else 2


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
            "--no-sync",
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
        command = [
            "uv",
            "run",
            "--locked",
            "--no-sync",
            "--group",
            "test",
            "pytest",
            "-vv",
            "-m",
            marker,
        ]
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
                "--no-sync",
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


def integration(pytest_args: list[str] | None = None, *, s3_fixture: bool = False) -> int:
    docker = None
    container = None
    s3_docker = None
    s3_container = None
    result = 2
    dsn = os.environ.get("DATARIS_TEST_DSN")
    execution_id = os.environ["DATARIS_VERIFY_RUN_ID"]
    try:
        s3_endpoint = s3_access = s3_secret = None
        if s3_fixture:
            s3_docker, s3_container, s3_endpoint, s3_access, s3_secret = docker_s3(execution_id)
        if not dsn:
            docker, container, dsn = docker_database(execution_id)
        require_postgres_17(dsn)
        environment = postgres_environment(dsn)
        environment["DATARIS_VERIFY_RUN_ID"] = execution_id
        if s3_fixture:
            environment["DATARIS_TEST_S3_ENDPOINT"] = s3_endpoint or ""
            environment["DATARIS_TEST_S3_ACCESS"] = s3_access or ""
            environment["DATARIS_TEST_S3_SECRET"] = s3_secret or ""
        coverage_path = os.environ.get("DATARIS_VERIFY_COVERAGE")
        result = pytest_run(
            "postgres and s3" if s3_fixture else "postgres and not s3",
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
    if (
        s3_docker
        and s3_container
        and not remove_owned_container(s3_docker, s3_container, execution_id, resource="RustFS")
    ):
        print(
            "Verification failed because the owned RustFS container was not cleaned up.",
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
            ["uv", "run", "--locked", "--no-sync", "--group", "test", "ruff", "check", "."],
            [
                "uv",
                "run",
                "--locked",
                "--no-sync",
                "--group",
                "test",
                "ruff",
                "format",
                "--check",
                ".",
            ],
            ["uv", "run", "--locked", "--no-sync", "--group", "test", "pyright"],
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
                "--no-sync",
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
                "--no-sync",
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
                "--no-sync",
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
    parser.add_argument(
        "mode", choices=("offline", "integration", "s3", "full", "recover", "doctor", "profile")
    )
    parser.add_argument(
        "--profile",
        choices=(
            "static",
            "offline",
            "integration",
            "s3",
            "airflow",
            "browser",
            "packaging",
            "frontend",
            "full",
        ),
        default="offline",
        help="prerequisite profile for doctor (place before the mode)",
    )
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
    if mode in {"doctor", "profile"}:
        return doctor(arguments.profile)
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
    if mode == "s3":
        selected = [
            "tests/test_registry.py::test_storage_lifecycle_replicates_verifies_retries_and_relocates",
            "apps/api/tests/test_acquisition_upload.py::test_s3_upload_session_resumes_and_finalizes_remote_content",
            "apps/api/tests/test_workspaces.py::test_authenticated_api_enforces_scope_and_archives_without_deleting",
        ]
        selected.extend(pytest_args)
        return integration(selected, s3_fixture=True)
    return engineering(collect_coverage=True, pytest_args=pytest_args)


if __name__ == "__main__":
    raise SystemExit(main())
