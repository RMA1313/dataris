from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError

from dataris.acquisition import AcquisitionError, acquire_distribution
from dataris.asset_registry import AcquisitionCancelledError, AssetRegistry, validate_relative_path
from dataris.configuration import load_yaml
from dataris.execution_owner import ProcessOwner, classify_process_owner
from dataris.local_storage import (
    StorageAccessError,
    create_staging_file,
    finalize_staged_asset,
    inspect_location,
    reconcile_locations,
    register_existing_file,
    stage_stream,
)
from dataris.network_security import PublicHTTPTransport, validate_public_url
from dataris.registry import (
    IdentityConflictError,
    Registry,
    RegistryError,
    RegistryValidationError,
    acquisitions,
    assets,
    dataset_releases,
    dataset_snapshots,
    distributions,
    external_identifiers,
    project_datasets,
    project_storage_locations,
    projects,
    registry_identities,
    registry_metadata_for_schema,
    source_collectors,
    source_datasets,
    storage_transfers,
)
from dataris.storage_lifecycle import reconcile_project_operations, transfer_asset
from dataris.web_acquisition import acquire_selected_candidate

pytestmark = pytest.mark.postgres

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection


def _postgres_engine(tmp_path: Path):
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    engine = create_engine(dsn, pool_size=5, max_overflow=5)
    schema = f"registry_test_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    configuration = tmp_path / "database.yml"
    configuration.write_text(
        "database:\n"
        f"  host: {engine.url.host}\n"
        f"  port: {engine.url.port or 5432}\n"
        f"  database: {engine.url.database}\n"
        f"  username: {engine.url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n"
        "  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(configuration)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if engine.url.password is not None:
        environment["DATARIS_TEST_PASSWORD"] = engine.url.password
    command = [sys.executable, "-m", "alembic", "-c", "src/dataris/migrations/alembic.ini"]
    environment.pop("PGOPTIONS", None)
    try:
        result = subprocess.run(
            command + ["upgrade", "head"],
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired as error:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
        pytest.fail(f"test schema migration exceeded 120 seconds: {error}")
    if result.returncode:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
        pytest.fail(f"test schema migration failed:\n{result.stdout}{result.stderr}")
    return engine.execution_options(schema_translate_map={None: schema}), engine, schema


def _dataset(
    identity: str, name: str | None = None, external_ids: list[dict[str, str]] | None = None
) -> dict[str, Any]:
    result: dict[str, Any] = {"contract_version": "1.0", "id": identity, "kind": "dataset"}
    if name is not None:
        result["aliases"] = [name]
    if external_ids:
        result["external_ids"] = external_ids
    return result


def _project(
    identity: str, dataset_ids: list[str], *, name: str = "Synthetic supply review"
) -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "id": identity,
        "kind": "project",
        "name": name,
        "datasets": [{"id": item} for item in dataset_ids],
        "processing_target": "Bronze",
        "enabled": True,
        "requirement_refs": ["urn:synthetic:requirement:coverage"],
        "access_policy_refs": ["urn:synthetic:access-policy"],
        "usage_policy_refs": ["urn:synthetic:redistribution-policy"],
    }


def test_asset_storage_registration_preserves_identity_and_locations(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    source_registry = Registry()
    asset_registry = AssetRegistry()
    dataset_id = uuid4()
    asset_id = uuid4()
    digest = "a" * 64
    root_ids = [uuid4(), uuid4()]

    def root_document(identity: UUID, uri: str) -> dict[str, Any]:
        return {
            "contract_version": "1.0",
            "storage_id": str(identity),
            "type": "local_filesystem",
            "role": "preserved_data",
            "root": {"uri": uri},
            "access": {"read": "allowed", "write": "allowed"},
            "capacity": {"minimum_free_bytes": 0},
            "availability": "required",
        }

    def asset_document(
        identity: UUID,
        selected_dataset: UUID,
        *,
        filename: str = "sample.csv",
        media_type: str = "text/csv",
        release_id: UUID | None = None,
    ) -> dict[str, Any]:
        document = {
            "contract_version": "1.0",
            "asset_id": str(identity),
            "dataset_ref": str(selected_dataset),
            "role": "original",
            "original_filename": filename,
            "media_type": media_type,
            "byte_size": 12,
            "integrity": {
                "status": "unverified",
                "verification_scope": "none",
                "expected_sha256": digest,
            },
            "provenance_refs": ["source-record://synthetic-1"],
            "relationships": [],
            "state": "staging",
        }
        if release_id is not None:
            document["release_ref"] = str(release_id)
        return document

    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            source_registry.register(connection, "dataset", _dataset(str(dataset_id)))
            other_dataset_id = uuid4()
            source_registry.register(connection, "dataset", _dataset(str(other_dataset_id)))
            other_release_id = uuid4()
            source_registry.register_release(
                connection,
                {"id": other_release_id, "dataset_id": other_dataset_id, "version": "synthetic-1"},
            )
            other_distribution_id = uuid4()
            source_registry.register_distribution(
                connection,
                {
                    "id": other_distribution_id,
                    "dataset_id": other_dataset_id,
                    "access_url": "https://example.invalid/synthetic.csv",
                },
            )
            asset_registry.register_storage_root(
                connection, root_document(root_ids[0], "file:///data/a")
            )
            asset_registry.register_storage_root(
                connection, root_document(root_ids[1], "C:/data/b")
            )
            original = asset_registry.register_asset(
                connection, asset_document(asset_id, dataset_id)
            )
            assert (
                asset_registry.register_asset(connection, asset_document(asset_id, dataset_id))
                == original
            )
            asset_registry.update_asset_metadata(
                connection, asset_id, metadata={"description": "synthetic CSV"}
            )
            assert asset_registry.register_asset(
                connection, asset_document(asset_id, dataset_id)
            ).metadata == {"description": "synthetic CSV"}
            independent = asset_registry.register_asset(
                connection, asset_document(uuid4(), dataset_id)
            )
            assert independent.id != original.id
            for filename, media_type in (
                (
                    "sample.xlsx",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
                ("sample.rdf", "application/rdf+xml"),
                ("sample.zip", "application/zip"),
                ("sample.parquet", "application/vnd.apache.parquet"),
            ):
                asset_registry.register_asset(
                    connection,
                    asset_document(uuid4(), dataset_id, filename=filename, media_type=media_type),
                )
            assert (
                asset_registry.get_asset(connection, asset_id).integrity["status"] == "unverified"
            )
            assert "verified_at" not in asset_registry.get_asset(connection, asset_id).integrity
            assert asset_registry.get_checksum(connection, original.id) == {
                "algorithm": "sha256",
                "value": digest,
                "source": "declared",
            }
            locations = []
            for root_id, location_id, path in (
                (root_ids[0], uuid4(), "csv/sample.csv"),
                (root_ids[1], uuid4(), "replica/sample.csv"),
            ):
                locations.append(
                    asset_registry.register_location(
                        connection,
                        {
                            "contract_version": "1.0",
                            "location_id": str(location_id),
                            "asset_ref": str(asset_id),
                            "storage_ref": str(root_id),
                            "relative_path": path,
                            "availability": "available",
                            "integrity_status": "unverified",
                        },
                    )
                )
            assert len(asset_registry.list_locations(connection, asset_id)) == 2
            assert len(asset_registry.list_dataset_assets(connection, dataset_id)) == 6
            assert locations[0].asset_id == locations[1].asset_id == asset_id
            assert asset_registry.get_asset(connection, asset_id).id == asset_id
            assert asset_registry.get_storage_root(connection, root_ids[0]).id == root_ids[0]
            with pytest.raises(RegistryError):
                asset_registry.link_distribution(connection, asset_id, other_distribution_id)

            conflicting_path = {
                "contract_version": "1.0",
                "location_id": str(uuid4()),
                "asset_ref": str(asset_id),
                "storage_ref": str(root_ids[1]),
                "relative_path": "Replica/Sample.csv",
                "availability": "available",
                "integrity_status": "unverified",
            }
            with pytest.raises(IdentityConflictError):
                asset_registry.register_location(connection, conflicting_path)
            changed_location = {
                "contract_version": "1.0",
                "location_id": str(locations[0].id),
                "asset_ref": str(asset_id),
                "storage_ref": str(root_ids[0]),
                "relative_path": "csv/changed.csv",
                "availability": "available",
                "integrity_status": "unverified",
            }
            with pytest.raises(IdentityConflictError):
                asset_registry.register_location(connection, changed_location)

            with pytest.raises(RegistryError):
                asset_registry.register_asset(
                    connection,
                    asset_document(uuid4(), dataset_id, release_id=other_release_id),
                )
            invalid_location = {
                "contract_version": "1.0",
                "location_id": str(uuid4()),
                "asset_ref": str(asset_id),
                "storage_ref": str(root_ids[0]),
                "relative_path": "../private.csv",
                "availability": "available",
                "integrity_status": "unverified",
            }
            with pytest.raises(RegistryError):
                asset_registry.register_location(connection, invalid_location)
            invalid_location["relative_path"] = "not-present.csv"
            invalid_location["storage_ref"] = str(uuid4())
            with pytest.raises(RegistryError):
                asset_registry.register_location(connection, invalid_location)
            assert asset_registry.get_asset(connection, uuid4()) is None
        with engine.begin() as connection:
            assert asset_registry.get_asset(connection, asset_id) is not None
            assert asset_registry.get_checksum(connection, uuid4()) is None
        concurrent_id = uuid4()

        def register_concurrently() -> UUID:
            with engine.begin() as connection:
                return asset_registry.register_asset(
                    connection, asset_document(concurrent_id, dataset_id)
                ).id

        with ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(lambda _: register_concurrently(), range(4)))
        assert results == [concurrent_id] * 4
        rolled_back_id = uuid4()
        with (
            pytest.raises(RuntimeError, match="rollback probe"),
            engine.begin() as connection,
        ):
            asset_registry.register_asset(connection, asset_document(rolled_back_id, dataset_id))
            raise RuntimeError("rollback probe")
        with engine.begin() as connection:
            assert asset_registry.get_asset(connection, rolled_back_id) is None
    finally:
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


def test_direct_acquisition_streams_retries_reuses_and_records_failures(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = AssetRegistry()
    dataset_id, source_id, storage_id = uuid4(), uuid4(), uuid4()

    def local_http_transport() -> PublicHTTPTransport:
        return PublicHTTPTransport(
            resolver=lambda host, port: (
                ("127.0.0.1",)
                if host in {"127.0.0.1", "localhost"}
                else validate_public_url(f"http://{host}:{port}")
            )
        )

    distribution_ids = {
        name: uuid4()
        for name in (
            "success",
            "transient",
            "http",
            "hash",
            "size",
            "limit",
            "interrupted",
            "declared_size",
            "changing",
            "cross_redirect",
            "resume",
            "resume-etag-change",
            "resume-ignore-range",
            "resume-bad-range",
            "resume-corrupt",
            "cancel",
        )
    }
    root = tmp_path / "acquisition-root"
    root.mkdir()
    content = b"streamed synthetic acquisition\n" * 512
    resume_content = b"0123456789abcdef" * (192 * 1024) + b"tail"
    counts: dict[str, int] = {}
    range_requests: dict[str, list[str | None]] = {}
    received_resume_headers: dict[str, list[dict[str, str | None]]] = {}
    transferred_resume: dict[str, int] = {}
    initial_transferred: dict[str, int] = {}
    cancel_response_release = threading.Event()
    cancel_content = b"durable cancellation checkpoint\n" * 120_000
    cancel_ranges: list[str | None] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            return

        def do_GET(self) -> None:
            name = self.path.lstrip("/")
            counts[name] = counts.get(name, 0) + 1
            if name.startswith("resume"):
                mode = name.removeprefix("resume-") if name != "resume" else "continue"
                requested_range = self.headers.get("Range")
                range_requests.setdefault(name, []).append(requested_range)
                received_resume_headers.setdefault(name, []).append(
                    {
                        "range": requested_range,
                        "if_range": self.headers.get("If-Range"),
                        "accept_encoding": self.headers.get("Accept-Encoding"),
                    }
                )
                changed_content = b"source changed after interruption\n" * 100_000
                response_body = changed_content if mode == "etag-change" else resume_content
                etag = (
                    '"changed-v2"' if mode == "etag-change" and counts[name] > 1 else '"stable-v1"'
                )
                if requested_range and mode == "bad-range" and len(range_requests[name]) == 2:
                    offset = int(requested_range.removeprefix("bytes=").removesuffix("-"))
                    self.send_response(206)
                    self.send_header(
                        "Content-Range",
                        f"bytes {offset + 1}-{len(resume_content) - 1}/{len(resume_content)}",
                    )
                    body = resume_content[offset + 1 :]
                elif requested_range and mode not in {"ignore-range", "etag-change"}:
                    offset = int(requested_range.removeprefix("bytes=").removesuffix("-"))
                    self.send_response(206)
                    body = response_body[offset:]
                    self.send_header(
                        "Content-Range",
                        f"bytes {offset}-{len(response_body) - 1}/{len(response_body)}",
                    )
                else:
                    offset = 0
                    body = response_body
                    self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("ETag", etag)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if name.startswith("resume") and counts[name] == 1:
                    initial_transfer = 1024 * 1024 + 128
                    initial_transferred[name] = initial_transfer
                    self.wfile.write(body[:initial_transfer])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                transferred_resume[name] = transferred_resume.get(name, 0) + len(body)
                self.wfile.write(body)
                self.wfile.flush()
                return
            response_body = (
                b"updated synthetic acquisition\n" * 384
                if name == "changing" and counts[name] > 1
                else content
            )
            if name == "cancel":
                requested_range = self.headers.get("Range")
                cancel_ranges.append(requested_range)
                offset = (
                    int(requested_range.removeprefix("bytes=").removesuffix("-"))
                    if requested_range
                    else 0
                )
                response_body = cancel_content[offset:]
                self.send_response(206 if requested_range else 200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("ETag", '"cancel-stable"')
                self.send_header("Content-Length", str(len(response_body)))
                if requested_range:
                    self.send_header(
                        "Content-Range",
                        f"bytes {offset}-{len(cancel_content) - 1}/{len(cancel_content)}",
                    )
                self.end_headers()
                self.wfile.write(response_body[: 1024 * 1024])
                self.wfile.flush()
                if not cancel_response_release.wait(timeout=15):
                    return
                self.wfile.write(response_body[1024 * 1024 :])
                self.wfile.flush()
                return
            if name == "http":
                self.send_error(404)
                return
            if name == "cross_redirect":
                self.send_response(302)
                self.send_header("Location", "http://example.invalid/private")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if name == "transient" and counts[name] == 1:
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if name == "interrupted" and counts[name] == 1:
                self.send_response(200)
                self.send_header("Content-Length", str(len(response_body)))
                self.end_headers()
                self.wfile.write(content[:128])
                self.wfile.flush()
                self.close_connection = True
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            if name != "limit":
                self.send_header("Content-Length", str(len(response_body)))
            self.end_headers()
            for offset in range(0, len(response_body), 4096):
                self.wfile.write(response_body[offset : offset + 4096])
                self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            Registry().register(connection, "dataset", _dataset(str(dataset_id)))
            Registry().register(
                connection,
                "source",
                {
                    "contract_version": "1.0",
                    "id": str(source_id),
                    "kind": "source",
                    "name": "Synthetic direct HTTP",
                    "access_locations": [base_url],
                    "access_method": "direct_http",
                    "datasets": [{"id": str(dataset_id)}],
                    "refresh": {"policy": "manual"},
                    "acquisition_strategy": "full",
                    "collector": {"name": "test", "version": "1"},
                    "enabled": True,
                },
            )
            for name, identity in distribution_ids.items():
                metadata: dict[str, Any] = {}
                if name == "hash":
                    metadata["sha256"] = "0" * 64
                if name == "size":
                    metadata["byte_size"] = len(content) + 1
                if name == "declared_size":
                    metadata["byte_size"] = len(content) - 1
                Registry().register_distribution(
                    connection,
                    {
                        "id": identity,
                        "dataset_id": dataset_id,
                        "source_id": source_id,
                        "access_url": f"{base_url}/{name}",
                        "metadata": metadata,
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

        success = acquire_distribution(
            registry,
            engine.connect,
            distribution_id=distribution_ids["success"],
            storage_id=storage_id,
            transport_factory=local_http_transport,
        )
        assert success["byte_size"] == len(content)
        assert success["sha256"] == hashlib.sha256(content).hexdigest()
        assert success["dataset_id"] == dataset_id
        reused = acquire_distribution(
            registry,
            engine.connect,
            distribution_id=distribution_ids["success"],
            storage_id=storage_id,
            transport_factory=local_http_transport,
        )
        assert reused["asset_id"] == success["asset_id"]
        assert reused["location_id"] == success["location_id"]
        assert reused["dataset_id"] == dataset_id
        assert reused["reused"] is True

        gate = tmp_path / "http-cancellation-checkpoint.json"
        child_environment = os.environ.copy()
        child_environment.update(
            {
                "DATARIS_DATABASE_SCHEMA": schema,
                "CANCEL_DISTRIBUTION_ID": str(distribution_ids["cancel"]),
                "CANCEL_STORAGE_ID": str(storage_id),
                "DATARIS_GATE_PATH": str(gate),
            }
        )
        child_code = (
            "import json, os\n"
            "from pathlib import Path\n"
            "from uuid import UUID\n"
            "from sqlalchemy import create_engine\n"
            "from dataris.acquisition import acquire_distribution\n"
            "from dataris.asset_registry import AcquisitionCancelledError, AssetRegistry\n"
            "from dataris.network_security import PublicHTTPTransport, validate_public_url\n"
            "engine=create_engine(os.environ['DATARIS_TEST_DSN']).execution_options("
            "schema_translate_map={None:os.environ['DATARIS_DATABASE_SCHEMA']})\n"
            "gate=Path(os.environ['DATARIS_GATE_PATH'])\n"
            "original=AssetRegistry.checkpoint_acquisition\n"
            "def checkpoint(self, connection, identity, *, checkpoint_key, checkpoint):\n"
            " result=original(self, connection, identity, checkpoint_key=checkpoint_key, "
            "checkpoint=checkpoint)\n"
            " if checkpoint_key == 'http_checkpoint' and checkpoint['offset'] >= 1048576:\n"
            "  gate.write_text(json.dumps({'acquisition_id':str(identity),"
            "'offset':checkpoint['offset'],'pid':os.getpid()}), encoding='utf-8')\n"
            " return result\n"
            "AssetRegistry.checkpoint_acquisition=checkpoint\n"
            "try:\n"
            " acquire_distribution(AssetRegistry(), engine.connect, "
            "distribution_id=UUID(os.environ['CANCEL_DISTRIBUTION_ID']), "
            "storage_id=UUID(os.environ['CANCEL_STORAGE_ID']), "
            "transport_factory=lambda: PublicHTTPTransport(resolver=lambda host, port: "
            "('127.0.0.1',) if host in {'127.0.0.1', 'localhost'} else "
            "validate_public_url(f'http://{host}:{port}')))\n"
            "except AcquisitionCancelledError:\n"
            " print(json.dumps({'status':'cancelled','pid':os.getpid()}), flush=True)\n"
            "else:\n"
            " raise RuntimeError('acquisition completed without observing cancellation')\n"
            "engine.dispose()\n"
        )
        gate.unlink(missing_ok=True)
        cancellation_process = subprocess.Popen(
            [sys.executable, "-u", "-c", child_code],
            cwd=Path(__file__).resolve().parents[1],
            env=child_environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        deadline = time.monotonic() + 20
        while (
            not gate.exists()
            and cancellation_process.poll() is None
            and time.monotonic() < deadline
        ):
            time.sleep(0.05)
        assert gate.exists(), cancellation_process.communicate(timeout=5)
        child_checkpoint = json.loads(gate.read_text(encoding="utf-8"))
        with engine.begin() as connection:
            running = (
                connection.execute(
                    select(acquisitions).where(
                        acquisitions.c.distribution_id == distribution_ids["cancel"],
                        acquisitions.c.status == "running",
                    )
                )
                .mappings()
                .one()
            )
            assert str(running["id"]) == child_checkpoint["acquisition_id"]
            assert running["owner_pid"] == child_checkpoint["pid"]
            first_request = registry.request_acquisition_cancellation(
                connection, running["id"], uuid4(), datetime.now(UTC)
            )
        assert first_request is not None
        cancel_response_release.set()
        child_stdout, child_stderr = cancellation_process.communicate(timeout=20)
        assert cancellation_process.returncode == 0, child_stdout + child_stderr
        assert json.loads(child_stdout.strip().splitlines()[-1])["status"] == "cancelled"
        with engine.connect() as connection:
            cancelled_attempt = registry.get_acquisition(connection, running["id"])
            assert cancelled_attempt is not None
            assert cancelled_attempt.status == "cancelled"
            assert cancelled_attempt.cancellation_requested_at is not None
            assert cancelled_attempt.owner_pid == child_checkpoint["pid"]
            assert cancellation_process.poll() is not None
            assert (
                classify_process_owner(
                    ProcessOwner(
                        cancelled_attempt.owner_host,
                        cancelled_attempt.owner_boot_id,
                        cancelled_attempt.owner_pid,
                        cancelled_attempt.owner_started_at,
                    )
                )
                == "terminated"
            )
            checkpoint = cancelled_attempt.response_metadata["http_checkpoint"]
            assert checkpoint["offset"] == 1024 * 1024
            assert (
                checkpoint["partial_sha256"]
                == hashlib.sha256(cancel_content[: checkpoint["offset"]]).hexdigest()
            )
            staging_path = root / ".dataris-staging" / checkpoint["partial_id"]
            assert staging_path.stat().st_size == checkpoint["offset"]
            assert (
                hashlib.sha256(staging_path.read_bytes()).hexdigest()
                == checkpoint["partial_sha256"]
            )
            assert cancelled_attempt.asset_id is None
        assert counts["cancel"] == 1
        with engine.begin() as connection:
            repeated_request = registry.request_acquisition_cancellation(
                connection,
                running["id"],
                uuid4(),
                datetime.now(UTC),
            )
        assert repeated_request is not None
        assert (
            repeated_request["cancellation_requested_at"]
            == first_request["cancellation_requested_at"]
        )
        assert counts["cancel"] == 1
        resumed_cancelled = acquire_distribution(
            registry,
            engine.connect,
            distribution_id=distribution_ids["cancel"],
            storage_id=storage_id,
            resume_cancelled=True,
            transport_factory=local_http_transport,
        )
        assert counts["cancel"] == 2
        assert cancel_ranges == [None, "bytes=1048576-"]
        assert resumed_cancelled["byte_size"] == len(cancel_content)
        assert resumed_cancelled["sha256"] == hashlib.sha256(cancel_content).hexdigest()
        print(
            "HTTP_CANCELLATION_EVIDENCE "
            + json.dumps(
                {
                    "acquisition_id": str(cancelled_attempt.id),
                    "owner_pid": cancelled_attempt.owner_pid,
                    "process_state_after_exit": "confirmed_terminated",
                    "committed_offset": checkpoint["offset"],
                    "prefix_sha256": checkpoint["partial_sha256"],
                    "staging_size": checkpoint["offset"],
                    "http_requests_before_resume": 1,
                    "explicit_resume_requests": counts["cancel"] - 1,
                    "authoritative_asset": cancelled_attempt.asset_id,
                    "resumed_acquisition_id": str(resumed_cancelled["acquisition_id"]),
                    "resumed_asset_id": str(resumed_cancelled["asset_id"]),
                    "resumed_sha256": resumed_cancelled["sha256"],
                    "reservation": "not_applicable_to_standalone_acquisition",
                    "repeated_request_preserved_timestamp": True,
                },
                sort_keys=True,
            )
        )
        first_snapshot = acquire_distribution(
            registry,
            engine.connect,
            distribution_id=distribution_ids["changing"],
            storage_id=storage_id,
            transport_factory=local_http_transport,
        )
        changed_snapshot = acquire_distribution(
            registry,
            engine.connect,
            distribution_id=distribution_ids["changing"],
            storage_id=storage_id,
            transport_factory=local_http_transport,
        )
        repeated_snapshot = acquire_distribution(
            registry,
            engine.connect,
            distribution_id=distribution_ids["changing"],
            storage_id=storage_id,
            transport_factory=local_http_transport,
        )
        assert changed_snapshot["asset_id"] != first_snapshot["asset_id"]
        assert changed_snapshot["location_id"] != first_snapshot["location_id"]
        assert repeated_snapshot["asset_id"] == changed_snapshot["asset_id"]
        assert repeated_snapshot["reused"] is True
        with engine.connect() as connection:
            first_location = next(
                item
                for item in registry.list_locations(
                    connection, UUID(str(first_snapshot["asset_id"]))
                )
                if item.id == UUID(str(first_snapshot["location_id"]))
            )
            changed_location = next(
                item
                for item in registry.list_locations(
                    connection, UUID(str(changed_snapshot["asset_id"]))
                )
                if item.id == UUID(str(changed_snapshot["location_id"]))
            )
        assert (root / first_location.relative_path).read_bytes() == content
        assert (
            root / changed_location.relative_path
        ).read_bytes() == b"updated synthetic acquisition\n" * 384
        candidate_response = root / "candidate.response"
        candidate_response.write_bytes(content)
        selected = acquire_selected_candidate(
            registry,
            engine.connect,
            candidate={
                "url": f"{base_url}/success",
                "resource_type": "download",
                "status": 200,
                "content_type": "application/octet-stream",
                "response_path": str(candidate_response),
            },
            source_id=source_id,
            dataset_id=dataset_id,
            storage_id=storage_id,
            distribution_id=distribution_ids["success"],
            transport_factory=local_http_transport,
        )
        assert selected["byte_size"] == len(content)
        assert selected["sha256"] == hashlib.sha256(content).hexdigest()
        assert selected["integrity_status"] == "verified"
        assert selected["request_count"] == 0
        with engine.connect() as connection:
            selected_attempt = registry.get_acquisition(connection, selected["acquisition_id"])
            selected_asset = registry.get_asset(connection, selected["asset_id"])
        assert selected_attempt is not None and selected_attempt.status == "succeeded"
        assert selected_attempt.response_metadata["method"] == "scrapy_response"
        assert selected_asset is not None
        assert selected_asset.provenance_refs == (f"acquisition://{selected['acquisition_id']}",)
        candidate_response.unlink(missing_ok=True)
        oversized_response = root / "oversized.response"
        oversized_response.write_bytes(content)
        with pytest.raises(ValueError, match="byte limit"):
            acquire_selected_candidate(
                registry,
                engine.connect,
                candidate={
                    "url": "https://example.com/success",
                    "resource_type": "download",
                    "status": 200,
                    "content_type": "application/octet-stream",
                    "response_path": str(oversized_response),
                },
                source_id=source_id,
                dataset_id=dataset_id,
                storage_id=storage_id,
                max_bytes=10,
                transport_factory=local_http_transport,
            )
        assert not list((root / ".dataris-staging").iterdir())
        oversized_response.unlink(missing_ok=True)
        for name in ("transient", "interrupted"):
            result = acquire_distribution(
                registry,
                engine.connect,
                distribution_id=distribution_ids[name],
                storage_id=storage_id,
                retries=1,
                transport_factory=local_http_transport,
            )
            assert result["byte_size"] == len(content)
            assert result["sha256"] == hashlib.sha256(content).hexdigest()
            assert counts[name] == 2
        with pytest.raises(AcquisitionError, match="Transient HTTP failure"):
            acquire_distribution(
                registry,
                engine.connect,
                distribution_id=distribution_ids["resume"],
                storage_id=storage_id,
                retries=0,
                transport_factory=local_http_transport,
            )
        with engine.connect() as connection:
            failed_resume = (
                connection.execute(
                    select(acquisitions)
                    .where(acquisitions.c.distribution_id == distribution_ids["resume"])
                    .order_by(acquisitions.c.started_at.desc())
                )
                .mappings()
                .one()
            )
        checkpoint = failed_resume["response_metadata"]["http_checkpoint"]
        offset = checkpoint["offset"]
        assert checkpoint["eligible"] is True
        assert offset >= 1024 * 1024
        assert checkpoint["partial_sha256"] == hashlib.sha256(resume_content[:offset]).hexdigest()

        child_environment = os.environ.copy()
        child_environment.update(
            {
                "DATARIS_DATABASE_SCHEMA": schema,
                "RESUME_DISTRIBUTION_ID": str(distribution_ids["resume"]),
                "RESUME_STORAGE_ID": str(storage_id),
                "RESUME_KILL_AFTER_OFFSET": "1048576",
                "RESUME_PAUSE_ONCE": "1",
                "DATARIS_GATE_PATH": str(tmp_path / "http-child-ready.json"),
            }
        )
        child_code = (
            "import json, os, time\n"
            "from contextlib import contextmanager\n"
            "from pathlib import Path\n"
            "from uuid import UUID\n"
            "from sqlalchemy import create_engine\n"
            "from dataris.acquisition import acquire_distribution\n"
            "from dataris.asset_registry import AssetRegistry\n"
            "from dataris.network_security import PublicHTTPTransport, validate_public_url\n"
            "from dataris.registry import acquisitions\n"
            "engine = create_engine(os.environ['DATARIS_TEST_DSN']).execution_options("
            "schema_translate_map={None: os.environ['DATARIS_DATABASE_SCHEMA']})\n"
            "gate = Path(os.environ['DATARIS_GATE_PATH'])\n"
            "pending_checkpoint = {}\n"
            "original = AssetRegistry.checkpoint_acquisition\n"
            "def checkpoint(self, connection, identity, *, checkpoint_key, checkpoint):\n"
            " result = original(self, connection, identity, checkpoint_key=checkpoint_key, "
            "checkpoint=checkpoint)\n"
            " threshold = int(os.environ.get('RESUME_KILL_AFTER_OFFSET', '0'))\n"
            " pause = os.environ.pop('RESUME_PAUSE_ONCE', '') == '1'\n"
            " if checkpoint.get('offset', 0) >= threshold and pause:\n"
            "  identity = {'pid': os.getpid(), 'acquisition_id': str(identity), "
            "'logical_acquisition_id': checkpoint['attempt_id'], "
            "'offset': checkpoint['offset']}\n"
            "  identity['partial_id'] = checkpoint['partial_id']\n"
            "  identity['partial_sha256'] = checkpoint['partial_sha256']\n"
            "  pending_checkpoint['identity'] = identity\n"
            " return result\n"
            "AssetRegistry.checkpoint_acquisition = checkpoint\n"
            "@contextmanager\n"
            "def connection_factory():\n"
            " with engine.connect() as connection:\n"
            "  yield connection\n"
            "  identity = pending_checkpoint.pop('identity', None)\n"
            "  if identity is not None:\n"
            "   temporary = gate.with_suffix('.tmp')\n"
            "   temporary.write_text(json.dumps(identity))\n"
            "   temporary.replace(gate)\n"
            "   time.sleep(120)\n"
            "result = acquire_distribution(AssetRegistry(), connection_factory, "
            "distribution_id=UUID(os.environ['RESUME_DISTRIBUTION_ID']), "
            "storage_id=UUID(os.environ['RESUME_STORAGE_ID']), retries=0, "
            "transport_factory=lambda: PublicHTTPTransport(resolver=lambda host, port: "
            "('127.0.0.1',) if host in {'127.0.0.1', 'localhost'} else "
            "validate_public_url(f'http://{host}:{port}')))\n"
            "print(json.dumps({'asset_id': str(result['asset_id']), "
            "'byte_size': result['byte_size'], "
            "'sha256': result['sha256'], 'acquisition_id': str(result['acquisition_id'])}))\n"
            "engine.dispose()\n"
        )
        gate = Path(child_environment["DATARIS_GATE_PATH"])
        gate.unlink(missing_ok=True)
        gate.with_suffix(".tmp").unlink(missing_ok=True)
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
        assert resumed_process.poll() is None
        child_identity = json.loads(gate.read_text(encoding="utf-8"))
        interrupted_staging_path = root / ".dataris-staging" / child_identity["partial_id"]
        interrupted_attempt_id = UUID(child_identity["acquisition_id"])
        with engine.connect() as connection:
            interrupted_attempt = registry.get_acquisition(connection, interrupted_attempt_id)
        assert interrupted_attempt is not None and interrupted_attempt.status == "running"
        assert interrupted_attempt.owner_pid == child_identity["pid"]
        durable_checkpoint = interrupted_attempt.response_metadata["http_checkpoint"]
        assert durable_checkpoint["offset"] == child_identity["offset"]
        assert durable_checkpoint["partial_id"] == child_identity["partial_id"]
        assert durable_checkpoint["partial_sha256"] == child_identity["partial_sha256"]
        assert interrupted_staging_path.stat().st_size == durable_checkpoint["offset"]
        assert (
            hashlib.sha256(interrupted_staging_path.read_bytes()).hexdigest()
            == (durable_checkpoint["partial_sha256"])
        )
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
        assert resumed_process.returncode != 0
        with engine.connect() as connection:
            still_running = registry.get_acquisition(connection, interrupted_attempt_id)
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
        recovered_offset = int(
            range_requests["resume"][-1].removeprefix("bytes=").removesuffix("-")
        )
        assert recovered_offset == child_identity["offset"]
        assert resumed_result["byte_size"] == len(resume_content)
        assert resumed_result["sha256"] == hashlib.sha256(resume_content).hexdigest()
        assert range_requests["resume"] == [
            None,
            f"bytes={offset}-",
            f"bytes={child_identity['offset']}-",
        ]
        assert received_resume_headers["resume"] == [
            {"range": None, "if_range": None, "accept_encoding": "identity"},
            {
                "range": f"bytes={offset}-",
                "if_range": '"stable-v1"',
                "accept_encoding": "identity",
            },
            {
                "range": f"bytes={child_identity['offset']}-",
                "if_range": '"stable-v1"',
                "accept_encoding": "identity",
            },
        ]
        assert transferred_resume["resume"] == (
            len(resume_content) - offset + len(resume_content) - child_identity["offset"]
        )
        with engine.connect() as connection:
            resumed_location = registry.list_locations(
                connection, UUID(resumed_result["asset_id"])
            )[0]
        assert (root / resumed_location.relative_path).read_bytes() == resume_content
        print(
            "HTTP_RESUME_EVIDENCE "
            + json.dumps(
                {
                    "source": "owned controlled HTTP endpoint",
                    "distribution_id": str(distribution_ids["resume"]),
                    "interrupted_attempt_id": str(interrupted_attempt.id),
                    "terminated_process_id": child_identity["pid"],
                    "recovery_offset": recovered_offset,
                    "staged_size_before_termination": durable_checkpoint["offset"],
                    "staged_prefix_sha256": child_identity["partial_sha256"],
                    "durable_checkpoint_offset": durable_checkpoint["offset"],
                    "exact_first_range_after_recovery": range_requests["resume"][-1],
                    "resumed_attempt_id": resumed_result["acquisition_id"],
                    "child_termination": {"stdout": child_stdout, "stderr": child_stderr[-200:]},
                    "etag": checkpoint["etag"],
                    "original_size": len(resume_content),
                    "committed_offset": offset,
                    "initial_response_transferred_bytes": 1024 * 1024 + 128,
                    "initial_transfer_measured_bytes": initial_transferred["resume"],
                    "resume_request_headers": received_resume_headers["resume"][1:],
                    "resume_transferred_bytes": transferred_resume["resume"],
                    "sha256": resumed_result["sha256"],
                    "integrity_status": resumed_location.integrity_status,
                    "repeated_finalization_reused_asset": True,
                },
                sort_keys=True,
            )
        )
        repeated_resume = acquire_distribution(
            registry,
            engine.connect,
            distribution_id=distribution_ids["resume"],
            storage_id=storage_id,
            retries=0,
            transport_factory=local_http_transport,
        )
        assert str(repeated_resume["asset_id"]) == resumed_result["asset_id"]
        assert repeated_resume["reused"] is True
        with engine.connect() as connection:
            authoritative = (
                connection.execute(
                    select(acquisitions).where(
                        acquisitions.c.distribution_id == distribution_ids["resume"]
                    )
                )
                .mappings()
                .all()
            )
        successful_attempts = [row for row in authoritative if row["status"] == "succeeded"]
        assert len(successful_attempts) == 2  # recovered attempt plus idempotent repeated lookup
        assert len({row["asset_id"] for row in successful_attempts}) == 1

        expected_content = {
            "resume-etag-change": b"source changed after interruption\n" * 100_000,
            "resume-ignore-range": resume_content,
            "resume-bad-range": resume_content,
            "resume-corrupt": resume_content,
        }
        for name, expected_body in expected_content.items():
            with pytest.raises(AcquisitionError, match="Transient HTTP failure"):
                acquire_distribution(
                    registry,
                    engine.connect,
                    distribution_id=distribution_ids[name],
                    storage_id=storage_id,
                    retries=0,
                    transport_factory=local_http_transport,
                )
            with engine.connect() as connection:
                interrupted_attempt = (
                    connection.execute(
                        select(acquisitions)
                        .where(acquisitions.c.distribution_id == distribution_ids[name])
                        .order_by(acquisitions.c.started_at.desc())
                    )
                    .mappings()
                    .one()
                )
            partial_checkpoint = interrupted_attempt["response_metadata"]["http_checkpoint"]
            partial_offset = partial_checkpoint["offset"]
            if name == "resume-corrupt":
                partial_path = root / ".dataris-staging" / partial_checkpoint["partial_id"]
                damaged = bytearray(partial_path.read_bytes())
                damaged[0] ^= 0xFF
                partial_path.write_bytes(damaged)
            if name == "resume-bad-range":
                with pytest.raises(AcquisitionError, match="Incorrect Content-Range"):
                    acquire_distribution(
                        registry,
                        engine.connect,
                        distribution_id=distribution_ids[name],
                        storage_id=storage_id,
                        retries=0,
                        transport_factory=local_http_transport,
                    )
            continued = acquire_distribution(
                registry,
                engine.connect,
                distribution_id=distribution_ids[name],
                storage_id=storage_id,
                retries=0,
                transport_factory=local_http_transport,
            )
            assert continued["byte_size"] == len(expected_body)
            assert continued["sha256"] == hashlib.sha256(expected_body).hexdigest()
            observed_ranges = range_requests[name]
            assert observed_ranges[0] is None
            if name == "resume-etag-change" or name == "resume-ignore-range":
                assert observed_ranges[1:] == [f"bytes={partial_offset}-", None]
            elif name == "resume-bad-range":
                assert observed_ranges[1:] == [
                    f"bytes={partial_offset}-",
                    f"bytes={partial_offset}-",
                ]
            else:
                assert observed_ranges[1:] == [None]
        for name, max_bytes in (
            ("http", 100_000_000),
            ("hash", 100_000_000),
            ("size", 100_000_000),
            ("limit", 10),
            ("declared_size", 100_000_000),
            ("cross_redirect", 100_000_000),
        ):
            with pytest.raises(AcquisitionError):
                acquire_distribution(
                    registry,
                    engine.connect,
                    distribution_id=distribution_ids[name],
                    storage_id=storage_id,
                    retries=0,
                    max_bytes=max_bytes,
                    transport_factory=local_http_transport,
                )
        with pytest.raises(ValueError, match="Maximum download size"):
            acquire_distribution(
                registry,
                engine.connect,
                distribution_id=distribution_ids["success"],
                storage_id=storage_id,
                max_bytes=0,
            )
        with engine.connect() as connection:
            attempts = connection.execute(select(acquisitions)).mappings().all()
            assert len(attempts) == 30
            assert sum(row["status"] == "succeeded" for row in attempts) == 15
            assert sum(row["status"] == "failed" for row in attempts) == 14
            assert sum(row["status"] == "cancelled" for row in attempts) == 1
            assert all(row["completed_at"] is not None for row in attempts)
            failed_asset_ids = {row["asset_id"] for row in attempts if row["status"] == "failed"}
            assert failed_asset_ids == {None}
            http_failure = next(
                row for row in attempts if row["distribution_id"] == distribution_ids["http"]
            )
            assert http_failure["response_metadata"]["status"] == "404"
        unavailable_root = tmp_path / "unavailable-root"
        with engine.begin() as connection:
            registry.register_storage_root(
                connection,
                {
                    "contract_version": "1.0",
                    "storage_id": str(uuid4()),
                    "type": "local_filesystem",
                    "role": "preserved_data",
                    "root": {"uri": str(unavailable_root)},
                    "access": {"read": "allowed", "write": "allowed"},
                    "capacity": {"minimum_free_bytes": 0},
                    "availability": "required",
                },
            )
        with engine.connect() as connection:
            unavailable_storage_id = next(
                item.id
                for item in registry.list_storage_roots(connection)
                if item.configuration["root"]["uri"] == str(unavailable_root)
            )
        with pytest.raises(StorageAccessError):
            acquire_distribution(
                registry,
                engine.connect,
                distribution_id=distribution_ids["success"],
                storage_id=unavailable_storage_id,
            )
        with engine.connect() as connection:
            latest = (
                connection.execute(select(acquisitions).order_by(acquisitions.c.started_at.desc()))
                .mappings()
                .first()
            )
            assert latest is not None
            assert latest["status"] == "failed" and latest["completed_at"] is not None
            assert latest["asset_id"] is None
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


def test_inspection_persists_location_scoped_integrity_evidence(tmp_path: Path) -> None:
    engine, base_engine, _schema = _postgres_engine(tmp_path)
    source_registry = Registry()
    asset_registry = AssetRegistry()
    dataset_id, asset_id, storage_id, location_id = (uuid4() for _ in range(4))
    root_path = tmp_path / "managed"
    root_path.mkdir()
    content = b"synthetic integrity evidence"
    (root_path / "payload.bin").write_bytes(content)
    root_document = {
        "contract_version": "1.0",
        "storage_id": str(storage_id),
        "type": "local_filesystem",
        "role": "preserved_data",
        "root": {"uri": str(root_path)},
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
    asset_document = {
        "contract_version": "1.0",
        "asset_id": str(asset_id),
        "dataset_ref": str(dataset_id),
        "role": "original",
        "byte_size": len(content),
        "integrity": {
            "status": "unverified",
            "verification_scope": "none",
            "expected_sha256": hashlib.sha256(content).hexdigest(),
        },
        "provenance_refs": ["source-record://synthetic-integrity"],
        "relationships": [],
        "state": "staging",
    }
    location_document = {
        "contract_version": "1.0",
        "location_id": str(location_id),
        "asset_ref": str(asset_id),
        "storage_ref": str(storage_id),
        "relative_path": "payload.bin",
        "availability": "available",
        "integrity_status": "unverified",
    }
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            source_registry.register(connection, "dataset", _dataset(str(dataset_id)))
            asset_registry.register_storage_root(connection, root_document)
            asset_registry.register_asset(connection, asset_document)
            asset_registry.register_location(connection, location_document)
        verified = inspect_location(asset_registry, engine.connect, location_id)
        assert verified.integrity_status == "verified"
        assert verified.verification is not None
        assert verified.verification["observed_sha256"] == hashlib.sha256(content).hexdigest()
        assert verified.verification["observed_byte_size"] == len(content)
        (root_path / "payload.bin").write_bytes(b"changed content")
        corrupted = inspect_location(asset_registry, engine.connect, location_id)
        assert corrupted.integrity_status == "corrupted"
        without_checksum = uuid4()
        unverified_asset = dict(asset_document)
        unverified_asset["asset_id"] = str(without_checksum)
        unverified_asset["integrity"] = {
            "status": "unverified",
            "verification_scope": "none",
        }
        unverified_asset["byte_size"] = 0
        unverified_location = uuid4()
        (root_path / "other-payload.bin").write_bytes(b"without declared checksum")
        with engine.begin() as connection:
            asset_registry.register_asset(connection, unverified_asset)
            asset_registry.register_location(
                connection,
                {
                    **location_document,
                    "location_id": str(unverified_location),
                    "asset_ref": str(without_checksum),
                    "relative_path": "other-payload.bin",
                },
            )
        no_expected_checksum = inspect_location(asset_registry, engine.connect, unverified_location)
        assert no_expected_checksum.integrity_status == "unverified"
        with engine.begin() as connection:
            record = asset_registry.get_asset(connection, asset_id)
            assert record is not None
            assert record.integrity["expected_sha256"] == hashlib.sha256(content).hexdigest()
            locations = asset_registry.list_locations(connection, asset_id)
            assert len(locations) == 1 and locations[0].id == location_id
            assert locations[0].integrity_status == "corrupted"
    finally:
        engine.dispose()
        base_engine.dispose()


@pytest.mark.s3
def test_storage_lifecycle_replicates_verifies_retries_and_relocates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = os.environ.get("DATARIS_TEST_S3_ENDPOINT")
    if not endpoint:
        pytest.skip("requires an explicitly configured disposable S3-compatible endpoint")
    import boto3
    from botocore.config import Config

    access_name, secret_name = "DATARIS_TEST_S3_ACCESS", "DATARIS_TEST_S3_SECRET"
    monkeypatch.setenv(access_name, os.environ.get(access_name, "dataris-test-access"))
    monkeypatch.setenv(secret_name, os.environ.get(secret_name, "dataris-test-secret"))
    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="us-east-1",
        aws_access_key_id=os.environ[access_name],
        aws_secret_access_key=os.environ[secret_name],
        config=Config(s3={"addressing_style": "path"}),
    )
    engine, base_engine, _schema = _postgres_engine(tmp_path)
    registry = AssetRegistry()
    project_id, dataset_id, asset_id = uuid4(), uuid4(), uuid4()
    content = b"synthetic lifecycle payload\n"
    digest = hashlib.sha256(content).hexdigest()
    source_root = tmp_path / "source"
    local_replica = tmp_path / "local-replica"
    local_relocation = tmp_path / "local-relocation"
    for root in (source_root, local_replica, local_relocation):
        root.mkdir()
    source_path = source_root / "payload.csv"
    source_path.write_bytes(content)
    root_ids = [uuid4(), uuid4(), uuid4(), uuid4()]
    bucket = f"dataris-r03c-{uuid4().hex[:16]}"
    s3.create_bucket(Bucket=bucket)

    def local_root(identity: UUID, path: Path) -> dict[str, Any]:
        return {
            "contract_version": "1.0",
            "storage_id": str(identity),
            "type": "local_filesystem",
            "role": "preserved_data",
            "root": {"uri": str(path)},
            "access": {"read": "allowed", "write": "allowed"},
            "capacity": {"minimum_free_bytes": 0},
            "availability": "required",
        }

    def s3_root(identity: UUID, prefix: str) -> dict[str, Any]:
        return {
            "contract_version": "1.0",
            "storage_id": str(identity),
            "type": "object_storage",
            "role": "preserved_data",
            "root": {
                "uri": f"s3://{bucket}/{prefix}",
                "bucket": bucket,
                "prefix": prefix,
                "region": "us-east-1",
                "endpoint_url": endpoint,
                "access_key_environment_variable": access_name,
                "secret_key_environment_variable": secret_name,
            },
            "access": {"read": "allowed", "write": "allowed"},
            "capacity": {"minimum_free_bytes": 0},
            "availability": "required",
        }

    locations = [uuid4(), uuid4(), uuid4(), uuid4()]
    try:
        with engine.begin() as connection:
            Registry().register(connection, "dataset", _dataset(str(dataset_id)))
            connection.execute(registry_identities.insert().values(id=project_id, kind="project"))
            connection.execute(
                projects.insert().values(
                    id=project_id, name="Synthetic transfer project", configuration={}
                )
            )
            for document in (
                local_root(root_ids[0], source_root),
                local_root(root_ids[1], local_replica),
                s3_root(root_ids[2], "first"),
                s3_root(root_ids[3], "second"),
            ):
                registry.register_storage_root(connection, document)
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "dataset_ref": str(dataset_id),
                    "role": "original",
                    "original_filename": "payload.csv",
                    "media_type": "text/csv",
                    "byte_size": len(content),
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": digest,
                        "observed_byte_size": len(content),
                        "verified_at": datetime.now(UTC).isoformat(),
                        "verification_evidence_ref": "synthetic://r03c/verified",
                    },
                    "provenance_refs": ["synthetic://r03c/input"],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(locations[0]),
                    "asset_ref": str(asset_id),
                    "storage_ref": str(root_ids[0]),
                    "relative_path": "payload.csv",
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "verified_at": datetime.now(UTC).isoformat(),
                        "evidence_ref": "synthetic://r03c/location",
                        "observed_sha256": digest,
                        "observed_byte_size": len(content),
                    },
                },
            )
            for identity in root_ids:
                connection.execute(
                    project_storage_locations.insert().values(
                        project_id=project_id, storage_id=identity
                    )
                )
        permitted = set(root_ids)
        operation_ids = [uuid4() for _ in range(6)]
        local_to_s3 = transfer_asset(
            registry,
            engine.connect,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=locations[0],
            destination_storage_id=root_ids[2],
            destination_path="replica/payload.csv",
            allowed_storage_ids=permitted,
            operation_id=operation_ids[0],
        )
        s3_to_local = transfer_asset(
            registry,
            engine.connect,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=local_to_s3["destination_location_id"],
            destination_storage_id=root_ids[1],
            destination_path="payload.csv",
            allowed_storage_ids=permitted,
            operation_id=operation_ids[1],
        )
        s3_to_s3 = transfer_asset(
            registry,
            engine.connect,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=local_to_s3["destination_location_id"],
            destination_storage_id=root_ids[3],
            destination_path="replica/payload.csv",
            allowed_storage_ids=permitted,
            operation_id=operation_ids[2],
        )
        s3.put_object(Bucket=bucket, Key="second/recovered/payload.csv", Body=content)
        reconciled = transfer_asset(
            registry,
            engine.connect,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=locations[0],
            destination_storage_id=root_ids[3],
            destination_path="recovered/payload.csv",
            allowed_storage_ids=permitted,
            operation_id=operation_ids[5],
        )
        conflict_path = local_replica / "occupied.csv"
        conflict_path.write_bytes(b"preserve existing object")
        try:
            transfer_asset(
                registry,
                engine.connect,
                project_id=project_id,
                asset_id=asset_id,
                source_location_id=locations[0],
                destination_storage_id=root_ids[1],
                destination_path="occupied.csv",
                allowed_storage_ids=permitted,
                operation_id=operation_ids[3],
            )
        except StorageAccessError:
            pass
        else:
            pytest.fail("replication overwrote a conflicting destination")
        conflict_path.unlink()
        retried = transfer_asset(
            registry,
            engine.connect,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=locations[0],
            destination_storage_id=root_ids[1],
            destination_path="occupied.csv",
            allowed_storage_ids=permitted,
            operation_id=operation_ids[3],
        )
        relocated = transfer_asset(
            registry,
            engine.connect,
            project_id=project_id,
            asset_id=asset_id,
            source_location_id=locations[0],
            destination_storage_id=root_ids[1],
            destination_path="relocated.csv",
            allowed_storage_ids=permitted,
            relocate=True,
            operation_id=operation_ids[4],
        )
        assert (
            local_to_s3["status"]
            == s3_to_local["status"]
            == s3_to_s3["status"]
            == reconciled["status"]
            == "verified"
        )
        assert retried["attempts"] == 2 and retried["status"] == "verified"
        assert relocated["status"] == "completed"
        assert not source_path.exists()
        interrupted_id = uuid4()
        with engine.begin() as connection:
            connection.execute(
                storage_transfers.insert().values(
                    id=interrupted_id,
                    project_id=project_id,
                    asset_id=asset_id,
                    source_location_id=locations[0],
                    destination_storage_id=root_ids[1],
                    destination_path="interrupted.csv",
                    kind="replicate",
                    status="running",
                    attempts=1,
                    owner_pid=987654321,
                    owner_host=socket.gethostname(),
                )
            )

        monkeypatch.setattr("dataris.storage_lifecycle._owner_process_stopped", lambda _pid: True)
        with engine.begin() as connection:
            plan = reconcile_project_operations(connection, project_id, dry_run=True)
            assert {item["id"] for item in plan["candidates"]} == {str(interrupted_id)}
            assert (
                connection.execute(
                    select(storage_transfers.c.status).where(
                        storage_transfers.c.id == interrupted_id
                    )
                ).scalar_one()
                == "running"
            )
        with engine.begin() as connection:
            recovered = reconcile_project_operations(connection, project_id, dry_run=False)
            assert {item["id"] for item in recovered["candidates"]} == {str(interrupted_id)}
        with engine.connect() as connection:
            asset = registry.get_asset(connection, asset_id)
            persisted_locations = registry.list_locations(connection, asset_id)
            states = connection.execute(
                select(
                    storage_transfers.c.id,
                    storage_transfers.c.status,
                    storage_transfers.c.integrity,
                )
                .where(storage_transfers.c.project_id == project_id)
                .order_by(storage_transfers.c.id)
            ).all()
        assert asset is not None and asset.id == asset_id
        assert {
            item.integrity_status
            for item in persisted_locations
            if item.availability == "available"
        } == {"verified"}
        assert {record[2]["sha256"] for record in states if record[2]} == {digest}
        print(
            json.dumps(
                {
                    "asset_id": str(asset_id),
                    "sha256": digest,
                    "operations": [{"id": str(row[0]), "status": row[1]} for row in states],
                    "location_count": len(persisted_locations),
                    "relocation_source_removed": not source_path.exists(),
                    "recovered_interrupted_operation": str(interrupted_id),
                },
                sort_keys=True,
            )
        )
    finally:
        engine.dispose()
        base_engine.dispose()


@pytest.mark.s3
def test_s3_acquisition_cancellation_preserves_unregistered_attempt_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    endpoint = os.environ.get("DATARIS_TEST_S3_ENDPOINT")
    if not endpoint:
        pytest.skip("requires an explicitly configured disposable S3-compatible endpoint")
    import boto3
    from botocore.config import Config

    from dataris.storage_backends import S3StorageBackend

    access_name, secret_name = "DATARIS_TEST_S3_ACCESS", "DATARIS_TEST_S3_SECRET"
    monkeypatch.setenv(access_name, os.environ.get(access_name, "dataris-test-access"))
    monkeypatch.setenv(secret_name, os.environ.get(secret_name, "dataris-test-secret"))
    monkeypatch.setenv("DATARIS_TEMP_STORAGE_ROOT", str(tmp_path / "temporary"))
    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="us-east-1",
        aws_access_key_id=os.environ[access_name],
        aws_secret_access_key=os.environ[secret_name],
        config=Config(s3={"addressing_style": "path"}),
    )
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = AssetRegistry()
    dataset_id, source_id, distribution_id, storage_id = (uuid4() for _ in range(4))
    bucket = f"dataris-acquisition-cancel-{uuid4().hex[:16]}"
    s3.create_bucket(Bucket=bucket)
    payload = b"remote cancellation payload with verified content\n"
    copy_entered = threading.Event()
    release_copy = threading.Event()

    class PayloadHandler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            return

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("ETag", '"remote-cancel"')
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), PayloadHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    endpoint_url = f"http://127.0.0.1:{server.server_port}/payload.bin"
    root_document = {
        "contract_version": "1.0",
        "storage_id": str(storage_id),
        "type": "object_storage",
        "role": "preserved_data",
        "root": {
            "uri": f"s3://{bucket}/acquisition-cancel",
            "bucket": bucket,
            "prefix": "acquisition-cancel",
            "region": "us-east-1",
            "endpoint_url": endpoint,
            "access_key_environment_variable": access_name,
            "secret_key_environment_variable": secret_name,
        },
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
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
                    "name": "Controlled remote acquisition",
                    "access_locations": [endpoint_url],
                    "access_method": "direct_http",
                    "datasets": [{"id": str(dataset_id)}],
                    "refresh": {"policy": "manual"},
                    "acquisition_strategy": "full",
                    "collector": {"name": "test", "version": "1"},
                    "enabled": True,
                },
            )
            Registry().register_distribution(
                connection,
                {
                    "id": distribution_id,
                    "dataset_id": dataset_id,
                    "source_id": source_id,
                    "access_url": endpoint_url,
                    "metadata": {},
                },
            )
            registry.register_storage_root(connection, root_document)

        original_write = S3StorageBackend.write_staged

        def delayed_remote_copy(self, relative_path, source, **kwargs):
            original_copy = self.client.copy_object

            def copy_and_hold_response(**arguments):
                result = original_copy(**arguments)
                if arguments.get("Key") == self.key(relative_path):
                    copy_entered.set()
                    if not release_copy.wait(timeout=15):
                        raise TimeoutError("controlled RustFS response gate timed out")
                return result

            self.client.copy_object = copy_and_hold_response
            try:
                return original_write(self, relative_path, source, **kwargs)
            finally:
                self.client.copy_object = original_copy

        monkeypatch.setattr(S3StorageBackend, "write_staged", delayed_remote_copy)
        with ThreadPoolExecutor(max_workers=1) as pool:
            acquisition = pool.submit(
                acquire_distribution,
                registry,
                engine.connect,
                distribution_id=distribution_id,
                storage_id=storage_id,
            )
            assert copy_entered.wait(timeout=15)
            with engine.begin() as connection:
                attempt = (
                    connection.execute(
                        select(acquisitions).where(
                            acquisitions.c.distribution_id == distribution_id,
                            acquisitions.c.status == "running",
                        )
                    )
                    .mappings()
                    .one()
                )
                registry.request_acquisition_cancellation(
                    connection, attempt["id"], uuid4(), datetime.now(UTC)
                )
            release_copy.set()
            with pytest.raises(AcquisitionCancelledError):
                acquisition.result(timeout=20)
        # The output remains owned by the cancelled attempt and is not accepted as an asset.
        with engine.connect() as connection:
            cancelled = registry.get_acquisition(connection, attempt["id"])
            assert cancelled is not None and cancelled.status == "cancelled"
            assert cancelled.cancellation_requested_at is not None
            assert cancelled.owner_pid == os.getpid()
            assert (
                classify_process_owner(
                    ProcessOwner(
                        cancelled.owner_host,
                        cancelled.owner_boot_id,
                        cancelled.owner_pid,
                        cancelled.owner_started_at,
                    )
                )
                == "active"
            )
            attempt_assets = connection.execute(
                select(assets.c.id, assets.c.state).where(
                    assets.c.provenance_refs.contains([f"acquisition://{attempt['id']}"])
                )
            ).all()
            assert len(attempt_assets) == 1 and attempt_assets[0].state == "incomplete"
            attempt_asset_id = attempt_assets[0].id
            remote_location = registry.list_locations(connection, attempt_asset_id)[0]
            final_key = f"acquisition-cancel/{remote_location.relative_path}"
        remote_metadata = s3.head_object(Bucket=bucket, Key=final_key)
        remote_response = s3.get_object(Bucket=bucket, Key=final_key)
        remote_body = remote_response["Body"].read()
        remote_response["Body"].close()
        assert remote_metadata["ContentLength"] == len(payload)
        assert remote_body == payload
        assert hashlib.sha256(remote_body).hexdigest() == hashlib.sha256(payload).hexdigest()
        print(
            json.dumps(
                {
                    "acquisition_id": str(attempt["id"]),
                    "owner_pid": attempt["owner_pid"],
                    "cancelled": cancelled.status,
                    "process_state": "active_after_worker_return",
                    "remote_object": final_key,
                    "remote_size": len(remote_body),
                    "remote_sha256": hashlib.sha256(remote_body).hexdigest(),
                    "authoritative_asset": False,
                    "reservation": "not_applicable_to_standalone_acquisition",
                },
                sort_keys=True,
            )
        )
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()
        objects = s3.list_objects_v2(Bucket=bucket).get("Contents", [])
        if objects:
            s3.delete_objects(
                Bucket=bucket,
                Delete={"Objects": [{"Key": item["Key"]} for item in objects]},
            )
        s3.delete_bucket(Bucket=bucket)


