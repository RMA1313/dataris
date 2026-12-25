"""Run reproducible offline and PostgreSQL verification with owned resources."""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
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
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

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
DOCKER_BUILD_TIMEOUT_SECONDS = 900
READINESS_TIMEOUT_SECONDS = 90
COMPOSE_STARTUP_TIMEOUT_SECONDS = 180
VERIFICATION_COMPOSE_FILE = ROOT / "deploy" / "compose.verify.yaml"


def verification_temporary_directory() -> Path:
    """Create one disposable directory inside the ignored generated-artifact area."""
    VERIFY_TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="run-", dir=VERIFY_TEMP_ROOT))


def remove_verification_directory(directory: Path) -> bool:
    """Remove only this run's scratch after resetting ACLs altered by containers."""
    resolved = directory.resolve()
    try:
        resolved.relative_to(VERIFY_TEMP_ROOT.resolve())
    except ValueError:
        print("Refusing to remove scratch outside .cache/verify.", file=sys.stderr)
        return False
    if os.name == "nt" and resolved.exists():
        icacls = shutil.which("icacls")
        if icacls is None:
            print("icacls is required to restore verifier scratch permissions.", file=sys.stderr)
            return False
        reset = subprocess.run(
            [icacls, str(resolved), "/reset", "/T", "/C", "/Q"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if reset.returncode:
            print(f"Could not reset verifier scratch ACLs: {reset.stderr.strip()}", file=sys.stderr)
            return False
        grant = subprocess.run(
            [icacls, str(resolved), "/grant:r", f"{getpass.getuser()}:(OI)(CI)F", "/T", "/C", "/Q"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if grant.returncode:
            print(
                f"Could not grant verifier scratch cleanup access: {grant.stderr.strip()}",
                file=sys.stderr,
            )
            return False
    try:
        shutil.rmtree(resolved)
    except OSError as error:
        print(f"Could not remove verifier scratch {resolved}: {error}", file=sys.stderr)
        return False
    return not resolved.exists()


def clear_airflow_bind_mounts(docker: str, directory: Path) -> bool:
    """Remove container-owned verification mounts before host cleanup on Windows."""
    if os.name != "nt":
        return True
    result = docker_command(
        docker,
        [
            "run",
            "--rm",
            "--entrypoint",
            "sh",
            "--volume",
            f"{directory.resolve().as_posix()}:/verify",
            "postgres:17.12-bookworm",
            "-ec",
            "rm -rf /verify/logs /verify/storage",
        ],
    )
    if result.returncode:
        print(
            f"Could not clear verifier-owned bind mounts: {result.stderr.strip()}", file=sys.stderr
        )
        return False
    return True


def docker_command(
    docker: str,
    arguments: list[str],
    *,
    check: bool = False,
    capture_output: bool = True,
    timeout: int = DOCKER_TIMEOUT_SECONDS,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a Docker operation with a bounded deadline and a useful phase label."""
    try:
        return subprocess.run(
            [docker, *arguments],
            cwd=ROOT,
            capture_output=capture_output,
            text=True,
            input=input_text,
            check=check,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as error:
        phase = arguments[0] if arguments else "command"
        raise RuntimeError(f"Docker {phase} exceeded {timeout} seconds") from error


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


def remove_owned_network(docker: str, network: str, execution_id: str) -> bool:
    """Remove an empty network only when its verifier execution label matches."""
    try:
        inspected = docker_command(
            docker,
            [
                "network",
                "inspect",
                "--format",
                f'{{{{index .Labels "{OWNER_LABEL}"}}}}|{{{{len .Containers}}}}',
                network,
            ],
        )
    except RuntimeError as error:
        print(f"Could not verify network ownership during cleanup: {error}", file=sys.stderr)
        return False
    if inspected.returncode:
        return True
    owner, attached = inspected.stdout.strip().split("|", 1)
    if owner != execution_id or attached != "0":
        print(f"Preserving network {network}: owner/attachments changed.", file=sys.stderr)
        return False
    removed = docker_command(docker, ["network", "rm", network])
    return removed.returncode == 0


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


def airflow_image_available() -> bool:
    docker = shutil.which("docker")
    if docker is None:
        return False
    result = docker_command(docker, ["image", "inspect", "dataris-airflow:3.4.0"])
    return result.returncode == 0


def airflow_image_matches_source(docker: str) -> bool:
    """Require the image's packaged application and DAG inputs to match source."""
    expected = airflow_build_identity()
    result = docker_command(
        docker,
        [
            "image",
            "inspect",
            "--format",
            '{{ index .Config.Labels "org.dataris.airflow-source" }}',
            "dataris-airflow:3.4.0",
        ],
    )
    if result.returncode == 0 and result.stdout.strip() == expected:
        return True
    return _airflow_image_package_matches(docker)


def _airflow_image_package_matches(docker: str) -> bool:
    """Check legacy images that predate the full source identity label."""
    package_root = ROOT / "src" / "dataris"
    source_files = sorted(package_root.rglob("*.py"))
    source_identity = hashlib.sha256()
    for path in source_files:
        source_identity.update(path.relative_to(package_root).as_posix().encode("utf-8"))
        source_identity.update(b"\0")
        source_identity.update(path.read_bytes())
        source_identity.update(b"\0")
    expected = source_identity.hexdigest()
    image_check = "\n".join(
        (
            "import hashlib",
            "import pathlib",
            "root = pathlib.Path(",
            "    '/home/airflow/.venvs/dataris/lib/python3.12/site-packages/dataris'",
            ")",
            "digest = hashlib.sha256()",
            "for path in sorted(root.rglob('*.py')):",
            "    digest.update(path.relative_to(root).as_posix().encode())",
            "    digest.update(b'\\0')",
            "    digest.update(path.read_bytes())",
            "    digest.update(b'\\0')",
            "print(digest.hexdigest())",
        )
    )
    result = docker_command(
        docker,
        [
            "run",
            "--rm",
            "--entrypoint",
            "/home/airflow/.local/bin/python",
            "dataris-airflow:3.4.0",
            "-c",
            image_check,
        ],
    )
    return result.returncode == 0 and result.stdout.strip() == expected


def airflow_build_identity() -> str:
    """Hash every maintained input copied into or executed by the Airflow image."""
    digest = hashlib.sha256()
    for relative in ("src/dataris", "airflow/Dockerfile", "pyproject.toml", "uv.lock"):
        path = ROOT / relative
        paths = sorted(path.rglob("*") if path.is_dir() else [path])
        for item in paths:
            if not item.is_file():
                continue
            digest.update(item.relative_to(ROOT).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(item.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


def airflow_source_identity() -> str:
    package_root = ROOT / "src" / "dataris"
    digest = hashlib.sha256()
    for path in sorted(package_root.rglob("*.py")):
        digest.update(path.relative_to(package_root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def image_build_identity(docker: str, image: str) -> str:
    result = docker_command(docker, ["image", "inspect", "--format", "{{.Id}}", image])
    if result.returncode:
        return "missing"
    return result.stdout.strip()


def build_airflow_image(docker: str) -> subprocess.CompletedProcess[str]:
    """Build from current inputs with a source label and bounded diagnostic tail."""
    command = [
        docker,
        "build",
        "--progress",
        "plain",
        "--build-arg",
        f"DATARIS_AIRFLOW_SOURCE_IDENTITY={airflow_build_identity()}",
        "--file",
        "airflow/Dockerfile",
        "--tag",
        "dataris-airflow:3.4.0",
        ".",
    ]
    try:
        built = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=DOCKER_BUILD_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        stdout = (
            error.stdout.decode(errors="replace")
            if isinstance(error.stdout, bytes)
            else (error.stdout or "")
        )
        stderr = (
            error.stderr.decode(errors="replace")
            if isinstance(error.stderr, bytes)
            else (error.stderr or "")
        )
        diagnostics = (stdout + "\n" + stderr).splitlines()
        return subprocess.CompletedProcess(
            command,
            124,
            "",
            "\n".join(diagnostics[-80:]) or "Docker build timed out without diagnostics",
        )
    if built.returncode:
        diagnostics = (built.stdout + "\n" + built.stderr).splitlines()
        built.stderr = "\n".join(diagnostics[-80:])
    return built


def airflow_api_image_ready(docker: str) -> bool:
    validation_script = (
        "import pyarrow; "
        "from pathlib import Path; import dataris; "
        "from alembic.config import Config; "
        "from alembic.script import ScriptDirectory; "
        "configuration = Config(str(Path(dataris.__file__).parent / 'migrations/alembic.ini')); "
        "print(ScriptDirectory.from_config(configuration).get_current_head())"
    )
    result = docker_command(
        docker,
        [
            "run",
            "--rm",
            "--entrypoint",
            "python",
            "dataris-api:0.1.0",
            "-c",
            validation_script,
        ],
    )
    return result.returncode == 0 and result.stdout.strip() == registry_migration_head()


def airflow_api_source_matches(docker: str) -> bool:
    package_root = ROOT / "apps" / "api" / "dataris_api"
    digest = hashlib.sha256()
    for path in sorted(package_root.rglob("*.py")):
        digest.update(path.relative_to(package_root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    check = (
        "import hashlib,pathlib;root=pathlib.Path('/app/apps/api/dataris_api');"
        "d=hashlib.sha256();"
        "[(d.update(p.relative_to(root).as_posix().encode()),d.update(b'\\0'),"
        "d.update(p.read_bytes()),d.update(b'\\0')) for p in sorted(root.rglob('*.py'))];"
        "print(d.hexdigest())"
    )
    result = docker_command(
        docker,
        ["run", "--rm", "--entrypoint", "python", "dataris-api:0.1.0", "-c", check],
    )
    return result.returncode == 0 and result.stdout.strip() == digest.hexdigest()


def airflow_compose_command(
    docker: str,
    project: str,
    arguments: list[str],
    *,
    env_file: Path,
    timeout: int = DOCKER_TIMEOUT_SECONDS,
    stream: bool = False,
) -> subprocess.CompletedProcess[str]:
    command = [
        "compose",
        "--project-name",
        project,
        "--env-file",
        str(env_file),
        "--file",
        str(VERIFICATION_COMPOSE_FILE),
        *arguments,
    ]
    if stream:
        return stream_command([docker, *command], timeout=timeout)
    return docker_command(docker, command, timeout=timeout)


def airflow_environment(directory: Path, execution_id: str) -> tuple[Path, Path, str]:
    """Prepare private synthetic credentials and config for one disposable stack."""
    password = secrets.token_urlsafe(32)
    airflow_password = secrets.token_urlsafe(32)
    fernet_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    api_secret = secrets.token_urlsafe(48)
    fixture_control_token = secrets.token_urlsafe(32)
    config_directory = directory / "config"
    fixture_directory = config_directory / "acquisition_fixture"
    fixture_directory.mkdir(parents=True, exist_ok=True)
    shutil.copy2(
        ROOT / "scripts" / "acquisition_transfer_fixture.py", fixture_directory / "server.py"
    )
    secrets_directory = directory / "secrets"
    for path in (
        config_directory,
        secrets_directory,
        directory / "dags",
        directory / "logs",
        directory / "storage",
        directory / "certificates",
        directory / "realm",
    ):
        path.mkdir(parents=True, exist_ok=True)
    docker = shutil.which("docker")
    if docker is None:
        raise RuntimeError("Docker is required to generate isolated database TLS material")
    certificates = directory / "certificates"
    certificate_mount = f"{certificates.resolve().as_posix()}:/certs"
    command = (
        "set -eu; "
        "openssl req -x509 -newkey rsa:2048 -nodes -days 1 "
        "-keyout /certs/ca.key -out /certs/ca.crt "
        "-subj '/CN=Dataris Disposable Verify CA' "
        "-addext 'basicConstraints=critical,CA:TRUE'; "
        "openssl req -newkey rsa:2048 -nodes -keyout /certs/server.key "
        "-out /certs/server.csr -subj '/CN=registry-postgres'; "
        "printf 'subjectAltName=DNS:registry-postgres\\n' >/certs/server.ext; "
        "openssl x509 -req -in /certs/server.csr -CA /certs/ca.crt "
        "-CAkey /certs/ca.key -CAcreateserial -days 1 "
        "-extfile /certs/server.ext -out /certs/server.crt; "
        "chmod 600 /certs/server.key; "
        "rm -f /certs/ca.key /certs/server.csr /certs/server.ext /certs/ca.srl"
    )
    certificate = docker_command(
        docker,
        [
            "run",
            "--rm",
            "--volume",
            certificate_mount,
            "--entrypoint",
            "sh",
            "postgres:17.12-bookworm",
            "-ec",
            command,
        ],
    )
    if certificate.returncode:
        raise RuntimeError("Could not create disposable PostgreSQL test certificates")
    permissions = docker_command(
        docker,
        [
            "run",
            "--rm",
            "--entrypoint",
            "sh",
            "--volume",
            certificate_mount,
            "postgres:17.12-bookworm",
            "-ec",
            (
                "chmod 755 /certs; chmod 644 /certs/ca.crt; "
                "chmod 600 /certs/server.key; chmod 644 /certs/server.crt"
            ),
        ],
    )
    if permissions.returncode:
        raise RuntimeError("Could not set disposable PostgreSQL certificate permissions")
    server_key = certificates / "server.key"
    if os.name != "nt":
        server_key.chmod(0o600)
    (directory / "dags" / "verification_probe.py").write_text(
        "from airflow.sdk import DAG, task\n"
        "from datetime import datetime\n"
        "import subprocess, sys\n"
        "with DAG('verification_probe', start_date=datetime(2024, 1, 1), "
        "schedule=None, catchup=False, is_paused_upon_creation=False) as dag:\n"
        "    @task\n"
        "    def record_process():\n"
        "        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(2)'])\n"
        f"        open('/tmp/dataris-verify-{execution_id}.pid', 'w').write(f'{{child.pid}}\\n')\n"
        "        if child.wait() != 0:\n"
        "            raise RuntimeError('Synthetic child process was terminated')\n"
        "    record_process()\n",
        encoding="utf-8",
    )
    shutil.copy2(
        ROOT / "airflow" / "dags" / "registered_dataset.py",
        directory / "dags" / "registered_dataset.py",
    )
    (config_directory / "workflow.json").write_text(
        json.dumps(
            {"dag_id": "dataris_registered_dataset_verify", "schedule": None, "workflows": []}
        ),
        encoding="utf-8",
    )
    (config_directory / "bronze.json").write_text(
        json.dumps(
            {
                "contract_version": "1.0",
                "kind": "bronze_processing",
                "policy_ref": "dataris:verification-bronze",
                "policy_version": "1",
                "rules": [{"rule_ref": "region-required", "kind": "required", "target": "Region"}],
                "discovery": {"header": True},
                "limits": {"max_scan_rows": 100, "max_scan_bytes": 10000},
            }
        ),
        encoding="utf-8",
    )
    (config_directory / "bronze-input.csv").write_text(
        '"Region","Value"\n"north",1\n"south",2\n', encoding="utf-8"
    )
    (config_directory / "bronze-gate.path").write_text(
        str(config_directory / "bronze-gate"), encoding="utf-8"
    )
    (config_directory / "database.yml").write_text(
        "database:\n"
        "  host: registry-postgres\n"
        "  port: 5432\n"
        "  database: dataris_verify\n"
        "  username: dataris_verify\n"
        "  password_secret: DATARIS_WORKFLOW_DB_PASSWORD\n"
        "  connect_timeout: 5\n"
        "  pool_size: 2\n"
        "  max_overflow: 1\n"
        "  pool_timeout: 5\n"
        "  sslmode: verify-full\n"
        "  sslrootcert: /run/certificates/ca.crt\n",
        encoding="utf-8",
    )
    (config_directory / "alembic.ini").write_text(
        "[alembic]\n"
        "script_location = /app/src/dataris/migrations\n"
        "prepend_sys_path = .\n"
        "\n[loggers]\nkeys = root,sqlalchemy,alembic\n"
        "[handlers]\nkeys = console\n"
        "[formatters]\nkeys = generic\n"
        "[logger_root]\nlevel = WARN\nhandlers = console\n"
        "[logger_sqlalchemy]\nlevel = WARN\nhandlers =\nqualname = sqlalchemy.engine\n"
        "[logger_alembic]\nlevel = INFO\nhandlers = console\nqualname = alembic\n"
        "[handler_console]\nclass = StreamHandler\n"
        "args = (sys.stderr,)\nlevel = NOTSET\nformatter = generic\n"
        "[formatter_generic]\nformat = %(levelname)-5.5s [%(name)s] %(message)s\n",
        encoding="utf-8",
    )
    (secrets_directory / "simple_auth_manager_passwords.json").write_text(
        json.dumps({"admin": airflow_password}), encoding="utf-8"
    )
    browser_password = secrets.token_urlsafe(32)
    browser_client_secret = secrets.token_urlsafe(32)
    browser_user_id = str(uuid.uuid4())
    ports = {}
    allocated_ports: set[int] = set()
    for name in ("WEB", "API", "KEYCLOAK"):
        candidate_ports = list(range(30000, 40000))
        secrets.SystemRandom().shuffle(candidate_ports)
        for port in candidate_ports:
            if port in allocated_ports:
                continue
            with socket.socket() as listener:
                try:
                    listener.bind(("127.0.0.1", port))
                except OSError:
                    continue
                ports[name] = port
                allocated_ports.add(port)
                break
        else:
            raise RuntimeError(f"Could not allocate a loopback port for isolated {name}")
    web_origin = f"http://127.0.0.1:{ports['WEB']}"
    api_origin = f"http://127.0.0.1:{ports['API']}"
    keycloak_origin = f"http://127.0.0.1:{ports['KEYCLOAK']}"
    realm = json.loads(
        (ROOT / "infra" / "keycloak" / "realm-dataris.json").read_text(encoding="utf-8")
    )
    client = next(item for item in realm["clients"] if item["clientId"] == "dataris-web")
    client["publicClient"] = False
    client["secret"] = browser_client_secret
    client["standardFlowEnabled"] = True
    client["directAccessGrantsEnabled"] = False
    client["redirectUris"] = [f"{api_origin}/api/v1/auth/callback"]
    client["webOrigins"] = [web_origin]
    client["attributes"]["post.logout.redirect.uris"] = f"{web_origin}/*"
    unauthorized_user_id = str(uuid.uuid4())
    unauthorized_password = secrets.token_urlsafe(32)
    realm["users"] = [
        {
            "id": browser_user_id,
            "username": "verify-user",
            "enabled": True,
            "email": "verify-user@localhost",
            "emailVerified": True,
            "firstName": "Synthetic",
            "lastName": "Verifier",
            "credentials": [{"type": "password", "value": browser_password, "temporary": False}],
        },
        {
            "id": unauthorized_user_id,
            "username": "verify-unauthorized",
            "enabled": True,
            "email": "verify-unauthorized@localhost",
            "emailVerified": True,
            "firstName": "Unauthorized",
            "lastName": "Verifier",
            "credentials": [
                {"type": "password", "value": unauthorized_password, "temporary": False}
            ],
        },
    ]
    (directory / "realm" / "realm-dataris.json").write_text(json.dumps(realm), encoding="utf-8")
    shutil.copytree(ROOT / "infra" / "keycloak" / "themes", directory / "realm" / "themes")
    browser_credentials = {
        "username": "verify-user",
        "password": browser_password,
        "subject": browser_user_id,
        "unauthorized_username": "verify-unauthorized",
        "unauthorized_password": unauthorized_password,
        "unauthorized_subject": unauthorized_user_id,
        "web_origin": web_origin,
        "api_origin": api_origin,
        "keycloak_origin": keycloak_origin,
    }
    (directory / "browser.json").write_text(json.dumps(browser_credentials), encoding="utf-8")
    environment_file = directory / "compose.env"
    environment_file.write_text(
        "\n".join(
            (
                f"VERIFY_ROOT={directory.as_posix()}",
                f"VERIFY_HOST_ROOT={directory.resolve().as_posix()}",
                f"VERIFY_NETWORK=dataris-verify-{execution_id}",
                f"VERIFY_EXECUTION_ID={execution_id}",
                "VERIFY_HTTP_FIXTURE_MODE=enabled",
                f"VERIFY_WEB_PORT={ports['WEB']}",
                f"VERIFY_API_PORT={ports['API']}",
                f"VERIFY_KEYCLOAK_PORT={ports['KEYCLOAK']}",
                f"VERIFY_WEB_ORIGIN={web_origin}",
                f"VERIFY_API_ORIGIN={api_origin}",
                f"VERIFY_KEYCLOAK_ORIGIN={keycloak_origin}",
                "VERIFY_KEYCLOAK_ADMIN=verify-admin",
                f"VERIFY_KEYCLOAK_PASSWORD={secrets.token_urlsafe(32)}",
                f"VERIFY_OIDC_CLIENT_SECRET={browser_client_secret}",
                f"VERIFY_SESSION_SECRET={secrets.token_urlsafe(48)}",
                f"VERIFY_DB_PASSWORD={password}",
                f"VERIFY_SYSTEM_DB_PASSWORD={password}",
                f"VERIFY_AIRFLOW_DB_PASSWORD={secrets.token_urlsafe(32)}",
                f"VERIFY_FERNET_KEY={fernet_key}",
                f"VERIFY_API_SECRET={api_secret}",
                f"VERIFY_FIXTURE_CONTROL_TOKEN={fixture_control_token}",
                f"VERIFY_OIDC_CLIENT_SECRET={browser_client_secret}",
                f"VERIFY_SESSION_SECRET={secrets.token_urlsafe(48)}",
                "",
            )
        ),
        encoding="utf-8",
    )
    if os.name != "nt":
        for path in (
            environment_file,
            secrets_directory / "simple_auth_manager_passwords.json",
            directory / "browser.json",
        ):
            path.chmod(0o600)
    return environment_file, config_directory, airflow_password


def seed_airflow_bronze_fixture(docker: str, project: str, directory: Path) -> dict[str, str]:
    """Seed one synthetic project/input and a persisted authenticated API session."""
    seed_script = directory / "config" / "seed_bronze_fixture.py"
    seed_script.write_text(
        """import json
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
sys.path.insert(0, '/app/apps/api')
from sqlalchemy import insert
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine
from dataris.registry import (
    Registry,
    project_datasets,
    project_storage_locations,
    project_storage_policies,
    project_storage_quotas,
    projects,
    registry_identities,
    application_operations,
    sources,
    project_sources,
)
from dataris.asset_registry import AssetRegistry, assets
from dataris.local_storage import register_existing_file
from dataris_api.identity import users, sessions, workspaces, workspace_projects, digest
from dataris_api.authorization import assign_scoped_role
database_config = load_yaml('/run/config/database.yml')['database']
engine = create_postgres_engine(DatabaseSettings.from_mapping(database_config))
workspace_id, project_id, dataset_id, asset_id, input_id, output_id, user_id, session_id = (
    uuid.uuid4() for _ in range(8)
)
base = Path('/var/lib/dataris')
input_path = base / 'bronze-input.csv'
output_path = base / 'bronze-output'
output_path.mkdir(exist_ok=True)
input_path.write_bytes(b'\"Region\",\"Value\"\\n\"north\",1\\n\"south\",2\\n')
now = datetime.now(UTC)
def root(identity, path, role, write):
    return {
        'contract_version': '1.0',
        'storage_id': str(identity),
        'type': 'local_filesystem',
        'role': role,
        'root': {'uri': path.as_uri()},
        'access': {'read': 'allowed', 'write': write},
        'capacity': {'minimum_free_bytes': 0},
        'availability': 'required',
    }
with engine.begin() as connection:
    connection.execute(
        insert(workspaces).values(
            id=workspace_id,
            name='Synthetic verification workspace',
            created_at=now,
            updated_at=now,
        )
    )
    Registry().register(
        connection,
        'dataset',
        {
            'contract_version': '1.0',
            'id': str(dataset_id),
            'kind': 'dataset',
            'name': 'Synthetic Bronze recovery',
        },
    )
    project_config = {
        'contract_version': '1.0',
        'id': str(project_id),
        'kind': 'project',
        'name': 'Synthetic recovery project',
        'datasets': [{'id': str(dataset_id)}],
        'processing_target': 'Bronze',
        'enabled': True,
        'requirement_refs': ['synthetic'],
        'access_policy_refs': ['synthetic'],
        'usage_policy_refs': ['synthetic'],
    }
    connection.execute(insert(registry_identities).values(id=project_id,kind='project'))
    connection.execute(insert(projects).values(id=project_id,name=project_config['name'],configuration=project_config))
    connection.execute(insert(project_datasets).values(project_id=project_id,dataset_id=dataset_id,enabled=True))
    source_id = uuid.uuid4()
    source_config = {'contract_version':'1.0','id':str(source_id),'kind':'source','name':'Synthetic API','access_method':'api','access_locations':['http://synthetic-http-fixture:8765/file.csv','http://synthetic-http-fixture:8765/api/page/1','http://synthetic-http-fixture:8765/crawl/data.csv'],'refresh':{'policy':'manual'},'acquisition_strategy':'full','enabled':False}
    Registry().register(connection,'source',source_config)
    connection.execute(insert(project_sources).values(project_id=project_id,source_id=source_id,enabled=True))
    connection.execute(insert(workspace_projects).values(workspace_id=workspace_id,project_id=project_id,created_at=now))
    registry = AssetRegistry()
    registry.register_storage_root(connection,root(input_id,base,'preserved_data','allowed'))
    registry.register_storage_root(connection,root(output_id,output_path,'derived_outputs','allowed'))
    connection.execute(insert(project_storage_locations),[{'project_id':project_id,'storage_id':input_id},{'project_id':project_id,'storage_id':output_id}])
    connection.execute(insert(project_storage_policies),[{'project_id':project_id,'purpose':'preserved_data','storage_id':input_id},{'project_id':project_id,'purpose':'bronze_outputs','storage_id':output_id},{'project_id':project_id,'purpose':'silver_outputs','storage_id':output_id}])
    connection.execute(
        insert(project_storage_quotas).values(
            project_id=project_id,
            quota_bytes=10_000_000,
            operation_limit_bytes=5_000_000,
            temporary_limit_bytes=5_000_000,
        )
    )
    connection.execute(
        insert(users).values(
            id=user_id,
            issuer='https://verify.invalid',
            subject=str(user_id),
            display_name='Synthetic verifier',
            email='verify@example.invalid',
            email_verified=True,
            active=True,
            created_at=now,
            updated_at=now,
        )
    )
    assign_scoped_role(connection,user_id,'project_admin','project',str(project_id),now)
    raw_session='verify-session-'+uuid.uuid4().hex
    csrf='verify-csrf-'+uuid.uuid4().hex
    connection.execute(insert(sessions).values(id=session_id,token_hash=digest(raw_session),user_id=user_id,csrf_hash=digest(csrf),created_at=now,expires_at=now+timedelta(hours=1),revoked_at=None))
register_existing_file(registry,engine.connect,asset_id=asset_id,dataset_id=dataset_id,storage_id=input_id,source_path=input_path,relative_path='bronze-input.csv',provenance_ref='source-record://synthetic-airflow-recovery')
with engine.begin() as connection:
    connection.execute(assets.update().where(assets.c.id == asset_id).values(media_type='text/csv'))
print(json.dumps({'workspace_id':str(workspace_id),'project_id':str(project_id),'dataset_id':str(dataset_id),'source_id':str(source_id),'asset_id':str(asset_id),'input_storage_id':str(input_id),'output_storage_id':str(output_id),'user_id':str(user_id),'session':raw_session,'csrf':csrf}))
engine.dispose()
""",
        encoding="utf-8",
    )
    source = docker_command(
        docker,
        [
            "exec",
            f"{project}-application-api-1",
            "python",
            "/run/config/seed_bronze_fixture.py",
        ],
        timeout=30,
    )
    if source.returncode:
        raise RuntimeError(f"Could not seed synthetic Bronze fixture: {source.stderr.strip()}")
    fixture = json.loads(source.stdout)
    browser = json.loads((directory / "browser.json").read_text(encoding="utf-8"))
    authorization_script = f"""import sys,uuid
sys.path.insert(0,"/app/apps/api")
from sqlalchemy import insert
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris_api.identity import users
from dataris_api.authorization import assign_scoped_role
from datetime import UTC,datetime
engine=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml("/run/config/database.yml")["database"]))
now=datetime.now(UTC)
with engine.begin() as connection:
    user_values = {{"id": uuid.uuid4(),
        "issuer": {json.dumps(browser["keycloak_origin"] + "/realms/dataris")},
        "subject": {json.dumps(browser["subject"])},
        "display_name": "Synthetic browser user", "email": "verify-user@localhost",
        "email_verified": True, "active": True, "created_at": now, "updated_at": now}}
    user = connection.execute(
        insert(users).values(**user_values).returning(users.c.id)
    ).scalar_one()
    assign_scoped_role(connection, user, "project_admin", "project",
        {json.dumps(fixture["project_id"])}, now)
engine.dispose()
"""
    authorized = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", authorization_script]
    )
    if authorized.returncode:
        raise RuntimeError(
            f"Could not grant the synthetic OIDC project role: {authorized.stderr.strip()}"
        )
    other_project_id = str(uuid.uuid4())
    other_workspace_id = str(uuid.uuid4())
    other_dataset_id = str(uuid.uuid4())
    other_project_seed = f"""import sys,uuid
sys.path.insert(0,"/app/apps/api")
from sqlalchemy import insert
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris.registry import Registry,projects,registry_identities,project_datasets
from dataris_api.identity import workspace_projects,workspaces
from datetime import UTC,datetime
engine=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml("/run/config/database.yml")["database"]))
now=datetime.now(UTC)
workspace_id=uuid.UUID({json.dumps(other_workspace_id)})
project_id=uuid.UUID({json.dumps(other_project_id)})
dataset_id=uuid.UUID({json.dumps(other_dataset_id)})
with engine.begin() as c:
 c.execute(insert(workspaces).values(
     id=workspace_id, name="Synthetic protected workspace", created_at=now, updated_at=now))
 Registry().register(c, "dataset", {{"contract_version":"1.0", "id":str(dataset_id),
     "kind":"dataset", "name":"Synthetic protected dataset"}})
 config={{"contract_version":"1.0", "id":str(project_id),
     "kind":"project", "name":"Synthetic protected project",
     "datasets":[{{"id":str(dataset_id)}}], "processing_target":"Bronze",
     "enabled":True, "requirement_refs":["synthetic"],
     "access_policy_refs":["synthetic"], "usage_policy_refs":["synthetic"]}}
 c.execute(insert(registry_identities).values(id=project_id, kind="project"))
 c.execute(insert(projects).values(id=project_id, name=config["name"], configuration=config))
 c.execute(insert(project_datasets).values(
     project_id=project_id, dataset_id=dataset_id, enabled=True))
 c.execute(insert(workspace_projects).values(
     workspace_id=workspace_id, project_id=project_id, created_at=now))
engine.dispose()
"""
    seeded = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", other_project_seed]
    )
    if seeded.returncode:
        raise RuntimeError(
            f"Could not seed the synthetic protected project: {seeded.stderr.strip()}"
        )
    fixture["other_project_id"] = other_project_id
    fixture["other_workspace_id"] = other_workspace_id
    fixture["browser_operations"] = []
    unauthorized = json.loads((directory / "browser.json").read_text(encoding="utf-8"))
    unauthorized_seed = f"""import sys,uuid
sys.path.insert(0,"/app/apps/api")
from sqlalchemy import insert
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris_api.identity import users
from datetime import UTC,datetime
engine=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml("/run/config/database.yml")["database"]))
now=datetime.now(UTC)
with engine.begin() as c:
 c.execute(insert(users).values(id=uuid.uuid4(),
     issuer={json.dumps(unauthorized["keycloak_origin"] + "/realms/dataris")},
     subject={json.dumps(unauthorized["unauthorized_subject"])},
     display_name="Synthetic unauthorized user", email="verify-unauthorized@localhost",
     email_verified=True, active=True, created_at=now, updated_at=now))
engine.dispose()
"""
    unauthorized_created = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", unauthorized_seed]
    )
    if unauthorized_created.returncode:
        raise RuntimeError(
            "Could not seed the isolated unauthorized identity: "
            f"{unauthorized_created.stderr.strip()}"
        )
    gate_path = directory / "storage" / "bronze-gate-operation"
    gate_path.write_text(str(uuid.uuid4()), encoding="utf-8")
    return fixture


def browser_recovery_fixture(
    docker: str, project: str, scheduler: str, directory: Path, fixture: Mapping[str, object]
) -> dict[str, str]:
    """Leave one genuinely terminated attempt recoverable for the UI journey."""
    storage = directory / "storage"
    gate = storage / "bronze-gate"
    for suffix in ("", ".started", ".child", ".release"):
        gate.with_suffix(suffix).unlink(missing_ok=True)
    (storage / "bronze-gate-mode").write_text("force", encoding="utf-8")
    endpoint = (
        f"/api/v1/workspaces/{fixture['workspace_id']}/projects/{fixture['project_id']}/operations"
    )
    operation = application_api_request(
        docker, project, "POST", endpoint + "/bronze", fixture, {"asset_id": fixture["asset_id"]}
    )
    operation_id = operation["operation_id"]
    run_id = operation["airflow_run_id"]
    (storage / "bronze-gate-operation").write_text(operation_id, encoding="utf-8")
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS * 2
    gate_data = None
    while time.monotonic() < deadline:
        observed = docker_command(
            docker, ["exec", scheduler, "cat", "/var/lib/dataris/bronze-gate"]
        )
        child = docker_command(
            docker, ["exec", scheduler, "cat", "/var/lib/dataris/bronze-gate.child"]
        )
        if observed.returncode == 0 and child.returncode == 0:
            gate_data = json.loads(observed.stdout)
            gate_data["child_pid"] = child.stdout.strip()
            break
        time.sleep(0.5)
    if not gate_data or gate_data.get("operation_id") != operation_id:
        raise RuntimeError(
            "Browser recovery operation did not reach the deterministic execution gate"
        )
    task_query = (
        "import sys,uuid; sys.path.insert(0,'/app/apps/api'); "
        "from sqlalchemy import select; from dataris.configuration import load_yaml; "
        "from dataris.database import DatabaseSettings,create_postgres_engine; "
        "from dataris.registry import application_operations; "
        "cfg=load_yaml('/run/config/database.yml'); "
        "e=create_postgres_engine(DatabaseSettings.from_mapping(cfg['database'])); "
        f"q=select(application_operations.c.owner_pid).where("
        f"application_operations.c.id==uuid.UUID('{operation_id}')); "
        "r=e.connect().execute(q).scalar_one(); "
        "print(r); e.dispose()"
    )
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
    task = None
    while time.monotonic() < deadline:
        task = docker_command(
            docker,
            [
                "exec",
                f"{project}-application-api-1",
                "python",
                "-c",
                task_query,
            ],
        )
        if task.returncode == 0 and task.stdout.strip().isdigit():
            break
        time.sleep(0.5)
    if task is None or task.returncode or not task.stdout.strip().isdigit():
        raise RuntimeError("Could not identify the owned Airflow task for browser recovery")
    task_pid = task.stdout.strip()
    stopped = docker_command(
        docker,
        [
            "exec",
            scheduler,
            "/home/airflow/.local/bin/python",
            "-c",
            f"import os; os.kill({int(task_pid)}, 9)",
        ],
    )
    if stopped.returncode:
        raise RuntimeError("Could not terminate the execution-owned recovery task")
    process_check = docker_command(
        docker,
        [
            "exec",
            scheduler,
            "/home/airflow/.local/bin/python",
            "-c",
            (
                "from pathlib import Path; "
                f"p=Path('/proc/{task_pid}/stat'); "
                "fields=p.read_text().split(') ',1)[1].split() if p.exists() else []; "
                "assert not fields or fields[0] in ('Z','X')"
            ),
        ],
    )
    if process_check.returncode:
        raise RuntimeError("The persisted browser recovery owner is still live")
    run_query = (
        f"select state from dag_run where dag_id='dataris_application_bronze' "  # noqa: S608
        f"and run_id='{run_id}'"
    )
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS * 2
    while time.monotonic() < deadline:
        current = docker_command(
            docker,
            [
                "exec",
                "-i",
                f"{project}-airflow-postgres-1",
                "psql",
                "-U",
                "airflow_verify",
                "-d",
                "airflow",
                "-Atc",
                run_query,
            ],
        )
        if current.returncode == 0 and current.stdout.strip() == "failed":
            break
        time.sleep(1)
    else:
        raise RuntimeError("Terminated browser recovery Airflow attempt did not settle failed")
    reconcile_status, reconcile = application_api_response(
        docker, project, "POST", endpoint + f"/{operation_id}/reconcile", fixture, {}
    )
    if reconcile_status != 200 or reconcile.get("state") != "recoverable":
        raise RuntimeError(f"Browser recovery fixture was not eligible: {reconcile}")
    (storage / "bronze-gate-mode").unlink(missing_ok=True)
    (storage / "bronze-gate-operation").unlink(missing_ok=True)
    browser_operations = fixture["browser_operations"]
    if not isinstance(browser_operations, list):
        raise RuntimeError("Browser operation identity list is missing")
    browser_operations.append(operation_id)
    return {"operation_id": operation_id, "attempt": "1", "airflow_run_id": run_id}


def application_api_request(
    docker: str,
    project: str,
    method: str,
    path: str,
    fixture: Mapping[str, object],
    body: dict | None = None,
) -> dict:
    """Use a persisted synthetic application session against the isolated API."""
    script = (
        "import json,urllib.request; "
        f"base='http://127.0.0.1:8000{path}'; "
        f"payload={json.dumps(body) if body is not None else 'None'}; "
        f"headers={{'Content-Type':'application/json','Cookie':'dataris_session={fixture['session']}; dataris_csrf={fixture['csrf']}','X-CSRF-Token':'{fixture['csrf']}'}}; "  # noqa: E501
        f"req=urllib.request.Request(base,data=json.dumps(payload).encode() if payload is not None else None,headers=headers,method={json.dumps(method)}); "  # noqa: E501
        "print(urllib.request.urlopen(req,timeout=8).read().decode())"
    )
    result = docker_command(
        docker,
        ["exec", f"{project}-application-api-1", "python", "-c", script],
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError(f"Application API {method} {path} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def application_api_response(
    docker: str,
    project: str,
    method: str,
    path: str,
    fixture: Mapping[str, object],
    body: dict | None = None,
) -> tuple[int, dict]:
    """Return the authenticated API status and JSON body, including expected denials."""
    script = f"""import json
import urllib.error
import urllib.request
base = {json.dumps(f"http://127.0.0.1:8000{path}")}
payload = {json.dumps(body) if body is not None else "None"}
headers = {{
    'Content-Type': 'application/json',
    'Cookie': {json.dumps(f"dataris_session={fixture['session']}; dataris_csrf={fixture['csrf']}")},
    'X-CSRF-Token': {json.dumps(fixture["csrf"])},
}}
request = urllib.request.Request(
    base,
    data=json.dumps(payload).encode() if payload is not None else None,
    headers=headers,
    method={json.dumps(method)},
)
try:
    response = urllib.request.urlopen(request, timeout=8)
    status = response.status
    raw = response.read().decode()
except urllib.error.HTTPError as error:
    status = error.code
    raw = error.read().decode()
print(json.dumps({{'status': status, 'body': json.loads(raw) if raw else {{}}}}))
"""
    result = docker_command(
        docker,
        ["exec", f"{project}-application-api-1", "python", "-c", script],
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError(f"Application API {method} {path} failed: {result.stderr.strip()}")
    response = json.loads(result.stdout)
    return int(response["status"]), response["body"]


def wait_for_managed_operation(
    docker: str,
    project: str,
    fixture: Mapping[str, object],
    operation_id: str,
    *,
    timeout: int = 180,
) -> dict:
    endpoint = (
        f"/api/v1/workspaces/{fixture['workspace_id']}/projects/"
        f"{fixture['project_id']}/operations/{operation_id}"
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        observed = application_api_request(docker, project, "GET", endpoint, fixture)
        if observed.get("status") in {"succeeded", "failed", "cancelled"}:
            return observed
        time.sleep(2)
    raise RuntimeError(f"Managed Airflow operation timed out: {operation_id}")


def control_transfer_fixture(
    docker: str,
    project: str,
    failures: int | None = None,
    *,
    action: str = "history",
    env_file: Path | None = None,
) -> dict:
    """Control the execution-owned synthetic transfer service from its container network."""
    if action not in {
        "fail",
        "succeed",
        "history",
        "reset",
        "pause",
        "release",
        "state",
        "interrupt",
    }:
        raise ValueError(f"Unsupported transfer fixture action: {action}")
    method = "POST" if action in {"fail", "interrupt"} else "GET"
    body = {"failures": failures} if action in {"fail", "interrupt"} else None
    script = f"""import json,urllib.request
url='http://synthetic-http-fixture:8765/__verify/{action}'
data=json.dumps({json.dumps(body)}).encode() if {json.dumps(method)}=='POST' else None
headers={{'X-Verify-Control':os.environ['VERIFY_FIXTURE_CONTROL_TOKEN']}}
request=urllib.request.Request(url,data=data,headers=headers,method={json.dumps(method)})
print(urllib.request.urlopen(request,timeout=5).read().decode())
"""
    if env_file is None:
        raise ValueError("An execution environment file is required for fixture control")
    token = next(
        (
            line.partition("=")[2]
            for line in env_file.read_text(encoding="utf-8").splitlines()
            if line.startswith("VERIFY_FIXTURE_CONTROL_TOKEN=")
        ),
        "",
    )
    if not token:
        raise RuntimeError("Execution fixture control credential is missing")
    result = docker_command(
        docker,
        [
            "exec",
            "-e",
            f"VERIFY_FIXTURE_CONTROL_TOKEN={token}",
            f"{project}-application-api-1",
            "python",
            "-c",
            "import os\n" + script,
        ],
        timeout=15,
    )
    if result.returncode:
        raise RuntimeError(f"Transfer fixture {action} control failed: {result.stderr.strip()}")
    response = json.loads(result.stdout)
    if not isinstance(response, dict):
        raise RuntimeError(f"Transfer fixture {action} returned invalid JSON")
    return response


def stream_command(
    command: list[str], *, cwd: Path = ROOT, timeout: int = 900
) -> subprocess.CompletedProcess[str]:
    """Stream child output live while retaining complete output and final status."""
    process = subprocess.Popen(
        command,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    if process.stdout is None or process.stderr is None:
        process.kill()
        raise RuntimeError("Verification process output pipe was not created")
    output_error: OSError | None = None

    def consume(pipe, lines: list[str], output_stream) -> None:
        nonlocal output_error
        try:
            for line in pipe:
                lines.append(line)
                print(line, end="", flush=True, file=output_stream)
        except OSError as error:
            output_error = error

    readers = [
        threading.Thread(
            target=consume, args=(process.stdout, stdout_lines, sys.stdout), daemon=True
        ),
        threading.Thread(
            target=consume, args=(process.stderr, stderr_lines, sys.stderr), daemon=True
        ),
    ]
    for reader in readers:
        reader.start()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        for reader in readers:
            reader.join(timeout=5)
        raise
    for reader in readers:
        reader.join(timeout=5)
    if any(reader.is_alive() for reader in readers):
        raise RuntimeError("Verification process output reader did not finish")
    if output_error is not None:
        raise RuntimeError(f"Could not capture verification process output: {output_error}")
    return subprocess.CompletedProcess(
        command, process.returncode, "".join(stdout_lines), "".join(stderr_lines)
    )


def persist_sanitized_evidence(
    execution_id: str, payload: Mapping[str, object], *, task_id: str = "101"
) -> Path:
    """Write sanitized run evidence under the permanent evidence directory."""
    evidence_directory = ROOT / "docs" / "evidence"
    evidence_directory.mkdir(parents=True, exist_ok=True)
    path = evidence_directory / f"dtr-{task_id}-{execution_id[:12]}.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)
    return path


def submit_verifier_crawl(docker: str, project: str, fixture: Mapping[str, object]) -> dict:
    """Use the production crawl workflow function under verifier-only transport policy."""
    script = f"""import json,sys
sys.path.insert(0,"/app/apps/api")
from types import SimpleNamespace
from uuid import UUID
from starlette.requests import Request
from dataris_api.operations import CrawlSubmission,submit_crawl_for_test
from dataris_api.main import app,_load_database_engine
from dataris_api.config import ApplicationSettings
from dataris_api.identity import digest
from dataris_api import operations
from dataris.network_security import verifier_fixture_url_validator
operations.validate_public_url=verifier_fixture_url_validator
scope={{"type":"http","method":"POST","path":"/","headers":[
 (b"cookie",({json.dumps(f"dataris_csrf={fixture['csrf']}")}).encode()),
 (b"x-csrf-token",({json.dumps(str(fixture["csrf"]))}).encode())],"app":app}}
request=Request(scope)
app.state.engine=_load_database_engine(ApplicationSettings.from_environment())
app.state.settings=ApplicationSettings.from_environment()
request.state.session={{"user_id":UUID({json.dumps(str(fixture["user_id"]))}),
 "csrf_hash":digest({json.dumps(str(fixture["csrf"]))})}}
body=CrawlSubmission(source_id=UUID({json.dumps(str(fixture["source_id"]))}),
 seed_urls=["http://synthetic-http-fixture:8765/crawl/"],
 allowed_domains=["synthetic-http-fixture"],max_depth=2,max_requests=10,obey_robots_txt=True)
print(json.dumps(submit_crawl_for_test(UUID({json.dumps(str(fixture["workspace_id"]))}),
 UUID({json.dumps(str(fixture["project_id"]))}),body,request),default=str))"""
    result = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", script], timeout=30
    )
    if result.returncode:
        raise RuntimeError(f"Managed crawl dispatch failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def run_managed_acquisition_scenario(
    docker: str,
    project: str,
    scheduler: str,
    fixture: Mapping[str, object],
    scenario: str,
) -> dict:
    """Run and inspect one isolated managed acquisition DAG end to end."""
    base = f"/api/v1/workspaces/{fixture['workspace_id']}/projects/{fixture['project_id']}"
    dag = {
        "managed-url-acquisition": "dataris_application_url",
        "managed-api-acquisition": "dataris_application_api",
        "crawl-acquisition-handoff": "dataris_application_crawl",
    }[scenario]
    unpaused = docker_command(docker, ["exec", scheduler, "airflow", "dags", "unpause", dag])
    if unpaused.returncode:
        raise RuntimeError(f"Could not unpause {dag}: {unpaused.stderr.strip()}")
    if scenario == "crawl-acquisition-handoff":
        operation = submit_verifier_crawl(docker, project, fixture)
        crawl_run_id = operation["run_id"]
        operation_id = operation["operation_id"]
        observed = wait_for_managed_operation(docker, project, fixture, operation_id)
        if observed.get("status") != "succeeded":
            raise RuntimeError(f"Managed crawl failed: {observed}")
        candidates = application_api_request(
            docker, project, "GET", base + "/crawls/candidates?limit=100", fixture
        ).get("items", [])
        selected = next(
            (
                row
                for row in candidates
                if row.get("run_id") == crawl_run_id and row.get("resource_type") == "download"
            ),
            None,
        )
        if selected is None:
            raise RuntimeError("Managed crawl persisted no download candidate")
        application_api_request(
            docker,
            project,
            "POST",
            base + "/crawls/candidates/select",
            fixture,
            {"candidate_ids": [selected["id"]]},
        )
        status, next_operation = application_api_response(
            docker,
            project,
            "POST",
            base + "/crawls/candidates/acquire-url",
            fixture,
            {"candidate_id": selected["id"], "dataset_id": fixture["dataset_id"]},
        )
        if status != 202:
            raise RuntimeError(
                f"Selected crawl candidate did not dispatch URL acquisition: {status}"
            )
        operation_id = next_operation["operation_id"]
        observed = wait_for_managed_operation(docker, project, fixture, operation_id)
    elif scenario == "managed-url-acquisition":
        status, operation = application_api_response(
            docker,
            project,
            "POST",
            base + "/operations/url",
            fixture,
            {
                "dataset_id": fixture["dataset_id"],
                "source_id": fixture["source_id"],
                "url": "http://synthetic-http-fixture:8765/file.csv",
            },
        )
        if status != 202:
            raise RuntimeError(f"Managed URL submission failed: {status} {operation}")
        operation_id = operation["operation_id"]
        observed = wait_for_managed_operation(docker, project, fixture, operation_id)
    else:
        status, operation = application_api_response(
            docker,
            project,
            "POST",
            base + "/operations/api",
            fixture,
            {
                "dataset_id": fixture["dataset_id"],
                "source_id": fixture["source_id"],
                "endpoint": "http://synthetic-http-fixture:8765/api/page/1",
                "pagination": {"type": "next_link"},
                "record_path": "items",
                "max_pages": 5,
            },
        )
        if status != 202:
            raise RuntimeError(f"Managed API submission failed: {status} {operation}")
        operation_id = operation["operation_id"]
        observed = wait_for_managed_operation(docker, project, fixture, operation_id)
    if observed.get("status") != "succeeded":
        raise RuntimeError(f"Managed acquisition failed: {observed}")
    output_ids = observed.get("output_asset_ids")
    expected_outputs = 2 if scenario == "managed-api-acquisition" else 1
    if not isinstance(output_ids, list) or len(output_ids) != expected_outputs:
        raise RuntimeError(
            f"Managed acquisition persisted {len(output_ids or [])} assets; "
            f"expected {expected_outputs} for {scenario}"
        )
    if observed.get("quota_reservation_state") != "committed":
        raise RuntimeError(f"Managed acquisition quota was not committed: {observed}")
    print(f"Actual DAG {dag} succeeded for operation {operation_id}.")
    return observed


def run_acquisition_lifecycle_scenario(
    docker: str,
    project: str,
    fixture: Mapping[str, object],
    scenario: str,
    env_file: Path | None = None,
) -> dict:
    """Dispatch a lifecycle scenario through authenticated managed-operation APIs."""
    if scenario not in {
        "acquisition-recovery",
        "acquisition-cancellation",
        "acquisition-retry",
        "acquisition-duplicate",
        "acquisition-stale-owner",
        "acquisition-quota",
    }:
        raise ValueError(f"Unknown acquisition lifecycle scenario: {scenario}")
    base = f"/api/v1/workspaces/{fixture['workspace_id']}/projects/{fixture['project_id']}"
    transfer_url = "http://synthetic-http-fixture:8765/file.csv"
    unpaused = docker_command(
        docker,
        [
            "exec",
            f"{project}-airflow-scheduler-1",
            "airflow",
            "dags",
            "unpause",
            "dataris_application_url",
        ],
    )
    if unpaused.returncode:
        raise RuntimeError(f"Could not unpause managed URL DAG: {unpaused.stderr.strip()}")
    if scenario == "acquisition-recovery" and env_file is None:
        raise RuntimeError("An execution environment file is required for URL recovery")
    if scenario == "acquisition-recovery":
        control_transfer_fixture(docker, project, action="reset", env_file=env_file)
        control_transfer_fixture(
            docker,
            project,
            failures=4 * 1024 * 1024 + 128 * 1024,
            action="interrupt",
            env_file=env_file,
        )
    if scenario == "acquisition-cancellation":
        if env_file is None:
            raise RuntimeError("An execution environment file is required for cancellation")
        return run_acquisition_cancellation_scenario(
            docker, project, fixture, env_file, base, transfer_url
        )
    if scenario == "acquisition-stale-owner":
        if env_file is None:
            raise RuntimeError("An execution environment file is required for owner recovery")
        return run_acquisition_stale_owner_scenario(
            docker, project, fixture, env_file, base, transfer_url
        )
    if scenario == "acquisition-retry":
        control_transfer_fixture(docker, project, action="reset", env_file=env_file)
        control_transfer_fixture(docker, project, failures=20, action="fail", env_file=env_file)
    status, submitted = application_api_response(
        docker,
        project,
        "POST",
        base + "/operations/url",
        fixture,
        {
            "dataset_id": fixture["dataset_id"],
            "source_id": fixture["source_id"],
            "url": transfer_url,
        },
    )
    if status != 202 or not submitted.get("operation_id"):
        raise RuntimeError(f"Lifecycle dispatch failed for {scenario}: HTTP {status}")
    operation_id = str(submitted["operation_id"])
    checkpoints_query = f"""import json,sys,uuid
sys.path.insert(0,'/app/apps/api')
from sqlalchemy import select
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris.registry import acquisitions
e=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml('/run/config/database.yml')['database']))
with e.connect() as c:
 rows=c.execute(select(acquisitions.c.response_metadata,acquisitions.c.status).where(
  acquisitions.c.dataset_id==uuid.UUID({json.dumps(fixture["dataset_id"])}),
  acquisitions.c.requested_url=='http://synthetic-http-fixture:8765/file.csv'
 ).order_by(acquisitions.c.started_at)).mappings().all()
 print(json.dumps([
  {{'status':r['status'],'checkpoint':r['response_metadata'].get('http_checkpoint')}}
  for r in rows
 ],default=str))
e.dispose()
"""  # noqa: S608 - values are encoded UUID and fixed URL literals.
    if scenario == "acquisition-recovery":
        deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
        checkpoint_rows: list[dict[str, object]] = []
        while time.monotonic() < deadline:
            checkpoint_result = docker_command(
                docker,
                ["exec", f"{project}-application-api-1", "python", "-c", checkpoints_query],
            )
            checkpoint_rows = (
                json.loads(checkpoint_result.stdout) if checkpoint_result.returncode == 0 else []
            )
            if any(
                isinstance(row.get("checkpoint"), dict) and row["checkpoint"].get("offset", 0) > 0
                for row in checkpoint_rows
            ):
                break
            time.sleep(0.25)
        else:
            raise RuntimeError(
                f"Managed URL did not persist a transfer checkpoint: {checkpoint_rows}"
            )
        control_transfer_fixture(docker, project, action="succeed", env_file=env_file)
        control_transfer_fixture(docker, project, action="release", env_file=env_file)
        first = wait_for_managed_operation(docker, project, fixture, operation_id)
        if first.get("status") != "succeeded":
            raise RuntimeError(f"Interrupted acquisition attempt did not settle: {first}")
        observed = first
    else:
        observed = wait_for_managed_operation(docker, project, fixture, operation_id)
    transfer_history = control_transfer_fixture(
        docker, project, action="history", env_file=env_file
    ).get("history")
    checkpoint_result = docker_command(
        docker,
        ["exec", f"{project}-application-api-1", "python", "-c", checkpoints_query],
    )
    checkpoint_rows = (
        json.loads(checkpoint_result.stdout) if checkpoint_result.returncode == 0 else []
    )
    if (
        not any(
            isinstance(row.get("checkpoint"), dict) and row["checkpoint"].get("offset", 0) > 0
            for row in checkpoint_rows
        )
        or not isinstance(transfer_history, list)
        or not any(
            isinstance(item, dict) and item.get("range") and item.get("range") != ""
            for item in transfer_history
        )
    ):
        raise RuntimeError(
            f"Managed recovery lacks durable checkpoint or resumed Range request: "
            f"{checkpoint_rows}, {transfer_history}"
        )
    if scenario == "acquisition-recovery":
        durable_offsets = [
            row["checkpoint"]["offset"]
            for row in checkpoint_rows
            if isinstance(row.get("checkpoint"), dict)
            and isinstance(row["checkpoint"].get("offset"), int)
            and row["checkpoint"]["offset"] > 0
        ]
        resumed_requests = [
            item for item in transfer_history if isinstance(item, dict) and item.get("range")
        ]
        if (
            not durable_offsets
            or not resumed_requests
            or resumed_requests[-1].get("range") != f"bytes={durable_offsets[-1]}-"
            or not isinstance(resumed_requests[-1].get("bytes"), int)
            or resumed_requests[-1]["bytes"] >= 4_718_592
        ):
            raise RuntimeError(
                "Managed recovery did not continue from durable bytes: "
                f"checkpoints={checkpoint_rows}, requests={transfer_history}"
            )
    duplicate_replay: dict[str, object] | None = None
    if scenario == "acquisition-retry":
        failure_history = control_transfer_fixture(
            docker, project, action="history", env_file=env_file
        ).get("history")
        if observed.get("status") != "failed" or not isinstance(observed.get("failure"), dict):
            raise RuntimeError(
                f"Controlled original acquisition did not fail authoritatively: {observed}"
            )
        if (
            not isinstance(failure_history, list)
            or not failure_history
            or any(
                not isinstance(item, dict) or item.get("status") != 503 for item in failure_history
            )
        ):
            raise RuntimeError(
                f"Fixture history does not prove controlled failure: {failure_history}"
            )
        if observed.get("failure", {}).get("category") != "url_acquisition_failed":
            raise RuntimeError(f"Failed acquisition has no sanitized failure category: {observed}")
        if observed.get("output_asset_ids"):
            raise RuntimeError("Failed acquisition unexpectedly committed an output asset")
        if observed.get("quota_reservation_state") not in {None, "released"}:
            raise RuntimeError(
                "Failed acquisition incorrectly settled quota: "
                f"{observed.get('quota_reservation_state')}"
            )
        retry_path = base + f"/operations/{operation_id}/retry"
        if "retry" not in observed.get("available_actions", []):
            raise RuntimeError(f"Application did not permit retry of failed operation: {observed}")
        control_transfer_fixture(docker, project, action="succeed", env_file=env_file)
        status, retry = application_api_response(docker, project, "POST", retry_path, fixture, {})
        if status != 202 or retry.get("attempt") != observed.get("attempt", 0) + 1:
            raise RuntimeError(
                f"Supported application retry was not accepted: HTTP {status} {retry}"
            )
        observed = wait_for_managed_operation(docker, project, fixture, operation_id)
        success_history = control_transfer_fixture(
            docker, project, action="history", env_file=env_file
        ).get("history")
        if not isinstance(success_history, list) or not any(
            isinstance(item, dict) and item.get("status") == 200 and item.get("bytes", 0) > 0
            for item in success_history
        ):
            raise RuntimeError(
                f"Fixture history lacks successful retried transfer: {success_history}"
            )
        if observed.get("attempt") != retry.get("attempt"):
            raise RuntimeError(f"Successful operation does not reflect retry attempt: {observed}")
    elif scenario == "acquisition-duplicate":
        if observed.get("status") != "succeeded":
            raise RuntimeError(f"Original operation did not succeed before replay: {observed}")
        replay_status, replay = application_api_response(
            docker,
            project,
            "POST",
            base + f"/operations/{operation_id}/retry",
            fixture,
            {},
        )
        after_replay = application_api_request(
            docker, project, "GET", base + f"/operations/{operation_id}", fixture
        )
        if replay_status != 409 or after_replay.get("output_asset_ids") != observed.get(
            "output_asset_ids"
        ):
            raise RuntimeError(
                f"Duplicate terminal replay changed authoritative operation: "
                f"HTTP {replay_status} {replay}; {after_replay}"
            )
        persisted = docker_command(
            docker,
            [
                "exec",
                f"{project}-application-api-1",
                "python",
                "-c",
                (
                    "import json,sys; sys.path.insert(0,'/app/apps/api'); "
                    "from sqlalchemy import select; "
                    "from dataris.configuration import load_yaml; "
                    "from dataris.database import DatabaseSettings,create_postgres_engine; "
                    "from dataris.registry import project_storage_reservations; "
                    "e=create_postgres_engine(DatabaseSettings.from_mapping("
                    "load_yaml('/run/config/database.yml')['database'])); "
                    f"r=e.connect().execute(select(project_storage_reservations).where("
                    "project_storage_reservations.c.operation_id=="
                    f"{json.dumps(operation_id)})).mappings().all(); "
                    "print(json.dumps([{'state':x['state'],"
                    "'actual_bytes':x['actual_bytes']} for x in r])); "
                    "e.dispose()"
                ),
            ],
        )
        reservations = json.loads(persisted.stdout) if persisted.returncode == 0 else None
        if (
            not isinstance(reservations, list)
            or len(reservations) != 1
            or reservations[0]["state"] != "committed"
        ):
            raise RuntimeError(f"Duplicate replay changed quota settlement: {reservations}")
        duplicate_replay = {"http_status": replay_status, "body": replay}
        observed = after_replay
    if observed.get("status") != "succeeded":
        raise RuntimeError(
            f"{scenario} ended in {observed.get('status')!r}; required lifecycle controls "
            "were not established by this execution"
        )
    output_ids = observed.get("output_asset_ids")
    if not isinstance(output_ids, list) or len(output_ids) != 1:
        raise RuntimeError(f"{scenario} did not register exactly one output asset")
    if observed.get("quota_reservation_state") != "committed":
        raise RuntimeError(f"{scenario} quota settlement is not committed")
    transfer_history = (
        control_transfer_fixture(docker, project, action="history", env_file=env_file).get(
            "history"
        )
        if scenario in {"acquisition-retry", "acquisition-recovery"}
        else None
    )
    integrity = None
    quota = None
    if scenario == "acquisition-retry":
        if (
            not isinstance(observed.get("attempt_history"), list)
            or len(observed["attempt_history"]) < 2
        ):
            raise RuntimeError(
                f"Retry attempt history is missing: {observed.get('attempt_history')}"
            )
        query = f"""import json,sys,uuid
sys.path.insert(0,'/app/apps/api')
from sqlalchemy import select
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris.registry import assets,asset_locations,project_storage_reservations
e=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml('/run/config/database.yml')['database']))
with e.connect() as c:
 a=c.execute(select(assets).where(assets.c.id==uuid.UUID({json.dumps(output_ids[0])}))).mappings().one()
 l=c.execute(select(asset_locations).where(asset_locations.c.asset_id==a['id'])).mappings().one()
 r=c.execute(select(project_storage_reservations).where(project_storage_reservations.c.operation_id=={json.dumps(operation_id)})).mappings().all()
 asset={{'id':str(a['id']),'state':a['state'],'byte_size':a['byte_size'],
  'integrity':a['integrity']}}
 reservations=[{{'state':x['state'],'actual_bytes':x['actual_bytes']}} for x in r]
 print(json.dumps({{'asset':asset,'location':dict(l),'reservations':reservations}},default=str))
e.dispose()
        """  # noqa: S608 - interpolated values are encoded UUID literals.
        readback = docker_command(
            docker, ["exec", f"{project}-application-api-1", "python", "-c", query]
        )
        if readback.returncode:
            raise RuntimeError(
                f"Could not inspect retry asset and quota: {readback.stderr.strip()}"
            )
        persisted = json.loads(readback.stdout)
        root_query = f"""import json,sys,uuid
sys.path.insert(0,'/app/apps/api')
from sqlalchemy import select
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris.registry import storage_roots
e=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml('/run/config/database.yml')['database']))
with e.connect() as c:
 root=c.execute(select(storage_roots.c.configuration).where(
  storage_roots.c.id==uuid.UUID({json.dumps(persisted["location"]["storage_id"])}))).scalar_one()
 print(json.dumps(root))
e.dispose()
        """  # noqa: S608 - interpolated value is an encoded UUID literal.
        root_result = docker_command(
            docker, ["exec", f"{project}-application-api-1", "python", "-c", root_query]
        )
        if root_result.returncode:
            raise RuntimeError(
                f"Could not resolve output storage root: {root_result.stderr.strip()}"
            )
        root_config = json.loads(root_result.stdout)
        root_path = Path(
            urllib.parse.unquote(urllib.parse.urlsplit(root_config["root"]["uri"]).path)
        )
        output_path = root_path / str(persisted["location"]["relative_path"])
        physical = docker_command(
            docker,
            [
                "exec",
                "-w",
                "/",
                f"{project}-airflow-scheduler-1",
                "python",
                "-c",
                (
                    "from pathlib import Path; import hashlib,json; "
                    f"p=Path({json.dumps(output_path.as_posix())}); b=p.read_bytes(); "
                    "print(json.dumps({'size':len(b),'sha256':hashlib.sha256(b).hexdigest()}))"
                ),
            ],
        )
        if physical.returncode:
            raise RuntimeError(f"Could not read retried physical output: {physical.stderr.strip()}")
        integrity = json.loads(physical.stdout)
        expected = hashlib.sha256(b"synthetic,dataris\nmanaged,acquisition\n").hexdigest()
        reservations = persisted["reservations"]
        if (
            persisted["asset"]["state"] != "finalized"
            or persisted["asset"]["byte_size"] != integrity["size"]
            or persisted["asset"]["integrity"].get("observed_sha256") != expected
            or integrity["sha256"] != expected
            or len(reservations) != 1
            or reservations[0]["state"] != "committed"
            or reservations[0]["actual_bytes"] != integrity["size"]
        ):
            raise RuntimeError(
                "Retry asset integrity or exactly-once quota assertion failed: "
                f"{persisted}, {integrity}"
            )
        quota = reservations
    evidence = {
        "scenario": scenario,
        "operation_id": operation_id,
        "attempt_history": observed.get("attempt_history"),
        "checkpoint_observations": checkpoint_rows if scenario == "acquisition-recovery" else None,
        "transfer_request_history": transfer_history,
        "asset_count": len(output_ids),
        "output_asset_ids": output_ids,
        "quota_reservation_state": observed.get("quota_reservation_state"),
        "terminal_status": observed.get("status"),
        "duplicate_replay": duplicate_replay,
        "fixture_history": transfer_history,
        "asset_integrity": integrity,
        "quota_reservations": quota,
        "assertions": {"terminal_success": True, "single_asset": True, "quota_committed": True},
    }
    required_evidence = [evidence["attempt_history"]]
    if scenario == "acquisition-recovery":
        required_evidence.append(evidence["checkpoint_observations"])
    if any(value is None for value in required_evidence):
        raise RuntimeError(f"{scenario} authoritative lifecycle evidence is incomplete")
    print(json.dumps(evidence, sort_keys=True), flush=True)
    return evidence


def run_acquisition_cancellation_scenario(
    docker: str,
    project: str,
    fixture: Mapping[str, object],
    env_file: Path,
    base: str,
    transfer_url: str,
) -> dict[str, object]:
    """Cancel a real URL transfer while the verifier fixture holds its response."""
    control_transfer_fixture(docker, project, action="reset", env_file=env_file)
    control_transfer_fixture(docker, project, action="pause", env_file=env_file)
    status, submitted = application_api_response(
        docker,
        project,
        "POST",
        base + "/operations/url",
        fixture,
        {
            "dataset_id": fixture["dataset_id"],
            "source_id": fixture["source_id"],
            "url": transfer_url,
        },
    )
    if status != 202 or not submitted.get("operation_id"):
        raise RuntimeError(f"Active cancellation dispatch failed: HTTP {status} {submitted}")
    operation_id = str(submitted["operation_id"])
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
    state: dict[str, object] = {}
    while time.monotonic() < deadline:
        state = control_transfer_fixture(docker, project, action="state", env_file=env_file)
        if state.get("paused") is True and state.get("active") is True:
            break
        time.sleep(0.25)
    else:
        raise RuntimeError(f"URL transfer did not reach the controlled active gate: {state}")
    endpoint = base + f"/operations/{operation_id}"
    cancellation = application_api_request(docker, project, "POST", endpoint + "/cancel", fixture)
    if cancellation.get("status") != "running" or not cancellation.get("cancellation_requested"):
        raise RuntimeError(f"Supported cancellation was not recorded while running: {cancellation}")
    control_transfer_fixture(docker, project, action="release", env_file=env_file)
    observed = wait_for_managed_operation(docker, project, fixture, operation_id)
    if observed.get("status") != "cancelled" or observed.get("output_asset_ids"):
        raise RuntimeError(f"Cancelled transfer published or did not settle cancelled: {observed}")
    reservation_state = observed.get("quota_reservation_state")
    if reservation_state != "released":
        raise RuntimeError(f"Cancelled transfer reservation was not released: {observed}")
    query = f"""import json,sys,uuid
sys.path.insert(0,'/app/apps/api')
from sqlalchemy import select
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris.registry import application_operations,project_storage_reservations
e=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml('/run/config/database.yml')['database']))
with e.connect() as c:
 op=c.execute(select(application_operations).where(
  application_operations.c.id==uuid.UUID({json.dumps(operation_id)}))).mappings().one()
 rs=c.execute(select(project_storage_reservations).where(
  project_storage_reservations.c.operation_id=={json.dumps(operation_id)})).mappings().all()
 print(json.dumps({{'status':op['status'],'output_asset_ids':op['output_asset_ids'],
  'reservations':[{{'state':r['state'],'actual_bytes':r['actual_bytes']}} for r in rs]}}))
e.dispose()
"""  # noqa: S608 - operation identity is an encoded UUID literal.
    readback = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", query]
    )
    if readback.returncode:
        raise RuntimeError(
            f"Could not inspect cancelled transfer settlement: {readback.stderr.strip()}"
        )
    persisted = json.loads(readback.stdout)
    if (
        persisted["status"] != "cancelled"
        or persisted["output_asset_ids"]
        or len(persisted["reservations"]) != 1
        or persisted["reservations"][0]["state"] != "released"
    ):
        raise RuntimeError(f"Cancelled transfer persistence mismatch: {persisted}")
    return {
        "scenario": "acquisition-cancellation",
        "operation_id": operation_id,
        "active_transfer_observed": True,
        "cancellation_requested": True,
        "terminal_status": persisted["status"],
        "output_asset_ids": persisted["output_asset_ids"],
        "quota_reservations": persisted["reservations"],
        "assertions": {
            "worker_terminal": True,
            "no_publication": True,
            "reservation_released": True,
        },
    }


def run_acquisition_stale_owner_scenario(
    docker: str,
    project: str,
    fixture: Mapping[str, object],
    env_file: Path,
    base: str,
    transfer_url: str,
) -> dict[str, object]:
    """Fence a paused URL worker, reconcile its termination, and recover as attempt 2."""
    control_transfer_fixture(docker, project, action="reset", env_file=env_file)
    control_transfer_fixture(docker, project, action="pause", env_file=env_file)
    status, submitted = application_api_response(
        docker,
        project,
        "POST",
        base + "/operations/url",
        fixture,
        {
            "dataset_id": fixture["dataset_id"],
            "source_id": fixture["source_id"],
            "url": transfer_url,
        },
    )
    if status != 202 or not submitted.get("operation_id"):
        raise RuntimeError(f"Stale-owner setup dispatch failed: HTTP {status} {submitted}")
    operation_id = str(submitted["operation_id"])
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
    transfer_state: dict[str, object] = {}
    while time.monotonic() < deadline:
        transfer_state = control_transfer_fixture(
            docker, project, action="state", env_file=env_file
        )
        if transfer_state.get("paused") is True and transfer_state.get("active") is True:
            break
        time.sleep(0.25)
    else:
        raise RuntimeError(f"Stale-owner transfer did not reach active gate: {transfer_state}")
    replace_owner = f"""import json,sys,uuid
sys.path.insert(0,'/app/apps/api')
from sqlalchemy import update
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris.execution_owner import current_process_owner
from dataris.registry import application_operations
e=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml('/run/config/database.yml')['database']))
owner=current_process_owner()
with e.begin() as c:
 changed=c.execute(update(application_operations).where(
  application_operations.c.id==uuid.UUID({json.dumps(operation_id)}),
  application_operations.c.status=='running').values(
   owner_host=owner.host_id,owner_boot_id=owner.boot_id,owner_pid=owner.pid,
   owner_started_at=owner.process_started_at))
 print(json.dumps({{'replaced':changed.rowcount==1,'owner_host':owner.host_id,
  'owner_boot_id':owner.boot_id,'owner_pid':owner.pid}}))
e.dispose()
"""
    replaced = docker_command(
        docker,
        ["exec", f"{project}-application-api-1", "python", "-c", replace_owner],
    )
    if replaced.returncode or not json.loads(replaced.stdout).get("replaced"):
        raise RuntimeError(f"Could not replace URL owner: {replaced.stderr.strip()}")
    control_transfer_fixture(docker, project, action="release", env_file=env_file)
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
    reconcile_status = 0
    reconcile: dict[str, object] = {}
    while time.monotonic() < deadline:
        reconcile_status, reconcile = application_api_response(
            docker,
            project,
            "POST",
            base + f"/operations/{operation_id}/reconcile",
            fixture,
            {},
        )
        if reconcile_status == 200 and reconcile.get("state") == "recoverable":
            break
        time.sleep(1)
    else:
        raise RuntimeError(
            f"Stale attempt was not fenced and reconciled: {reconcile_status} {reconcile}"
        )
    before_retry = application_api_request(
        docker, project, "GET", base + f"/operations/{operation_id}", fixture
    )
    if before_retry.get("status") != "failed" or before_retry.get("output_asset_ids"):
        raise RuntimeError(f"Stale owner altered authoritative result: {before_retry}")
    status, retry = application_api_response(
        docker,
        project,
        "POST",
        base + f"/operations/{operation_id}/retry",
        fixture,
        {},
    )
    if status != 202 or retry.get("attempt") != 2:
        raise RuntimeError(f"Valid-owner retry was not accepted: HTTP {status} {retry}")
    final = wait_for_managed_operation(docker, project, fixture, operation_id)
    if final.get("status") != "succeeded" or len(final.get("output_asset_ids", [])) != 1:
        raise RuntimeError(f"Valid-owner retry did not settle once: {final}")
    if final.get("quota_reservation_state") != "committed":
        raise RuntimeError(f"Valid-owner retry quota did not commit: {final}")
    return {
        "scenario": "acquisition-stale-owner",
        "operation_id": operation_id,
        "active_transfer_observed": True,
        "ownership_replaced": True,
        "stale_attempt_reconcile": reconcile,
        "stale_attempt_terminal_state": before_retry.get("status"),
        "valid_owner_retry_attempt": retry.get("attempt"),
        "terminal_status": final.get("status"),
        "output_asset_ids": final.get("output_asset_ids"),
        "quota_reservation_state": final.get("quota_reservation_state"),
        "assertions": {
            "stale_owner_rejected": True,
            "no_stale_publication": True,
            "valid_owner_recovered": True,
            "quota_committed_once": True,
        },
    }


def browser_acceptance(
    docker: str,
    project: str,
    directory: Path,
    env_file: Path,
    fixture: Mapping[str, object],
) -> bool:
    """Build and run the optional synthetic OIDC journey against owned services."""
    docker_path = shutil.which("docker")
    if docker_path is None:
        raise RuntimeError("Docker is required for browser acceptance")
    docker = docker_path
    browser_operations = fixture.get("browser_operations")
    if not isinstance(browser_operations, list) or not browser_operations:
        raise RuntimeError("No actual browser recovery operation was prepared")
    image_state = {
        "airflow": image_build_identity(docker, "dataris-airflow:3.4.0"),
        "api": image_build_identity(docker, "dataris-api:0.1.0"),
        "web": image_build_identity(docker, "dataris-web:0.1.0"),
        "airflow_source": airflow_source_identity(),
    }
    print(
        f"Browser image source identities before startup: {json.dumps(image_state, sort_keys=True)}"
    )
    if not airflow_image_matches_source(docker):
        print("Rebuilding stale dataris-airflow:3.4.0 from airflow/Dockerfile.", flush=True)
        built = build_airflow_image(docker)
        if built.returncode or not airflow_image_matches_source(docker):
            raise RuntimeError(
                f"Airflow image rebuild failed source identity: {built.stderr.strip()}"
            )
    if not airflow_api_image_ready(docker) or not airflow_api_source_matches(docker):
        print("Rebuilding stale dataris-api:0.1.0 from apps/api/Dockerfile.", flush=True)
        built = docker_command(
            docker,
            ["build", "--file", "apps/api/Dockerfile", "--tag", "dataris-api:0.1.0", "."],
            timeout=DOCKER_BUILD_TIMEOUT_SECONDS,
        )
        if (
            built.returncode
            or not airflow_api_image_ready(docker)
            or not airflow_api_source_matches(docker)
        ):
            raise RuntimeError(
                f"API image rebuild failed current-source validation: {built.stderr.strip()}"
            )
    frontend_root = ROOT / "apps" / "web"
    frontend_digest = hashlib.sha256()
    for path in sorted(frontend_root.rglob("*")):
        if path.is_file() and (
            "src" in path.parts
            or path.name
            in {
                "package.json",
                "package-lock.json",
                "Dockerfile",
                "vite.config.ts",
                "tsconfig.json",
            }
        ):
            frontend_digest.update(path.relative_to(frontend_root).as_posix().encode())
            frontend_digest.update(b"\0")
            frontend_digest.update(path.read_bytes())
            frontend_digest.update(b"\0")
    browser_image_stamp = directory / "web-source-identity"
    current_frontend_identity = frontend_digest.hexdigest()
    if (
        not browser_image_stamp.exists()
        or browser_image_stamp.read_text(encoding="utf-8") != current_frontend_identity
    ):
        print("Building dataris-web:0.1.0 from current frontend source.", flush=True)
        built = airflow_compose_command(
            docker,
            project,
            ["build", "browser-frontend"],
            env_file=env_file,
            timeout=DOCKER_BUILD_TIMEOUT_SECONDS,
        )
        if built.returncode:
            raise RuntimeError(f"Isolated frontend image build failed: {built.stderr.strip()}")
        browser_image_stamp.write_text(current_frontend_identity, encoding="utf-8")
    started = airflow_compose_command(
        docker,
        project,
        ["up", "-d", "--wait", "--wait-timeout", "180", "keycloak", "api", "browser-frontend"],
        env_file=env_file,
        timeout=240,
    )
    if started.returncode:
        raise RuntimeError(f"Browser service readiness failed: {started.stderr.strip()}")
    credentials = json.loads((directory / "browser.json").read_text(encoding="utf-8"))
    compose_container = f"{project}-api-1"
    for container in (compose_container, f"{project}-browser-frontend-1"):
        ownership = docker_command(
            docker,
            [
                "inspect",
                "--format",
                '{{index .Config.Labels "org.dataris.verify.execution"}}',
                container,
            ],
        )
        if ownership.returncode or ownership.stdout.strip() != os.environ["DATARIS_VERIFY_RUN_ID"]:
            raise RuntimeError(f"Browser container ownership check failed for {container}")
    node_environment = os.environ.copy()
    node_environment.update(
        DATARIS_VERIFY_WEB_ORIGIN=credentials["web_origin"],
        DATARIS_VERIFY_API_ORIGIN=credentials["api_origin"],
        DATARIS_VERIFY_KEYCLOAK_ORIGIN=credentials["keycloak_origin"],
        DATARIS_VERIFY_USERNAME=credentials["username"],
        DATARIS_VERIFY_PASSWORD=credentials["password"],
        DATARIS_VERIFY_SUBJECT=credentials["subject"],
        DATARIS_VERIFY_API_CONTAINER=compose_container,
        DATARIS_VERIFY_EXECUTION_ID=os.environ["DATARIS_VERIFY_RUN_ID"],
        DATARIS_VERIFY_USERNAME_UNAUTHORIZED=credentials["unauthorized_username"],
        DATARIS_VERIFY_PASSWORD_UNAUTHORIZED=credentials["unauthorized_password"],
        DATARIS_VERIFY_SUBJECT_UNAUTHORIZED=credentials["unauthorized_subject"],
        DATARIS_VERIFY_WORKSPACE_ID=str(fixture["workspace_id"]),
        DATARIS_VERIFY_PROJECT_ID=str(fixture["project_id"]),
        DATARIS_VERIFY_DATASET_ID=str(fixture["dataset_id"]),
        DATARIS_VERIFY_SOURCE_ID=str(fixture["source_id"]),
        DATARIS_VERIFY_ASSET_ID=str(fixture["asset_id"]),
        DATARIS_VERIFY_ARTIFACTS=str(ROOT / "apps" / "web" / "artifacts" / "r04c2b"),
        DATARIS_VERIFY_OTHER_PROJECT_ID=str(fixture["other_project_id"]),
        DATARIS_VERIFY_OTHER_WORKSPACE_ID=str(fixture["other_workspace_id"]),
        DATARIS_VERIFY_RECOVERY_OPERATION_ID=str(browser_operations[0]),
    )
    web_root = ROOT / "apps" / "web"
    npm = shutil.which("npm")
    if npm is None:
        raise RuntimeError("npm is required to run the isolated Playwright journey")
    npm_script = (
        "verify:recover"
        if os.environ.get("DATARIS_VERIFY_RECOVER_ONLY") == "1"
        else "verify:operations"
    )
    npm_command = [npm, "run", npm_script]
    if npm.lower().endswith((".cmd", ".bat")):
        node = shutil.which("node")
        npm_cli = Path(npm).resolve().parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if node is None or not npm_cli.is_file():
            raise RuntimeError(
                "Node.js and npm-cli.js are required for Windows browser verification"
            )
        npm_command = [node, str(npm_cli), "run", npm_script]
    try:
        result = subprocess.run(
            npm_command,
            cwd=web_root,
            env=node_environment,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"Isolated browser runner could not complete: {error}") from error
    if result.stdout:
        print(result.stdout.strip())
    if result.returncode:
        raise RuntimeError(
            f"Isolated browser journey failed: {result.stderr.strip() or result.stdout.strip()}"
        )
    return True


AIRFLOW_SCENARIOS = frozenset(
    {
        "probe",
        "orphan-recovery",
        "cooperative-cancellation",
        "forced-cancellation",
        "browser-operations",
        "recovery-fixture",
        "managed-bronze",
        "managed-silver",
        "managed-gold",
        "managed-pipeline",
        "managed-url-acquisition",
        "managed-api-acquisition",
        "crawl-acquisition-handoff",
        "acquisition-recovery",
        "acquisition-cancellation",
        "acquisition-retry",
        "acquisition-duplicate",
        "acquisition-stale-owner",
        "acquisition-quota",
    }
)


def registry_migration_head() -> str:
    """Resolve the repository's current Alembic head instead of pinning a revision."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    configuration = Config(str(ROOT / "src" / "dataris" / "migrations" / "alembic.ini"))
    head = ScriptDirectory.from_config(configuration).get_current_head()
    if head is None:
        raise RuntimeError("The registry migration graph has no current head")
    return head


def prepare_recovery_records(
    docker: str, project: str, fixture: Mapping[str, object]
) -> dict[str, str]:
    """Create a resumable upload session through the authenticated application API."""
    workspace_id = str(fixture["workspace_id"])
    project_id = str(fixture["project_id"])
    submitted = application_api_response(docker, project, "GET", "/api/v1/health", fixture, None)
    if submitted[0] != 200:
        raise RuntimeError("The recovery fixture application API is not ready")
    content = b"unfinished recovery upload\n"
    multipart = docker_command(
        docker,
        [
            "exec",
            f"{project}-application-api-1",
            "python",
            "-c",
            f"""import json,urllib.request,uuid,hashlib
boundary="----dataris-recovery-boundary"
fields={{"dataset_id":{json.dumps(str(fixture["dataset_id"]))},"filename":"pending.csv","expected_size":str({len(content)}),"expected_sha256":{json.dumps(hashlib.sha256(content).hexdigest())}}}
part_template=(
    f"--{{boundary}}\\r\\n"
    "Content-Disposition: form-data; name=\\\"{{key}}\\\"\\r\\n\\r\\n{{value}}\\r\\n"
)
body=b"".join(part_template.format(key=key,value=value).encode() for key,value in fields.items())
body+=f"--{{boundary}}--\\r\\n".encode()
cookie={json.dumps(f"dataris_session={fixture['session']}; dataris_csrf={fixture['csrf']}")}
headers={{
    "Content-Type":f"multipart/form-data; boundary={{boundary}}",
    "Cookie":cookie,
    "X-CSRF-Token":{json.dumps(str(fixture["csrf"]))},
}}
request=urllib.request.Request("http://127.0.0.1:8000/api/v1/workspaces/{workspace_id}/projects/{project_id}/acquisitions/upload-sessions",data=body,headers=headers,method="POST")
print(urllib.request.urlopen(request,timeout=10).read().decode())
""",
        ],
    )
    if multipart.returncode:
        raise RuntimeError(f"Upload session API failed: {multipart.stderr.strip()}")
    upload = json.loads(multipart.stdout)
    return {
        "upload_session_id": str(upload["id"]),
    }


def capture_recovery_fixture_manifest(
    docker: str, project: str, fixture: Mapping[str, object], directory: Path
) -> dict[str, object]:
    """Assert representative persisted state and capture portable restore comparisons."""
    project_id = str(fixture["project_id"])
    user_id = str(fixture["user_id"])
    script = f"""import hashlib,json,sys,uuid  # noqa: S608 - values are serialized UUID literals.
from pathlib import Path
from urllib.parse import unquote,urlsplit
sys.path.insert(0,"/app/apps/api")
from sqlalchemy import select
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings,create_postgres_engine
from dataris.registry import (
 application_operation_checkpoints,application_operations,application_upload_sessions,
 asset_locations,assets,processing_executions,project_storage_reservations,storage_roots,
)
from dataris_api.authorization import assignments,scoped_permissions
from dataris_api.identity import users,workspace_projects,workspaces
project_id=uuid.UUID({json.dumps(project_id)})
user_id=uuid.UUID({json.dumps(user_id)})
engine=create_postgres_engine(DatabaseSettings.from_mapping(load_yaml("/run/config/database.yml")["database"]))
with engine.connect() as connection:
 operations=connection.execute(
  select(application_operations).where(application_operations.c.project_id==project_id)
 ).mappings().all()
 checkpoints=connection.execute(
  select(application_operation_checkpoints).where(
   application_operation_checkpoints.c.operation_id.in_([row["id"] for row in operations])
  )
 ).mappings().all()
 reservations=connection.execute(
  select(project_storage_reservations).where(
   project_storage_reservations.c.project_id==project_id
  )
 ).mappings().all()
 uploads=connection.execute(
  select(application_upload_sessions).where(
   application_upload_sessions.c.project_id==project_id
  )
 ).mappings().all()
 expected_statuses={{row["status"] for row in operations}}
 if not {{"succeeded","cancelled"}}.issubset(expected_statuses):
  raise RuntimeError(f"Representative operation states missing: {{expected_statuses}}")
 if not checkpoints or not any(
  row["resume_eligible"] and row["verified_outputs"] for row in checkpoints
 ):
  raise RuntimeError("No durable committed resumable checkpoint exists")
 reservation_states={{row["state"] for row in reservations}}
 if not {{"committed","released","active"}}.issubset(reservation_states):
  raise RuntimeError(
   "Quota commitment, release, or upload reservation missing: "
   f"{{reservation_states}}"
  )
 if not uploads or not any(row["status"]=="active" for row in uploads):
  raise RuntimeError("No active upload session exists")
 execution_ids=[
  row["execution_id"] for row in operations if row["execution_id"] is not None
 ]
 executions=connection.execute(
  select(processing_executions).where(processing_executions.c.id.in_(execution_ids))
 ).mappings().all()
 output_ids=[uuid.UUID(str(asset_id)) for row in operations for asset_id in row["output_asset_ids"]]
 asset_ids=set(output_ids+[uuid.UUID({json.dumps(str(fixture["asset_id"]))})])
 asset_rows=connection.execute(select(assets).where(assets.c.id.in_(asset_ids))).mappings().all()
 location_rows=connection.execute(select(asset_locations).where(asset_locations.c.asset_id.in_(asset_ids))).mappings().all()
 locations={{row["id"]:row for row in location_rows}}
 storage_ids={{row["storage_id"] for row in location_rows}}
 roots=connection.execute(select(storage_roots).where(storage_roots.c.id.in_(storage_ids))).mappings().all()
 root_by_id={{row["id"]:row["configuration"] for row in roots}}
 file_checksums=[]
 for location in location_rows:
  uri=root_by_id[location["storage_id"]]["root"]["uri"]
  storage_path=Path(unquote(urlsplit(uri).path))
  content=(storage_path/location["relative_path"]).read_bytes()
  digest=hashlib.sha256(content).hexdigest()
  record=next(item for item in asset_rows if item["id"]==location["asset_id"])
  if (
   len(content)!=record["byte_size"]
   or record["integrity"].get("observed_sha256")!=digest
  ):
   raise RuntimeError(f"Registered asset content mismatch: {{record['id']}}")
  file_checksums.append({{
   "asset_id":str(record["id"]),
   "location_id":str(location["id"]),
   "bytes":len(content),
   "sha256":digest,
  }})
 permission_names=scoped_permissions(connection,user_id,"project",str(project_id))
 assigned=connection.execute(
  select(assignments).where(
   assignments.c.user_id==user_id,assignments.c.scope_id==str(project_id)
  )
 ).mappings().all()
 memberships=connection.execute(
  select(workspace_projects).where(workspace_projects.c.project_id==project_id)
 ).mappings().all()
 identity=connection.execute(
  select(users.c.id,users.c.issuer,users.c.subject,users.c.active)
  .where(users.c.id==user_id)
 ).mappings().one()
 if not permission_names or not assigned or not memberships:
  raise RuntimeError(
   "Persisted project authorization or identity records are missing: "
   f"permissions={{permission_names}}, assignments={{len(assigned)}}, "
   f"workspace_projects={{len(memberships)}}"
  )
 manifest={{
  "project_id":str(project_id),
  "counts":{{
   "operations":len(operations),
   "checkpoints":len(checkpoints),
   "processing_executions":len(executions),
   "reservations":len(reservations),
   "uploads":len(uploads),
   "assets":len(asset_rows),
   "locations":len(location_rows),
   "assignments":len(assigned),
   "workspace_projects":len(memberships),
  }},
  "operations":[{{
   "id":str(row["id"]),"status":row["status"],"attempt":row["attempt"],
   "execution_id":str(row["execution_id"]) if row["execution_id"] else None,
   "output_asset_ids":[str(item) for item in row["output_asset_ids"]],
   "airflow_run_id":row["airflow_run_id"],
  }} for row in operations],
  "checkpoints":[{{
   "id":str(row["id"]),"operation_id":str(row["operation_id"]),
   "attempt":row["attempt"],"stage":row["stage"],"fingerprint":row["fingerprint"],
   "resume_eligible":row["resume_eligible"],"verified_outputs":row["verified_outputs"],
  }} for row in checkpoints],
  "reservations":[{{
   "id":str(row["id"]),"operation_id":row["operation_id"],"state":row["state"],
   "reserved_bytes":row["reserved_bytes"],"actual_bytes":row["actual_bytes"],
   "asset_id":str(row["asset_id"]) if row["asset_id"] else None,
  }} for row in reservations],
  "uploads":[{{
   "id":str(row["id"]),"status":row["status"],
   "committed_offset":row["committed_offset"],"expected_size":row["expected_size"],
   "expected_sha256":row["expected_sha256"],
   "reservation_id":str(row["reservation_id"]),
  }} for row in uploads],
  "asset_checksums":file_checksums,
  "identity":{{
   "id":str(identity["id"]),"issuer":identity["issuer"],
   "subject":identity["subject"],"active":identity["active"],
  }},
  "permission_reads":sorted(permission_names),
  "assignments":[{{
   "id":str(row["id"]),"role_id":str(row["role_id"]),
   "scope_type":row["scope_type"],"scope_id":row["scope_id"],
  }} for row in assigned],
  "workspace_projects":[{{
   "workspace_id":str(row["workspace_id"]),
   "project_id":str(row["project_id"]),"status":row["status"],
  }} for row in memberships],
 }}
 print(json.dumps(manifest,default=str))
engine.dispose()
"""  # noqa: S608 - values are serialized UUID literals and SQLAlchemy builds the statements.
    captured = docker_command(
        docker,
        ["exec", f"{project}-application-api-1", "python", "-c", script],
    )
    if captured.returncode:
        raise RuntimeError(
            "Required current-schema recovery records failed their pre-backup assertion: "
            f"{captured.stderr.strip()}"
        )
    manifest = json.loads(captured.stdout)
    manifest_path = directory / "config" / "recovery-comparison.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


class AirflowScenarioCompleteError(Exception):
    """Stop after a selected scenario while preserving Compose cleanup."""


def parse_airflow_scenarios(values: list[str] | None) -> frozenset[str]:
    """Resolve explicit scenario names; no selection preserves comprehensive coverage."""
    if not values:
        return AIRFLOW_SCENARIOS
    unknown = set(values) - AIRFLOW_SCENARIOS
    if unknown:
        raise ValueError(f"Unknown Airflow scenario(s): {', '.join(sorted(unknown))}")
    return frozenset(values)


def airflow_scenario_requested(selected: frozenset[str], scenario: str) -> bool:
    return scenario in selected


@dataclass
class ScenarioAccounting:
    """Track selected scenario outcomes and reject missing dispatches."""

    requested: frozenset[str]
    executed: set[str] = field(default_factory=set)
    passed: set[str] = field(default_factory=set)
    failed: dict[str, str] = field(default_factory=dict)
    details: dict[str, object] = field(default_factory=dict)

    def run(self, scenario: str, action: Callable[[], object]) -> None:
        if scenario not in self.requested:
            return
        self.executed.add(scenario)
        try:
            action()
        except Exception as error:
            self.failed[scenario] = str(error)
        else:
            self.passed.add(scenario)

    @property
    def missing(self) -> frozenset[str]:
        return self.requested - self.executed

    def verify(self) -> None:
        print(
            "Scenario accounting: "
            f"requested={len(self.requested)} executed={len(self.executed)} "
            f"passed={len(self.passed)} failed={len(self.failed)} missing={len(self.missing)}"
        )
        if self.failed or self.missing or self.passed != self.requested:
            details = [f"{name}: {reason}" for name, reason in sorted(self.failed.items())]
            details.extend(f"{name}: not executed" for name in sorted(self.missing))
            raise RuntimeError("Scenario accounting failed: " + "; ".join(details))


def airflow_static_analysis() -> int:
    """Analyze DAG source in the pinned Airflow runtime on a Linux target."""
    docker = shutil.which("docker")
    if docker is None:
        print("Docker CLI is required for Airflow DAG static analysis.", file=sys.stderr)
        return 2
    result = docker_command(
        docker,
        [
            "run",
            "--rm",
            "--entrypoint",
            "/home/airflow/.venvs/dataris/bin/python",
            "--volume",
            f"{ROOT / 'airflow' / 'dags'}:/opt/airflow/dags:ro",
            "dataris-airflow:3.4.0",
            "-m",
            "pyright",
            "--pythonversion",
            "3.12",
            "--pythonplatform",
            "Linux",
            "--pythonpath",
            "/home/airflow/.local/bin/python",
            "/opt/airflow/dags",
        ],
        timeout=120,
    )
    if result.stdout:
        print(result.stdout.strip())
    if result.stderr:
        print(result.stderr.strip(), file=sys.stderr)
    return result.returncode


def run_cooperative_cancellation(
    docker: str,
    project: str,
    scheduler: str,
    directory: Path,
    fixture: dict[str, str],
    endpoint: str,
    *,
    require_task_traceback: bool = True,
) -> dict[str, str]:
    (directory / "storage").mkdir(parents=True, exist_ok=True)
    operation = application_api_request(
        docker,
        project,
        "POST",
        endpoint + "/bronze",
        fixture,
        {"asset_id": fixture["asset_id"]},
    )
    operation_id = operation["operation_id"]
    run_id = operation["airflow_run_id"]
    (directory / "storage" / "bronze-gate-operation").write_text(operation_id, encoding="utf-8")
    (directory / "storage" / "bronze-gate-mode").write_text("cancel", encoding="utf-8")
    gate = directory / "storage" / "bronze-gate"
    gate.unlink(missing_ok=True)
    gate.with_suffix(".started").unlink(missing_ok=True)
    gate_document: dict[str, object] | None = None
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS * 2
    while time.monotonic() < deadline:
        started = docker_command(
            docker,
            ["exec", scheduler, "test", "-s", "/var/lib/dataris/bronze-gate.started"],
        )
        if started.returncode == 0:
            gate_data = docker_command(
                docker, ["exec", scheduler, "cat", "/var/lib/dataris/bronze-gate"]
            )
            if gate_data.returncode == 0:
                gate_document = json.loads(gate_data.stdout)
                break
        time.sleep(0.5)
    if gate_document is None:
        raise RuntimeError("Cooperative cancellation operation did not reach its execution gate")
    first = application_api_request(
        docker, project, "POST", f"{endpoint}/{operation_id}/cancel", fixture
    )
    second = application_api_request(
        docker, project, "POST", f"{endpoint}/{operation_id}/cancel", fixture
    )
    if first.get("status") != "running" or not (
        second.get("cancellation_pending") is True or second.get("status") == "cancelled"
    ):
        raise RuntimeError(
            f"Repeated running cancellation did not remain pending: {first}; {second}"
        )
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS * 2
    while time.monotonic() < deadline:
        status = application_api_request(
            docker, project, "GET", f"{endpoint}/{operation_id}", fixture
        )
        if status.get("status") == "cancelled":
            evidence_script = (
                "import json,uuid; from sqlalchemy import select; "
                "from dataris.configuration import load_yaml; "
                "from dataris.database import DatabaseSettings,create_postgres_engine; "
                "from dataris.registry import application_operations,processing_executions,"
                "project_storage_reservations; "
                "cfg=load_yaml('/run/config/database.yml')['database']; "
                "e=create_postgres_engine(DatabaseSettings.from_mapping(cfg)); "
                f"oid=uuid.UUID({json.dumps(operation_id)}); "
                "c=e.connect(); "
                "op=c.execute(select(application_operations).where("
                "application_operations.c.id==oid)).mappings().one(); "
                "ex=c.execute(select(processing_executions).where("
                "processing_executions.c.application_operation_id==oid)).mappings().all(); "
                "rs=c.execute(select(project_storage_reservations).where("
                "project_storage_reservations.c.operation_id==str(oid))).mappings().all(); "
                "print(json.dumps({'operation':dict(op),"
                "'executions':[dict(r) for r in ex],"
                "'reservations':[dict(r) for r in rs]},default=str)); "
                "c.close(); e.dispose()"
            )
            evidence = docker_command(
                docker,
                ["exec", f"{project}-application-api-1", "python", "-c", evidence_script],
            )
            if evidence.returncode:
                raise RuntimeError(
                    "Could not independently verify cooperative cancellation persistence: "
                    f"{evidence.stderr.strip()}"
                )
            persisted = json.loads(evidence.stdout)
            reservation_states = [row["state"] for row in persisted["reservations"]]
            if (
                persisted["operation"]["status"] != "cancelled"
                or persisted["operation"]["attempt"] != 1
                or not persisted["operation"]["cancellation_requested_at"]
                or persisted["operation"]["output_asset_ids"]
                or len(persisted["executions"]) != 1
                or persisted["executions"][0]["status"] != "cancelled"
                or reservation_states.count("released") != 1
                or len(reservation_states) != 1
                or "active" in reservation_states
            ):
                raise RuntimeError(
                    "Independent cooperative cancellation state mismatch: "
                    f"{evidence.stdout.strip()}"
                )
            airflow_query = (  # noqa: S608 - run_id is generated as a verifier UUID.
                "select dr.state || ':' || coalesce(ti.state,'') || ':' || "  # noqa: S608
                "coalesce(ti.try_number,0)::text from dag_run dr "
                "left join task_instance ti on ti.dag_id=dr.dag_id and ti.run_id=dr.run_id "
                "and ti.task_id='execute_registered_bronze' "
                "where dr.dag_id='dataris_application_bronze' "
                f"and dr.run_id='{run_id.replace(chr(39), chr(39) * 2)}'"  # noqa: S608
            )
            airflow_state = None
            terminal_deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
            while time.monotonic() < terminal_deadline:
                airflow_state = docker_command(
                    docker,
                    [
                        "exec",
                        f"{project}-airflow-postgres-1",
                        "psql",
                        "-U",
                        "airflow_verify",
                        "-d",
                        "airflow",
                        "-Atc",
                        airflow_query,
                    ],
                )
                if (
                    airflow_state.returncode == 0
                    and airflow_state.stdout.strip() == "failed:failed:1"
                ):
                    break
                time.sleep(0.25)
            else:
                observed = (
                    f"{airflow_state.stdout.strip()} {airflow_state.stderr.strip()}"
                    if airflow_state is not None
                    else "no query result"
                )
                raise RuntimeError(
                    f"Cooperative cancellation Airflow state is not terminal: {observed}"
                )
            task_logs = docker_command(docker, ["logs", "--tail", "250", scheduler])
            log_text = task_logs.stdout + task_logs.stderr
            marker = "Bronze cancellation observed"
            marker_position = log_text.find(marker)
            if marker_position < 0:
                marker = "BronzeCancellationRequestedError"
                marker_position = log_text.find(marker)
            if marker_position < 0 and require_task_traceback:
                raise RuntimeError(
                    "Airflow task logs omitted the underlying Bronze cancellation exception"
                )
            if marker_position < 0:
                cancellation_diagnostic = (
                    "Traceback readback not required for recovery fixture; "
                    "operation, execution, reservation, and Airflow state were checked."
                )
            else:
                diagnostic_start = max(0, marker_position - 1200)
                cancellation_diagnostic = log_text[
                    diagnostic_start : marker_position + len(marker) + 1800
                ]
            if require_task_traceback and (
                "Traceback (most recent call last):" not in cancellation_diagnostic
                or "BronzeCancellationRequestedError" not in cancellation_diagnostic
            ):
                raise RuntimeError(
                    "Airflow cancellation logs did not retain the sanitized CLI traceback: "
                    f"{cancellation_diagnostic[-2500:]}"
                )
            if gate_document is None:
                raise RuntimeError("Cooperative cancellation gate omitted worker identity")
            (directory / "storage" / "bronze-gate-mode").unlink(missing_ok=True)
            return {
                "operation_id": operation_id,
                "airflow_run_id": run_id,
                "attempt": str(persisted["operation"]["attempt"]),
                "execution_id": str(persisted["executions"][0]["id"]),
                "reservation_id": str(persisted["reservations"][0]["id"]),
                "reservation_state": str(persisted["reservations"][0]["state"]),
                "airflow_state": airflow_state.stdout.strip(),
                "worker_pid": str(gate_document["pid"]),
                "task_pid": str(gate_document["parent_pid"]),
                "cancellation_requested_at": str(
                    persisted["operation"]["cancellation_requested_at"]
                ),
                "execution_status": str(persisted["executions"][0]["status"]),
                "release_count": str(reservation_states.count("released")),
                "cli_diagnostic": cancellation_diagnostic,
            }
        time.sleep(0.5)
    raise RuntimeError("Cooperative cancellation did not reach a confirmed terminal state")


def run_forced_cancellation(
    docker: str,
    project: str,
    scheduler: str,
    directory: Path,
    fixture: dict[str, str],
    endpoint: str,
) -> dict[str, str]:
    """Force-cancel a registered Bronze attempt and verify its durable settlement."""
    storage = directory / "storage"
    storage.mkdir(parents=True, exist_ok=True)
    gate = storage / "bronze-gate"
    for suffix in ("", ".started", ".child", ".release"):
        gate.with_suffix(suffix).unlink(missing_ok=True)
    operation = application_api_request(
        docker,
        project,
        "POST",
        endpoint + "/bronze",
        fixture,
        {"asset_id": fixture["asset_id"]},
    )
    operation_id = operation["operation_id"]
    run_id = operation["airflow_run_id"]
    (storage / "bronze-gate-operation").write_text(operation_id, encoding="utf-8")
    (storage / "bronze-gate-mode").write_text("force", encoding="utf-8")
    expected_run = f"dataris_{uuid.UUID(operation_id).hex}_attempt_1"
    if operation.get("status") != "queued" or run_id != expected_run:
        raise RuntimeError(f"Invalid forced-cancellation submission identity: {operation}")
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS * 2
    gate_data: dict[str, str] | None = None
    while time.monotonic() < deadline:
        observed = docker_command(
            docker, ["exec", scheduler, "cat", "/var/lib/dataris/bronze-gate"]
        )
        if observed.returncode == 0:
            gate_data = json.loads(observed.stdout)
            started = docker_command(
                docker, ["exec", scheduler, "test", "-s", "/var/lib/dataris/bronze-gate.started"]
            )
            child_path = docker_command(
                docker, ["exec", scheduler, "cat", "/var/lib/dataris/bronze-gate.child"]
            )
            if gate_data is not None and started.returncode == 0 and child_path.returncode == 0:
                gate_data["child_pid"] = child_path.stdout.strip()
                break
        time.sleep(0.5)
    if gate_data is None or "child_pid" not in gate_data:
        raise RuntimeError("Forced Bronze operation did not reach its deterministic child gate")
    if gate_data is None:
        raise RuntimeError("Forced Bronze gate data disappeared")
    gate = gate_data
    if (
        gate.get("operation_id") != operation_id
        or gate.get("attempt") != 1
        or int(gate["pid"]) <= 0
        or int(gate["child_pid"]) <= 0
    ):
        raise RuntimeError(f"Forced-cancellation gate identity mismatch: {gate}")

    cancel = application_api_request(
        docker, project, "POST", f"{endpoint}/{operation_id}/cancel", fixture
    )
    if cancel.get("cancellation_pending") is not True and cancel.get("status") != "running":
        raise RuntimeError(f"Durable cancellation intent was not retained pending: {cancel}")
    operation_path = f"{endpoint}/{operation_id}"
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS * 2
    terminal: dict[str, str] | None = None
    task_state_query = (
        "select state from task_instance where dag_id='dataris_application_bronze' "
        "and run_id=:'run_id' and task_id='execute_registered_bronze'"
    )
    while time.monotonic() < deadline:
        current = application_api_request(docker, project, "GET", operation_path, fixture)
        if current.get("status") in {"cancelled", "succeeded", "failed"}:
            terminal = current
            break
        task_state = docker_command(
            docker,
            [
                "exec",
                "-i",
                f"{project}-airflow-postgres-1",
                "psql",
                "-U",
                "airflow_verify",
                "-d",
                "airflow",
                "-v",
                f"run_id={run_id}",
                "-Atf",
                "-",
            ],
            input_text=task_state_query + ";\n",
        )
        if task_state.returncode == 0 and task_state.stdout.strip() in {
            "failed",
            "upstream_failed",
        }:
            raise RuntimeError(
                "Forced-cancellation Airflow task failed before application settlement: "
                f"{task_state.stdout.strip()}; operation remains {current.get('status')}"
            )
        time.sleep(0.5)
    if terminal is None or terminal.get("status") != "cancelled":
        raise RuntimeError(f"Forced cancellation did not settle cancelled: {terminal}")

    task_state_query = (
        "select concat(coalesce(state, 'null'), ':', coalesce(try_number::text, 'null')) "
        "from task_instance where dag_id='dataris_application_bronze' "
        "and run_id=:'run_id' and task_id='execute_registered_bronze';\n"
    )
    task_state = None
    for _ in range(30):
        task_state = docker_command(
            docker,
            [
                "exec",
                "-i",
                f"{project}-airflow-postgres-1",
                "psql",
                "-U",
                "airflow_verify",
                "-d",
                "airflow",
                "-v",
                f"run_id={run_id}",
                "-Atf",
                "-",
            ],
            input_text=task_state_query,
        )
        if task_state.returncode == 0 and task_state.stdout.strip().startswith("failed:"):
            break
        time.sleep(1)
    if task_state is None or task_state.returncode or task_state.stdout.strip() != "failed:1":
        raise RuntimeError(
            "Forced-cancellation task did not fail once without retry: "
            f"stdout={task_state.stdout.strip() if task_state else None!r}; "
            f"stderr={task_state.stderr.strip() if task_state else None!r}"
        )

    child_pid = int(gate["child_pid"])
    cli_pid = int(gate["pid"])
    process_group = cli_pid
    process_checks = docker_command(
        docker,
        [
            "exec",
            scheduler,
            "/home/airflow/.local/bin/python",
            "-c",
            (
                "from pathlib import Path\n"
                f"pids=({cli_pid},{child_pid})\n"
                "bad=[]\n"
                "for pid in pids:\n"
                "    path=Path(f'/proc/{pid}/stat')\n"
                "    stat=path.read_text() if path.exists() else None\n"
                "    fields=stat[stat.rfind(')')+2:].split() if stat else []\n"
                "    if fields and fields[0] not in ('Z','X'): bad.append(pid)\n"
                "assert not bad, bad\n"
            ),
        ],
    )
    if process_checks.returncode:
        raise RuntimeError("Forced cancellation did not confirm both owned processes stopped")

    owner_query = f'''import json,sys,uuid
sys.path.insert(0, "/app/apps/api")
from dataris.database import DatabaseSettings, create_postgres_engine
from dataris.configuration import load_yaml
from dataris.registry import (
    application_operations, processing_executions, project_storage_reservations,
    application_operation_checkpoints,
)
from sqlalchemy import select
configuration = load_yaml("/run/config/database.yml")
engine = create_postgres_engine(DatabaseSettings.from_mapping(configuration["database"]))
connection = engine.connect()
operation_id = uuid.UUID("{operation_id}")
execution_id = uuid.UUID("{gate["execution_id"]}")
operation = connection.execute(
    select(application_operations).where(application_operations.c.id == operation_id)
).mappings().one()
execution = connection.execute(
    select(processing_executions).where(processing_executions.c.id == execution_id)
).mappings().one()
reservation = connection.execute(
    select(project_storage_reservations).where(
        project_storage_reservations.c.operation_id == str(operation_id)
    )
).mappings().one()
checkpoints = connection.execute(
    select(application_operation_checkpoints).where(
        application_operation_checkpoints.c.operation_id == operation_id
    )
).mappings().all()
print(json.dumps({{
    "operation": dict(operation), "execution": dict(execution),
    "reservation": dict(reservation), "checkpoints": [dict(row) for row in checkpoints],
}}, default=str))
connection.close()
engine.dispose()'''
    persisted = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", owner_query]
    )
    if persisted.returncode:
        raise RuntimeError(
            "Could not inspect forced-cancellation persistence evidence: "
            f"exit={persisted.returncode}; stdout={persisted.stdout.strip()!r}; "
            f"stderr={persisted.stderr.strip()!r}"
        )
    evidence = json.loads(persisted.stdout)
    op = evidence["operation"]
    execution = evidence["execution"]
    reservation = evidence["reservation"]
    if (
        op["status"] != "cancelled"
        or op["cancellation_requested_at"] is None
        or op["attempt"] != 1
        or op["airflow_run_id"] != run_id
        or op["owner_pid"] != int(gate_data["parent_pid"])
        or execution["status"] != "cancelled"
        or execution["result"].get("termination") != "SIGTERM_then_SIGKILL"
        or execution["result"].get("boundary") != "supervised_process_session"
        or execution["asset_id"] != fixture["asset_id"]
        or execution["evidence_refs"]
        or evidence["checkpoints"]
        or reservation["state"] != "released"
        or reservation["actual_bytes"] not in (None, 0)
    ):
        raise RuntimeError(f"Forced-cancellation durable evidence mismatch: {evidence}")
    if (storage / "bronze-gate.release").exists():
        raise RuntimeError("Forced-cancellation gate was unexpectedly released")
    (storage / "bronze-gate-mode").unlink(missing_ok=True)
    return {
        "operation_id": operation_id,
        "airflow_run_id": run_id,
        "execution_id": gate["execution_id"],
        "task_pid": str(gate["parent_pid"]),
        "cli_pid": str(cli_pid),
        "child_pid": str(child_pid),
        "process_group": str(process_group),
        "reservation_id": str(reservation["id"]),
    }


def run_orphan_recovery_scenario(
    docker: str, project: str, scheduler: str, directory: Path, fixture: dict[str, str]
) -> int:
    """Recover a terminated registered Bronze attempt and verify its committed output."""
    endpoint = (
        f"/api/v1/workspaces/{fixture['workspace_id']}/projects/"
        f"{fixture['project_id']}/operations/bronze"
    )
    operation = application_api_request(
        docker,
        project,
        "POST",
        endpoint,
        fixture,
        {"asset_id": fixture["asset_id"]},
    )
    operation_id = operation["operation_id"]
    run_id_value = operation["airflow_run_id"]
    operation_path = (
        f"/api/v1/workspaces/{fixture['workspace_id']}/projects/"
        f"{fixture['project_id']}/operations/{operation_id}"
    )
    (directory / "storage" / "bronze-gate-operation").write_text(operation_id, encoding="utf-8")
    expected_run = f"dataris_{uuid.UUID(operation_id).hex}_attempt_1"
    if operation["status"] != "queued" or run_id_value != expected_run:
        raise RuntimeError("Application API returned an invalid initial attempt identity")
    print(
        f"Submitted application Bronze operation {operation_id}; Airflow run {run_id_value}."  # noqa: E501
    )
    # Scheduler's actual DAG task writes its identity into the storage bind mount.
    gate_host = directory / "storage" / "bronze-gate"
    gate_host.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS * 2
    while time.monotonic() < deadline:
        claim = docker_command(
            docker,
            ["exec", scheduler, "test", "-s", "/var/lib/dataris/bronze-gate"],
        )
        if claim.returncode == 0:
            data = docker_command(
                docker, ["exec", scheduler, "cat", "/var/lib/dataris/bronze-gate"]
            )
            if data.returncode == 0 and operation_id in data.stdout:
                break
        task_state = docker_command(
            docker,
            [
                "exec",
                f"{project}-airflow-postgres-1",
                "psql",
                "-U",
                "airflow_verify",
                "-d",
                "airflow",
                "-v",
                f"run_id={run_id_value}",
                "-Atf",
                "-",
            ],
            input_text=(
                "select coalesce(ti.state, dr.state) from dag_run dr "
                "left join task_instance ti on ti.dag_id=dr.dag_id and ti.run_id=dr.run_id "
                "and ti.task_id='execute_registered_bronze' "
                "where dr.dag_id='dataris_application_bronze' and dr.run_id=:'run_id';\n"
            ),
        )
        if task_state.returncode == 0 and task_state.stdout.strip() in {
            "failed",
            "success",
        }:
            scheduler_logs = docker_command(docker, ["logs", "--tail", "30", scheduler]).stdout[
                -3000:
            ]
            raise RuntimeError(
                "Registered Bronze Airflow task became terminal before reaching its "
                f"execution gate: {task_state.stdout.strip()}; "
                f"scheduler output: {scheduler_logs}"
            )
        time.sleep(1)
    else:
        raise RuntimeError("Registered Bronze task did not reach the deterministic execution gate")
    gate_document = json.loads(data.stdout)
    processing_pid = int(gate_document["pid"])
    task_pid = int(gate_document["parent_pid"])
    original_execution_id = gate_document["execution_id"]
    process_containers = [
        scheduler,
        f"{project}-airflow-api-server-1",
        f"{project}-airflow-dag-processor-1",
    ]
    process_owner = None
    identity = None
    for container in process_containers:
        candidate = docker_command(
            docker,
            [
                "exec",
                container,
                "sh",
                "-ec",
                (f"test -r /proc/{processing_pid}/cmdline && cat /proc/{processing_pid}/cmdline"),
            ],
        )
        if candidate.returncode == 0 and candidate.stdout.strip():
            process_owner = container
            identity = candidate
            break
    if process_owner is None or identity is None:
        evidence = []
        for container in process_containers:
            snapshot = docker_command(docker, ["exec", container, "ps", "-ef"])
            evidence.append(f"{container}: {snapshot.stdout.strip()[-1200:]}")
        raise RuntimeError(
            f"LocalExecutor task process {task_pid} was not observable in its "
            f"execution containers: {'; '.join(evidence)}"
        )
    active_reconciliation = application_api_request(
        docker,
        project,
        "POST",
        operation_path + "/reconcile",
        fixture,
        {},
    )
    if active_reconciliation.get("state") != "preserved":
        raise RuntimeError(f"Active Bronze task was not preserved: {active_reconciliation}")
    print(
        f"Airflow run {run_id_value}; Bronze execution {original_execution_id}; "
        f"Airflow task process {task_pid}; Bronze CLI process {processing_pid} "
        f"in {process_owner}: {identity.stdout.strip()}"
    )
    terminated_signal = docker_command(
        docker,
        [
            "exec",
            process_owner,
            "sh",
            "-ec",
            f"kill -KILL {task_pid} {processing_pid}",
        ],
    )
    if terminated_signal.returncode:
        raise RuntimeError(
            f"Could not send SIGKILL to owned task process {task_pid}: "
            f"{terminated_signal.stderr.strip()}"
        )
    terminated = False
    for _ in range(60):
        check = docker_command(
            docker,
            [
                "exec",
                process_owner,
                "sh",
                "-ec",
                (
                    f"for pid in {task_pid} {processing_pid}; do "
                    'if kill -0 "$pid" 2>/dev/null; then '
                    "read -r _ _ state _ </proc/$pid/stat; "
                    '[ "$state" = Z ] || exit 1; fi; done'
                ),
            ],
        )
        if check.returncode == 0:
            terminated = True
            break
        time.sleep(1)
    print(
        f"Airflow task PID {task_pid} and Bronze CLI PID {processing_pid} "
        f"termination observed: {terminated}."
    )
    task_state = None
    airflow_database = f"{project}-airflow-postgres-1"
    for _ in range(30):
        current_state = docker_command(
            docker,
            [
                "exec",
                "-i",
                airflow_database,
                "psql",
                "-U",
                "airflow_verify",
                "-d",
                "airflow",
                "-v",
                f"run_id={run_id_value}",
                "-Atf",
                "-",
            ],
            input_text=(
                "select state from task_instance where "
                "dag_id='dataris_application_bronze' and run_id=:'run_id' "
                "and task_id='execute_registered_bronze';\n"
            ),
        )
        if current_state.returncode == 0 and current_state.stdout.strip() == "failed":
            task_state = current_state
            break
        task_state = current_state
        time.sleep(2)
    if task_state is None:
        raise RuntimeError("Persisted task state could not be queried")
    print(f"Persisted task state query: {task_state.stdout.strip() or task_state.stderr.strip()}")
    if not terminated or task_state.returncode or task_state.stdout.strip() != "failed":
        raise RuntimeError(
            "Task process termination or persisted Airflow task state could not be verified."
        )
    if (
        not terminated
        or task_state is None
        or task_state.returncode
        or task_state.stdout.strip() != "failed"
    ):
        raise RuntimeError(
            "Registered Bronze task termination or Airflow failed state was not verified"
        )
    owner_query = (
        "import json,sys,uuid; sys.path.insert(0,'/app/apps/api'); "
        "from dataris.database import DatabaseSettings,create_postgres_engine; "
        "from dataris.configuration import load_yaml; "
        "from dataris.registry import application_operations,processing_executions; "
        "from sqlalchemy import select; cfg=load_yaml('/run/config/database.yml'); "
        "e=create_postgres_engine(DatabaseSettings.from_mapping(cfg['database'])); "
        f"r=e.connect().execute(select(application_operations).where(application_operations.c.id==uuid.UUID('{operation_id}'))).mappings().one(); "  # noqa: E501
        f"x=e.connect().execute(select(processing_executions).where(processing_executions.c.id==uuid.UUID('{original_execution_id}'))).mappings().one(); "  # noqa: E501
        "print(json.dumps({'operation':dict(r),'execution':dict(x)},default=str)); "
        "e.dispose()"
    )
    owner = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", owner_query]
    )
    if owner.returncode:
        raise RuntimeError("Could not read persisted operation owner after termination")
    persisted_owner = json.loads(owner.stdout)
    owner_record = persisted_owner["operation"]
    original_execution = persisted_owner["execution"]
    if (
        owner_record["status"] != "running"
        or owner_record["attempt"] != 1
        or owner_record["airflow_run_id"] != run_id_value
        or owner_record["owner_pid"] != task_pid
        or original_execution["status"] != "running"
        or original_execution["asset_id"] != fixture["asset_id"]
    ):
        raise RuntimeError(
            "Terminated attempt ownership or running Bronze execution was not "
            f"durably persisted as expected: operation={owner_record}; "
            f"execution={original_execution}"
        )
    print(
        f"Persisted operation remains running at attempt 1 with terminated owner PID "
        f"{task_pid}; processing execution {original_execution_id} remains recoverable."
    )
    cleared_gate = docker_command(
        docker,
        [
            "exec",
            scheduler,
            "rm",
            "-f",
            "/var/lib/dataris/bronze-gate",
            "/var/lib/dataris/bronze-gate.release",
        ],
    )
    if cleared_gate.returncode:
        raise RuntimeError("Could not reset the execution-owned Bronze gate")
    # Reconciliation must accept the failed Airflow run and confirmed-dead local owner.
    base = operation_path
    denied_project_id = str(uuid.uuid4())
    denied_status, _ = application_api_response(
        docker,
        project,
        "POST",
        f"/api/v1/workspaces/{fixture['workspace_id']}/projects/"
        f"{denied_project_id}/operations/{operation_id}/reconcile",
        fixture,
        {},
    )
    if denied_status < 400 or denied_status >= 500:
        raise RuntimeError(f"Cross-project recovery was not denied: HTTP {denied_status}")
    owner_update = f"""import sys,uuid
sys.path.insert(0, '/app/apps/api')
from sqlalchemy import update
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine
from dataris.registry import application_operations
database = load_yaml('/run/config/database.yml')['database']
engine = create_postgres_engine(DatabaseSettings.from_mapping(database))
with engine.begin() as connection:
    connection.execute(
update(application_operations)
.where(application_operations.c.id == uuid.UUID('{operation_id}'))
.values(owner_host={json.dumps("unknown-verification-authority")})
    )
engine.dispose()
    """
    owner_updated = docker_command(
        docker,
        ["exec", f"{project}-application-api-1", "python", "-c", owner_update],
    )
    if owner_updated.returncode:
        raise RuntimeError(
            f"Could not inject unknown owner for preservation check: {owner_updated.stderr.strip()}"
        )
    unknown_status, unknown_result = application_api_response(
        docker, project, "POST", base + "/reconcile", fixture, {}
    )
    if (
        unknown_status != 200
        or unknown_result.get("state") != "preserved"
        or unknown_result.get("owner_state") not in {"unknown", "completed_unsettled"}
    ):
        raise RuntimeError(f"Unknown Bronze owner was reclaimed: {unknown_result}")
    restore_update = f"""import sys,uuid
sys.path.insert(0, '/app/apps/api')
from sqlalchemy import update
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine
from dataris.registry import application_operations
database = load_yaml('/run/config/database.yml')['database']
engine = create_postgres_engine(DatabaseSettings.from_mapping(database))
with engine.begin() as connection:
    connection.execute(
update(application_operations)
.where(application_operations.c.id == uuid.UUID('{operation_id}'))
.values(owner_host={json.dumps(owner_record["owner_host"])})
    )
engine.dispose()
    """
    restored_owner = docker_command(
        docker,
        ["exec", f"{project}-application-api-1", "python", "-c", restore_update],
    )
    if restored_owner.returncode:
        raise RuntimeError("Could not restore confirmed terminated owner identity")
    with ThreadPoolExecutor(max_workers=2) as executor:
        concurrent_recoveries = list(
            executor.map(
                lambda _: application_api_response(
                    docker, project, "POST", base + "/reconcile", fixture, {}
                ),
                range(2),
            )
        )
    successful_recoveries = [
        body
        for status, body in concurrent_recoveries
        if status == 200 and body.get("state") == "recoverable"
    ]
    rejected_recoveries = [status for status, _ in concurrent_recoveries if status == 409]
    recoverable_identities = {
        (body.get("operation_id"), body.get("airflow_run_id")) for body in successful_recoveries
    }
    if (
        not successful_recoveries
        or len(successful_recoveries) + len(rejected_recoveries) != 2
        or len(rejected_recoveries) > 1
        or len(recoverable_identities) != 1
    ):
        raise RuntimeError(
            "Concurrent recovery did not produce one consistent recoverable result "
            "with an optional conflict: "
            f"{concurrent_recoveries}"
        )
    reconcile = successful_recoveries[0]
    if reconcile.get("state") != "recoverable":
        raise RuntimeError(f"Terminated operation did not become recoverable: {reconcile}")
    retry = application_api_request(docker, project, "POST", base + "/dispatch", fixture, {})
    if (
        retry.get("attempt") != 2
        or retry.get("airflow_run_id") != f"dataris_{uuid.UUID(operation_id).hex}_attempt_2"
    ):
        raise RuntimeError(
            f"Retry did not preserve operation identity and advance Airflow run: {retry}"
        )
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        retry_claim = docker_command(
            docker,
            ["exec", scheduler, "test", "-s", "/var/lib/dataris/bronze-gate"],
        )
        if retry_claim.returncode == 0:
            retry_data = docker_command(
                docker,
                ["exec", scheduler, "cat", "/var/lib/dataris/bronze-gate"],
            )
            if retry_data.returncode == 0:
                retry_gate = json.loads(retry_data.stdout)
                if retry_gate.get("attempt") == 2:
                    break
        time.sleep(0.5)
    else:
        raise RuntimeError("Recovered attempt did not reach Bronze processing gate")
    if retry_gate.get("execution_id") == original_execution_id:
        raise RuntimeError("Recovered attempt reused the terminated processing execution")
    released = docker_command(
        docker,
        [
            "exec",
            scheduler,
            "sh",
            "-ec",
            "printf continue > /var/lib/dataris/bronze-gate.release",
        ],
    )
    if released.returncode:
        raise RuntimeError("Could not release the recovered Bronze processing gate")
    deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
    final_operation = None
    while time.monotonic() < deadline:
        final_operation = application_api_request(docker, project, "GET", base, fixture)
        if final_operation.get("status") == "succeeded":
            break
        time.sleep(2)
    if not final_operation or final_operation.get("status") != "succeeded":
        raise RuntimeError(f"Recovered Bronze operation did not settle: {final_operation}")
    output_ids = final_operation["output_asset_ids"]
    if len(output_ids) != 1 or not final_operation.get("execution_id"):
        raise RuntimeError("Recovered operation did not register exactly one output")
    evidence_query = (
        "import json,sys,uuid,hashlib; sys.path.insert(0,'/app/apps/api'); "
        "from dataris.database import DatabaseSettings,create_postgres_engine; from dataris.configuration import load_yaml; "  # noqa: E501
        "from dataris.registry import assets,asset_locations,project_storage_reservations,processing_executions; "  # noqa: E501
        "from sqlalchemy import select; cfg=load_yaml('/run/config/database.yml'); e=create_postgres_engine(DatabaseSettings.from_mapping(cfg['database'])); "  # noqa: E501
        f"c=e.connect(); aid=uuid.UUID('{output_ids[0]}'); a=c.execute(select(assets).where(assets.c.id==aid)).mappings().one(); "  # noqa: E501
        "loc=c.execute(select(asset_locations).where(asset_locations.c.asset_id==aid)).mappings().one(); "  # noqa: E501
        "uri=c.execute(select(assets.c.original_filename).where(assets.c.id==aid)).scalar_one(); "  # noqa: E501
        f"res=c.execute(select(project_storage_reservations).where(project_storage_reservations.c.operation_id=='{operation_id}')).mappings().one(); "  # noqa: E501
        f"exe=c.execute(select(processing_executions).where(processing_executions.c.id==uuid.UUID('{final_operation['execution_id']}'))).mappings().one(); "  # noqa: E501
        "path=c.execute(select(assets.c.id).where(assets.c.id==aid)).scalar_one(); "
        "print(json.dumps({'asset':{'id':str(a['id']),'state':a['state'],'byte_size':a['byte_size'],'integrity':a['integrity']},'location':dict(loc),'reservation':dict(res),'execution':{'id':str(exe['id']),'status':exe['status'],'evidence_refs':exe['evidence_refs']}},default=str)); c.close(); e.dispose()"  # noqa: E501
    )
    evidence = docker_command(
        docker, ["exec", f"{project}-application-api-1", "python", "-c", evidence_query]
    )
    if evidence.returncode:
        raise RuntimeError("Could not independently read recovered output registration")
    output = json.loads(evidence.stdout)
    physical = docker_command(
        docker,
        [
            "exec",
            scheduler,
            "sh",
            "-ec",
            "find /var/lib/dataris/bronze-output -type f -print -quit",
        ],
    )
    if physical.returncode or not physical.stdout.strip():
        raise RuntimeError(
            "Recovered authoritative output file was not found on isolated local storage"
        )
    content = docker_command(docker, ["exec", scheduler, "sha256sum", physical.stdout.strip()])
    size = docker_command(docker, ["exec", scheduler, "wc", "-c", physical.stdout.strip()])
    sha256 = content.stdout.split()[0]
    byte_size = int(size.stdout.split()[0])
    integrity = output["asset"]["integrity"]
    if (
        output["asset"]["state"] != "finalized"
        or output["asset"]["byte_size"] != byte_size
        or integrity.get("observed_sha256") != sha256
    ):
        raise RuntimeError("Independent output readback did not match persisted size/SHA-256")
    if (
        output["reservation"]["state"] != "committed"
        or output["reservation"]["actual_bytes"] != byte_size
        or output["execution"]["status"] != "succeeded"
    ):
        raise RuntimeError(
            "Recovered operation output or quota settlement did not commit exactly once"
        )
    print(
        f"Bronze recovery evidence: operation {operation_id}; original attempt 1 run "
        f"{run_id_value}, processing execution {original_execution_id}, "
        f"task PID {task_pid}; "
        f"recovered attempt 2 run {retry['airflow_run_id']}, "
        f"execution {output['execution']['id']}, asset {output['asset']['id']}, "
        f"reservation {output['reservation']['id']}; bytes {byte_size}; "
        f"SHA-256 {sha256}; cross-project recovery denied with HTTP {denied_status}; "
        f"concurrent reconciliation returned {len(successful_recoveries)} idempotent "
        f"recoverable result(s) and {len(rejected_recoveries)} conflict(s); "
        "quota committed once."
    )
    return 0


def airflow_stack(
    execution_id: str,
    *,
    browser: bool = False,
    scenarios: frozenset[str] | None = None,
) -> int:
    """Validate, execute, inspect, and always remove one verifier-owned Compose stack."""
    docker = shutil.which("docker")
    if docker is None:
        print("Docker is required for Airflow integration verification.", file=sys.stderr)
        return 2
    if not airflow_image_available():
        print("Build dataris-airflow:3.4.0 before running this profile.", file=sys.stderr)
        return 2
    if not airflow_image_matches_source(docker):
        print("Rebuilding stale dataris-airflow:3.4.0 from airflow/Dockerfile.", flush=True)
        built = build_airflow_image(docker)
        if built.returncode or not airflow_image_matches_source(docker):
            print(f"Airflow image rebuild failed: {built.stderr.strip()}", file=sys.stderr)
            return 2
    api_image = docker_command(docker, ["image", "inspect", "dataris-api:0.1.0"])
    if (
        api_image.returncode
        or not airflow_api_image_ready(docker)
        or not airflow_api_source_matches(docker)
    ):
        print("Building current dataris-api:0.1.0 from apps/api/Dockerfile.", flush=True)
        built = docker_command(
            docker,
            ["build", "--file", "apps/api/Dockerfile", "--tag", "dataris-api:0.1.0", "."],
            timeout=DOCKER_BUILD_TIMEOUT_SECONDS,
        )
        if (
            built.returncode
            or not airflow_api_image_ready(docker)
            or not airflow_api_source_matches(docker)
        ):
            print(
                f"Current API image build/validation failed: {built.stderr.strip()}",
                file=sys.stderr,
            )
            return 2
    selected_scenarios = AIRFLOW_SCENARIOS if scenarios is None else scenarios
    accounting = ScenarioAccounting(selected_scenarios)
    execution_scenarios = selected_scenarios
    execution_accounting = accounting
    directory = verification_temporary_directory()
    try:
        env_file, _, _ = airflow_environment(directory, execution_id)
        project = f"dataris-verify-{execution_id[:12]}"
        result = 1
        try:
            resolved = airflow_compose_command(
                docker, project, ["config", "--quiet"], env_file=env_file
            )
            if resolved.returncode:
                raise RuntimeError(f"Compose config validation failed: {resolved.stderr.strip()}")
            print(f"Validated isolated Compose project {project}.")
            certificates = airflow_compose_command(
                docker, project, ["run", "--rm", "install-registry-certificates"], env_file=env_file
            )
            if certificates.returncode:
                raise RuntimeError(
                    "Could not install disposable PostgreSQL certificates: "
                    f"{certificates.stderr.strip()}"
                )
            migrated = airflow_compose_command(
                docker,
                project,
                ["up", "-d", "registry-postgres", "airflow-postgres"],
                env_file=env_file,
            )
            if migrated.returncode:
                raise RuntimeError(f"Database startup failed: {migrated.stderr.strip()}")
            migrate_result = airflow_compose_command(
                docker, project, ["run", "--rm", "registry-migrate"], env_file=env_file
            )
            if migrate_result.returncode:
                raise RuntimeError(
                    f"Registry role initialization failed: {migrate_result.stderr.strip()}"
                )
            migrate_result = airflow_compose_command(
                docker, project, ["run", "--rm", "apply-registry-migrations"], env_file=env_file
            )
            if migrate_result.returncode:
                raise RuntimeError(
                    f"Registry migration to head failed: {migrate_result.stderr.strip()}"
                )
            print(f"Registry migration command completed: {migrate_result.stdout.strip()}")
            started = airflow_compose_command(
                docker, project, ["run", "--rm", "airflow-init"], env_file=env_file
            )
            if started.returncode:
                raise RuntimeError(
                    f"Airflow metadata initialization failed: {started.stderr.strip()}"
                )
            started = airflow_compose_command(
                docker,
                project,
                [
                    "up",
                    "-d",
                    "airflow-scheduler",
                    "airflow-dag-processor",
                    "airflow-api-server",
                ]
                + ([] if selected_scenarios == frozenset({"probe"}) else ["application-api"])
                + (
                    ["synthetic-http-fixture"]
                    if selected_scenarios
                    & {
                        "managed-url-acquisition",
                        "managed-api-acquisition",
                        "crawl-acquisition-handoff",
                        "acquisition-retry",
                        "acquisition-cancellation",
                        "acquisition-recovery",
                        "acquisition-duplicate",
                        "acquisition-stale-owner",
                        "acquisition-quota",
                    }
                    else []
                )
                + (
                    ["recovery-keycloak"]
                    if selected_scenarios == frozenset({"recovery-fixture"})
                    else []
                ),
                env_file=env_file,
                timeout=COMPOSE_STARTUP_TIMEOUT_SECONDS + 30,
                stream=True,
            )
            if started.returncode:
                raise RuntimeError(f"Compose service startup failed: {started.stderr.strip()}")
            if selected_scenarios & {
                "managed-url-acquisition",
                "managed-api-acquisition",
                "crawl-acquisition-handoff",
                "acquisition-retry",
            }:
                fixture_ready = control_transfer_fixture(
                    docker, project, action="reset", env_file=env_file
                )
                if fixture_ready != {"reset": True}:
                    raise RuntimeError(
                        f"Synthetic transfer fixture readiness failed: {fixture_ready}"
                    )
            ready = airflow_compose_command(
                docker,
                project,
                [
                    "up",
                    "-d",
                    "--wait",
                    "--wait-timeout",
                    str(COMPOSE_STARTUP_TIMEOUT_SECONDS),
                    "airflow-api-server",
                ],
                env_file=env_file,
            )
            if ready.returncode:
                raise RuntimeError(f"Airflow readiness failed: {ready.stderr.strip()}")
            if selected_scenarios != frozenset({"probe"}):
                api_ready = airflow_compose_command(
                    docker,
                    project,
                    [
                        "up",
                        "-d",
                        "--wait",
                        "--wait-timeout",
                        str(COMPOSE_STARTUP_TIMEOUT_SECONDS),
                        "application-api",
                    ],
                    env_file=env_file,
                )
                if api_ready.returncode:
                    state = airflow_compose_command(
                        docker,
                        project,
                        ["ps", "--all", "application-api"],
                        env_file=env_file,
                    )
                    logs = airflow_compose_command(
                        docker,
                        project,
                        ["logs", "--tail=100", "application-api"],
                        env_file=env_file,
                    )
                    raise RuntimeError(
                        "Application API readiness failed before fixture seeding; "
                        f"state: {state.stdout.strip() or state.stderr.strip()}; "
                        f"startup logs: {(logs.stdout or logs.stderr).strip()[-5000:]}"
                    )
            scheduler = f"{project}-airflow-scheduler-1"
            revision = docker_command(
                docker,
                [
                    "exec",
                    scheduler,
                    "bash",
                    "-ec",
                    (
                        '/home/airflow/.local/bin/python -c "from airflow.models import DagBag; '
                        "bag=DagBag('/opt/airflow/dags'); "
                        "assert not bag.import_errors, bag.import_errors; "
                        "required={'verification_probe','dataris_application_bronze',"
                        "'dataris_registered_dataset_verify'}; "
                        "assert required.issubset(set(bag.dag_ids)), bag.dag_ids; "
                        "print('DAG imports:', ', '.join(bag.dag_ids))\"; "
                        '/home/airflow/.local/bin/python -c "import airflow; '
                        "assert airflow.__version__ == '3.4.0'\"; dataris --help >/dev/null"
                    ),
                ],
            )
            if revision.returncode:
                raise RuntimeError(
                    f"DAG import/image verification failed: {revision.stderr.strip()}"
                )
            migrated = docker_command(
                docker,
                [
                    "exec",
                    f"{project}-registry-postgres-1",
                    "psql",
                    "-U",
                    "dataris_verify",
                    "-d",
                    "dataris_verify",
                    "-Atc",
                    (
                        "select schemaname || '.' || tablename from pg_tables "
                        "where tablename='dataris_alembic_version'"
                    ),
                ],
            )
            print(f"Alembic version table location: {migrated.stdout.strip()}")
            if migrated.returncode or migrated.stdout.strip() != "public.dataris_alembic_version":
                raise RuntimeError(
                    "Registry migration table verification failed: "
                    f"{migrated.stdout.strip()} {migrated.stderr.strip()}"
                )
            migrated = docker_command(
                docker,
                [
                    "exec",
                    f"{project}-registry-postgres-1",
                    "psql",
                    "-U",
                    "dataris_verify",
                    "-d",
                    "dataris_verify",
                    "-Atc",
                    "select version_num from public.dataris_alembic_version",
                ],
            )
            expected_revision = registry_migration_head()
            if migrated.returncode or migrated.stdout.strip() != expected_revision:
                raise RuntimeError(
                    "Registry revision verification failed: "
                    f"expected {expected_revision}; observed "
                    f"{migrated.stdout.strip()} {migrated.stderr.strip()}"
                )
            print(f"DAG imports cleanly; registry revision is {migrated.stdout.strip()}.")
            if airflow_scenario_requested(selected_scenarios, "probe"):
                probe_run_id = f"manual__verification_probe_{uuid.uuid4().hex}"
                triggered = docker_command(
                    docker,
                    [
                        "exec",
                        scheduler,
                        "airflow",
                        "dags",
                        "trigger",
                        "--run-id",
                        probe_run_id,
                        "--output",
                        "json",
                        "verification_probe",
                    ],
                )
                if triggered.returncode:
                    raise RuntimeError(
                        f"Synthetic executor probe trigger failed: {triggered.stderr.strip()}"
                    )
                if probe_run_id not in triggered.stdout:
                    raise RuntimeError("Airflow did not confirm the requested probe run ID")
                probe_result = None
                deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
                print(
                    "Waiting up to "
                    f"{READINESS_TIMEOUT_SECONDS} seconds for Airflow executor probe "
                    f"{probe_run_id}.",
                    flush=True,
                )
                while time.monotonic() < deadline:
                    try:
                        probe_result = docker_command(
                            docker,
                            [
                                "exec",
                                "-i",
                                f"{project}-airflow-postgres-1",
                                "psql",
                                "-U",
                                "airflow_verify",
                                "-d",
                                "airflow",
                                "-v",
                                f"run_id={probe_run_id}",
                                "-Atf",
                                "-",
                            ],
                            input_text=(
                                "select ti.state from task_instance ti join dag_run dr "
                                "on dr.dag_id=ti.dag_id and dr.run_id=ti.run_id "
                                "where dr.dag_id='verification_probe' and dr.run_id=:'run_id' "
                                "and ti.task_id='record_process';\n"
                            ),
                            timeout=10,
                        )
                    except RuntimeError as error:
                        raise RuntimeError(
                            f"Airflow executor probe state query failed: {error}"
                        ) from error
                    if probe_result.returncode == 0 and probe_result.stdout.strip() == "success":
                        break
                    if probe_result.returncode == 0 and probe_result.stdout.strip() == "failed":
                        raise RuntimeError("Synthetic executor probe task failed")
                    time.sleep(1)
                else:
                    raise RuntimeError(
                        "Synthetic executor probe did not reach success within "
                        f"{READINESS_TIMEOUT_SECONDS} seconds; last query exit="
                        f"{probe_result.returncode if probe_result else 'none'}, stdout="
                        f"{probe_result.stdout.strip() if probe_result else ''!r}, stderr="
                        f"{probe_result.stderr.strip() if probe_result else ''!r}"
                    )
                print(
                    f"Synthetic executor probe succeeded: run {probe_run_id}; "
                    "LocalExecutor task and child process completed."
                )
                accounting.executed.add("probe")
                accounting.passed.add("probe")
                if selected_scenarios == frozenset({"probe"}) or (
                    browser and selected_scenarios == frozenset({"browser-operations"})
                ):
                    accounting.verify()
                    raise AirflowScenarioCompleteError
            fixture = seed_airflow_bronze_fixture(docker, project, directory)
            (directory / "storage" / "bronze-gate-mode").write_text("hold", encoding="utf-8")
            dag_ready = False
            dag_deadline = time.monotonic() + READINESS_TIMEOUT_SECONDS
            while time.monotonic() < dag_deadline:
                check_dag = docker_command(
                    docker, ["exec", scheduler, "airflow", "dags", "list", "--output", "json"]
                )
                if (
                    check_dag.returncode == 0
                    and '"dag_id": "verification_probe"' in check_dag.stdout
                ):
                    dag_ready = True
                    break
                time.sleep(2)
            if not dag_ready:
                raise RuntimeError("Synthetic DAG did not become available in Airflow metadata.")
            if selected_scenarios == frozenset({"recovery-fixture"}):
                unpaused = docker_command(
                    docker,
                    ["exec", scheduler, "airflow", "dags", "unpause", "dataris_application_bronze"],
                )
                if unpaused.returncode:
                    raise RuntimeError(
                        f"Could not unpause the recovery fixture DAG: {unpaused.stderr.strip()}"
                    )
                operations_endpoint = (
                    f"/api/v1/workspaces/{fixture['workspace_id']}/projects/"
                    f"{fixture['project_id']}/operations"
                )
                cancellation = run_cooperative_cancellation(
                    docker,
                    project,
                    scheduler,
                    directory,
                    fixture,
                    operations_endpoint,
                    require_task_traceback=False,
                )
                print(
                    "Prepared real cancelled operation through the application service: "
                    f"{cancellation['operation_id']} (attempt {cancellation['attempt']})."
                )
                (directory / "storage" / "bronze-gate-mode").write_text("hold", encoding="utf-8")
                run_orphan_recovery_scenario(docker, project, scheduler, directory, fixture)
                records = prepare_recovery_records(docker, project, fixture)
                manifest = capture_recovery_fixture_manifest(docker, project, fixture, directory)
                airflow_metadata = docker_command(
                    docker,
                    [
                        "exec",
                        f"{project}-airflow-postgres-1",
                        "psql",
                        "-U",
                        "airflow_verify",
                        "-d",
                        "airflow",
                        "-Atc",
                        (
                            "select json_build_object("
                            "'dag_runs',(select json_agg(json_build_object('dag_id',dag_id,"
                            "'run_id',run_id,'state',state) order by run_id) from dag_run "
                            "where dag_id in ('dataris_application_bronze','verification_probe')),"
                            "'task_instances',(select json_agg(json_build_object('dag_id',dag_id,"
                            "'run_id',run_id,'task_id',task_id,'state',state) "
                            "order by dag_id,run_id,task_id) from task_instance "
                            "where dag_id in ('dataris_application_bronze','verification_probe')))"
                        ),
                    ],
                )
                if airflow_metadata.returncode:
                    raise RuntimeError(
                        "Could not capture Airflow fixture metadata: "
                        f"{airflow_metadata.stderr.strip()}"
                    )
                manifest["airflow_metadata"] = json.loads(airflow_metadata.stdout)
                (directory / "config" / "recovery-comparison.json").write_text(
                    json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
                )
                print(
                    "Pre-backup recovery assertions passed: "
                    f"{manifest['counts']}; cancelled operation "
                    f"{cancellation['operation_id']}; upload {records['upload_session_id']}; "
                    f"Airflow DAG runs {len(manifest['airflow_metadata']['dag_runs'])}."
                )
                stopped = airflow_compose_command(
                    docker,
                    project,
                    [
                        "stop",
                        "application-api",
                        "airflow-api-server",
                        "airflow-scheduler",
                        "airflow-dag-processor",
                        "recovery-keycloak",
                    ],
                    env_file=env_file,
                )
                if stopped.returncode:
                    raise RuntimeError(
                        f"Could not quiesce recovery fixture writers: {stopped.stderr.strip()}"
                    )
                accounting.executed.add("recovery-fixture")
                accounting.passed.add("recovery-fixture")
                accounting.verify()
                raise AirflowScenarioCompleteError
            needs_bronze = bool(
                selected_scenarios
                & {
                    "orphan-recovery",
                    "cooperative-cancellation",
                    "forced-cancellation",
                    "browser-operations",
                }
            )
            lifecycle_scenarios = (
                "acquisition-recovery",
                "acquisition-cancellation",
                "acquisition-retry",
                "acquisition-duplicate",
                "acquisition-stale-owner",
                "acquisition-quota",
            )
            lifecycle_errors = []
            for scenario in lifecycle_scenarios:
                if scenario not in selected_scenarios:
                    continue
                try:
                    accounting.details[scenario] = run_acquisition_lifecycle_scenario(
                        docker, project, fixture, scenario, env_file
                    )
                    accounting.executed.add(scenario)
                    accounting.passed.add(scenario)
                except Exception as error:
                    accounting.executed.add(scenario)
                    accounting.failed[scenario] = str(error)
                    lifecycle_errors.append(f"{scenario}: {error}")
            if lifecycle_errors:
                raise RuntimeError("; ".join(lifecycle_errors))
            if selected_scenarios & {
                "managed-url-acquisition",
                "managed-api-acquisition",
                "crawl-acquisition-handoff",
            }:
                scenario_errors = []
                for scenario in (
                    "managed-url-acquisition",
                    "managed-api-acquisition",
                    "crawl-acquisition-handoff",
                ):
                    if scenario not in selected_scenarios:
                        continue
                    try:
                        run_managed_acquisition_scenario(
                            docker, project, scheduler, fixture, scenario
                        )
                        accounting.executed.add(scenario)
                        accounting.passed.add(scenario)
                    except Exception as error:
                        accounting.executed.add(scenario)
                        accounting.failed[scenario] = str(error)
                        scenario_errors.append(f"{scenario}: {error}")
                        print(f"Scenario failed; continuing: {scenario}: {error}", file=sys.stderr)
                if scenario_errors:
                    raise RuntimeError("; ".join(scenario_errors))
                accounting.verify()
                raise AirflowScenarioCompleteError
            if airflow_scenario_requested(selected_scenarios, "managed-bronze"):
                unpaused = docker_command(
                    docker,
                    ["exec", scheduler, "airflow", "dags", "unpause", "dataris_application_bronze"],
                )
                if unpaused.returncode:
                    raise RuntimeError(
                        f"Could not unpause isolated Bronze DAG: {unpaused.stderr.strip()}"
                    )
                bronze_path = (
                    f"/api/v1/workspaces/{fixture['workspace_id']}/projects/{fixture['project_id']}"
                )
                status_code, submission = application_api_response(
                    docker,
                    project,
                    "POST",
                    bronze_path + "/operations/bronze",
                    fixture,
                    {"asset_id": fixture["asset_id"]},
                )
                if status_code != 202:
                    raise RuntimeError(
                        f"Managed Bronze submission failed: {status_code} {submission}"
                    )
                operation_endpoint = bronze_path + f"/operations/{submission['operation_id']}"
                deadline = time.monotonic() + 180
                while True:
                    observed = application_api_request(
                        docker, project, "GET", operation_endpoint, fixture
                    )
                    if observed.get("status") in {"succeeded", "failed", "cancelled"}:
                        break
                    if time.monotonic() >= deadline:
                        raise RuntimeError(
                            f"Managed Bronze Airflow run timed out: {submission['airflow_run_id']}"
                        )
                    time.sleep(2)
                if observed.get("status") != "succeeded":
                    raise RuntimeError(f"Managed Bronze operation did not succeed: {observed}")
                output_ids = observed.get("output_asset_ids")
                if not isinstance(output_ids, list) or len(output_ids) != 1:
                    raise RuntimeError(f"Managed Bronze output binding is invalid: {output_ids}")
                readback_script = """import json, sys, uuid
sys.path.insert(0, "/app/apps/api")
from sqlalchemy import select
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine
from dataris.registry import (
    application_operations, asset_locations, assets, processing_executions,
    project_storage_reservations,
)
engine = create_postgres_engine(DatabaseSettings.from_mapping(
    load_yaml("/run/config/database.yml")["database"]
))
operation_id = uuid.UUID(sys.argv[1])
with engine.connect() as connection:
    operation = connection.execute(
        select(application_operations).where(application_operations.c.id == operation_id)
    ).mappings().one()
    output = connection.execute(
        select(assets).where(assets.c.id == uuid.UUID(operation["output_asset_ids"][0]))
    ).mappings().one()
    locations = connection.execute(
        select(asset_locations).where(asset_locations.c.asset_id == output["id"])
    ).mappings().all()
    execution = connection.execute(
        select(processing_executions).where(
            processing_executions.c.id == operation["execution_id"]
        )
    ).mappings().one()
    reservation = connection.execute(
        select(project_storage_reservations).where(
            project_storage_reservations.c.operation_id == str(operation_id)
        )
    ).mappings().one()
    print(json.dumps({
        "operation": {
            "status": operation["status"], "attempt": operation["attempt"],
            "output_asset_ids": operation["output_asset_ids"],
            "execution_id": str(operation["execution_id"]),
        },
        "output": {
            "id": str(output["id"]), "state": output["state"],
            "byte_size": output["byte_size"], "integrity": output["integrity"],
            "provenance_refs": output["provenance_refs"],
        },
        "locations": [{
            "storage_id": str(item["storage_id"]),
            "relative_path": item["relative_path"],
            "availability": item["availability"],
            "integrity_status": item["integrity_status"],
        } for item in locations],
        "execution": {
            "id": str(execution["id"]),
            "asset_id": str(execution["asset_id"]), "status": execution["status"],
            "application_operation_id": str(execution["application_operation_id"]),
            "application_attempt": execution["application_attempt"],
        },
        "reservation": {
            "state": reservation["state"], "actual_bytes": reservation["actual_bytes"],
            "asset_id": str(reservation["asset_id"]),
        },
    }, default=str))
engine.dispose()
"""
                readback = docker_command(
                    docker,
                    [
                        "exec",
                        f"{project}-application-api-1",
                        "python",
                        "-c",
                        readback_script,
                        submission["operation_id"],
                    ],
                )
                if readback.returncode:
                    raise RuntimeError(
                        "Could not independently read managed Bronze records: "
                        f"{readback.stderr.strip()}"
                    )
                persisted = json.loads(readback.stdout)
                if (
                    persisted["operation"]["status"] != "succeeded"
                    or persisted["operation"]["attempt"] != 1
                    or persisted["operation"]["output_asset_ids"] != output_ids
                    or persisted["output"]["state"] != "finalized"
                    or f"processing:{persisted['execution']['id']}"
                    not in persisted["output"]["provenance_refs"]
                    or len(persisted["locations"]) != 1
                    or persisted["locations"][0]["storage_id"] != fixture["output_storage_id"]
                    or persisted["locations"][0]["availability"] != "available"
                    or persisted["locations"][0]["integrity_status"] != "verified"
                    or persisted["execution"]["status"] != "succeeded"
                    or persisted["execution"]["asset_id"] != fixture["asset_id"]
                    or persisted["execution"]["application_operation_id"]
                    != submission["operation_id"]
                    or persisted["execution"]["application_attempt"] != 1
                    or persisted["reservation"]["state"] != "committed"
                    or persisted["reservation"]["asset_id"] != output_ids[0]
                    or persisted["reservation"]["actual_bytes"] != persisted["output"]["byte_size"]
                ):
                    raise RuntimeError(
                        f"Managed Bronze persisted bindings are inconsistent: {persisted}"
                    )
                relative_path = Path(persisted["locations"][0]["relative_path"])
                output_path = directory / "storage" / "bronze-output" / relative_path
                if not output_path.is_file():
                    raise RuntimeError(f"Managed Bronze evidence file is missing: {relative_path}")
                content = output_path.read_bytes()
                output_sha256 = hashlib.sha256(content).hexdigest()
                if (
                    len(content) != persisted["output"]["byte_size"]
                    or output_sha256 != persisted["output"]["integrity"].get("observed_sha256")
                    or persisted["reservation"]["actual_bytes"] != len(content)
                ):
                    raise RuntimeError(
                        "Managed Bronze evidence bytes do not match registry integrity"
                    )
                evidence_document = json.loads(content)
                if (
                    evidence_document.get("processing", {}).get("outcome") != "succeeded"
                    or evidence_document.get("discovery", {}).get("input", {}).get("sha256")
                    != hashlib.sha256(b'"Region","Value"\n"north",1\n"south",2\n').hexdigest()
                    or evidence_document.get("integrity", {}).get("outcome") != "pass"
                    or evidence_document.get("quality_assessments", [{}])[0].get("result") != "pass"
                    or evidence_document.get("discovery", {})
                    .get("structures", [{}])[0]
                    .get("row_count", {})
                    .get("value")
                    != 2
                ):
                    raise RuntimeError("Managed Bronze evidence content is incorrect")
                accounting.details["managed-bronze"] = {
                    "operation_id": submission["operation_id"],
                    "output_asset_id": output_ids[0],
                    "output_path": relative_path.as_posix(),
                    "byte_size": len(content),
                    "sha256": output_sha256,
                    "input_sha256": evidence_document["input"]["sha256"],
                    "processing_execution_id": persisted["execution"]["id"],
                    "quota_state": persisted["reservation"]["state"],
                }
                accounting.executed.add("managed-bronze")
                accounting.passed.add("managed-bronze")
                print(
                    f"Managed Bronze Airflow output verified: asset {output_ids[0]}; "
                    f"bytes {len(content)}; SHA-256 {output_sha256}; quota committed."
                )
            if airflow_scenario_requested(selected_scenarios, "managed-silver"):
                unpaused = docker_command(
                    docker,
                    ["exec", scheduler, "airflow", "dags", "unpause", "dataris_application_silver"],
                )
                if unpaused.returncode:
                    raise RuntimeError(
                        f"Could not unpause isolated Silver DAG: {unpaused.stderr.strip()}"
                    )
                silver_path = (
                    f"/api/v1/workspaces/{fixture['workspace_id']}/projects/{fixture['project_id']}"
                )
                recipe = application_api_request(
                    docker,
                    project,
                    "POST",
                    silver_path + "/transformation-recipes",
                    fixture,
                    {
                        "name": "Synthetic Airflow Silver",
                        "description": "Verifier-owned managed Silver execution",
                        "configuration": {
                            "contract_version": "1.0",
                            "kind": "silver_transformation",
                            "columns": [
                                {"source": "Region", "name": "region", "type": "string"},
                                {"source": "Value", "name": "value", "type": "int64"},
                            ],
                        },
                    },
                )
                operation_status, operation = application_api_response(
                    docker,
                    project,
                    "POST",
                    silver_path + "/operations/silver",
                    fixture,
                    {
                        "asset_id": fixture["asset_id"],
                        "recipe_id": recipe["id"],
                        "recipe_revision": 1,
                    },
                )
                if operation_status != 202:
                    api_logs = airflow_compose_command(
                        docker,
                        project,
                        ["logs", "--tail=100", "application-api"],
                        env_file=env_file,
                    )
                    diagnostic_lines = [
                        line
                        for line in (api_logs.stdout or "").splitlines()
                        if "API request failed" in line or "operations/silver" in line
                    ]
                    raise RuntimeError(
                        f"Managed Silver submission failed ({operation_status}): {operation}; "
                        f"sanitized API diagnostics: {diagnostic_lines[-12:]}"
                    )
                operation_endpoint = silver_path + f"/operations/{operation['operation_id']}"
                deadline = time.monotonic() + 180
                while True:
                    observed = application_api_request(
                        docker, project, "GET", operation_endpoint, fixture
                    )
                    if observed.get("status") in {"succeeded", "failed", "cancelled"}:
                        break
                    if time.monotonic() >= deadline:
                        raise RuntimeError(
                            f"Managed Silver Airflow run timed out: {operation['airflow_run_id']}"
                        )
                    time.sleep(2)
                if observed.get("status") != "succeeded":
                    worker_logs = airflow_compose_command(
                        docker,
                        project,
                        ["logs", "--tail=120", "application-api"],
                        env_file=env_file,
                    )
                    raise RuntimeError(
                        f"Managed Silver operation did not succeed: {observed}; "
                        f"application worker diagnostics: "
                        f"{(worker_logs.stdout or '')[-12000:]}"
                    )
                output_ids = observed.get("output_asset_ids")
                if not isinstance(output_ids, list) or len(output_ids) != 1:
                    raise RuntimeError(f"Managed Silver output binding is invalid: {output_ids}")
                readback_script = """import json, sys, uuid
sys.path.insert(0, "/app/apps/api")
from sqlalchemy import select
from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine
from dataris.registry import (
    application_operations, asset_locations, assets, processing_executions,
    project_storage_reservations,
)
from dataris_api.identity import recipes

engine = create_postgres_engine(DatabaseSettings.from_mapping(
    load_yaml("/run/config/database.yml")["database"]
))
operation_id = uuid.UUID(sys.argv[1])
with engine.connect() as connection:
    operation = connection.execute(
        select(application_operations).where(application_operations.c.id == operation_id)
    ).mappings().one()
    output_id = uuid.UUID(operation["output_asset_ids"][0])
    output = connection.execute(
        select(assets).where(assets.c.id == output_id)
    ).mappings().one()
    locations = connection.execute(
        select(asset_locations).where(asset_locations.c.asset_id == output_id)
    ).mappings().all()
    execution = connection.execute(
        select(processing_executions).where(
            processing_executions.c.id == operation["execution_id"]
        )
    ).mappings().one()
    reservation = connection.execute(
        select(project_storage_reservations).where(
            project_storage_reservations.c.operation_id == str(operation_id)
        )
    ).mappings().one()
    recipe = connection.execute(
        select(recipes).where(
            recipes.c.id == operation["recipe_id"],
            recipes.c.revision == operation["recipe_revision"],
        )
    ).mappings().one()
    evidence = {
        "operation": {
            "status": operation["status"],
            "attempt": operation["attempt"],
            "output_asset_ids": operation["output_asset_ids"],
            "execution_id": str(operation["execution_id"]),
            "recipe_id": str(operation["recipe_id"]),
            "recipe_revision": operation["recipe_revision"],
        },
        "output": {
            "id": str(output["id"]),
            "state": output["state"],
            "role": output["role"],
            "media_type": output["media_type"],
            "dataset_id": str(output["dataset_id"]),
            "byte_size": output["byte_size"],
            "integrity": output["integrity"],
            "relationships": output["relationships"],
            "provenance_refs": output["provenance_refs"],
        },
        "locations": [{
            "id": str(item["id"]),
            "storage_id": str(item["storage_id"]),
            "relative_path": item["relative_path"],
            "availability": item["availability"],
            "integrity_status": item["integrity_status"],
        } for item in locations],
        "execution": {
            "id": str(execution["id"]),
            "asset_id": str(execution["asset_id"]),
            "status": execution["status"],
            "application_operation_id": str(execution["application_operation_id"]),
            "application_attempt": execution["application_attempt"],
        },
        "reservation": {
            "state": reservation["state"],
            "reserved_bytes": reservation["reserved_bytes"],
            "actual_bytes": reservation["actual_bytes"],
            "asset_id": str(reservation["asset_id"]),
        },
        "recipe_fingerprint": recipe["fingerprint"],
    }
    print(json.dumps(evidence, default=str))
engine.dispose()
"""
                readback = docker_command(
                    docker,
                    [
                        "exec",
                        f"{project}-application-api-1",
                        "python",
                        "-c",
                        readback_script,
                        operation["operation_id"],
                    ],
                )
                if readback.returncode:
                    raise RuntimeError(
                        "Could not independently read managed Silver records: "
                        f"{readback.stderr.strip()}"
                    )
                persisted = json.loads(readback.stdout)
                relationships = persisted["output"]["relationships"]
                lineage_execution = f"processing:{persisted['execution']['id']}"
                if persisted["operation"]["status"] != "succeeded":
                    raise RuntimeError("Persisted managed Silver operation is not successful")
                if persisted["operation"]["attempt"] != 1:
                    raise RuntimeError("Persisted managed Silver attempt is incorrect")
                if persisted["operation"]["output_asset_ids"] != output_ids:
                    raise RuntimeError("Managed Silver output binding differs from the API result")
                if persisted["operation"]["recipe_revision"] != 1:
                    raise RuntimeError("Managed Silver recipe revision binding is incorrect")
                if (
                    persisted["output"]["state"] != "finalized"
                    or persisted["output"]["role"] != "derived"
                    or persisted["output"]["media_type"] != "application/vnd.apache.parquet"
                    or persisted["output"]["dataset_id"] != fixture["dataset_id"]
                ):
                    raise RuntimeError("Managed Silver output registration is inconsistent")
                location = persisted["locations"]
                if (
                    len(location) != 1
                    or location[0]["storage_id"] != fixture["output_storage_id"]
                    or location[0]["availability"] != "available"
                    or location[0]["integrity_status"] != "verified"
                ):
                    raise RuntimeError("Managed Silver storage location is not verified")
                if (
                    persisted["execution"]["status"] != "succeeded"
                    or persisted["execution"]["asset_id"] != fixture["asset_id"]
                    or persisted["execution"]["application_operation_id"]
                    != operation["operation_id"]
                    or persisted["execution"]["application_attempt"] != 1
                ):
                    raise RuntimeError("Managed Silver processing execution identity is incorrect")
                if (
                    persisted["reservation"]["state"] != "committed"
                    or persisted["reservation"]["asset_id"] != output_ids[0]
                    or persisted["reservation"]["actual_bytes"] != persisted["output"]["byte_size"]
                ):
                    raise RuntimeError("Managed Silver quota settlement is inconsistent")
                if (
                    persisted["recipe_fingerprint"] == ""
                    or str(fixture["asset_id"]) not in {item["asset_ref"] for item in relationships}
                    or lineage_execution not in persisted["output"]["provenance_refs"]
                ):
                    raise RuntimeError("Managed Silver recipe identity or lineage is missing")
                relative_path = Path(persisted["locations"][0]["relative_path"])
                output_path = directory / "storage" / "bronze-output" / relative_path
                if not output_path.is_file():
                    raise RuntimeError(f"Managed Silver Parquet output is missing: {relative_path}")
                content = output_path.read_bytes()
                output_sha256 = hashlib.sha256(content).hexdigest()
                if (
                    len(content) != persisted["output"]["byte_size"]
                    or output_sha256 != persisted["output"]["integrity"].get("observed_sha256")
                    or persisted["reservation"]["actual_bytes"] != len(content)
                ):
                    raise RuntimeError(
                        "Managed Silver output bytes do not match registry integrity"
                    )
                import pyarrow as pa
                import pyarrow.parquet as parquet

                table = parquet.read_table(output_path)
                expected_rows = [{"region": "north", "value": 1}, {"region": "south", "value": 2}]
                actual_rows = [
                    {"region": row["region"], "value": row["value"]} for row in table.to_pylist()
                ]
                if (
                    table.schema.field("region").type != pa.string()
                    or table.schema.field("value").type != pa.int64()
                    or actual_rows != expected_rows
                ):
                    raise RuntimeError(
                        "Managed Silver Parquet content/schema mismatch: "
                        f"{table.schema}, {actual_rows}"
                    )
                accounting.details["managed-silver"] = {
                    "operation_id": operation["operation_id"],
                    "recipe_revision": persisted["operation"]["recipe_revision"],
                    "output_asset_id": output_ids[0],
                    "output_path": relative_path.as_posix(),
                    "byte_size": len(content),
                    "sha256": output_sha256,
                    "row_count": table.num_rows,
                    "schema": str(table.schema),
                    "lineage_execution_id": persisted["execution"]["id"],
                    "quota_state": persisted["reservation"]["state"],
                    "expected_rows": expected_rows,
                }
                accounting.executed.add("managed-silver")
                accounting.passed.add("managed-silver")
                print(
                    f"Managed Silver Airflow execution succeeded: operation "
                    f"{operation['operation_id']}; run {operation['airflow_run_id']}; "
                    f"verified Parquet output {output_ids[0]}; rows {table.num_rows}; "
                    f"bytes {len(content)}; SHA-256 {output_sha256}; quota committed."
                )
            if needs_bronze:
                unpaused = docker_command(
                    docker,
                    ["exec", scheduler, "airflow", "dags", "unpause", "dataris_application_bronze"],
                )
                if unpaused.returncode:
                    raise RuntimeError(
                        f"Could not unpause isolated Bronze DAG: {unpaused.stderr.strip()}"
                    )
            cancellation_endpoint = (
                f"/api/v1/workspaces/{fixture['workspace_id']}/projects/"
                f"{fixture['project_id']}/operations"
            )
            if not browser and airflow_scenario_requested(
                selected_scenarios, "cooperative-cancellation"
            ):
                cancel_operation = run_cooperative_cancellation(
                    docker, project, scheduler, directory, fixture, cancellation_endpoint
                )
                accounting.executed.add("cooperative-cancellation")
                accounting.passed.add("cooperative-cancellation")
                print(
                    f"Cooperative cancellation: operation {cancel_operation['operation_id']}; "
                    f"attempt {cancel_operation['attempt']}; processing execution "
                    f"{cancel_operation['execution_id']}; Airflow run "
                    f"{cancel_operation['airflow_run_id']} ({cancel_operation['airflow_state']}); "
                    f"worker PID {cancel_operation['worker_pid']} under task PID "
                    f"{cancel_operation['task_pid']}; cancellation requested at "
                    f"{cancel_operation['cancellation_requested_at']}; operation and execution "
                    f"{cancel_operation['execution_status']}; reservation "
                    f"{cancel_operation['reservation_id']} {cancel_operation['reservation_state']} "
                    f"released {cancel_operation['release_count']} time; independent DB read.\n"
                    f"Sanitized CLI cancellation traceback:\n{cancel_operation['cli_diagnostic']}"
                )
            if not browser and airflow_scenario_requested(
                selected_scenarios, "forced-cancellation"
            ):
                forced = run_forced_cancellation(
                    docker,
                    project,
                    scheduler,
                    directory,
                    fixture,
                    cancellation_endpoint,
                )
                accounting.executed.add("forced-cancellation")
                accounting.passed.add("forced-cancellation")
                print(
                    "Forced cancellation confirmed: "
                    f"operation {forced['operation_id']}; attempt 1; "
                    f"Airflow run {forced['airflow_run_id']}; processing execution "
                    f"{forced['execution_id']}; task PID {forced['task_pid']}; "
                    f"CLI PID {forced['cli_pid']}; child PID {forced['child_pid']}; "
                    f"process group {forced['process_group']}; reservation "
                    f"{forced['reservation_id']} released once."
                )
            if browser and airflow_scenario_requested(selected_scenarios, "browser-operations"):
                recovery = browser_recovery_fixture(docker, project, scheduler, directory, fixture)
                print(
                    f"Browser recovery fixture: operation {recovery['operation_id']}; "
                    f"terminated attempt 1; run {recovery['airflow_run_id']}."
                )
                browser_acceptance(docker, project, directory, env_file, fixture)
                accounting.executed.add("browser-operations")
                accounting.passed.add("browser-operations")
            if "orphan-recovery" not in selected_scenarios:
                print("Selected Airflow scenario(s) completed.")
                accounting.verify()
                raise AirflowScenarioCompleteError
            accounting.executed.add("orphan-recovery")
            result = run_orphan_recovery_scenario(docker, project, scheduler, directory, fixture)
            accounting.passed.add("orphan-recovery")
            accounting.verify()
        except AirflowScenarioCompleteError:
            result = 0
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as error:
            print(f"Airflow verification failed: {error}", file=sys.stderr)
            log_services = ["airflow-scheduler", "airflow-api-server", "application-api"]
            if browser:
                log_services.extend(["keycloak", "api", "browser-frontend"])
            logs = airflow_compose_command(
                docker, project, ["logs", "--tail=35", *log_services], env_file=env_file
            )
            if logs.stdout:
                print(logs.stdout, file=sys.stderr)
                # Preserve the selected cancellation run's durable state before the
                # execution-owned database volumes are removed below.
                if selected_scenarios == frozenset({"cooperative-cancellation"}):
                    state_script = (
                        "import json,uuid; from sqlalchemy import select; "
                        "from dataris.configuration import load_yaml; "
                        "from dataris.database import DatabaseSettings,create_postgres_engine; "
                        "from dataris.registry import application_operations,processing_executions,"
                        "project_storage_reservations; "
                        "cfg=load_yaml('/run/config/database.yml')['database']; "
                        "e=create_postgres_engine(DatabaseSettings.from_mapping(cfg)); "
                        "c=e.connect(); "
                        "ops=c.execute(select(application_operations)).mappings().all(); "
                        "print(json.dumps({'operations':[dict(r) for r in ops]},default=str)); "
                        "c.close(); e.dispose()"
                    )
                    state = docker_command(
                        docker,
                        ["exec", f"{project}-application-api-1", "python", "-c", state_script],
                    )
                    if state.returncode == 0:
                        print(
                            "Independent application database snapshot before cleanup: "
                            f"{state.stdout.strip()}",
                            file=sys.stderr,
                        )
            containers = docker_command(
                docker, ["ps", "-aq", "--filter", f"label=com.docker.compose.project={project}"]
            )
            for container_id in containers.stdout.splitlines():
                details = docker_command(
                    docker,
                    [
                        "inspect",
                        "--format",
                        "{{.Name}} {{.State.Status}} {{.State.ExitCode}}",
                        container_id,
                    ],
                )
                print(details.stdout.strip(), file=sys.stderr)
                tail = docker_command(docker, ["logs", "--tail=100", container_id])
                combined_logs = tail.stdout + tail.stderr
                if combined_logs:
                    print(combined_logs[-5000:], file=sys.stderr)
                    safe_name = details.stdout.strip().split()[0].strip("/")
                    log_path = directory / f"{safe_name}.log"
                    log_path.write_text(combined_logs, encoding="utf-8")
                    print(f"Retained verifier diagnostics at {log_path}.", file=sys.stderr)
        finally:
            evidence_path = persist_sanitized_evidence(
                execution_id,
                {
                    "execution_id": execution_id,
                    "requested_scenarios": sorted(execution_scenarios),
                    "executed_scenarios": sorted(execution_accounting.executed),
                    "passed_scenarios": sorted(execution_accounting.passed),
                    "failed_scenarios": execution_accounting.failed,
                    "scenario_details": execution_accounting.details,
                    "missing_scenarios": sorted(execution_accounting.missing),
                    "result": result,
                    "project": project,
                },
                task_id=(
                    "121"
                    if selected_scenarios
                    & {"managed-bronze", "managed-silver", "managed-gold", "managed-pipeline"}
                    else "101"
                ),
            )
            print(f"Sanitized execution evidence retained at {evidence_path}", flush=True)
            preserve_browser_stack = (
                (browser and airflow_scenario_requested(selected_scenarios, "browser-operations"))
                or selected_scenarios == frozenset({"recovery-fixture"})
                and result == 0
            )
            stopped = (
                None
                if preserve_browser_stack
                else airflow_compose_command(
                    docker,
                    project,
                    [
                        "--profile",
                        "browser",
                        "--profile",
                        "recovery",
                        "down",
                        "--volumes",
                        "--remove-orphans",
                    ],
                    env_file=env_file,
                )
            )
            if stopped is not None and stopped.returncode:
                print(
                    f"Owned verification cleanup failed: {stopped.stderr.strip()}", file=sys.stderr
                )
                network_clean = remove_owned_network(
                    docker, f"dataris-verify-{execution_id}", execution_id
                )
                result = 3 if not network_clean else result
            elif not preserve_browser_stack:
                print(f"Removed owned Compose stack {project}, its volumes and isolated network.")
            else:
                print(
                    f"Kept verified Compose stack {project} running; retained private run data at "
                    f"{directory}."
                )
        preserve_browser_stack = (
            (browser and airflow_scenario_requested(selected_scenarios, "browser-operations"))
            or selected_scenarios == frozenset({"recovery-fixture"})
            and result == 0
        )
        preserve_failed_diagnostics = result != 0
        if not preserve_browser_stack:
            if not remove_owned_network(docker, f"dataris-verify-{execution_id}", execution_id):
                result = 3
            if preserve_failed_diagnostics:
                print(f"Retained failed scenario diagnostics at {directory}.", file=sys.stderr)
            else:
                scratch_mounts_clean = clear_airflow_bind_mounts(docker, directory)
                if not scratch_mounts_clean or not remove_verification_directory(directory):
                    result = 3
        return result
    except (OSError, RuntimeError) as error:
        print(f"Could not prepare Airflow verification: {error}", file=sys.stderr)
        remove_verification_directory(directory)
        return 2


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
            scratch = verification_temporary_directory()
            probe = scratch / "write-check"
            probe.write_text("verification", encoding="utf-8")
            writable = probe.read_text(encoding="utf-8") == "verification"
            writable = remove_verification_directory(scratch) and writable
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
        report("current Airflow image", airflow_image_available(), "dataris-airflow:3.4.0")
        report(
            "verification Compose definition",
            VERIFICATION_COMPOSE_FILE.is_file(),
            str(VERIFICATION_COMPOSE_FILE.relative_to(ROOT)),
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
            "synthetic identity setup",
            True,
            "isolated realm and credentials are generated per execution",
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
            allowed = (
                bool(allowed_skip_pattern)
                and len(skip_summaries) == int(skipped.group(1))
                and all(re.search(allowed_skip_pattern, summary) for summary in skip_summaries)
            )
            if allowed:
                for summary in skip_summaries:
                    print(f"Supported platform limitation: {summary}")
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
                    r"(?:tests[\\/]test_airflow_process_supervision\.py:\d+: "
                    r"Linux procfs process supervision|test_local_storage\.py:\d+: "
                    r"symlinks are unavailable)$"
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
                r"(?:tests[\\/]test_airflow_process_supervision\.py:\d+: "
                r"Linux procfs process supervision|test_local_storage\.py:\d+: "
                r"symlinks are unavailable)$"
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
            remove_verification_directory(temporary_directory)


def main() -> int:
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
        print(
            "Verification requires CPython 3.12; invoke it through `uv run --locked`.",
            file=sys.stderr,
        )
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=(
            "offline",
            "integration",
            "s3",
            "airflow",
            "browser",
            "airflow-static",
            "full",
            "recover",
            "doctor",
            "profile",
        ),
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
        "--scenario",
        action="append",
        help="select an Airflow scenario (repeatable); default runs the comprehensive suite",
    )
    parser.add_argument(
        "--recover-only",
        action="store_true",
        help="run only the authenticated browser Recover action (browser mode)",
    )
    parser.add_argument(
        "pytest_args",
        nargs=argparse.REMAINDER,
        help="optional pytest selection and options after --",
    )
    arguments = parser.parse_args()
    mode = arguments.mode
    if mode in {"airflow", "browser"} and arguments.pytest_args:
        trailing_scenarios: list[str] = []
        remaining: list[str] = []
        pending_scenario = False
        for value in arguments.pytest_args:
            if pending_scenario:
                trailing_scenarios.append(value)
                pending_scenario = False
            elif value == "--scenario":
                pending_scenario = True
            else:
                remaining.append(value)
        if pending_scenario:
            parser.error("--scenario requires a scenario name")
        if trailing_scenarios:
            arguments.scenario = (arguments.scenario or []) + trailing_scenarios
            arguments.pytest_args = remaining
    if arguments.recover_only and mode != "browser":
        parser.error("--recover-only is valid only with browser mode")
    if arguments.recover_only:
        os.environ["DATARIS_VERIFY_RECOVER_ONLY"] = "1"
    if arguments.scenario:
        try:
            parse_airflow_scenarios(arguments.scenario)
        except ValueError as error:
            parser.error(str(error))
    if mode in {"doctor", "profile"}:
        return doctor(arguments.profile)
    if mode == "recover":
        return recover_abandoned_resources()
    pytest_args = arguments.pytest_args
    if "--recover-only" in pytest_args:
        parser.error("place --recover-only before the browser mode")
    if pytest_args[:1] == ["--"]:
        pytest_args = pytest_args[1:]
    try:
        configure_rclone()
    except RuntimeError as error:
        print(f"Verification prerequisite failed: {error}", file=sys.stderr)
        return 2
    os.environ["DATARIS_VERIFY_RUN_ID"] = uuid.uuid4().hex
    if arguments.scenario:
        os.environ["DATARIS_VERIFY_SCENARIOS"] = json.dumps(arguments.scenario)
    if mode == "offline":
        if not arguments.coverage:
            return pytest_run(
                "not postgres",
                pytest_args=pytest_args,
                require_no_skips=True,
                allowed_skip_pattern=(
                    r"(?:tests[\\/]test_airflow_process_supervision\.py:\d+: "
                    r"Linux procfs process supervision|test_local_storage\.py:\d+: "
                    r"symlinks are unavailable)$"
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
            "tests/test_registry.py::test_s3_acquisition_cancellation_preserves_unregistered_attempt_output",
            "apps/api/tests/test_acquisition_upload.py::test_s3_upload_session_resumes_and_finalizes_remote_content",
            "apps/api/tests/test_workspaces.py::test_authenticated_api_enforces_scope_and_archives_without_deleting",
        ]
        selected.extend(pytest_args)
        return integration(selected, s3_fixture=True)
    if mode in {"airflow", "browser"}:
        return airflow_stack(
            os.environ["DATARIS_VERIFY_RUN_ID"],
            browser=mode == "browser",
            scenarios=parse_airflow_scenarios(
                json.loads(os.environ.get("DATARIS_VERIFY_SCENARIOS", "null"))
            ),
        )
    if mode == "airflow-static":
        return airflow_static_analysis()
    return engineering(collect_coverage=True, pytest_args=pytest_args)


if __name__ == "__main__":
    raise SystemExit(main())
