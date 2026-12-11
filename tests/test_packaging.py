from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import bagit
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from dataris.asset_registry import AssetRegistry
from dataris.packaging import PackageError, build_package, validate_package

pytestmark = pytest.mark.postgres


def _postgres_engine(tmp_path: Path):
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires isolated PostgreSQL 17")
    base_engine = create_engine(dsn)
    schema = f"packaging_{uuid4().hex}"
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
    environment = os.environ.copy()
    environment["DATARIS_DATABASE_CONFIG"] = str(config)
    environment["DATARIS_DATABASE_SCHEMA"] = schema
    if url.password:
        environment["DATARIS_TEST_PASSWORD"] = url.password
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
        env=environment,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return base_engine.execution_options(schema_translate_map={None: schema}), base_engine


@pytest.fixture
def package_assets(tmp_path: Path):
    engine, base_engine = _postgres_engine(tmp_path)
    registry = AssetRegistry()
    storage_id = UUID("01890f3e-7b2c-7abc-8def-012345678901")
    source_root = tmp_path / "source-root"
    source_root.mkdir()
    bodies = {"first.csv": b"id,value\r\n001,exact\r\n", "second.bin": b"\x00original\xff"}
    asset_ids = []
    now = datetime.now(UTC).isoformat()
    with engine.begin() as connection:
        registry.register_storage_root(
            connection,
            {
                "contract_version": "1.0",
                "storage_id": str(storage_id),
                "type": "local_filesystem",
                "role": "preserved_data",
                "root": {"uri": str(source_root)},
                "access": {"read": "allowed", "write": "allowed"},
                "capacity": {"minimum_free_bytes": 0},
                "availability": "required",
            },
        )
        for filename, body in bodies.items():
            identity_index = len(asset_ids)
            asset_id = UUID(f"01890f3e-7b2c-7abc-8def-01234567890{identity_index + 2}")
            location_id = UUID(f"01890f3e-7b2c-7abc-8def-01234567890{identity_index + 4}")
            asset_ids.append(asset_id)
            (source_root / filename).write_bytes(body)
            digest = hashlib.sha256(body).hexdigest()
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "role": "original",
                    "original_filename": filename,
                    "media_type": "text/csv"
                    if filename.endswith(".csv")
                    else "application/octet-stream",
                    "byte_size": len(body),
                    "integrity": {
                        "status": "verified",
                        "verification_scope": "full_content",
                        "observed_sha256": digest,
                        "observed_byte_size": len(body),
                        "verified_at": now,
                        "verification_evidence_ref": f"test://{asset_id}/verification",
                    },
                    "provenance_refs": [
                        f"acquisition://01890f3e-7b2c-7abc-8def-01234567890{identity_index + 6}"
                    ],
                    "relationships": [],
                    "state": "finalized",
                },
            )
            registry.register_location(
                connection,
                {
                    "contract_version": "1.0",
                    "location_id": str(location_id),
                    "asset_ref": str(asset_id),
                    "storage_ref": str(storage_id),
                    "relative_path": filename,
                    "availability": "available",
                    "integrity_status": "verified",
                    "verification": {
                        "verified_at": now,
                        "evidence_ref": f"test://{location_id}/verification",
                        "observed_sha256": digest,
                        "observed_byte_size": len(body),
                    },
                },
            )

    yield engine, base_engine, registry, tuple(asset_ids), bodies, source_root
    schema_name = engine.get_execution_options()["schema_translate_map"][None]
    with base_engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{schema_name}" CASCADE'))
    base_engine.dispose()


def _build(package_assets, destination: Path, **kwargs):
    engine, _, registry, asset_ids, _, _ = package_assets
    return build_package(
        registry,
        engine.connect,
        asset_ids=asset_ids,
        destination_root=destination,
        **kwargs,
    )


