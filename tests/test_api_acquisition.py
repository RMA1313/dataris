from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from dataris.api_acquisition import acquire_api
from dataris.asset_registry import AssetRegistry
from dataris.registry import Registry, RegistryError, acquisitions, api_checkpoints
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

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
        [sys.executable, "-m", "alembic", "-c", "src/dataris/migrations/alembic.ini", "upgrade", "head"],
        env=env, capture_output=True, text=True,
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
    bodies = [b'{"rows":[1,2],"cursor":"c1"}\n', b'{"rows":[3],"cursor":"c2"}\n']

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            counts[path] = counts.get(path, 0) + 1
            if path == "/single":
                body = b"{ \"exact\" : true }\n"
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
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
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                if path == "/pages":
                    self.send_header("Link", '</page-two>; rel="next"')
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
            Registry().register(connection, "source", {
                "contract_version": "1.0", "id": str(source_id), "kind": "source",
                "name": "Synthetic API", "access_locations": [base_url], "access_method": "api",
                "datasets": [{"id": str(dataset_id)}], "refresh": {"policy": "manual"},
                "acquisition_strategy": "incremental", "collector": {"name": "test", "version": "1"}, "enabled": True,
            })
            registry.register_storage_root(connection, {
                "contract_version": "1.0", "storage_id": str(storage_id), "type": "local_filesystem",
                "role": "preserved_data", "root": {"uri": str(root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0}, "availability": "required",
            })

        def run(query: dict[str, Any], *, max_pages: int = 10) -> dict[str, Any]:
            return acquire_api(registry, engine.connect, source_id=source_id, dataset_id=dataset_id,
                storage_id=storage_id, query={"endpoint": base_url + query.pop("path"), **query},
                max_pages=max_pages, retries=1)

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

        pages = run({"path": "/pages", "params": {"page": 0}, "pagination": {"type": "next_link"},
                     "strategy": "incremental", "cursor": {"path": ["cursor"]}})
        assert len(pages["pages"]) == 2
        assert counts["/pages"] == 2 and counts["/page-two"] == 1
        assert pages["cursor_after"] == "c2"
        for info, body in zip(pages["pages"], bodies, strict=True):
            with engine.connect() as connection:
                loc = registry.list_locations(connection, info["asset_id"])[0]
            assert (root / loc.relative_path).read_bytes() == body

        checkpoint_before = pages["cursor_after"]
        with pytest.raises(ValueError, match="cycle"):
            run({"path": "/cycle", "pagination": {"type": "next_link"}})
        query = {"endpoint": base_url + "/pages", "params": {"page": 0},
                 "pagination": {"type": "next_link"}, "strategy": "incremental",
                 "cursor": {"path": ["cursor"]}}
        first_scope = json.dumps({"endpoint": query["endpoint"], "params": query["params"],
                                  "pagination": query["pagination"], "cursor": query["cursor"]},
                                 sort_keys=True, separators=(",", ":"))
        scope_key = hashlib.sha256(first_scope.encode()).hexdigest()
        with engine.begin() as connection:
            connection.execute(insert(api_checkpoints)
                .values(source_id=source_id, dataset_id=dataset_id, scope_key=scope_key, cursor="raced")
                .on_conflict_do_update(index_elements=["source_id", "dataset_id", "scope_key"],
                                       set_={"cursor": "raced"}))
        with pytest.raises(RegistryError, match="checkpoint changed"):
            acquire_api(registry, engine.connect, source_id=source_id, dataset_id=dataset_id,
                        storage_id=storage_id, query=query, retries=1)
        with pytest.raises(ValueError, match="maximum"):
            run({"path": "/limited", "pagination": {"type": "next_link"}}, max_pages=1)
        with engine.connect() as connection:
            checkpoint_rows = connection.execute(text("SELECT cursor FROM api_checkpoints WHERE source_id=:s"), {"s": source_id}).scalars().all()
            assert checkpoint_rows == [checkpoint_before]
            records = connection.execute(select(acquisitions).where(acquisitions.c.source_id == source_id)).mappings().all()
            assert sum(row["status"] == "succeeded" for row in records) == 2
            assert any(row["status"] == "failed" for row in records)
            assert all(row["requested_url"].startswith(base_url) for row in records)
        # A snapshot request remains independent of the incremental checkpoint.
        repeated = run({"path": "/single", "strategy": "snapshot"})
        assert repeated["pages"][0]["sha256"] == single["pages"][0]["sha256"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()
