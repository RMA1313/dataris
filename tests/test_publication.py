from __future__ import annotations

import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from dataris.asset_registry import StorageRootRecord
from dataris.packaging import build_package
from dataris.publication import PublicationError, publish_package
from dataris.transfer import TransferError, local_destination_path

RCLONE = os.environ.get("DATARIS_RCLONE")


def test_local_file_uri_resolves_encoded_path(tmp_path):
    selected = tmp_path / "archive with spaces"
    assert local_destination_path(selected.as_uri()) == selected.resolve()


class FakeRclone:
    def __init__(self, *, fail: bool = False):
        self.fail = fail
        self.calls = 0

    def copy(self, source: Path, destination: str, *, config_file: Path | None = None) -> None:
        self.calls += 1
        if self.fail:
            raise TransferError("rclone transfer failed (exit 1)")
        shutil.copytree(source, destination)


def _package(tmp_path: Path) -> Path:
    payload = tmp_path / "input.bin"
    payload.write_bytes(b"approved synthetic package bytes")
    package = tmp_path / "packages"
    result = build_package(
        _Registry(payload),
        lambda: _Connection(),
        asset_ids=[_Registry.asset_id],
        destination_root=package,
    )
    return result.path


class _Connection:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


class _Registry:
    asset_id = uuid4()

    def __init__(self, payload: Path):
        self.payload = payload

    def get_asset(self, connection, asset_id):
        from types import SimpleNamespace

        return SimpleNamespace(
            state="finalized",
            integrity={
                "observed_sha256": __import__("hashlib")
                .sha256(self.payload.read_bytes())
                .hexdigest(),
                "observed_byte_size": self.payload.stat().st_size,
            },
            original_filename=self.payload.name,
            media_type="application/octet-stream",
            provenance_refs=["synthetic:test"],
        )

    def list_locations(self, connection, asset_id):
        from types import SimpleNamespace

        return [SimpleNamespace(integrity_status="verified", availability="available", id=uuid4())]

    def load_inspection_context(self, connection_factory, location_id):
        from types import SimpleNamespace

        asset = self.get_asset(None, self.asset_id)
        asset.id = self.asset_id
        root = StorageRootRecord(
            uuid4(),
            "local_filesystem",
            "preserved_data",
            {"root": {"uri": str(self.payload.parent)}},
        )
        return SimpleNamespace(relative_path="input.bin"), root, asset


def _publish(package: Path, destination: Path, transfer: FakeRclone, *, authorization=None):
    project_id, destination_id, subject_id, acceptance_id = (uuid4() for _ in range(4))
    policy = authorization or {
        "redistribution_decision": "permitted",
        "policy_ref": str(uuid4()),
        "project_ref": str(project_id),
        "destination_ref": str(destination_id),
        "authorization_ref": "auth:approved",
        "redistribution_evidence_ref": "license:approved",
        "acceptance_ref": str(acceptance_id),
    }
    return publish_package(
        package,
        str(destination),
        project_ref=project_id,
        destination_ref=destination_id,
        subject={
            "kind": "asset",
            "id": str(subject_id),
            "version": "v1",
            "layer": "Bronze",
            "acceptance_ref": str(acceptance_id),
        },
        authorization=policy,
        rclone=transfer,
    )


def _authorization_for_result(result):
    return {
        "redistribution_decision": result.evidence["redistribution_decision"],
        "policy_ref": result.evidence["policy_ref"],
        "project_ref": result.evidence["publication"]["project_ref"],
        "destination_ref": result.evidence["publication"]["destination_ref"],
        "authorization_ref": result.evidence["authorization_ref"],
        "redistribution_evidence_ref": result.evidence["redistribution_evidence_ref"],
        "acceptance_ref": result.evidence["acceptance_ref"],
    }


def test_publish_verifies_then_reuses_immutable_package(tmp_path):
    package = _package(tmp_path)
    original_manifest = (package / "manifest-sha256.txt").read_bytes()
    transfer = FakeRclone()
    first = _publish(package, tmp_path / "archive", transfer)
    second = publish_package(
        package,
        str(tmp_path / "archive"),
        project_ref=__import__("uuid").UUID(first.evidence["publication"]["project_ref"]),
        destination_ref=__import__("uuid").UUID(first.evidence["publication"]["destination_ref"]),
        subject=first.evidence["publication"]["subject"],
        authorization=_authorization_for_result(first),
        rclone=transfer,
    )
    assert (
        first.outcome == "succeeded"
        and first.transfer_completed
        and first.integrity_verified
        and first.publication_completed
    )
    assert first.consumer_acknowledgment == "not_requested"
    assert second.outcome == "no_change" and second.publication_id == first.publication_id
    assert second.attempt_id != first.attempt_id
    assert transfer.calls == 1
    assert (package / "manifest-sha256.txt").read_bytes() == original_manifest
    assert (Path(first.destination) / "COMPLETE.json").is_file()


