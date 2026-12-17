from __future__ import annotations

import errno
import hashlib
import io
from contextlib import nullcontext
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest

from dataris.asset_registry import AssetRegistry, StorageRootRecord, validate_relative_path
from dataris.cli import create_parser
from dataris.local_storage import (
    StorageAccessError,
    create_staging_file,
    inspect_file,
    resolve_local_path,
    stage_stream,
)
from dataris.registry import RegistryValidationError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from sqlalchemy.engine import Connection


def _root(path: Path) -> StorageRootRecord:
    return StorageRootRecord(
        uuid4(), "local_filesystem", "preserved_data", {"root": {"uri": str(path)}}
    )


def test_resolution_requires_real_containment_and_regular_file(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "ok.txt").write_bytes(b"safe")
    assert resolve_local_path(_root(root), "ok.txt") == (root / "ok.txt").resolve()
    for invalid in ("../outside", "/absolute", "C:/absolute", "a\\b"):
        with pytest.raises((RegistryValidationError, ValueError)):
            resolve_local_path(_root(root), invalid)
    outside = tmp_path / "outside"
    outside.write_bytes(b"outside")
    try:
        (root / "escape").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable")
    with pytest.raises(StorageAccessError, match="escapes"):
        resolve_local_path(_root(root), "escape")


def test_inspection_hashes_empty_and_known_vector_with_bounded_reads(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.write_bytes(b"")
    assert inspect_file(empty).observed_sha256 == hashlib.sha256(b"").hexdigest()
    large = tmp_path / "large"
    block = b"0123456789abcdef" * 65536
    with large.open("wb") as stream:
        for _ in range(8):
            stream.write(block)
    inspected = inspect_file(large, chunk_size=4096)
    assert inspected.observed_byte_size == len(block) * 8
    assert inspected.observed_sha256 == hashlib.sha256(block * 8).hexdigest()


def test_non_regular_path_and_missing_path_fail(tmp_path: Path) -> None:
    with pytest.raises(StorageAccessError):
        inspect_file(tmp_path / "missing")
    with pytest.raises(StorageAccessError, match="regular"):
        inspect_file(tmp_path)


def test_missing_mount_root_fails_closed(tmp_path: Path) -> None:
    unavailable = tmp_path / "unavailable-mount"
    with pytest.raises(StorageAccessError):
        resolve_local_path(_root(unavailable), "asset.bin", allow_missing=True)


def test_reconciliation_classifies_only_explicit_enoent_as_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataris.local_storage import reconcile_locations

    asset_id = uuid4()
    asset = type("Asset", (), {"id": asset_id, "integrity": {}})()
    location = type(
        "Location",
        (),
        {
            "id": uuid4(),
            "asset_id": asset_id,
            "storage_id": uuid4(),
            "relative_path": "asset.bin",
            "verification": None,
        },
    )()
    root = object()
    registry = type(
        "RegistryStub",
        (),
        {"list_locations_with_storage": lambda self, connection: [(asset, location, root)]},
    )()
    connection_factory = nullcontext
    monkeypatch.setattr(
        "dataris.local_storage.resolve_local_path",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            StorageAccessError(errno.EACCES, "permission denied")
        ),
    )
    assessments = reconcile_locations(
        cast("AssetRegistry", registry),
        cast("Callable[[], Connection]", connection_factory),
    )
    assert assessments[0].status == "inaccessible"


def test_staging_uses_unique_exclusive_files_and_bounded_copy(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    record = _root(root)
    staged = create_staging_file(record)
    content = b"streamed content" * 100
    assert stage_stream(staged, io.BytesIO(content), chunk_size=31) == len(content)
    assert inspect_file(staged.path).observed_sha256 == hashlib.sha256(content).hexdigest()
    with pytest.raises(StorageAccessError, match="already exists"):
        create_staging_file(record, operation_id=staged.operation_id)


@pytest.mark.parametrize("path", ["", "../x", "a//b", "C:/x", "a\\b"])
def test_portable_location_paths(path: str) -> None:
    with pytest.raises(RegistryValidationError):
        validate_relative_path(path)


def test_storage_cli_parses_minimum_commands() -> None:
    parser = create_parser()
    arguments = parser.parse_args(
        [
            "storage",
            "--database-config",
            "database.yml",
            "register-file",
            "--asset-id",
            str(uuid4()),
            "--dataset-id",
            str(uuid4()),
            "--storage-id",
            str(uuid4()),
            "--file",
            "observations.csv",
            "--relative-path",
            "observations.csv",
            "--provenance-ref",
            "source-record://approved",
        ]
    )
    assert arguments.command == "storage"
    assert arguments.storage_command == "register-file"
    assert arguments.relative_path == "observations.csv"


def test_cli_storage_arguments_parse() -> None:
    arguments = create_parser().parse_args(
        [
            "storage",
            "--database-config",
            "database.yml",
            "find",
            "--sha256",
            "a" * 64,
        ]
    )
    assert arguments.command == "storage"
    assert arguments.storage_command == "find"


def test_cli_acquisition_arguments_parse() -> None:
    distribution_id, storage_id = uuid4(), uuid4()
    arguments = create_parser().parse_args(
        [
            "storage",
            "--database-config",
            "database.yml",
            "acquire",
            str(distribution_id),
            "--storage-id",
            str(storage_id),
        ]
    )
    assert arguments.storage_command == "acquire"
    assert arguments.distribution_id == distribution_id
    assert arguments.storage_id == storage_id
