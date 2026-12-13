from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.engine import make_url

from dataris.api_acquisition import acquire_api
from dataris.asset_registry import AssetRegistry
from dataris.registry import Registry, RegistryError, acquisitions, api_checkpoints

pytestmark = pytest.mark.postgres

if TYPE_CHECKING:
    from pathlib import Path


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

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def do_GET(self) -> None:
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
            query: dict[str, Any], *, max_pages: int = 10, max_bytes: int = 100_000_000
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
        with pytest.raises(ValueError, match="configured origin"):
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
            )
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
            assert checkpoint_rows == ["raced"]
            records = (
                connection.execute(
                    select(acquisitions).where(acquisitions.c.source_id == source_id)
                )
                .mappings()
                .all()
            )
            assert sum(row["status"] == "succeeded" for row in records) == 5
            assert any(row["status"] == "failed" for row in records)
            assert all(row["requested_url"].startswith(base_url) for row in records)
        # A snapshot request remains independent of the incremental checkpoint.
        repeated = run({"path": "/single", "strategy": "snapshot"})
        assert repeated["pages"][0]["sha256"] == single["pages"][0]["sha256"]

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
                is None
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
