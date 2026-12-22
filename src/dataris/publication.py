"""Immutable package publication with manifest-bound completion evidence."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from dataris.packaging import PackageError, validate_package
from dataris.transfer import RcloneTransfer, TransferError, local_destination_path


class PublicationError(RuntimeError):
    """A package could not be safely published."""


@dataclass(frozen=True)
class PublicationResult:
    publication_id: str
    attempt_id: str
    package_fingerprint: str
    destination: str
    outcome: str
    transfer_completed: bool
    integrity_verified: bool
    publication_completed: bool
    consumer_acknowledgment: str
    evidence: dict[str, Any]


def publish_package(
    package_path: Path,
    destination_uri: str,
    *,
    project_ref: UUID,
    destination_ref: UUID,
    subject: dict[str, str],
    authorization: dict[str, Any],
    rclone: RcloneTransfer | None = None,
    config_file: Path | None = None,
    trusted_sha256: bool = False,
    single_writer: bool = False,
    publication_id: UUID | None = None,
    attempt_id: UUID | None = None,
) -> PublicationResult:
    """Publish an immutable package to local storage or an explicit rclone S3 remote.

    Local publication uses same-filesystem rename. S3 remains unavailable until a
    real exclusive writer boundary can be established.
    """
    _validate_authorization(subject, authorization, project_ref, destination_ref)
    try:
        validation = validate_package(package_path)
        source = package_path.resolve(strict=True)
    except (PackageError, OSError) as error:
        raise PublicationError("Selected package failed validation") from error
    publication_identity = str(
        publication_id
        or uuid5_url(
            f"{project_ref}:{destination_ref}:{subject['id']}:{subject['version']}:{validation['fingerprint']}"
        )
    )
    attempt_identity = str(attempt_id or uuid4())
    transfer = rclone or RcloneTransfer(executable=os.environ.get("DATARIS_RCLONE", "rclone"))
    if destination_uri.startswith("s3://"):
        return _publish_s3(
            source,
            destination_uri.rstrip("/"),
            validation,
            publication_identity,
            attempt_identity,
            project_ref,
            destination_ref,
            subject,
            authorization,
            transfer,
            config_file,
            trusted_sha256,
            single_writer,
        )
    if destination_uri.startswith(("s3:", "s3://")):
        raise PublicationError("S3 destinations must use the explicit s3:// URI form")
    root = local_destination_path(destination_uri)
    versioned = root / str(project_ref) / str(destination_ref) / publication_identity
    if versioned.exists() or versioned.is_symlink():
        return _verify_reuse(versioned, validation, publication_identity, attempt_identity)
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".dataris-delivery-{attempt_identity}-", dir=root))
    try:
        transfer.copy(source, str(staging / "package"), config_file=config_file)
        remote_package = staging / "package"
        _verify_local_package(remote_package, validation)
        marker = _marker(
            publication_identity,
            project_ref,
            destination_ref,
            subject,
            validation["fingerprint"],
            _sha256(remote_package / "manifest-sha256.txt"),
            authorization,
            "full-sha256-readback",
        )
        _write_exclusive(remote_package / "COMPLETE.json", marker)
        _verify_tree(remote_package)
        versioned.parent.mkdir(parents=True, exist_ok=True)
        if versioned.exists() or versioned.is_symlink():
            raise PublicationError("Destination publication appeared concurrently")
        os.rename(remote_package, versioned)
        return _result(
            versioned,
            publication_identity,
            attempt_identity,
            validation["fingerprint"],
            "succeeded",
            True,
            True,
            "full-sha256-readback",
            marker,
            _sha256(versioned / "COMPLETE.json"),
            str(root),
        )
    except (TransferError, PackageError, OSError, PublicationError) as error:
        _remove_staging(staging, root)
        if isinstance(error, PublicationError):
            raise
        raise PublicationError("Publication transfer or verification failed") from error


def _publish_s3(
    source: Path,
    remote: str,
    validation: dict[str, Any],
    publication_id: str,
    attempt_id: str,
    project_ref: UUID,
    destination_ref: UUID,
    subject: dict[str, str],
    authorization: dict[str, Any],
    transfer: RcloneTransfer,
    config_file: Path | None,
    trusted_sha256: bool,
    single_writer: bool,
) -> PublicationResult:
    del single_writer
    raise PublicationError(
        "S3 publication is unavailable until an exclusive single-writer boundary is established"
    )
    base = f"{remote}/{project_ref}/{destination_ref}/{publication_id}"
    try:
        files = transfer.list_files(base, config_file=config_file)
        if "COMPLETE.json" in files:
            return _verify_s3_reuse(
                base,
                validation,
                publication_id,
                attempt_id,
                source,
                transfer,
                config_file,
                trusted_sha256,
            )
        if files:
            # Retry recovery is safe only for exact expected object names. Existing
            # partial objects are verified individually and missing objects copied.
            _validate_remote_names(files)
        expected_files = _package_files(source)
        if set(files) - set(expected_files):
            raise PublicationError("Existing partial publication has conflicting object paths")
        for relative, path in expected_files.items():
            if relative in files:
                _verify_s3_file(base, relative, path, transfer, config_file, trusted_sha256)
            else:
                transfer.copy_file(path, f"{base}/{relative}", config_file=config_file)
        _verify_s3_contents(base, expected_files, transfer, config_file, trusted_sha256)
        manifest_hash = _sha256(source / "manifest-sha256.txt")
        marker = _marker(
            publication_id,
            project_ref,
            destination_ref,
            subject,
            validation["fingerprint"],
            manifest_hash,
            authorization,
            "trusted-sha256" if trusted_sha256 else "full-sha256-readback",
        )
        with tempfile.TemporaryDirectory(prefix="dataris-publication-") as temporary:
            marker_path = Path(temporary) / "COMPLETE.json"
            marker_path.write_text(
                json.dumps(marker, sort_keys=True, indent=2) + "\n", encoding="utf-8"
            )
            transfer.copy_file(marker_path, f"{base}/COMPLETE.json", config_file=config_file)
        observed_marker = json.loads(transfer.cat(f"{base}/COMPLETE.json", config_file=config_file))
        if observed_marker != marker:
            raise PublicationError("Remote completion marker verification failed")
        marker_hash = hashlib.sha256(
            transfer.cat(f"{base}/COMPLETE.json", config_file=config_file)
        ).hexdigest()
        return _result(
            base,
            publication_id,
            attempt_id,
            validation["fingerprint"],
            "succeeded",
            True,
            True,
            marker["verification_method"],
            marker,
            marker_hash,
            remote,
        )
    except (TransferError, OSError, json.JSONDecodeError, PublicationError) as error:
        if isinstance(error, PublicationError):
            raise
        raise PublicationError(
            "Object publication failed; incomplete objects may be recovered by retry"
        ) from error


def _verify_s3_reuse(
    base: str,
    validation: dict[str, Any],
    publication_id: str,
    attempt_id: str,
    source: Path,
    transfer: RcloneTransfer,
    config_file: Path | None,
    trusted_sha256: bool,
) -> PublicationResult:
    try:
        expected_files = _package_files(source)
        remote_names = transfer.list_files(base, config_file=config_file)
        _validate_remote_names(remote_names)
        if set(remote_names) != set(expected_files) | {"COMPLETE.json"}:
            raise PublicationError("Existing object publication has unexpected objects")
        _verify_s3_contents(base, expected_files, transfer, config_file, trusted_sha256)
        marker_bytes = transfer.cat(f"{base}/COMPLETE.json", config_file=config_file)
        marker = json.loads(marker_bytes)
        if (
            marker.get("publication_id") != publication_id
            or marker.get("package_fingerprint") != validation["fingerprint"]
        ):
            raise PublicationError("Existing destination conflicts with publication identity")
        return _result(
            base,
            publication_id,
            attempt_id,
            validation["fingerprint"],
            "no_change",
            False,
            True,
            "trusted-sha256" if trusted_sha256 else "manifest-readback",
            marker,
            hashlib.sha256(marker_bytes).hexdigest(),
            base,
        )
    except (TransferError, OSError, json.JSONDecodeError) as error:
        raise PublicationError("Existing object publication is incomplete or corrupted") from error


def _package_files(package: Path) -> dict[str, Path]:
    result = {}
    for path in package.rglob("*"):
        if path.is_symlink():
            raise PublicationError("Package contains a symlink")
        if path.is_file():
            result[path.relative_to(package).as_posix()] = path
    return result


def _validate_remote_names(names: list[str]) -> None:
    if any(name.startswith("/") or ".." in Path(name).parts or "\\" in name for name in names):
        raise PublicationError("Remote publication contains unexpected object paths")


def _verify_s3_contents(
    base: str,
    expected: dict[str, Path],
    transfer: RcloneTransfer,
    config_file: Path | None,
    trusted: bool,
) -> None:
    observed = transfer.list_files(base, config_file=config_file)
    _validate_remote_names(observed)
    wanted = set(expected)
    if set(observed) != wanted:
        raise PublicationError("Remote publication object inventory does not match package")
    for relative, path in expected.items():
        _verify_s3_file(base, relative, path, transfer, config_file, trusted)


def _verify_s3_file(
    base: str,
    relative: str,
    path: Path,
    transfer: RcloneTransfer,
    config_file: Path | None,
    trusted: bool,
) -> None:
    try:
        remote_bytes = transfer.cat(f"{base}/{relative}", config_file=config_file)
    except TransferError as error:
        raise PublicationError("Remote package object could not be read back") from error
    if hashlib.sha256(remote_bytes).digest() != hashlib.sha256(path.read_bytes()).digest():
        raise PublicationError("Remote package object conflicts with the selected package")
    # trusted currently remains conservative: remote readback confirms the evidence.
    del trusted


def _verify_local_package(package: Path, validation: dict[str, Any]) -> None:
    observed = validate_package(package, expected_fingerprint=validation["fingerprint"])
    if observed != validation:
        raise PublicationError("Delivered package differs from validated source")
    _verify_tree(package)


def _validate_authorization(
    subject: dict[str, str],
    authorization: dict[str, Any],
    project_ref: UUID,
    destination_ref: UUID,
) -> None:
    if authorization.get("redistribution_decision") != "permitted" or not all(
        isinstance(authorization.get(key), str) and authorization[key].strip()
        for key in (
            "policy_ref",
            "project_ref",
            "destination_ref",
            "authorization_ref",
            "redistribution_evidence_ref",
            "acceptance_ref",
        )
    ):
        raise PublicationError(
            "Persisted delivery policy and redistribution evidence are not affirmative"
        )
    try:
        if UUID(authorization["policy_ref"]).int == 0:
            raise ValueError
        if UUID(authorization["project_ref"]) != project_ref:
            raise ValueError
        if UUID(authorization["destination_ref"]) != destination_ref:
            raise ValueError
        if subject.get("acceptance_ref") != authorization["acceptance_ref"]:
            raise ValueError
        UUID(subject["id"])
        if subject["kind"] not in {
            "dataset",
            "release",
            "snapshot",
            "asset",
            "output",
            "data_product",
        }:
            raise ValueError
        if subject["layer"] not in {"Bronze", "Silver", "Gold"} or not subject["version"].strip():
            raise ValueError
    except (KeyError, ValueError, AttributeError) as error:
        raise PublicationError("An explicit valid package subject is required") from error


def _marker(
    publication_id: str,
    project_ref: UUID,
    destination_ref: UUID,
    subject: dict[str, str],
    fingerprint: str,
    manifest_hash: str,
    authorization: dict[str, Any],
    verification: str,
) -> dict[str, Any]:
    return {
        "contract_version": "1.0",
        "kind": "publication_completion",
        "publication_id": publication_id,
        "project_ref": str(project_ref),
        "destination_ref": str(destination_ref),
        "subject": subject,
        "package_fingerprint": fingerprint,
        "manifest_path": "manifest-sha256.txt",
        "manifest_sha256": manifest_hash,
        "completed_at": datetime.now(UTC).isoformat(),
        "transfer_method": "rclone-copy",
        "verification_method": verification,
        "authorization_ref": authorization["authorization_ref"],
        "redistribution_evidence_ref": authorization["redistribution_evidence_ref"],
        "policy_ref": authorization["policy_ref"],
        "redistribution_decision": authorization["redistribution_decision"],
    }


def _result(
    destination: str | Path,
    publication_id: str,
    attempt_id: str,
    fingerprint: str,
    outcome: str,
    transferred: bool,
    verified: bool,
    method: str,
    marker: dict[str, Any],
    marker_hash: str,
    destination_identity: str,
) -> PublicationResult:
    return PublicationResult(
        publication_id,
        attempt_id,
        fingerprint,
        str(destination),
        outcome,
        transferred,
        verified,
        True,
        "not_requested",
        {
            "publication": {
                "contract_version": "1.0",
                "kind": "publication",
                "publication_id": publication_id,
                "project_ref": marker["project_ref"],
                "destination_ref": marker["destination_ref"],
                "subject": marker["subject"],
                "package_fingerprint": fingerprint,
                "manifest_path": "manifest-sha256.txt",
                "manifest_sha256": marker["manifest_sha256"],
                "completion_marker_path": "COMPLETE.json",
                "completion_marker_sha256": marker_hash,
                "state": "complete",
            },
            "destination_identity": destination_identity,
            "transfer_method": "rclone-copy",
            "verification_method": method,
            "attempt_id": attempt_id,
            "authorization_ref": marker["authorization_ref"],
            "redistribution_evidence_ref": marker["redistribution_evidence_ref"],
            "acceptance_ref": marker["subject"]["acceptance_ref"],
            "outcome": outcome,
            "policy_ref": marker["policy_ref"],
            "redistribution_decision": marker["redistribution_decision"],
        },
    )


def _verify_reuse(
    destination: Path, validation: dict[str, Any], publication_id: str, attempt_id: str
) -> PublicationResult:
    try:
        remote = validate_package(destination, expected_fingerprint=validation["fingerprint"])
        marker_bytes = (destination / "COMPLETE.json").read_bytes()
        marker = json.loads(marker_bytes)
        if (
            marker.get("publication_id") != publication_id
            or marker.get("package_fingerprint") != validation["fingerprint"]
            or remote != validation
        ):
            raise PublicationError("Existing destination conflicts with publication identity")
        _verify_tree(destination)
        return _result(
            destination,
            publication_id,
            attempt_id,
            validation["fingerprint"],
            "no_change",
            False,
            True,
            "full-sha256-readback",
            marker,
            hashlib.sha256(marker_bytes).hexdigest(),
            str(destination),
        )
    except (OSError, json.JSONDecodeError, PackageError) as error:
        raise PublicationError(
            "Existing destination is incomplete, corrupted or conflicting"
        ) from error


def _verify_tree(package: Path) -> None:
    expected: dict[str, str] = {}
    manifest = package / "manifest-sha256.txt"
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, separator, name = line.partition("  ")
        if not separator or len(digest) != 64:
            raise PublicationError("Package manifest is malformed")
        expected[name] = digest
    expected["manifest-sha256.txt"] = _sha256(manifest)
    tag_manifest = package / "tagmanifest-sha256.txt"
    if tag_manifest.is_file():
        for line in tag_manifest.read_text(encoding="utf-8").splitlines():
            digest, separator, name = line.partition(" ")
            if not separator or len(digest) != 64:
                raise PublicationError("Package tag manifest is malformed")
            expected[name] = digest
        expected["tagmanifest-sha256.txt"] = _sha256(tag_manifest)
    observed = {
        p.relative_to(package).as_posix(): _sha256(p)
        for p in package.rglob("*")
        if p.is_file() and p.name != "COMPLETE.json"
    }
    if observed != expected:
        raise PublicationError("Package content does not match SHA-256 manifests")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _write_exclusive(path: Path, document: dict[str, Any]) -> None:
    try:
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(
                document, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
    except (OSError, ValueError) as error:
        raise PublicationError("Completion marker could not be written") from error


def _remove_staging(staging: Path, root: Path) -> None:
    try:
        if staging.parent.resolve(strict=True) == root and staging.name.startswith(
            ".dataris-delivery-"
        ):
            shutil.rmtree(staging)
    except OSError:
        pass


def uuid5_url(value: str):
    from uuid import NAMESPACE_URL, uuid5

    return uuid5(NAMESPACE_URL, value)
