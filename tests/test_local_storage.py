from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from dataris.asset_registry import StorageRootRecord, validate_relative_path
from dataris.local_storage import StorageAccessError, inspect_file, resolve_local_path
from dataris.registry import RegistryValidationError

if TYPE_CHECKING:
    from pathlib import Path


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


@pytest.mark.parametrize("path", ["", "../x", "a//b", "C:/x", "a\\b"])
def test_portable_location_paths(path: str) -> None:
    with pytest.raises(RegistryValidationError):
        validate_relative_path(path)
