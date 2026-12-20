from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import make_url

from dataris.api_acquisition import acquire_api
from dataris.asset_registry import AcquisitionCancelledError, AssetRegistry
from dataris.execution_owner import ProcessOwner, classify_process_owner
from dataris.network_security import PublicHTTPTransport, validate_public_url
from dataris.registry import Registry, RegistryError, acquisitions, api_checkpoints

pytestmark = pytest.mark.postgres


def _postgres_engine(tmp_path: Path):
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    base_engine = create_engine(dsn, pool_size=5, max_overflow=5)
    schema = f"api_test_{uuid4().hex}"
    with base_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(dsn)
    config = tmp_path / "database.yml"
    config.write_text(
        "database:\n"
        f"  host: {url.host}\n  port: {url.port or 5432}\n"
        f"  database: {url.database}\n  username: {url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["DATARIS_DATABASE_CONFIG"] = str(config)
    env["DATARIS_DATABASE_SCHEMA"] = schema
    if url.password:
        env["DATARIS_TEST_PASSWORD"] = url.password
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            "src/dataris/migrations/alembic.ini",
            "upgrade",
            "head",
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return base_engine.execution_options(schema_translate_map={None: schema}), base_engine, schema


def _dataset(identity: str) -> dict[str, Any]:
    return {"contract_version": "1.0", "id": identity, "kind": "dataset"}


def test_api_acquisition_persists_complete_byte_exact_pages_and_checkpoint(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = AssetRegistry()
    dataset_id, source_id, storage_id = uuid4(), uuid4(), uuid4()
    root = tmp_path / "api-root"
    root.mkdir()
    counts: dict[str, int] = {}
    race_checkpoint_on_request = False
    race_scope_key: str | None = None
    bodies = [b'{"rows":[1,2],"cursor":"0001"}\n', b'{"rows":[3],"cursor":"0002"}\n']
    resume_page_requests: list[int] = []
    cancel_page_requests: list[int] = []
    interrupt_third_page = True
    expired_page_requests: list[int] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def do_GET(self) -> None:
            nonlocal interrupt_third_page
            path = self.path.split("?", 1)[0]
            counts[path] = counts.get(path, 0) + 1
            if path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/single")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/external-redirect":
                self.send_response(302)
                self.send_header("Location", "http://example.invalid/private")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/oversized":
                body = b"x" * 1024
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/pages" and race_checkpoint_on_request and race_scope_key is not None:
                with engine.begin() as connection:
                    connection.execute(
                        update(api_checkpoints)
                        .where(
                            api_checkpoints.c.source_id == source_id,
                            api_checkpoints.c.dataset_id == dataset_id,
                            api_checkpoints.c.scope_key == race_scope_key,
                        )
                        .values(cursor="raced")
                    )
            if path == "/single":
                body = b'{ "exact" : true }\n'
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/csv":
                body = b"id,value\r\n001,exact\r\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=iso-8859-1")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/resume-pages":
                page_number = int(self.path.split("page=", 1)[1])
                resume_page_requests.append(page_number)
                body = json.dumps({"rows": [{"id": page_number}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if page_number < 3:
                    self.send_header("Link", f'</resume-pages?page={page_number + 1}>; rel="next"')
                self.end_headers()
                if page_number == 3 and interrupt_third_page:
                    interrupt_third_page = False
                    self.wfile.write(body[: max(1, len(body) // 2)])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                self.wfile.write(body)
                return
            if path == "/cancel-pages":
                page_number = int(self.path.split("page=", 1)[1]) if "page=" in self.path else 1
                cancel_page_requests.append(page_number)
                body = (
                    b'{"rows":[{"id":"committed"}],"cursor":"page-1"}'
                    if page_number == 1
                    else b'{"rows":[{"id":"continued"}],"cursor":"page-2"}'
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                if page_number == 1:
                    self.send_header("Link", '</cancel-pages?page=2>; rel="next"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/expired-pages":
                page_number = int(self.path.split("page=", 1)[1])
                expired_page_requests.append(page_number)
                if page_number == 2:
                    self.send_response(410)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = b'{"rows":[{"id":1}]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Link", '</expired-pages?page=2>; rel="next"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path in {"/pages", "/page-two"}:
                index = 0 if path == "/pages" else 1
                if index == 0 and counts[path] == 1:
                    self.send_response(429)
                    self.send_header("Retry-After", "0")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = bodies[index]
                if race_checkpoint_on_request:
                    body = ('{"rows":[],"cursor":"' + f"{index + 3:04d}" + '"}').encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if path == "/pages":
                    self.send_header("Link", '</page-two>; rel="next"')
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/paged":
                page_number = int(self.path.split("page=", 1)[1].split("&", 1)[0])
                rows = [] if page_number > 2 else [{"year": 2019 + page_number}]
                body = json.dumps(rows).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path in {"/limited", "/cycle"}:
                body = b'{"rows":[1],"cursor":"limit"}'
                self.send_response(200)
                next_path = "/cycle" if path == "/cycle" else "/limited"
                self.send_header("Link", f'<{next_path}>; rel="next"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/cycle":
                body = b'{"cursor":"cycle"}'
                self.send_response(200)
                self.send_header("Link", '</cycle>; rel="next"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(503 if counts[path] == 1 else 200)
            body = b'{"cursor":"retry"}'
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        with engine.begin() as connection:
            Registry().register(connection, "dataset", _dataset(str(dataset_id)))
            Registry().register(
                connection,
                "source",
                {
                    "contract_version": "1.0",
                    "id": str(source_id),
                    "kind": "source",
                    "name": "Synthetic API",
                    "access_locations": [base_url],
                    "access_method": "api",
                    "datasets": [{"id": str(dataset_id)}],
                    "refresh": {"policy": "manual"},
                    "acquisition_strategy": "incremental",
                    "collector": {"name": "test", "version": "1"},
                    "enabled": True,
                },
            )
            registry.register_storage_root(
                connection,
                {
                    "contract_version": "1.0",
                    "storage_id": str(storage_id),
                    "type": "local_filesystem",
                    "role": "preserved_data",
                    "root": {"uri": str(root)},
                    "access": {"read": "allowed", "write": "allowed"},
                    "capacity": {"minimum_free_bytes": 0},
                    "availability": "required",
                },
            )

        def run(
            query: dict[str, Any],
            *,
            max_pages: int = 10,
            max_bytes: int = 100_000_000,
            resume_cancelled: bool = False,
        ) -> dict[str, Any]:
            return acquire_api(
                registry,
                engine.connect,
                source_id=source_id,
                dataset_id=dataset_id,
                storage_id=storage_id,
                query={"endpoint": base_url + query.pop("path"), **query},
                max_pages=max_pages,
                retries=1,
                max_bytes=max_bytes,
                resume_cancelled=resume_cancelled,
                transport_factory=lambda: PublicHTTPTransport(
                    resolver=lambda host, port: (
                        ("127.0.0.1",)
                        if host in {"127.0.0.1", "localhost"}
                        else validate_public_url(f"http://{host}:{port}")
                    )
                ),
                url_validator=lambda url: validate_public_url(
                    url,
                    allow_private=urlsplit(url).hostname in {"127.0.0.1", "localhost"}
                    and urlsplit(url).port == int(base_url.rsplit(":", 1)[1]),
                ),
            )

        single_body = b'{ "exact" : true }\n'
        single = run({"path": "/single"})
        assert single["pages"][0]["byte_size"] == len(single_body)
        assert single["pages"][0]["sha256"] == hashlib.sha256(single_body).hexdigest()
        single_asset_id = single["pages"][0]["asset_id"]
        with engine.connect() as connection:
            asset = registry.get_asset(connection, single_asset_id)
            location = registry.list_locations(connection, single_asset_id)[0]
        assert (root / location.relative_path).read_bytes() == single_body
        assert asset.state == "finalized"

        redirected = run({"path": "/redirect"})
        assert redirected["pages"][0]["byte_size"] == len(single_body)
        with pytest.raises(ValueError, match="byte limit"):
            run({"path": "/oversized"}, max_bytes=64)
        with pytest.raises(ValueError, match="not publicly routable"):
            run({"path": "/external-redirect"})
        with pytest.raises(ValueError, match="between 1 and 100 MB"):
            run({"path": "/single"}, max_bytes=0)

        csv_body = b"id,value\r\n001,exact\r\n"
        csv_page = run({"path": "/csv"})
        with engine.connect() as connection:
            csv_asset = registry.get_asset(connection, csv_page["pages"][0]["asset_id"])
            csv_location = registry.list_locations(connection, csv_page["pages"][0]["asset_id"])[0]
        assert csv_asset.original_filename.endswith(".csv")
        assert csv_location.relative_path.endswith(".csv")
        assert (root / csv_location.relative_path).read_bytes() == csv_body

        pages = run(
            {
                "path": "/pages",
                "params": {"page": 0},
                "pagination": {"type": "next_link"},
                "strategy": "incremental",
                "cursor": {"path": ["cursor"]},
            }
        )
        assert len(pages["pages"]) == 2
        assert counts["/pages"] == 2 and counts["/page-two"] == 1
        assert pages["cursor_after"] == "0002"
        for info, body in zip(pages["pages"], bodies, strict=True):
            with engine.connect() as connection:
                loc = registry.list_locations(connection, info["asset_id"])[0]
            assert (root / loc.relative_path).read_bytes() == body

        paged = run(
            {
                "path": "/paged",
                "params": {"period": "2020:2021"},
                "pagination": {
                    "type": "offset",
                    "offset_parameter": "page",
                    "limit_parameter": "per_page",
                    "page_size": 1,
                    "start_offset": 1,
                },
            }
        )
        assert [item["page"] for item in paged["pages"]] == [1, 2, 3]
        assert counts["/paged"] == 3
        paged_rows = []
        for item in paged["pages"]:
            with engine.connect() as connection:
                location = registry.list_locations(connection, item["asset_id"])[0]
            paged_rows.append(json.loads((root / location.relative_path).read_bytes()))
        assert paged_rows == [
            [{"year": 2020}],
            [{"year": 2021}],
            [],
        ]

        resume_query = {
            "endpoint": base_url + "/resume-pages",
            "params": {"page": 1},
            "pagination": {"type": "next_link"},
        }
        with pytest.raises(httpx.RemoteProtocolError):
            acquire_api(
                registry,
                engine.connect,
                source_id=source_id,
                dataset_id=dataset_id,
                storage_id=storage_id,
                query=resume_query,
                retries=0,
                transport_factory=lambda: PublicHTTPTransport(
                    resolver=lambda _host, _port: ("127.0.0.1",)
                ),
                url_validator=lambda url: validate_public_url(url, allow_private=True),
            )
        with engine.connect() as connection:
            interrupted_attempt = (
                connection.execute(
                    select(acquisitions)
                    .where(
                        acquisitions.c.source_id == source_id,
                        acquisitions.c.status == "failed",
                    )
                    .order_by(acquisitions.c.started_at.desc())
                )
                .mappings()
                .first()
            )
        assert interrupted_attempt is not None
        checkpoint = interrupted_attempt["response_metadata"]["api_checkpoint"]
        assert checkpoint["last_committed_page"] == 2
        assert checkpoint["next_url"].endswith("/resume-pages?page=3")
        assert checkpoint["committed_records"] == 2
        child_environment = os.environ.copy()
        child_environment.update(
            {
                "DATARIS_DATABASE_SCHEMA": schema,
                "RESUME_SOURCE_ID": str(source_id),
                "RESUME_DATASET_ID": str(dataset_id),
                "RESUME_STORAGE_ID": str(storage_id),
                "RESUME_QUERY": json.dumps(resume_query),
                "DATARIS_GATE_PATH": str(tmp_path / "api-child-ready.json"),
                "RESUME_PAUSE_ONCE": "1",
            }
        )
        child_code = (
            "import json, os, time\n"
            "from contextlib import contextmanager\n"
            "from pathlib import Path\n"
            "from uuid import UUID\n"
            "from sqlalchemy import create_engine\n"
            "from dataris.api_acquisition import acquire_api\n"
            "from dataris.network_security import PublicHTTPTransport, validate_public_url\n"
            "from urllib.parse import urlsplit\n"
            "from dataris.asset_registry import AssetRegistry\n"
            "engine = create_engine(os.environ['DATARIS_TEST_DSN']).execution_options("
            "schema_translate_map={None: os.environ['DATARIS_DATABASE_SCHEMA']})\n"
            "gate = Path(os.environ['DATARIS_GATE_PATH'])\n"
            "pending_checkpoint = {}\n"
            "original = AssetRegistry.checkpoint_acquisition\n"
            "def checkpoint(self, connection, identity, *, checkpoint_key, checkpoint):\n"
            " result = original(self, connection, identity, checkpoint_key=checkpoint_key, "
            "checkpoint=checkpoint)\n"
            " pause = os.environ.pop('RESUME_PAUSE_ONCE', '') == '1'\n"
            " if checkpoint.get('last_committed_page', 0) >= 1 and pause:\n"
            "  identity_data = {'pid': os.getpid(), 'acquisition_id': str(identity), "
            "'page': checkpoint['last_committed_page']}\n"
            "  pending_checkpoint['identity'] = identity_data\n"
            " return result\n"
            "AssetRegistry.checkpoint_acquisition = checkpoint\n"
            "@contextmanager\n"
            "def connection_factory():\n"
            " with engine.connect() as connection:\n"
            "  yield connection\n"
            "  identity_data = pending_checkpoint.pop('identity', None)\n"
            "  if identity_data is not None:\n"
            "   gate.write_text(json.dumps(identity_data))\n"
            "   time.sleep(120)\n"
            "def fixture_validator(url):\n"
            " parsed = urlsplit(url)\n"
            " origin = urlsplit(json.loads(os.environ['RESUME_QUERY'])['endpoint'])\n"
            " return validate_public_url(url, allow_private=parsed.hostname == origin.hostname "
            "and parsed.port == origin.port)\n"
            "result = acquire_api(AssetRegistry(), connection_factory, "
            "source_id=UUID(os.environ['RESUME_SOURCE_ID']), "
            "dataset_id=UUID(os.environ['RESUME_DATASET_ID']), "
            "storage_id=UUID(os.environ['RESUME_STORAGE_ID']), "
            "query=json.loads(os.environ['RESUME_QUERY']), retries=0, "
            "transport_factory=lambda: PublicHTTPTransport(resolver=lambda host, port: "
            "('127.0.0.1',) if host in {'127.0.0.1', 'localhost'} else "
            "validate_public_url(f'http://{host}:{port}')), "
            "url_validator=fixture_validator)\n"
            "print(json.dumps({'acquisition_id': str(result['acquisition_id']), "
            "'pages': result['pages']}, default=str))\n"
            "engine.dispose()\n"
        )
        gate = Path(child_environment["DATARIS_GATE_PATH"])
        gate.unlink(missing_ok=True)
        resumed_process = subprocess.Popen(
            [sys.executable, "-u", "-c", child_code],
            cwd=Path(__file__).resolve().parents[1],
            env=child_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 30
        while not gate.exists() and resumed_process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert gate.exists(), resumed_process.communicate(timeout=5)
        child_identity = json.loads(gate.read_text(encoding="utf-8"))
        with engine.connect() as connection:
            running_attempt = registry.get_acquisition(
                connection, UUID(child_identity["acquisition_id"])
            )
        assert running_attempt is not None and running_attempt.status == "running"
        assert running_attempt.owner_pid == child_identity["pid"]
        if os.name == "nt":
            stopped = subprocess.run(
                [
                    shutil.which("taskkill.exe") or "taskkill.exe",
                    "/PID",
                    str(resumed_process.pid),
                    "/T",
                    "/F",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            assert stopped.returncode == 0, stopped.stderr
        else:
            resumed_process.kill()
        child_stdout, child_stderr = resumed_process.communicate(timeout=10)
        assert resumed_process.returncode != 0 and child_stdout == ""
        with engine.connect() as connection:
            still_running = registry.get_acquisition(connection, running_attempt.id)
        assert still_running is not None and still_running.status == "running"
        child_environment["RESUME_PAUSE_ONCE"] = "0"
        recovered_process = subprocess.run(
            [sys.executable, "-c", child_code],
            cwd=Path(__file__).resolve().parents[1],
            env=child_environment,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert recovered_process.returncode == 0, recovered_process.stderr
        resumed_result = json.loads(recovered_process.stdout)
        resumed_pages = resumed_result["pages"]
        assert resume_page_requests == [1, 2, 3, 3]
        assert child_identity["page"] == 3
        assert [str(page["asset_id"]) for page in resumed_pages[:2]] == [
            page["asset_id"] for page in checkpoint["pages"]
        ]
        assert len({page["asset_id"] for page in resumed_pages}) == 3
        assert sum(page["record_count"] for page in resumed_pages) == 3
        resumed_rows = []
        resumed_page_bodies = []
        for page in resumed_pages:
            with engine.connect() as connection:
                location = registry.list_locations(connection, UUID(page["asset_id"]))[0]
            page_body = (root / location.relative_path).read_bytes()
            resumed_page_bodies.append(page_body)
            resumed_rows.extend(json.loads(page_body)["rows"])
        assert resumed_rows == [{"id": 1}, {"id": 2}, {"id": 3}]
        raw_response_sha256 = hashlib.sha256(b"".join(resumed_page_bodies)).hexdigest()
        print(
            "API_RESUME_EVIDENCE "
            + json.dumps(
                {
                    "interrupted_attempt_id": str(interrupted_attempt["id"]),
                    "killed_attempt_id": str(running_attempt.id),
                    "terminated_process_id": child_identity["pid"],
                    "committed_page_before_termination": child_identity["page"],
                    "resumed_attempt_id": resumed_result["acquisition_id"],
                    "requested_pages": resume_page_requests,
                    "committed_page_numbers": [page["page"] for page in checkpoint["pages"]],
                    "continuation": "/resume-pages?page=3",
                    "request_configuration_fingerprint": checkpoint["scope_key"],
                    "committed_pages_before_restart": checkpoint["last_committed_page"],
                    "committed_records_before_restart": checkpoint["committed_records"],
                    "final_page_count": len(resumed_pages),
                    "final_record_count": sum(page["record_count"] for page in resumed_pages),
                    "page_sha256": [page["sha256"] for page in resumed_pages],
                    "page_asset_ids": [str(page["asset_id"]) for page in resumed_pages],
                    "total_output_bytes": sum(page["byte_size"] for page in resumed_pages),
                    "acquisition_page_manifest_sha256": hashlib.sha256(
                        "".join(page["sha256"] for page in resumed_pages).encode()
                    ).hexdigest(),
                    "raw_response_concat_sha256": raw_response_sha256,
                    "source_consistency": checkpoint["source_consistency"],
                    "unique_page_assets": len({page["asset_id"] for page in resumed_pages}),
                },
                sort_keys=True,
            )
        )

        changed_configuration = {**resume_query, "params": {"page": 99}}
        changed_run = acquire_api(
            registry,
            engine.connect,
            source_id=source_id,
            dataset_id=dataset_id,
            storage_id=storage_id,
            query=changed_configuration,
            retries=0,
            transport_factory=lambda: PublicHTTPTransport(
                resolver=lambda _host, _port: ("127.0.0.1",)
            ),
            url_validator=lambda url: validate_public_url(url, allow_private=True),
        )
        assert resume_page_requests[-1] == 99
        assert len(changed_run["pages"]) == 1

        expired_query = {
            "endpoint": base_url + "/expired-pages",
            "params": {"page": 1},
            "pagination": {"type": "next_link"},
        }
        with pytest.raises(httpx.HTTPStatusError):
            acquire_api(
                registry,
                engine.connect,
                source_id=source_id,
                dataset_id=dataset_id,
                storage_id=storage_id,
                query=expired_query,
                retries=0,
                transport_factory=lambda: PublicHTTPTransport(
                    resolver=lambda _host, _port: ("127.0.0.1",)
                ),
                url_validator=lambda url: validate_public_url(url, allow_private=True),
            )
        with pytest.raises(RegistryError, match="continuation expired"):
            acquire_api(
                registry,
                engine.connect,
                source_id=source_id,
                dataset_id=dataset_id,
                storage_id=storage_id,
                query=expired_query,
                retries=0,
                transport_factory=lambda: PublicHTTPTransport(
                    resolver=lambda _host, _port: ("127.0.0.1",)
                ),
                url_validator=lambda url: validate_public_url(url, allow_private=True),
            )
        assert expired_page_requests == [1, 2]

        with pytest.raises(ValueError, match="cycle"):
            run({"path": "/cycle", "pagination": {"type": "next_link"}})
        query = {
            "endpoint": base_url + "/pages",
            "params": {"page": 0},
            "pagination": {"type": "next_link"},
            "strategy": "incremental",
            "cursor": {"path": ["cursor"]},
        }
        first_scope = json.dumps(
            {
                "endpoint": query["endpoint"],
                "params": query["params"],
                "pagination": query["pagination"],
                "cursor": query["cursor"],
                "strategy": "incremental",
                "secret_headers": {},
                "max_bytes": 100_000_000,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        scope_key = hashlib.sha256(first_scope.encode()).hexdigest()
        race_scope_key = scope_key
        race_checkpoint_on_request = True
        with pytest.raises(RegistryError, match="checkpoint changed"):
            acquire_api(
                registry,
                engine.connect,
                source_id=source_id,
                dataset_id=dataset_id,
                storage_id=storage_id,
                query=query,
                retries=1,
                transport_factory=lambda: PublicHTTPTransport(
                    resolver=lambda _host, _port: ("127.0.0.1",)
                ),
                url_validator=lambda url: validate_public_url(url, allow_private=True),
            )
        with engine.connect() as connection:
            assert (
                connection.execute(
                    select(api_checkpoints.c.cursor).where(
                        api_checkpoints.c.source_id == source_id,
                        api_checkpoints.c.dataset_id == dataset_id,
                        api_checkpoints.c.scope_key == scope_key,
                    )
                ).scalar_one()
                == "raced"
            )
        race_checkpoint_on_request = False
        with pytest.raises(ValueError, match="maximum"):
            acquire_api(
                registry,
                engine.connect,
                source_id=source_id,
                dataset_id=dataset_id,
                storage_id=storage_id,
                query=query,
                retries=1,
                max_pages=1,
                transport_factory=lambda: PublicHTTPTransport(
                    resolver=lambda _host, _port: ("127.0.0.1",)
                ),
                url_validator=lambda url: validate_public_url(url, allow_private=True),
            )
        with pytest.raises(ValueError, match="maximum"):
            run({"path": "/limited", "pagination": {"type": "next_link"}}, max_pages=1)
        with engine.connect() as connection:
            checkpoint_rows = (
                connection.execute(
                    select(api_checkpoints.c.cursor).where(api_checkpoints.c.source_id == source_id)
                )
                .scalars()
                .all()
            )
            assert checkpoint_rows == ["0001"]
            records = (
                connection.execute(
                    select(acquisitions).where(acquisitions.c.source_id == source_id)
                )
                .mappings()
                .all()
            )
            assert sum(row["status"] == "succeeded" for row in records) == 7
            assert any(row["status"] == "failed" for row in records)
            assert all(row["requested_url"].startswith(base_url) for row in records)
            assert all(
                row["owner_host"]
                and row["owner_boot_id"]
                and row["owner_pid"]
                and row["owner_started_at"] is not None
                for row in records
            )
            resumed_owner_row = next(
                row for row in records if str(row["id"]) == resumed_result["acquisition_id"]
            )
            assert (
                classify_process_owner(
                    ProcessOwner(
                        resumed_owner_row["owner_host"],
                        resumed_owner_row["owner_boot_id"],
                        resumed_owner_row["owner_pid"],
                        resumed_owner_row["owner_started_at"],
                    )
                )
                == "terminated"
            )
        # A snapshot request remains independent of the incremental checkpoint.
        repeated = run({"path": "/single", "strategy": "snapshot"})
        assert repeated["pages"][0]["sha256"] == single["pages"][0]["sha256"]

        original_page_checkpoint = registry.checkpoint_acquisition
        cancellation_actor = uuid4()

        def checkpoint_and_cancel(connection, identity, *, checkpoint_key, checkpoint):
            result = original_page_checkpoint(
                connection,
                identity,
                checkpoint_key=checkpoint_key,
                checkpoint=checkpoint,
            )
            if checkpoint_key == "api_checkpoint" and checkpoint["last_committed_page"] == 1:
                registry.request_acquisition_cancellation(
                    connection, identity, cancellation_actor, datetime.now(UTC)
                )
            return result

        registry.checkpoint_acquisition = checkpoint_and_cancel
        with pytest.raises(AcquisitionCancelledError):
            run(
                {
                    "path": "/cancel-pages",
                    "strategy": "incremental",
                    "cursor": {"path": ["cursor"], "parameter": "since"},
                    "pagination": {"type": "next_link"},
                }
            )
        registry.checkpoint_acquisition = original_page_checkpoint
        assert counts["/cancel-pages"] == 1
        with engine.connect() as connection:
            cancelled_attempt = (
                connection.execute(
                    select(acquisitions).where(
                        acquisitions.c.source_id == source_id,
                        acquisitions.c.requested_url == base_url + "/cancel-pages",
                    )
                )
                .mappings()
                .one()
            )
            assert cancelled_attempt["status"] == "cancelled"
            assert cancelled_attempt["cancellation_requested_at"] is not None
            assert cancelled_attempt["owner_pid"] == os.getpid()
            assert (
                classify_process_owner(
                    ProcessOwner(
                        cancelled_attempt["owner_host"],
                        cancelled_attempt["owner_boot_id"],
                        cancelled_attempt["owner_pid"],
                        cancelled_attempt["owner_started_at"],
                    )
                )
                == "active"
            )
            saved_pages = cancelled_attempt["response_metadata"]["api_checkpoint"]["pages"]
            assert len(saved_pages) == 1
            saved_asset = registry.get_asset(connection, UUID(saved_pages[0]["asset_id"]))
            assert saved_asset is not None and saved_asset.state == "finalized"
            assert saved_asset.integrity["observed_sha256"] == saved_pages[0]["sha256"]
            print(
                "API_CANCELLATION_EVIDENCE "
                + json.dumps(
                    {
                        "acquisition_id": str(cancelled_attempt["id"]),
                        "owner_pid": cancelled_attempt["owner_pid"],
                        "process_state": "active_after_worker_return",
                        "status": cancelled_attempt["status"],
                        "committed_pages": [entry["page"] for entry in saved_pages],
                        "page_asset_ids": [entry["asset_id"] for entry in saved_pages],
                        "page_sha256": [entry["sha256"] for entry in saved_pages],
                        "requests": counts["/cancel-pages"],
                        "requested_pages": cancel_page_requests,
                        "cursor": cancelled_attempt["response_metadata"]["api_checkpoint"].get(
                            "next_cursor"
                        ),
                        "reservation": "not_applicable_to_standalone_acquisition",
                    },
                    sort_keys=True,
                )
            )
        assert counts["/cancel-pages"] == 1
        assert cancel_page_requests == [1]
        resumed_cancelled = run(
            {
                "path": "/cancel-pages",
                "strategy": "incremental",
                "cursor": {"path": ["cursor"], "parameter": "since"},
                "pagination": {"type": "next_link"},
            },
            resume_cancelled=True,
        )
        assert counts["/cancel-pages"] == 2
        assert cancel_page_requests == [1, 2]
        assert str(resumed_cancelled["pages"][0]["asset_id"]) == saved_pages[0]["asset_id"]
        assert len({page["asset_id"] for page in resumed_cancelled["pages"]}) == 2
        with engine.connect() as connection:
            assert (
                registry.get_api_checkpoint(
                    connection,
                    source_id,
                    dataset_id,
                    cancelled_attempt["response_metadata"]["api_checkpoint"]["scope_key"],
                )
                == "page-2"
            )
        print(
            "API_CANCELLATION_RESUME_EVIDENCE "
            + json.dumps(
                {
                    "resumed_acquisition_id": str(resumed_cancelled["acquisition_id"]),
                    "status": "succeeded",
                    "committed_pages": [page["page"] for page in resumed_cancelled["pages"]],
                    "page_asset_ids": [
                        str(page["asset_id"]) for page in resumed_cancelled["pages"]
                    ],
                    "requests": cancel_page_requests,
                    "cursor_after": "page-2",
                    "cancelled_attempt_was_reused": False,
                    "old_page_asset_reused": True,
                },
                sort_keys=True,
            )
        )

        late_failure_query = {
            "path": "/retry",
            "strategy": "incremental",
            "cursor": {"path": ["cursor"]},
        }
        late_failure_scope = json.dumps(
            {
                "endpoint": base_url + "/retry",
                "params": {},
                "pagination": {"type": "none"},
                "cursor": late_failure_query["cursor"],
                "strategy": "incremental",
                "secret_headers": {},
                "max_bytes": 100_000_000,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        late_failure_scope_key = hashlib.sha256(late_failure_scope.encode()).hexdigest()
        finish_in_transaction = registry.finish_acquisition_in_transaction

        def fail_success_update(connection: Any, identity: UUID, **kwargs: Any) -> Any:
            if kwargs["status"] == "succeeded":
                raise RuntimeError("simulated success-record failure")
            return finish_in_transaction(connection, identity, **kwargs)

        registry.finish_acquisition_in_transaction = fail_success_update
        with pytest.raises(RuntimeError, match="simulated success-record failure"):
            run(late_failure_query)
        registry.finish_acquisition_in_transaction = finish_in_transaction
        with engine.connect() as connection:
            assert (
                registry.get_api_checkpoint(
                    connection, source_id, dataset_id, late_failure_scope_key
                )
                == "retry"
            )
            failed_records = (
                connection.execute(
                    select(acquisitions.c.status).where(
                        acquisitions.c.source_id == source_id,
                        acquisitions.c.status == "failed",
                    )
                )
                .scalars()
                .all()
            )
            assert len(failed_records) >= 2
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


def test_api_checkpoint_changes_require_the_expected_state(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    source_id, dataset_id = uuid4(), uuid4()
    registry = AssetRegistry()
    scope_key = "api-checkpoint-invariant-test"
    try:
        with engine.begin() as connection:
            Registry().register(connection, "dataset", _dataset(str(dataset_id)))
            Registry().register(
                connection,
                "source",
                {
                    "contract_version": "1.0",
                    "id": str(source_id),
                    "kind": "source",
                    "name": "Synthetic API",
                    "access_locations": ["https://example.invalid/api"],
                    "access_method": "api",
                    "datasets": [{"id": str(dataset_id)}],
                    "refresh": {"policy": "manual"},
                    "acquisition_strategy": "incremental",
                    "collector": {"name": "test", "version": "1"},
                    "enabled": True,
                },
            )

        def set_checkpoint(cursor: str, expected_cursor: str | None) -> None:
            with engine.begin() as connection:
                registry.set_api_checkpoint(
                    connection,
                    source_id=source_id,
                    dataset_id=dataset_id,
                    scope_key=scope_key,
                    cursor=cursor,
                    expected_cursor=expected_cursor,
                )

        def current_checkpoint() -> str | None:
            with engine.connect() as connection:
                return registry.get_api_checkpoint(connection, source_id, dataset_id, scope_key)

        initialization_barrier = threading.Barrier(2)

        def initialize(cursor: str) -> bool:
            initialization_barrier.wait(timeout=5)
            try:
                set_checkpoint(cursor, None)
            except RegistryError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=2) as executor:
            initialization_results = list(executor.map(initialize, ("first", "second")))
        assert sorted(initialization_results) == [False, True]
        initial_cursor = current_checkpoint()
        assert initial_cursor in {"first", "second"}

        set_checkpoint("advanced", initial_cursor)
        with pytest.raises(RegistryError, match="checkpoint changed"):
            set_checkpoint("stale-writer", initial_cursor)
        assert current_checkpoint() == "advanced"

        with engine.begin() as connection:
            connection.execute(
                api_checkpoints.delete().where(
                    api_checkpoints.c.source_id == source_id,
                    api_checkpoints.c.dataset_id == dataset_id,
                    api_checkpoints.c.scope_key == scope_key,
                )
            )
        with pytest.raises(RegistryError, match="checkpoint changed"):
            set_checkpoint("must-not-reinitialize", "advanced")
        assert current_checkpoint() is None
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()