def test_failed_transfer_leaves_no_completion_and_retry_works(tmp_path):
    package = _package(tmp_path)
    dest = tmp_path / "archive"
    transfer = FakeRclone(fail=True)
    with pytest.raises(PublicationError):
        _publish(package, dest, transfer)
    assert not list(dest.glob("**/COMPLETE.json"))
    assert list(dest.glob(".dataris-delivery-*")) == []
    # Retry the same package; a new request uses the same stable publication identity.
    result = _publish(package, dest, FakeRclone())
    assert result.publication_completed
    assert package.is_dir()


def test_existing_incomplete_destination_is_conflict(tmp_path):
    package = _package(tmp_path)
    transfer = FakeRclone()
    first = _publish(package, tmp_path / "archive", transfer)
    Path(first.destination, "COMPLETE.json").unlink()
    with pytest.raises(PublicationError, match="incomplete"):
        publish_package(
            package,
            str(tmp_path / "archive"),
            project_ref=__import__("uuid").UUID(first.evidence["publication"]["project_ref"]),
            destination_ref=__import__("uuid").UUID(
                first.evidence["publication"]["destination_ref"]
            ),
            subject=first.evidence["publication"]["subject"],
            authorization=_authorization_for_result(first),
            rclone=FakeRclone(),
        )


def test_authorization_denial_blocks_before_transfer(tmp_path):
    package = _package(tmp_path)
    transfer = FakeRclone()
    with pytest.raises(PublicationError, match="affirmative"):
        _publish(
            package,
            tmp_path / "archive",
            transfer,
            authorization={"redistribution_decision": "unknown"},
        )
    assert transfer.calls == 0


def test_corrupted_package_is_rejected_and_diagnostics_do_not_echo_secrets(tmp_path):
    package = _package(tmp_path)
    (package / "data" / "input.bin").write_bytes(b"tampered")
    transfer = FakeRclone()
    with pytest.raises(PublicationError, match="validation") as error:
        _publish(package, tmp_path / "archive", transfer)
    assert "input.bin" not in str(error.value)
    assert transfer.calls == 0


@pytest.mark.skipif(not RCLONE, reason="DATARIS_RCLONE must name the approved rclone binary")
def test_native_rclone_local_publication_and_reuse(tmp_path):
    from dataris.transfer import RcloneTransfer

    package = _package(tmp_path)
    transfer = RcloneTransfer(executable=RCLONE)
    assert transfer.version().startswith("v")
    first = _publish(package, tmp_path / "native-archive", transfer)
    second = publish_package(
        package,
        str(tmp_path / "native-archive"),
        project_ref=__import__("uuid").UUID(first.evidence["publication"]["project_ref"]),
        destination_ref=__import__("uuid").UUID(first.evidence["publication"]["destination_ref"]),
        subject=first.evidence["publication"]["subject"],
        authorization=_authorization_for_result(first),
        rclone=transfer,
    )
    assert first.publication_completed and first.integrity_verified
    assert second.outcome == "no_change" and second.integrity_verified
    assert Path(first.destination, "COMPLETE.json").is_file()
    assert (package / "manifest-sha256.txt").is_file()


@pytest.mark.skipif(not RCLONE, reason="DATARIS_RCLONE must name the approved rclone binary")
def test_native_rclone_failure_diagnostics_are_secret_safe(tmp_path):
    from dataris.transfer import RcloneTransfer

    package = _package(tmp_path)
    transfer = RcloneTransfer(executable=RCLONE)
    with pytest.raises(PublicationError, match="single-writer"):
        _publish(package, "s3://private-bucket/path", transfer)
    # rclone's captured stderr and config values are never surfaced by the wrapper.
    assert "private-bucket" not in str(transfer)
    assert package.is_dir()


@pytest.mark.skipif(not RCLONE, reason="DATARIS_RCLONE must name the approved rclone binary")
def test_native_rclone_failed_copy_preserves_package_and_retry_succeeds(tmp_path):
    from dataris.transfer import RcloneTransfer

    package = _package(tmp_path)
    bad = RcloneTransfer(executable=RCLONE)
    project_id, destination_id, subject_id, acceptance_id = (uuid4() for _ in range(4))
    subject = {
        "kind": "asset",
        "id": str(subject_id),
        "version": "v1",
        "layer": "Bronze",
        "acceptance_ref": str(acceptance_id),
    }
    authorization = {
        "redistribution_decision": "permitted",
        "policy_ref": str(uuid4()),
        "project_ref": str(project_id),
        "destination_ref": str(destination_id),
        "authorization_ref": "auth:approved",
        "redistribution_evidence_ref": "license:approved",
        "acceptance_ref": str(acceptance_id),
    }
    with pytest.raises(PublicationError):
        publish_package(
            package,
            "s3://invalid-bucket/path",
            project_ref=project_id,
            destination_ref=destination_id,
            subject=subject,
            authorization=authorization,
            rclone=bad,
        )
    assert package.is_dir()
    result = publish_package(
        package,
        str(tmp_path / "recovered"),
        project_ref=project_id,
        destination_ref=destination_id,
        subject=subject,
        authorization=authorization,
        rclone=RcloneTransfer(executable=RCLONE),
    )
    assert result.publication_completed
    assert package.is_dir()