def test_asset_reuse_registration_and_explicit_location_reconciliation(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = AssetRegistry()
    dataset_id, storage_id = uuid4(), uuid4()
    asset_id, second_asset_id = uuid4(), uuid4()
    root = tmp_path / "managed"
    root.mkdir()
    source = root / "observations.csv"
    content = b"id,value\n1,2\n"
    source.write_bytes(content)
    root_document = {
        "contract_version": "1.0",
        "storage_id": str(storage_id),
        "type": "local_filesystem",
        "role": "preserved_data",
        "root": {"uri": str(root)},
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            Registry().register(connection, "dataset", _dataset(str(dataset_id)))
            registry.register_storage_root(connection, root_document)
        original_bytes = source.read_bytes()
        asset, location, observed, candidates = register_existing_file(
            registry,
            engine.connect,
            asset_id=asset_id,
            dataset_id=dataset_id,
            storage_id=storage_id,
            source_path=source,
            relative_path="observations.csv",
            provenance_ref="source-record://synthetic-pilot",
        )
        assert source.read_bytes() == original_bytes
        assert observed.observed_sha256 == hashlib.sha256(content).hexdigest()
        assert asset.state == "finalized" and location.integrity_status == "verified"
        repeated, repeated_location, _, _ = register_existing_file(
            registry,
            engine.connect,
            asset_id=asset_id,
            dataset_id=dataset_id,
            storage_id=storage_id,
            source_path=source,
            relative_path="observations.csv",
            provenance_ref="source-record://synthetic-pilot",
        )
        assert repeated.id == asset.id and repeated_location.id == location.id
        assert not candidates
        with engine.connect() as connection:
            reusable = registry.find_reusable_assets(
                connection, observed_sha256=observed.observed_sha256
            )
        assert [item.id for item in reusable] == [asset_id]
        second_file = root / "copy.csv"
        second_file.write_bytes(content)
        second, _, _, candidates = register_existing_file(
            registry,
            engine.connect,
            asset_id=second_asset_id,
            dataset_id=dataset_id,
            storage_id=storage_id,
            source_path=second_file,
            relative_path="copy.csv",
            provenance_ref="source-record://synthetic-pilot",
        )
        assert second.id == second_asset_id and candidates[0].id == asset_id
        preview = reconcile_locations(registry, engine.connect)
        assert all(item.status == "verified" for item in preview)
        with engine.connect() as connection:
            assert registry.list_locations(connection, asset_id)[0].verification is not None
        second_file.write_bytes(b"changed")
        changed = reconcile_locations(registry, engine.connect)
        changed_item = next(item for item in changed if item.asset_id == second_asset_id)
        assert changed_item.status == "changed"
        assert changed_item.observed_sha256 == hashlib.sha256(b"changed").hexdigest()
        changed_preview_evidence = changed_item.observed_sha256
        with engine.connect() as connection:
            stored_location = registry.list_locations(connection, second_asset_id)[0]
            stored_verification = stored_location.verification
            assert stored_verification is not None
            assert stored_verification["observed_sha256"] == hashlib.sha256(content).hexdigest()
        changed_applied = reconcile_locations(registry, engine.connect, apply=True)
        assert (
            next(
                item for item in changed_applied if item.asset_id == second_asset_id
            ).observed_sha256
            == changed_preview_evidence
        )
        with engine.connect() as connection:
            stored_location = registry.list_locations(connection, second_asset_id)[0]
            assert stored_location.verification is not None
            assert stored_location.verification["observed_sha256"] == changed_preview_evidence
        stable = reconcile_locations(registry, engine.connect)
        stable_item = next(item for item in stable if item.asset_id == second_asset_id)
        assert stable_item.status == "verified"
        second_file.unlink()
        missing = reconcile_locations(registry, engine.connect)
        missing_item = next(item for item in missing if item.asset_id == second_asset_id)
        assert missing_item.status == "missing"
        applied = reconcile_locations(registry, engine.connect, apply=True)
        assert (
            next(item for item in applied if item.asset_id == second_asset_id).status == "missing"
        )
        with engine.connect() as connection:
            stored = registry.list_locations(connection, second_asset_id)[0]
            assert stored.availability == "missing"
    finally:
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
        base_engine.dispose()


def test_asset_finalization_is_idempotent_and_preserves_conflicts(tmp_path: Path) -> None:
    engine, base_engine, _schema = _postgres_engine(tmp_path)
    source_registry = Registry()
    asset_registry = AssetRegistry()
    dataset_id, asset_id, storage_id, location_id = (uuid4() for _ in range(4))
    root_path = tmp_path / "managed-final"
    root_path.mkdir()
    content = b"preserved original bytes"
    asset_document = {
        "contract_version": "1.0",
        "asset_id": str(asset_id),
        "dataset_ref": str(dataset_id),
        "role": "original",
        "byte_size": 0,
        "integrity": {
            "status": "unverified",
            "verification_scope": "none",
            "expected_sha256": hashlib.sha256(content).hexdigest(),
            "expected_byte_size": len(content),
        },
        "provenance_refs": ["source-record://synthetic-finalization"],
        "relationships": [],
        "state": "staging",
    }
    root_document = {
        "contract_version": "1.0",
        "storage_id": str(storage_id),
        "type": "local_filesystem",
        "role": "preserved_data",
        "root": {"uri": str(root_path)},
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
    location_document = {
        "contract_version": "1.0",
        "location_id": str(location_id),
        "asset_ref": str(asset_id),
        "storage_ref": str(storage_id),
        "relative_path": "nested/payload.bin",
        "availability": "missing",
        "integrity_status": "unverified",
    }
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            source_registry.register(connection, "dataset", _dataset(str(dataset_id)))
            asset_registry.register_storage_root(connection, root_document)
            asset_registry.register_asset(connection, asset_document)
            asset_registry.register_location(connection, location_document)
        staged = create_staging_file(
            asset_registry.load_inspection_context(engine.connect, location_id)[1]
        )
        stage_stream(staged, io.BytesIO(content))
        result = finalize_staged_asset(
            asset_registry,
            engine.connect,
            asset_id=asset_id,
            location_id=location_id,
            staged=staged,
        )
        assert result.state == "finalized"
        assert (root_path / "nested" / "payload.bin").read_bytes() == content
        assert (
            finalize_staged_asset(
                asset_registry,
                engine.connect,
                asset_id=asset_id,
                location_id=location_id,
                staged=staged,
            )
            == result
        )
        concurrent_asset_id, concurrent_location_id = uuid4(), uuid4()
        with engine.begin() as connection:
            asset_registry.register_asset(
                connection,
                {
                    **asset_document,
                    "asset_id": str(concurrent_asset_id),
                    "state": "staging",
                },
            )
            asset_registry.register_location(
                connection,
                {
                    **location_document,
                    "location_id": str(concurrent_location_id),
                    "asset_ref": str(concurrent_asset_id),
                    "relative_path": "nested/concurrent.bin",
                },
            )
        concurrent_staged = create_staging_file(
            asset_registry.load_inspection_context(engine.connect, concurrent_location_id)[1]
        )
        stage_stream(concurrent_staged, io.BytesIO(content))
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(
                executor.map(
                    lambda _: finalize_staged_asset(
                        asset_registry,
                        engine.connect,
                        asset_id=concurrent_asset_id,
                        location_id=concurrent_location_id,
                        staged=concurrent_staged,
                    ),
                    range(2),
                )
            )
        assert all(outcome.state == "finalized" for outcome in outcomes)
        assert (root_path / "nested" / "concurrent.bin").read_bytes() == content
        with engine.begin() as connection:
            record = asset_registry.get_asset(connection, asset_id)
            assert record is not None and record.state == "finalized"
            assert record.integrity["observed_sha256"] == hashlib.sha256(content).hexdigest()
    finally:
        engine.dispose()
        base_engine.dispose()


def test_asset_finalization_rejects_mismatch_and_existing_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, base_engine, _schema = _postgres_engine(tmp_path)
    source_registry = Registry()
    asset_registry = AssetRegistry()
    dataset_id, asset_id, storage_id, location_id = (uuid4() for _ in range(4))
    root_path = tmp_path / "managed-conflict"
    root_path.mkdir()
    content = b"expected"
    asset_document = {
        "contract_version": "1.0",
        "asset_id": str(asset_id),
        "dataset_ref": str(dataset_id),
        "role": "original",
        "byte_size": 0,
        "integrity": {
            "status": "unverified",
            "verification_scope": "none",
            "expected_sha256": hashlib.sha256(content).hexdigest(),
        },
        "provenance_refs": ["source-record://synthetic-conflict"],
        "relationships": [],
        "state": "staging",
    }
    root_document = {
        "contract_version": "1.0",
        "storage_id": str(storage_id),
        "type": "local_filesystem",
        "role": "preserved_data",
        "root": {"uri": str(root_path)},
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
    location_document = {
        "contract_version": "1.0",
        "location_id": str(location_id),
        "asset_ref": str(asset_id),
        "storage_ref": str(storage_id),
        "relative_path": "payload.bin",
        "availability": "missing",
        "integrity_status": "unverified",
    }
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            source_registry.register(connection, "dataset", _dataset(str(dataset_id)))
            asset_registry.register_storage_root(connection, root_document)
            asset_registry.register_asset(connection, asset_document)
            asset_registry.register_location(connection, location_document)
        root = asset_registry.load_inspection_context(engine.connect, location_id)[1]
        staged = create_staging_file(root)
        stage_stream(staged, io.BytesIO(b"wrong"))
        with pytest.raises(StorageAccessError, match="expected integrity"):
            finalize_staged_asset(
                asset_registry,
                engine.connect,
                asset_id=asset_id,
                location_id=location_id,
                staged=staged,
            )
        assert not (root_path / "payload.bin").exists()
        with engine.begin() as connection:
            current = asset_registry.get_asset(connection, asset_id)
            assert current is not None and current.state == "incomplete"
        asset_registry.transition_asset(
            engine.connect, asset_id, expected_state="incomplete", state="staging"
        )
        staged = create_staging_file(root)
        stage_stream(staged, io.BytesIO(content))
        (root_path / "payload.bin").write_bytes(b"user content")
        with pytest.raises(StorageAccessError, match="different content"):
            finalize_staged_asset(
                asset_registry,
                engine.connect,
                asset_id=asset_id,
                location_id=location_id,
                staged=staged,
            )
        assert (root_path / "payload.bin").read_bytes() == b"user content"
        unsupported_asset, unsupported_location = uuid4(), uuid4()
        with engine.begin() as connection:
            asset_registry.register_asset(
                connection,
                {**asset_document, "asset_id": str(unsupported_asset)},
            )
            asset_registry.register_location(
                connection,
                {
                    **location_document,
                    "location_id": str(unsupported_location),
                    "asset_ref": str(unsupported_asset),
                    "relative_path": "unsupported.bin",
                },
            )
        unsupported_staged = create_staging_file(root)
        stage_stream(unsupported_staged, io.BytesIO(content))

        def reject_cross_device_link(*_args: Any, **_kwargs: Any) -> None:
            raise OSError(errno.EXDEV, "cross-device link is unavailable")

        monkeypatch.setattr("dataris.local_storage.os.link", reject_cross_device_link)
        with pytest.raises(StorageAccessError, match="different filesystems"):
            finalize_staged_asset(
                asset_registry,
                engine.connect,
                asset_id=unsupported_asset,
                location_id=unsupported_location,
                staged=unsupported_staged,
            )
        assert not (root_path / "unsupported.bin").exists()
        with engine.begin() as connection:
            current = asset_registry.get_asset(connection, unsupported_asset)
            assert current is not None and current.state == "staging"
    finally:
        engine.dispose()
        base_engine.dispose()


def test_finalization_publication_survives_registry_failure_and_symlink_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine, base_engine, _schema = _postgres_engine(tmp_path)
    source_registry = Registry()
    asset_registry = AssetRegistry()
    dataset_id, asset_id, storage_id, location_id = (uuid4() for _ in range(4))
    root_path = tmp_path / "managed-recovery"
    root_path.mkdir()
    outside = tmp_path / "outside-recovery"
    outside.mkdir()
    content = b"recover after database update failure"
    asset_document = {
        "contract_version": "1.0",
        "asset_id": str(asset_id),
        "dataset_ref": str(dataset_id),
        "role": "original",
        "byte_size": 0,
        "integrity": {"status": "unverified", "verification_scope": "none"},
        "provenance_refs": ["source-record://synthetic-recovery"],
        "relationships": [],
        "state": "staging",
    }
    root_document = {
        "contract_version": "1.0",
        "storage_id": str(storage_id),
        "type": "local_filesystem",
        "role": "preserved_data",
        "root": {"uri": str(root_path)},
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
    location_document = {
        "contract_version": "1.0",
        "location_id": str(location_id),
        "asset_ref": str(asset_id),
        "storage_ref": str(storage_id),
        "relative_path": "published.bin",
        "availability": "missing",
        "integrity_status": "unverified",
    }
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            source_registry.register(connection, "dataset", _dataset(str(dataset_id)))
            asset_registry.register_storage_root(connection, root_document)
            asset_registry.register_asset(connection, asset_document)
            asset_registry.register_location(connection, location_document)
        staged = create_staging_file(
            asset_registry.load_inspection_context(engine.connect, location_id)[1]
        )
        stage_stream(staged, io.BytesIO(content))
        original = asset_registry.record_location_publication

        def fail_once(*args: Any, **kwargs: Any):
            raise RuntimeError("simulated registry failure")

        monkeypatch.setattr(asset_registry, "record_location_publication", fail_once)
        with pytest.raises(RuntimeError, match="simulated registry failure"):
            finalize_staged_asset(
                asset_registry,
                engine.connect,
                asset_id=asset_id,
                location_id=location_id,
                staged=staged,
            )
        assert (root_path / "published.bin").read_bytes() == content
        with engine.begin() as connection:
            pending = asset_registry.get_asset(connection, asset_id)
            assert pending is not None and pending.state == "finalized"
        monkeypatch.setattr(asset_registry, "record_location_publication", original)
        recovered = finalize_staged_asset(
            asset_registry,
            engine.connect,
            asset_id=asset_id,
            location_id=location_id,
            staged=staged,
        )
        assert recovered.state == "finalized"
        assert not staged.path.exists()

        try:
            (root_path / "escape").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            pytest.skip("Windows symlinks are unavailable; Linux verification is required")
        escape_asset, escape_location = uuid4(), uuid4()
        with engine.begin() as connection:
            asset_registry.register_asset(
                connection,
                {
                    **asset_document,
                    "asset_id": str(escape_asset),
                    "state": "staging",
                    "integrity": {"status": "unverified", "verification_scope": "none"},
                },
            )
            asset_registry.register_location(
                connection,
                {
                    **location_document,
                    "location_id": str(escape_location),
                    "asset_ref": str(escape_asset),
                    "relative_path": "escape/payload.bin",
                },
            )
        escape_staged = create_staging_file(
            asset_registry.load_inspection_context(engine.connect, escape_location)[1]
        )
        stage_stream(escape_staged, io.BytesIO(content))
        with pytest.raises(StorageAccessError, match="escapes"):
            finalize_staged_asset(
                asset_registry,
                engine.connect,
                asset_id=escape_asset,
                location_id=escape_location,
                staged=escape_staged,
            )
        assert not (outside / "payload.bin").exists()
    finally:
        engine.dispose()
        base_engine.dispose()


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/etc/passwd",
        "C:/private",
        "\\\\server\\share",
        "../x",
        "a/./b",
        "a//b",
        "a\\b",
        "name. ",
    ],
)
def test_asset_relative_path_rejects_nonportable_components(path: str) -> None:
    with pytest.raises(RegistryValidationError):
        validate_relative_path(path)


def test_project_reconciliation_isolated_and_read_only_before_apply(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    dataset_id = UUID("550e8400-e29b-41d4-a716-4466554400a1")
    project_ids = [
        UUID("550e8400-e29b-41d4-a716-4466554400a2"),
        UUID("550e8400-e29b-41d4-a716-4466554400a3"),
    ]
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(connection, "dataset", _dataset(str(dataset_id)))
            first = _project(str(project_ids[0]), [str(dataset_id)])
            preview = registry.preview_project_reconciliation(connection, first)
            assert preview.results[0].outcome == "created"
            assert registry.get_project(connection, project_ids[0]) is None
            assert (
                registry.apply_project_reconciliation(connection, preview)[0].outcome == "created"
            )
            second = _project(str(project_ids[1]), [str(dataset_id)], name="Independent review")
            registry.apply_project_reconciliation(
                connection, registry.preview_project_reconciliation(connection, second)
            )
            assert (
                len(registry.list_project_associations(connection, project_ids[0], "dataset")) == 1
            )
            assert (
                len(registry.list_project_associations(connection, project_ids[1], "dataset")) == 1
            )
            first_association = registry.update_project_association(
                connection,
                project_ids[0],
                "dataset",
                dataset_id,
                configuration={"refresh": "manual"},
            )
            second_association = registry.update_project_association(
                connection,
                project_ids[1],
                "dataset",
                dataset_id,
                configuration={"refresh": "quarterly"},
            )
            assert first_association.configuration != second_association.configuration
            unchanged = registry.preview_project_reconciliation(connection, first)
            assert (
                registry.apply_project_reconciliation(connection, unchanged)[0].outcome
                == "unchanged"
            )
            changed = _project(str(project_ids[0]), [], name="Updated descriptive name")
            result = registry.apply_project_reconciliation(
                connection, registry.preview_project_reconciliation(connection, changed)
            )
            assert result[0].outcome == "updated"
            assert (
                connection.execute(
                    select(project_datasets.c.enabled).where(
                        project_datasets.c.project_id == project_ids[0]
                    )
                ).scalar_one()
                is False
            )
            assert (
                connection.execute(
                    select(project_datasets.c.enabled).where(
                        project_datasets.c.project_id == project_ids[1]
                    )
                ).scalar_one()
                is True
            )
            assert registry.get(connection, "dataset", dataset_id) is not None
            stored_configuration = registry.get_project(connection, project_ids[0]).configuration
            assert stored_configuration["access_policy_refs"] == ["urn:synthetic:access-policy"]
            assert stored_configuration["usage_policy_refs"] == [
                "urn:synthetic:redistribution-policy"
            ]
            assert registry.list_project_associations(connection, project_ids[0], "dataset")[
                0
            ].configuration == {"refresh": "manual"}

            late_dataset_id = UUID("550e8400-e29b-41d4-a716-4466554400a4")
            late_project_id = UUID("550e8400-e29b-41d4-a716-4466554400a5")
            late_configuration = _project(str(late_project_id), [str(late_dataset_id)])
            stale_preview = registry.preview_project_reconciliation(connection, late_configuration)
            assert stale_preview.results[1].outcome == "unresolved"
            assert registry.apply_project_reconciliation(connection, stale_preview)[1].outcome == (
                "unresolved"
            )
            assert registry.get_project(connection, late_project_id) is None
            registry.register(connection, "dataset", _dataset(str(late_dataset_id)))
            assert registry.apply_project_reconciliation(connection, stale_preview)[0].outcome == (
                "created"
            )
    finally:
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()
        base_engine.dispose()


def test_project_reconciliation_conflict_rolls_back_and_rejects_secrets(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    conflicted_id = UUID("550e8400-e29b-41d4-a716-4466554400b1")
    dataset_id = UUID("550e8400-e29b-41d4-a716-4466554400b2")
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(connection, "dataset", _dataset(str(conflicted_id)))
            registry.register(connection, "dataset", _dataset(str(dataset_id)))
            configuration = _project(str(conflicted_id), [str(dataset_id)])
            preview = registry.preview_project_reconciliation(connection, configuration)
            result = registry.apply_project_reconciliation(connection, preview)
            assert result[0].outcome == "conflicting"
            assert registry.get_project(connection, conflicted_id) is None
            assert registry.list_project_associations(connection, conflicted_id, "dataset") == []
            partially_invalid = _project(
                "550e8400-e29b-41d4-a716-4466554400b4",
                [str(dataset_id), "550e8400-e29b-41d4-a716-4466554400b5"],
            )
            with pytest.raises(RegistryError, match="Unresolved dataset reference"):
                registry.register_project(connection, partially_invalid)
            assert (
                registry.get_project(connection, UUID("550e8400-e29b-41d4-a716-4466554400b4"))
                is None
            )
            assert (
                registry.get(connection, "project", UUID("550e8400-e29b-41d4-a716-4466554400b4"))
                is None
            )
            with pytest.raises(RegistryValidationError) as error:
                registry.preview_project_reconciliation(
                    connection,
                    {
                        **_project("550e8400-e29b-41d4-a716-4466554400b3", [str(dataset_id)]),
                        "password": "synthetic-secret-value",
                    },
                )
            assert "synthetic-secret-value" not in str(error.value)
    finally:
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()
        base_engine.dispose()


def test_concurrent_project_association_registration_is_idempotent(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    dataset_id = UUID("550e8400-e29b-41d4-a716-4466554400c1")
    project_id = UUID("550e8400-e29b-41d4-a716-4466554400c2")
    configuration = _project(str(project_id), [str(dataset_id)])
    barrier = threading.Barrier(2)
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(connection, "dataset", _dataset(str(dataset_id)))

        def register_project() -> UUID:
            barrier.wait(timeout=10)
            with engine.begin() as connection:
                return registry.register_project(connection, configuration).id

        with ThreadPoolExecutor(max_workers=2) as executor:
            assert list(executor.map(lambda _: register_project(), range(2))) == [
                project_id,
                project_id,
            ]
        with engine.connect() as connection:
            associations = registry.list_project_associations(connection, project_id, "dataset")
            assert len(associations) == 1
            assert associations[0].entity_id == dataset_id
    finally:
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()
        base_engine.dispose()


def _collector(identity: str) -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "id": identity,
        "kind": "collector",
        "name": "FAOSTAT API",
        "version": "git:synthetic-1",
        "acquisition_methods": ["api"],
        "entry_point": "dataris.synthetic:collect",
        "config_schema": "urn:synthetic:faostat-config",
        "input_boundary": "request scope",
        "output_boundary": "source artifacts",
        "preservation": {"source_artifacts": True, "acquisition_evidence": True},
    }


def _source(
    identity: str, collector_id: str, dataset_ids: list[str], *, name: str = "FAOSTAT synthetic"
) -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "id": identity,
        "kind": "source",
        "name": name,
        "access_locations": ["https://example.test/faostat"],
        "access_method": "api",
        "datasets": [{"id": dataset_id} for dataset_id in dataset_ids],
        "collector": {"id": collector_id, "version": "git:synthetic-1"},
        "refresh": {"policy": "manual"},
        "acquisition_strategy": "full",
        "enabled": True,
    }


def _clean_registry(connection: Connection) -> None:
    for table in reversed(
        registry_metadata_for_schema(
            connection.schema_for_object(registry_identities)
        ).sorted_tables
    ):
        connection.execute(table.delete())


def test_register_retrieve_external_lookup_pagination_update_and_idempotency(
    tmp_path: Path,
) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    publisher_id = "550e8400-e29b-41d4-a716-446655440010"
    dataset_id = "550e8400-e29b-41d4-a716-446655440011"
    collector_id = "550e8400-e29b-41d4-a716-446655440012"
    source_id = "550e8400-e29b-41d4-a716-446655440013"
    external = {"scheme": "https://registry.example.org/datasets", "value": "eurostat:demo"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            publisher = {"contract_version": "1.0", "id": publisher_id, "kind": "publisher"}
            registry.register(connection, "publisher", publisher)
            registry.register(
                connection,
                "dataset",
                _dataset(dataset_id, "Eurostat synthetic", [external]),
                verified_external_ids=[external],
            )
            registry.register(connection, "collector", _collector(collector_id))
            source = _source(source_id, collector_id, [dataset_id])
            first = registry.register(connection, "source", source)
            second = registry.register(connection, "source", source)
            assert first.id == second.id == UUID(source_id)
            assert registry.get(connection, "source", UUID(source_id)) == first
            assert registry.by_verified_external_id(
                connection, "dataset", external["scheme"], external["value"]
            ).id == UUID(dataset_id)
            assert (
                registry.by_verified_external_id(
                    connection, "dataset", "https://unverified.example", "x"
                )
                is None
            )
            assert [record.id for record in registry.list(connection, "dataset", limit=1)] == [
                UUID(dataset_id)
            ]
            updated = registry.update_descriptive_metadata(
                connection,
                "source",
                UUID(source_id),
                name="FAOSTAT (reviewed)",
                description="Synthetic test record",
            )
            assert updated.name == "FAOSTAT (reviewed)"
            assert updated.id == UUID(source_id)
        assert engine.pool.checkedout() == 0
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_external_identifier_conflict_and_invalid_reference_are_explicit(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    identifier = {"scheme": "https://authority.example/records", "value": "same-record"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(
                connection,
                "dataset",
                _dataset("550e8400-e29b-41d4-a716-446655440021"),
                verified_external_ids=[identifier],
            )
        with pytest.raises(IdentityConflictError), engine.begin() as connection:
            registry.register(
                connection,
                "dataset",
                _dataset("550e8400-e29b-41d4-a716-446655440022"),
                verified_external_ids=[identifier],
            )
        with (
            pytest.raises(RegistryError, match="Unknown dataset reference"),
            engine.begin() as connection,
        ):
            registry.register(
                connection,
                "collector",
                _collector("550e8400-e29b-41d4-a716-446655440024"),
            )
            registry.register(
                connection,
                "source",
                _source(
                    "550e8400-e29b-41d4-a716-446655440023",
                    "550e8400-e29b-41d4-a716-446655440024",
                    ["550e8400-e29b-41d4-a716-446655440025"],
                ),
            )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_identity_resolution_exact_candidates_conflicts_and_read_only(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    first_id = UUID("550e8400-e29b-41d4-a716-446655440091")
    second_id = UUID("550e8400-e29b-41d4-a716-446655440092")
    shared_title = "FAOSTAT: Cereal production"
    eurostat_id = {"scheme": "https://ec.europa.eu/eurostat/dataset", "value": "demo_a"}
    fao_id = {"scheme": "https://www.fao.org/faostat/identifier", "value": "demo_b"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(
                connection,
                "dataset",
                _dataset(str(first_id)),
                verified_external_ids=[eurostat_id, fao_id],
                original_metadata={
                    "publisher": "FAO",
                    "source": "FAOSTAT",
                    "endpoint": "https://example.test/a?lang=en",
                },
            )
            registry.update_descriptive_metadata(connection, "dataset", first_id, name=shared_title)
            registry.register(
                connection,
                "dataset",
                _dataset(str(second_id)),
                original_metadata={
                    "publisher": "Eurostat",
                    "source": "Eurostat",
                    "endpoint": "https://example.test/a?lang=fr",
                },
            )
            assert (
                registry.resolve_identity(connection, "dataset", identity=first_id).outcome
                == "exact"
            )
            by_ids = registry.resolve_identity(
                connection, "dataset", external_ids=[eurostat_id, fao_id]
            )
            assert by_ids.outcome == "exact" and by_ids.entity.id == first_id
            assert len(by_ids.matched_identifiers) == 2
            candidate = registry.resolve_identity(connection, "dataset", name=shared_title)
            assert candidate.outcome == "candidate" and candidate.entity is None
            assert candidate.candidates[0].reasons == ("name",)
            assert {item.entity.id for item in candidate.candidates} == {first_id}
            endpoint_candidate = registry.resolve_identity(
                connection, "dataset", endpoint="https://example.test/a?lang=en"
            )
            assert endpoint_candidate.outcome == "candidate"
            assert {item.entity.id for item in endpoint_candidate.candidates} == {first_id}
            assert registry.resolve_identity(connection, "dataset", name="absent").outcome == "none"
            assert (
                registry.resolve_identity(connection, "source", external_ids=[eurostat_id]).outcome
                == "none"
            )
            unverified_id = {
                "scheme": "https://unverified.example/records",
                "value": "demo_c",
            }
            registry.register(
                connection,
                "dataset",
                _dataset("550e8400-e29b-41d4-a716-446655440093", external_ids=[unverified_id]),
            )
            before = connection.execute(select(registry_identities.c.id)).all()
            assert (
                registry.resolve_identity(
                    connection, "dataset", external_ids=[unverified_id]
                ).outcome
                == "none"
            )
            assert (
                registry.resolve_identity(
                    connection, "dataset", external_ids=[eurostat_id], identity=second_id
                ).outcome
                == "conflict"
            )
            assert connection.execute(select(registry_identities.c.id)).all() == before
            with pytest.raises(IdentityConflictError):
                registry.register(
                    connection,
                    "dataset",
                    _dataset(str(second_id)),
                    verified_external_ids=[eurostat_id],
                )
            with pytest.raises(IdentityConflictError):
                registry.register(
                    connection,
                    "dataset",
                    _dataset("550e8400-e29b-41d4-a716-446655440094"),
                    verified_external_ids=[eurostat_id],
                )
            assert (
                registry.get(connection, "dataset", UUID("550e8400-e29b-41d4-a716-446655440094"))
                is None
            )
            with pytest.raises(ValueError, match="Candidate limit"):
                registry.resolve_identity(connection, "dataset", name=shared_title, limit=51)
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_conflict_rolls_back_registration_and_secret_values_are_rejected(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    identity = "550e8400-e29b-41d4-a716-446655440031"
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(connection, "dataset", _dataset(identity))
            registry.register(
                connection,
                "collector",
                _collector("550e8400-e29b-41d4-a716-446655440032"),
            )
        with pytest.raises(IdentityConflictError), engine.begin() as connection:
            registry.register(
                connection,
                "source",
                _source(identity, "550e8400-e29b-41d4-a716-446655440032", []),
            )
        with engine.connect() as connection:
            assert registry.get(connection, "source", UUID(identity)) is None
        with (
            pytest.raises(RegistryValidationError, match="Secret-bearing"),
            engine.begin() as connection,
        ):
            registry.register(
                connection,
                "source",
                {
                    **_source(
                        "550e8400-e29b-41d4-a716-446655440033",
                        "550e8400-e29b-41d4-a716-446655440034",
                        [],
                    ),
                    "collector_config": {"api_token": "synthetic-secret"},
                },
            )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_concurrent_verified_registration_creates_one_entity(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    barrier = threading.Barrier(2)
    identity = "550e8400-e29b-41d4-a716-446655440041"
    identifier = {"scheme": "https://authority.example/records", "value": "shared"}
    try:
        with engine.begin() as connection:
            _clean_registry(connection)

        def register() -> UUID:
            barrier.wait(timeout=10)
            with engine.begin() as connection:
                return registry.register(
                    connection, "dataset", _dataset(identity), verified_external_ids=[identifier]
                ).id

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: register(), range(2)))
        assert results == [UUID(identity), UUID(identity)]
        with engine.connect() as connection:
            assert registry.get(connection, "dataset", UUID(identity)) is not None
            count = connection.execute(
                external_identifiers.select()
                .with_only_columns(external_identifiers.c.scheme)
                .where(
                    external_identifiers.c.scheme == identifier["scheme"],
                    external_identifiers.c.value == identifier["value"],
                )
            ).scalar_one_or_none()
            assert count == identifier["scheme"]
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


@pytest.mark.parametrize("kind", ["release", "snapshot", "distribution"])
def test_concurrent_dataset_version_registration_is_idempotent(tmp_path: Path, kind: str) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    dataset_id = UUID("550e8400-e29b-41d4-a716-446655440081")
    identity = UUID("550e8400-e29b-41d4-a716-446655440082")
    collector_id = "550e8400-e29b-41d4-a716-446655440083"
    source_id = "550e8400-e29b-41d4-a716-446655440084"
    documents = {
        "release": {"id": identity, "dataset_id": dataset_id, "version": "synthetic-v1"},
        "snapshot": {
            "id": identity,
            "dataset_id": dataset_id,
            "observed_at": "2026-04-01T00:00:00Z",
        },
        "distribution": {
            "id": identity,
            "dataset_id": dataset_id,
            "access_url": "https://example.test/synthetic.csv",
        },
    }
    barrier = threading.Barrier(2)
    try:
        with engine.begin() as connection:
            registry.register(connection, "dataset", _dataset(str(dataset_id)))
            if kind == "distribution":
                registry.register(connection, "collector", _collector(collector_id))
                registry.register(
                    connection, "source", _source(source_id, collector_id, [str(dataset_id)])
                )
                documents[kind]["source_id"] = UUID(source_id)

        def register():
            barrier.wait(timeout=10)
            with engine.begin() as connection:
                method = {
                    "release": registry.register_release,
                    "snapshot": registry.register_snapshot,
                    "distribution": registry.register_distribution,
                }[kind]
                return method(connection, documents[kind]).id

        with ThreadPoolExecutor(max_workers=2) as executor:
            assert list(executor.map(lambda _: register(), range(2))) == [identity, identity]
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_foreign_keys_and_pagination_bounds_are_enforced(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    try:
        with engine.connect() as connection:
            assert source_datasets.name in inspect(connection).get_table_names(schema=schema)
        with pytest.raises(ValueError, match="Pagination"), engine.connect() as connection:
            registry.list(connection, "dataset", limit=201)
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                source_datasets.insert().values(
                    source_id=UUID("550e8400-e29b-41d4-a716-446655440051"),
                    dataset_id=UUID("550e8400-e29b-41d4-a716-446655440052"),
                )
            )
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_dataset_version_registry_preserves_releases_snapshots_and_distributions(
    tmp_path: Path,
) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    registry = Registry()
    dataset_id = UUID("550e8400-e29b-41d4-a716-446655440061")
    source_id = UUID("550e8400-e29b-41d4-a716-446655440062")
    collector_id = UUID("550e8400-e29b-41d4-a716-446655440063")
    release_id = UUID("550e8400-e29b-41d4-a716-446655440064")
    next_release_id = UUID("550e8400-e29b-41d4-a716-446655440072")
    unknown_release_id = UUID("550e8400-e29b-41d4-a716-446655440065")
    snapshot_ids = [
        UUID("550e8400-e29b-41d4-a716-446655440066"),
        UUID("550e8400-e29b-41d4-a716-446655440067"),
    ]
    distribution_ids = [
        UUID("550e8400-e29b-41d4-a716-446655440068"),
        UUID("550e8400-e29b-41d4-a716-446655440069"),
    ]
    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            registry.register(connection, "dataset", _dataset(str(dataset_id)))
            registry.register(connection, "collector", _collector(str(collector_id)))
            registry.register(
                connection,
                "source",
                _source(str(source_id), str(collector_id), [str(dataset_id)]),
            )
            release = registry.register_release(
                connection,
                {"id": release_id, "dataset_id": dataset_id, "version": "2026.1"},
            )
            assert (
                registry.register_release(
                    connection,
                    {"id": release_id, "dataset_id": dataset_id, "version": "2026.1"},
                )
                == release
            )
            unknown_release = registry.register_release(
                connection,
                {"id": unknown_release_id, "dataset_id": dataset_id, "version": None},
            )
            assert unknown_release.version is None and unknown_release.version_known is False
            next_release = registry.register_release(
                connection,
                {
                    "id": next_release_id,
                    "dataset_id": dataset_id,
                    "version": "2026.2",
                    "supersedes_id": release_id,
                },
            )
            assert next_release.id == next_release_id
            with pytest.raises(IdentityConflictError):
                registry.register_release(
                    connection,
                    {
                        "id": UUID("550e8400-e29b-41d4-a716-446655440073"),
                        "dataset_id": dataset_id,
                        "version": "2026.1",
                    },
                )
            snapshots = [
                registry.register_snapshot(
                    connection,
                    {
                        "id": identity,
                        "dataset_id": dataset_id,
                        "observed_at": observed,
                        "release_id": release_id,
                    },
                )
                for identity, observed in zip(
                    snapshot_ids, ("2026-02-01T00:00:00Z", "2026-03-01T00:00:00Z"), strict=True
                )
            ]
            assert [
                record.id for record in registry.list_snapshots(connection, dataset_id)
            ] == snapshot_ids
            assert all(record.release_id == release_id for record in snapshots)
            first_distribution = registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[0],
                    "dataset_id": dataset_id,
                    "release_id": release_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/current",
                    "format": "CSV",
                },
            )
            repeated_distribution = registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[0],
                    "dataset_id": dataset_id,
                    "release_id": release_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/current",
                    "format": "CSV",
                },
            )
            assert first_distribution == repeated_distribution
            registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[1],
                    "dataset_id": dataset_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/archive",
                    "format": "JSON",
                },
            )
            assert len(registry.list_distributions(connection, dataset_id)) == 2
            mutable_endpoint = registry.register_distribution(
                connection,
                {
                    "id": distribution_ids[1],
                    "dataset_id": dataset_id,
                    "source_id": source_id,
                    "access_url": "https://example.test/data/archive-v2",
                    "format": "JSON",
                },
            )
            assert mutable_endpoint.access_url == "https://example.test/data/archive-v2"
            with pytest.raises(IdentityConflictError):
                registry.register_distribution(
                    connection,
                    {
                        "id": distribution_ids[0],
                        "dataset_id": dataset_id,
                        "access_url": "https://example.test/data/changed",
                        "format": "CSV",
                    },
                )
            assert (
                registry.register_distribution(
                    connection,
                    {
                        "id": distribution_ids[1],
                        "dataset_id": dataset_id,
                        "source_id": source_id,
                        "access_url": "https://example.test/data/archive",
                        "format": "JSON",
                    },
                ).id
                == distribution_ids[1]
            )
            with pytest.raises(IntegrityError), connection.begin_nested():
                connection.execute(
                    dataset_snapshots.insert().values(
                        id=UUID("550e8400-e29b-41d4-a716-446655440070"),
                        dataset_id=UUID("550e8400-e29b-41d4-a716-446655440071"),
                        release_id=release_id,
                        observed_at="2026-04-01T00:00:00Z",
                    )
                )
            assert (
                len(
                    connection.execute(
                        select(dataset_releases.c.id).where(
                            dataset_releases.c.dataset_id == dataset_id
                        )
                    ).all()
                )
                == 3
            )
        with engine.connect() as connection:
            assert (
                len(
                    connection.execute(
                        select(registry_identities.c.id).where(
                            registry_identities.c.kind == "distribution"
                        )
                    ).all()
                )
                == 2
            )
        assert dataset_releases.name == "dataset_releases"
        assert distributions.name == "distributions"
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_registry_cli_reconciles_source_bundle_transactionally(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    database_url = base_engine.url
    assert database_url.password is not None
    configuration = tmp_path / "database.yml"
    configuration.write_text(
        "database:\n"
        f"  host: {database_url.host}\n"
        f"  port: {database_url.port or 5432}\n"
        f"  database: {database_url.database}\n"
        f"  username: {database_url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_TEST_PASSWORD"] = database_url.password
    environment["PGOPTIONS"] = f"-c search_path={schema}"

    def cli(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "dataris.cli", *arguments],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    bundle = load_yaml(Path("config/sources/supply-registry.yml"))
    bundle.pop("distributions", None)
    verified_dataset_reference = {
        "scheme": "https://catalog.example.test/datasets",
        "value": "figaro-supply",
    }
    bundle["datasets"][1]["external_ids"] = [verified_dataset_reference]
    test_collector_id = "01890f3e-7b2c-7abc-8def-0123456789a5"
    bundle["collectors"] = [
        {
            "contract_version": "1.0",
            "id": test_collector_id,
            "kind": "collector",
            "name": "synthetic-registry-test-collector",
            "version": "test:1",
            "acquisition_methods": ["web"],
            "capabilities": ["full"],
            "entry_point": "test_collectors.web:collect",
            "config_schema": "synthetic-http-config.schema.json",
            "input_boundary": "Synthetic source configuration.",
            "output_boundary": "Synthetic test artifacts.",
            "preservation": {"source_artifacts": True, "acquisition_evidence": True},
        }
    ]
    bundle["sources"][0]["collector"] = {"id": test_collector_id, "version": "test:1"}
    bundle["sources"][0].pop("collector_discovery_hint")
    bundle_path = tmp_path / "registry.json"

    def write_bundle(document: object) -> None:
        bundle_path.write_text(json.dumps(document), encoding="utf-8")

    write_bundle(bundle)
    prefix = ("registry", "--database-config", str(configuration))
    schema_identifier = engine.dialect.identifier_preparer.quote(schema)
    try:
        assert cli("validate", "--kind", "registry", "--file", str(bundle_path)).returncode == 0
        planned = cli(*prefix, "plan", "--file", str(bundle_path), "--json")
        assert planned.returncode == 0, planned.stderr
        assert all(item["outcome"] == "created" for item in json.loads(planned.stdout))
        applied = cli(*prefix, "apply", "--file", str(bundle_path), "--json")
        assert applied.returncode == 0, applied.stderr
        with engine.begin() as connection:
            connection.execute(
                external_identifiers.update()
                .where(
                    external_identifiers.c.scheme == verified_dataset_reference["scheme"],
                    external_identifiers.c.value == verified_dataset_reference["value"],
                )
                .values(verified=True)
            )
        bundle["projects"].append(
            {
                "contract_version": "1.0",
                "id": "01890f3e-7b2c-7abc-8def-0123456789e2",
                "kind": "project",
                "name": "Supply independent validation",
                "sources": [{"id": "01890f3e-7b2c-7abc-8def-0123456789c2"}],
                "datasets": [{"external_ids": [verified_dataset_reference]}],
                "processing_target": "Bronze",
                "enabled": True,
            }
        )
        write_bundle(bundle)
        second_plan = cli(*prefix, "plan", "--file", str(bundle_path), "--json")
        assert second_plan.returncode == 0, second_plan.stderr
        assert any(
            item["identity"] == "01890f3e-7b2c-7abc-8def-0123456789e2"
            and item["outcome"] == "created"
            for item in json.loads(second_plan.stdout)
        )
        second_apply = cli(*prefix, "apply", "--file", str(bundle_path), "--json")
        assert second_apply.returncode == 0, second_apply.stderr
        repeated = cli(*prefix, "apply", "--file", str(bundle_path), "--json")
        assert repeated.returncode == 0, repeated.stderr
        assert all(item["outcome"] == "unchanged" for item in json.loads(repeated.stdout))
        listed = cli(*prefix, "list", "dataset", "--json")
        assert listed.returncode == 0
        assert {item["id"] for item in json.loads(listed.stdout)} == {
            item["id"] for item in bundle["datasets"]
        }
        listed_collectors = cli(*prefix, "list", "collector", "--json")
        assert listed_collectors.returncode == 0
        assert len(json.loads(listed_collectors.stdout)) == 1
        with engine.connect() as connection:
            assert connection.execute(
                select(source_collectors.c.collector_id).where(
                    source_collectors.c.collector_id == UUID(test_collector_id)
                )
            ).all() == [(UUID(test_collector_id),)]
        shown = cli(*prefix, "show", "source", "01890f3e-7b2c-7abc-8def-0123456789c2", "--json")
        assert (
            shown.returncode == 0 and json.loads(shown.stdout)["name"] == "Eurostat FIGARO portal"
        )
        resolved = cli(
            *prefix, "resolve", "dataset", "--id", "01890f3e-7b2c-7abc-8def-0123456789b2", "--json"
        )
        assert resolved.returncode == 0 and json.loads(resolved.stdout)["outcome"] == "exact"
        resolved_external = cli(
            *prefix,
            "resolve",
            "dataset",
            "--external-id",
            "https://catalog.example.test/datasets=figaro-supply",
            "--json",
        )
        assert resolved_external.returncode == 0
        assert json.loads(resolved_external.stdout)["outcome"] == "exact"
        with engine.connect() as connection:
            assert (
                len(
                    connection.execute(
                        select(project_datasets.c.project_id).where(
                            project_datasets.c.dataset_id
                            == UUID("01890f3e-7b2c-7abc-8def-0123456789b2")
                        )
                    ).all()
                )
                == 2
            )
            assert connection.execute(select(distributions.c.id)).all() == []
            assert connection.execute(select(dataset_releases.c.version_known)).all() == [
                (False,),
                (False,),
                (False,),
                (False,),
            ]

        unresolved = dict(bundle)
        unresolved["projects"] = [
            dict(
                bundle["projects"][0],
                id="01890f3e-7b2c-7abc-8def-0123456789e3",
                datasets=[{"id": "01890f3e-7b2c-7abc-8def-0123456789f1"}],
            )
        ]
        write_bundle(unresolved)
        preview = cli(*prefix, "plan", "--file", str(bundle_path), "--json")
        assert preview.returncode == 1
        assert any(item["outcome"] == "unresolved" for item in json.loads(preview.stdout))
        rejected = cli(*prefix, "apply", "--file", str(bundle_path), "--json")
        assert rejected.returncode == 1
        assert (
            "01890f3e-7b2c-7abc-8def-0123456789e3"
            not in cli(*prefix, "list", "project", "--json").stdout
        )

        conflicting = load_yaml(Path("config/sources/supply-registry.yml"))
        conflicting["datasets"][1]["external_ids"] = [
            {"scheme": "https://catalog.example.test/datasets", "value": "same"}
        ]
        conflicting["datasets"][2]["external_ids"] = [
            {"scheme": "https://catalog.example.test/datasets", "value": "same"}
        ]
        write_bundle(conflicting)
        invalid = cli(*prefix, "plan", "--file", str(bundle_path), "--json")
        assert invalid.returncode == 1
        assert "same" not in invalid.stdout + invalid.stderr

        failing = load_yaml(Path("config/sources/supply-registry.yml"))
        failing["publishers"].append(
            {
                "contract_version": "1.0",
                "id": "01890f3e-7b2c-7abc-8def-0123456789f2",
                "kind": "publisher",
                "name": "Rollback probe",
            }
        )
        source = dict(failing["sources"][0])
        source.update(
            id="01890f3e-7b2c-7abc-8def-0123456789c5",
            name="Trigger rollback source",
        )
        failing["sources"].append(source)
        write_bundle(failing)
        with base_engine.begin() as connection:
            connection.execute(
                text(
                    f"CREATE FUNCTION {schema_identifier}.reject_source_insert() "
                    "RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
                    "RAISE EXCEPTION 'synthetic persistence failure'; END $$"
                )
            )
            connection.execute(
                text(
                    f"CREATE TRIGGER reject_source_insert BEFORE INSERT ON "
                    f"{schema_identifier}.sources FOR EACH ROW EXECUTE FUNCTION "
                    f"{schema_identifier}.reject_source_insert()"
                )
            )
        failure = cli(*prefix, "apply", "--file", str(bundle_path), "--json")
        assert failure.returncode == 1
        assert "Rollback probe" not in cli(*prefix, "list", "publisher", "--json").stdout
        assert database_url.password not in failure.stdout + failure.stderr
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(
                text(f"DROP FUNCTION IF EXISTS {schema_identifier}.reject_source_insert() CASCADE")
            )
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        base_engine.dispose()


def test_supply_source_bundle_cli_persists_verified_portal_records(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    database_url = base_engine.url
    assert database_url.password is not None
    configuration = tmp_path / "database.yml"
    configuration.write_text(
        "database:\n"
        f"  host: {database_url.host}\n"
        f"  port: {database_url.port or 5432}\n"
        f"  database: {database_url.database}\n"
        f"  username: {database_url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_TEST_PASSWORD"] = database_url.password
    environment["PGOPTIONS"] = f"-c search_path={schema}"

    def cli(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "dataris.cli", *arguments],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    source_bundle = "config/sources/supply-registry.yml"
    bundle = load_yaml(Path(source_bundle))
    bundle.pop("distributions", None)
    isolated_bundle = tmp_path / "supply-registry.json"
    isolated_bundle.write_text(json.dumps(bundle), encoding="utf-8")
    source_bundle = str(isolated_bundle)
    prefix = ("registry", "--database-config", str(configuration))
    try:
        assert cli("validate", "--kind", "registry", "--file", source_bundle).returncode == 0
        planned = cli(*prefix, "plan", "--file", source_bundle, "--json")
        assert planned.returncode == 0, planned.stderr
        assert all(item["outcome"] == "created" for item in json.loads(planned.stdout))
        applied = cli(*prefix, "apply", "--file", source_bundle, "--json")
        assert applied.returncode == 0, applied.stderr
        repeated = cli(*prefix, "apply", "--file", source_bundle, "--json")
        assert repeated.returncode == 0, repeated.stderr
        assert all(item["outcome"] == "unchanged" for item in json.loads(repeated.stdout))
        listed_sources = json.loads(cli(*prefix, "list", "source", "--json").stdout)
        listed_datasets = json.loads(cli(*prefix, "list", "dataset", "--json").stdout)
        assert {item["id"] for item in listed_sources} == {item["id"] for item in bundle["sources"]}
        assert {item["id"] for item in listed_datasets} == {
            item["id"] for item in bundle["datasets"]
        }
        assert (
            json.loads(
                cli(
                    *prefix,
                    "show",
                    "dataset",
                    "01890f3e-7b2c-7abc-8def-0123456789b4",
                    "--json",
                ).stdout
            )["name"]
            == "CONAB historical grain crop statistics"
        )
        with engine.connect() as connection:
            assert set(connection.execute(select(source_datasets.c.source_id)).scalars()) == {
                UUID(item["id"]) for item in bundle["sources"]
            }
            assert set(connection.execute(select(project_datasets.c.dataset_id)).scalars()) == {
                UUID(item["id"]) for item in bundle["datasets"]
            }
            assert connection.execute(select(distributions.c.id)).all() == []
            release_knowledge = (
                connection.execute(select(dataset_releases.c.version_known)).scalars().all()
            )
            assert release_knowledge and all(known is False for known in release_knowledge)
            registry = Registry()
            records = registry.list(connection, "source")
            assert all(record.configuration["enabled"] is False for record in records)
            assert all("collector" not in record.configuration for record in records)
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()


def test_storage_cli_workflow_on_bounded_fixture_asset(tmp_path: Path) -> None:
    engine, base_engine, schema = _postgres_engine(tmp_path)
    database_url = base_engine.url
    assert database_url.password is not None
    configuration = tmp_path / "database.yml"
    configuration.write_text(
        "database:\n"
        f"  host: {database_url.host}\n"
        f"  port: {database_url.port or 5432}\n"
        f"  database: {database_url.database}\n"
        f"  username: {database_url.username}\n"
        "  password_secret: DATARIS_TEST_PASSWORD\n  sslmode: disable\n",
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["DATARIS_TEST_PASSWORD"] = database_url.password
    environment["PGOPTIONS"] = f"-c search_path={schema}"
    dataset_id, storage_id, asset_id = uuid4(), uuid4(), uuid4()
    managed_root = tmp_path / "managed-fixture"
    managed_root.mkdir()
    fixture_path = Path("schemas/metadata-fixtures/observations.csv")
    content = fixture_path.read_bytes()
    selected_file = managed_root / "observations.csv"
    selected_file.write_bytes(content)
    root_document = {
        "contract_version": "1.0",
        "storage_id": str(storage_id),
        "type": "local_filesystem",
        "role": "preserved_data",
        "root": {"uri": str(managed_root)},
        "access": {"read": "allowed", "write": "allowed"},
        "capacity": {"minimum_free_bytes": 0},
        "availability": "required",
    }
    root_file = tmp_path / "storage-root.json"
    root_file.write_text(json.dumps(root_document), encoding="utf-8")

    def cli(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "dataris.cli",
                "storage",
                "--database-config",
                str(configuration),
                *arguments,
            ],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    try:
        with engine.begin() as connection:
            _clean_registry(connection)
            Registry().register(connection, "dataset", _dataset(str(dataset_id)))
        registered_root = cli("register-root", "--file", str(root_file), "--json")
        assert registered_root.returncode == 0, registered_root.stderr
        assert json.loads(registered_root.stdout)["id"] == str(storage_id)

        registration_arguments = (
            "register-file",
            "--asset-id",
            str(asset_id),
            "--dataset-id",
            str(dataset_id),
            "--storage-id",
            str(storage_id),
            "--file",
            str(selected_file),
            "--relative-path",
            "observations.csv",
            "--provenance-ref",
            "source-record://synthetic-fixture-pilot",
            "--json",
        )
        registered = cli(*registration_arguments)
        assert registered.returncode == 0, registered.stderr
        result = json.loads(registered.stdout)
        assert result["observed_byte_size"] == len(content)
        assert result["reusable_candidates"] == []
        location_id = result["location"]["id"]
        repeated = cli(*registration_arguments)
        assert repeated.returncode == 0, repeated.stderr
        assert json.loads(repeated.stdout)["location"]["id"] == location_id
        digest = hashlib.sha256(content).hexdigest()

        checked_file = cli(
            "file-check",
            "--storage-id",
            str(storage_id),
            "--relative-path",
            "observations.csv",
            "--json",
        )
        assert checked_file.returncode == 0, checked_file.stderr
        assert json.loads(checked_file.stdout)["observed_sha256"] == digest
        shown = cli("show", str(asset_id), "--json")
        assert shown.returncode == 0, shown.stderr
        assert json.loads(shown.stdout)["asset"]["id"] == str(asset_id)
        found = cli("find", "--sha256", digest, "--json")
        assert found.returncode == 0, found.stderr
        assert [record["id"] for record in json.loads(found.stdout)] == [str(asset_id)]
        verified = cli("verify", location_id, "--json")
        assert verified.returncode == 0, verified.stderr
        assert json.loads(verified.stdout)["integrity_status"] == "verified"
        roots = cli("roots", "--json")
        assert roots.returncode == 0, roots.stderr
        assert [record["id"] for record in json.loads(roots.stdout)] == [str(storage_id)]
        listed = cli("dataset", str(dataset_id), "--json")
        assert listed.returncode == 0, listed.stderr
        assert len(json.loads(listed.stdout)) == 1
        healthy = cli("check", "--json")
        assert healthy.returncode == 0, healthy.stderr
        assert json.loads(healthy.stdout)["locations"][0]["status"] == "verified"

        selected_file.unlink()
        missing = cli("check", "--json")
        assert missing.returncode == 1
        assert json.loads(missing.stdout)["locations"][0]["status"] == "missing"
        applied = cli("check", "--apply", "--json")
        assert applied.returncode == 1
        assert json.loads(applied.stdout)["applied"] is True
        with engine.connect() as connection:
            stored = AssetRegistry().list_locations(connection, asset_id)[0]
            assert stored.availability == "missing"
        assert fixture_path.read_bytes() == content
    finally:
        engine.dispose()
        with base_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        base_engine.dispose()