def test_builds_stable_datapackage_bagit_and_preserves_source_bytes(package_assets, tmp_path):
    _, _, _, asset_ids, bodies, source_root = package_assets
    result = _build(
        package_assets,
        tmp_path / "packages",
        package_metadata={"name": "synthetic-package"},
    )
    assert result.path.name == result.fingerprint == result.package_id
    assert validate_package(result.path, expected_fingerprint=result.fingerprint) == {
        "valid": True,
        "fingerprint": result.fingerprint,
        "resources": 2,
    }
    descriptor = json.loads((result.path / "datapackage.json").read_text(encoding="utf-8"))
    assert descriptor["$schema"] == "https://datapackage.org/profiles/2.0/datapackage.json"
    assert descriptor["name"] == "synthetic-package"
    assert [resource["dataris:asset_id"] for resource in descriptor["resources"]] == [
        str(identity) for identity in sorted(asset_ids, key=str)
    ]
    for resource in descriptor["resources"]:
        payload = result.path / resource["path"]
        expected = bodies[Path(resource["path"]).name]
        assert payload.read_bytes() == expected
        assert resource["dataris:byte_size"] == len(expected)
        assert resource["dataris:sha256"] == hashlib.sha256(expected).hexdigest()
    bag = bagit.Bag(str(result.path))
    assert bag.validate(processes=1) is True
    independent_bagit = subprocess.run(
        [sys.executable, "-m", "bagit", "--validate", str(result.path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert independent_bagit.returncode == 0, independent_bagit.stdout + independent_bagit.stderr
    assert "data/datapackage.json" not in bag.entries  # descriptor is a tag, not payload
    assert (result.path / "manifest-sha256.txt").is_file()
    assert (result.path / "tagmanifest-sha256.txt").is_file()
    assert (result.path / "datapackage.json").relative_to(result.path).as_posix() in bag.entries
    assert all((source_root / name).read_bytes() == body for name, body in bodies.items())

    repeated = build_package(
        package_assets[2],
        package_assets[0].connect,
        asset_ids=tuple(reversed(asset_ids)),
        destination_root=tmp_path / "packages",
        package_metadata={"name": "synthetic-package"},
    )
    assert repeated.reused is True
    assert repeated.fingerprint == result.fingerprint


def test_rejects_missing_source_asset(package_assets, tmp_path):
    engine, _, registry, asset_ids, _, source_root = package_assets
    with pytest.raises(PackageError, match="source integrity"):
        (source_root / "first.csv").unlink()
        build_package(
            registry, engine.connect, asset_ids=[asset_ids[0]], destination_root=tmp_path / "out"
        )


def test_rejects_corrupted_source_bytes(package_assets, tmp_path):
    engine, _, registry, asset_ids, _, source_root = package_assets
    source = source_root / "first.csv"
    source.write_bytes(b"changed source bytes")
    with pytest.raises(PackageError, match="does not match registry evidence"):
        build_package(
            registry, engine.connect, asset_ids=[asset_ids[0]], destination_root=tmp_path / "out"
        )


def test_independent_validator_detects_corrupted_package_payload(package_assets, tmp_path):
    result = _build(package_assets, tmp_path / "out")
    descriptor = json.loads((result.path / "datapackage.json").read_text(encoding="utf-8"))
    payload = result.path / descriptor["resources"][0]["path"]
    payload.write_bytes(payload.read_bytes() + b"changed")
    with pytest.raises(PackageError, match="BagIt validation failed"):
        validate_package(result.path)


def test_package_fingerprint_detects_rewritten_descriptor(package_assets, tmp_path):
    result = _build(package_assets, tmp_path / "out")
    descriptor = result.path / "datapackage.json"
    document = json.loads(descriptor.read_text(encoding="utf-8"))
    document["name"] = "changed metadata"
    descriptor.write_text(json.dumps(document), encoding="utf-8")
    bagit.Bag(str(result.path)).save(processes=1, manifests=True)
    with pytest.raises(PackageError, match="stable package identity"):
        validate_package(result.path)


def test_rejects_unsafe_duplicate_paths_and_destination_conflicts(package_assets, tmp_path):
    engine, _, registry, asset_ids, _, _ = package_assets
    with pytest.raises(PackageError, match="safe portable"):
        build_package(
            registry,
            engine.connect,
            asset_ids=[asset_ids[0]],
            destination_root=tmp_path / "out",
            payload_paths={asset_ids[0]: "data/../escape"},
        )
    duplicate_paths = dict.fromkeys(asset_ids, "data/shared.bin")
    with pytest.raises(PackageError, match="duplicate payload"):
        build_package(
            registry,
            engine.connect,
            asset_ids=asset_ids,
            destination_root=tmp_path / "out",
            payload_paths=duplicate_paths,
        )
    result = _build(package_assets, tmp_path / "out")
    descriptor = result.path / "datapackage.json"
    document = json.loads(descriptor.read_text(encoding="utf-8"))
    document["dataris:package_fingerprint"] = "0" * 64
    descriptor.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(PackageError):
        _build(package_assets, tmp_path / "out")


def test_interrupted_build_removes_only_its_owned_staging(package_assets, tmp_path, monkeypatch):
    import dataris.packaging as packaging

    engine, _, registry, asset_ids, _, _ = package_assets
    destination = tmp_path / "packages"
    destination.mkdir()

    def interrupt(*_args, **_kwargs):
        raise OSError("synthetic interrupted copy")

    monkeypatch.setattr(packaging, "_copy_verified", interrupt)
    with pytest.raises(PackageError, match="construction failed"):
        build_package(registry, engine.connect, asset_ids=asset_ids, destination_root=destination)
    assert list(destination.iterdir()) == []
