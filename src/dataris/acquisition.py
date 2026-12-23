"""Direct HTTP file acquisition into registered local storage."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from dataris.local_storage import (
    StagedAsset,
    create_staging_file,
    discard_staged_file,
    finalize_staged_asset,
    inspect_file,
    resolve_local_path,
)
from dataris.network_security import PublicHTTPTransport, validate_public_url
from dataris.registry import RegistryError, acquisitions, distributions, sources

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.engine import Connection

    from dataris.asset_registry import AssetRegistry

from dataris.asset_registry import AcquisitionCancelledError


class AcquisitionError(RuntimeError):
    """Sanitized acquisition failure."""


def acquire_distribution(
    registry: AssetRegistry,
    connection_factory: Callable[[], Connection],
    *,
    distribution_id: UUID,
    storage_id: UUID,
    connect_timeout: float = 10,
    read_timeout: float = 60,
    retries: int = 2,
    resume_cancelled: bool = False,
    max_bytes: int = 100_000_000,
    execution_timeout: float = 900,
    client_factory: Any = httpx.Client,
    transport_factory: Callable[[], httpx.BaseTransport] = PublicHTTPTransport,
    cancellation_check: Callable[[], None] | None = None,
    checkpoint_interval_bytes: int = 4 * 1024 * 1024,
    resume_failed: bool = False,
    ownership_check: Callable[[], None] | None = None,
) -> dict[str, Any]:
    """Acquire a registered distribution; cancelled checkpoints resume only by explicit opt-in."""
    if not 0 <= retries <= 5 or connect_timeout <= 0 or read_timeout <= 0 or execution_timeout <= 0:
        raise ValueError("Timeouts and retry limit are outside supported bounds")
    if checkpoint_interval_bytes < 1:
        raise ValueError("Checkpoint interval must be positive")
    with connection_factory() as connection:
        distribution = (
            connection.execute(select(distributions).where(distributions.c.id == distribution_id))
            .mappings()
            .one_or_none()
        )
        if distribution is None:
            raise RegistryError("Unknown distribution identity")
        if distribution["source_id"] is None:
            raise RegistryError("Distribution has no registered source")
        source = (
            connection.execute(select(sources).where(sources.c.id == distribution["source_id"]))
            .mappings()
            .one()
        )
        root = registry.get_storage_root(connection, storage_id)
    if root is None:
        raise RegistryError("Unknown storage root")
    requested_url = distribution["access_url"]
    parsed = urlsplit(requested_url)
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        raise AcquisitionError("Distribution URL must use credential-free HTTP or HTTPS")
    expected_sha = distribution["metadata"].get("sha256")
    if expected_sha is not None and not re.fullmatch(r"[a-f0-9]{64}", expected_sha):
        raise AcquisitionError("Registered expected SHA-256 is invalid")
    expected_size = distribution["metadata"].get("byte_size")
    if expected_size is not None and (
        isinstance(expected_size, bool) or not isinstance(expected_size, int) or expected_size < 0
    ):
        raise AcquisitionError("Registered expected size is invalid")
    if (
        isinstance(max_bytes, bool)
        or not isinstance(max_bytes, int)
        or not 1 <= max_bytes <= 100_000_000
    ):
        raise ValueError("Maximum download size must be between 1 and 100 MB")
    asset_id, location_id, acquisition_id = uuid4(), uuid4(), uuid4()
    filename = PurePosixPath(parsed.path).name or f"{distribution_id}.bin"
    relative_path = f"{distribution_id}/{asset_id}/{filename}"
    started = datetime.now(UTC)
    source_reference = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    request_fingerprint = hashlib.sha256(
        json.dumps(
            {
                "url": requested_url,
                "headers": {"accept-encoding": "identity"},
                "expected_sha256": expected_sha,
                "expected_size": expected_size,
                "max_bytes": max_bytes,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    acquisition_identity = hashlib.sha256(
        f"{distribution_id}:{storage_id}:{request_fingerprint}".encode()
    ).hexdigest()
    previous_checkpoint: dict[str, Any] | None = None
    with connection_factory() as connection:
        registry.claim_interrupted_acquisition(
            connection,
            source_id=source["id"],
            dataset_id=distribution["dataset_id"],
            distribution_id=distribution_id,
            storage_id=storage_id,
            requested_url=source_reference,
        )
        connection.commit()
        prior = (
            connection.execute(
                select(acquisitions)
                .where(
                    acquisitions.c.distribution_id == distribution_id,
                    acquisitions.c.storage_id == storage_id,
                    acquisitions.c.status.in_({"failed", "cancelled"})
                    if resume_cancelled or resume_failed
                    else acquisitions.c.status == "failed",
                )
                .order_by(acquisitions.c.started_at.desc())
            )
            .mappings()
            .first()
        )
        if prior is not None:
            candidate = prior["response_metadata"].get("http_checkpoint")
            if (
                isinstance(candidate, dict)
                and candidate.get("eligible") is True
                and candidate.get("fingerprint") == request_fingerprint
                and candidate.get("url") == requested_url
            ):
                previous_checkpoint = dict(candidate)
    with connection_factory() as connection, connection.begin():
        registry.start_acquisition(
            connection,
            identity=acquisition_id,
            source_id=source["id"],
            dataset_id=distribution["dataset_id"],
            distribution_id=distribution_id,
            storage_id=storage_id,
            requested_url=source_reference,
            started_at=started,
        )
    try:
        owned_path = None
        operation_id = None
        if previous_checkpoint is not None:
            candidate_operation_id = None
            candidate_path = None
            try:
                candidate_operation_id = UUID(previous_checkpoint["partial_id"])
                if root.storage_type == "object_storage":
                    from dataris.configuration import materialization_settings

                    temporary_root, _ = materialization_settings()
                    candidate_path = (
                        temporary_root
                        / "dataris-staging"
                        / str(root.id)
                        / str(candidate_operation_id)
                    )
                else:
                    candidate_path = resolve_local_path(
                        root,
                        f".dataris-staging/{candidate_operation_id}",
                        allow_missing=True,
                    )
                owned_path = candidate_path
                operation_id = candidate_operation_id
                staged_info = owned_path.lstat()
                if (
                    not stat.S_ISREG(staged_info.st_mode)
                    or staged_info.st_size != previous_checkpoint["offset"]
                ):
                    raise ValueError("Partial staging content changed")
                if (
                    hashlib.sha256(owned_path.read_bytes()).hexdigest()
                    != previous_checkpoint["partial_sha256"]
                ):
                    raise ValueError("Partial staging integrity changed")
            except (KeyError, OSError, TypeError, ValueError):
                if candidate_operation_id is not None and candidate_path is not None:
                    with suppress(OSError):
                        discard_staged_file(
                            root, StagedAsset(candidate_operation_id, candidate_path)
                        )
                previous_checkpoint = None
                owned_path = None
                operation_id = None
        staging = create_staging_file(root, operation_id=operation_id, owned_path=owned_path)
    except Exception:
        registry.finish_acquisition(
            connection_factory,
            acquisition_id,
            status="failed",
            completed_at=datetime.now(UTC),
            failure_category="storage",
        )
        raise
    headers: dict[str, str] = {}
    response_meta: dict[str, str] = {}
    size = 0
    digest = hashlib.sha256()
    request_attempts = 0
    current_checkpoint: dict[str, Any] | None = None
    deadline = time.monotonic() + execution_timeout
    try:
        for attempt in range(retries + 1):
            try:
                timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
                current_url = requested_url
                redirects = 0
                with client_factory(
                    timeout=timeout,
                    follow_redirects=False,
                    trust_env=False,
                    headers={"Accept-Encoding": "identity"},
                    transport=transport_factory(),
                ) as client:
                    while True:
                        if time.monotonic() >= deadline:
                            raise AcquisitionError("Acquisition execution time limit exceeded")
                        if cancellation_check is not None:
                            cancellation_check()
                        if ownership_check is not None:
                            ownership_check()
                        registry.check_acquisition_cancellation(connection_factory, acquisition_id)
                        request_attempts += 1
                        if request_attempts > (retries + 1) * 6:
                            raise AcquisitionError("HTTP request attempt limit exceeded")
                        request_headers: dict[str, str] = {}
                        resume_offset = 0
                        if previous_checkpoint is not None:
                            resume_offset = int(previous_checkpoint["offset"])
                            request_headers["Range"] = f"bytes={resume_offset}-"
                            if previous_checkpoint.get("etag"):
                                request_headers["If-Range"] = previous_checkpoint["etag"]
                            elif previous_checkpoint.get("last_modified"):
                                request_headers["If-Range"] = previous_checkpoint["last_modified"]
                        with client.stream("GET", current_url, headers=request_headers) as response:
                            if response.is_redirect:
                                if redirects >= 5:
                                    raise AcquisitionError("Redirect limit exceeded")
                                location = response.headers.get("location")
                                if not location:
                                    raise AcquisitionError("Redirect has no target")
                                target = response.url.join(location)
                                validate_public_url(str(target))
                                original_port = parsed.port or (
                                    443 if parsed.scheme == "https" else 80
                                )
                                target_port = target.port or (
                                    443 if target.scheme == "https" else 80
                                )
                                if (
                                    target.scheme not in {"http", "https"}
                                    or target.username
                                    or target.password
                                    or target.host is None
                                    or target.host.lower() != parsed.hostname.lower()
                                    or (parsed.scheme == "https" and target.scheme != "https")
                                    or not (
                                        target_port == original_port
                                        or (
                                            parsed.scheme == "http"
                                            and original_port == 80
                                            and target.scheme == "https"
                                            and target_port == 443
                                        )
                                    )
                                ):
                                    raise AcquisitionError("Unsafe redirect target")
                                current_url = str(target)
                                redirects += 1
                                continue
                            resumed = resume_offset > 0 and response.status_code == 206
                            content_range = response.headers.get("content-range", "")
                            range_match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", content_range)
                            validator_matches = (
                                not previous_checkpoint
                                or (
                                    bool(previous_checkpoint.get("etag"))
                                    and response.headers.get("etag")
                                    == previous_checkpoint.get("etag")
                                )
                                or (
                                    not previous_checkpoint.get("etag")
                                    and bool(previous_checkpoint.get("last_modified"))
                                    and response.headers.get("last-modified")
                                    == previous_checkpoint.get("last_modified")
                                )
                            )
                            encoding_ok = (
                                response.headers.get("content-encoding", "identity").lower()
                                == "identity"
                            )
                            if resumed and (
                                range_match is None or int(range_match.group(1)) != resume_offset
                            ):
                                raise AcquisitionError("Incorrect Content-Range rejected")
                            if resumed and range_match is not None:
                                range_end = int(range_match.group(2))
                                range_total = (
                                    int(range_match.group(3))
                                    if range_match.group(3) != "*"
                                    else None
                                )
                                range_bytes = range_end - resume_offset + 1
                                response_length = response.headers.get("content-length")
                                if (
                                    range_bytes < 1
                                    or (range_total is not None and range_end >= range_total)
                                    or (
                                        response_length is not None
                                        and int(response_length) != range_bytes
                                    )
                                ):
                                    raise AcquisitionError("Content-Range length is inconsistent")
                            if resumed and (not encoding_ok or not validator_matches):
                                resumed = False
                                previous_checkpoint = None
                            if response.status_code == 206 and resume_offset == 0:
                                raise AcquisitionError("Unrequested partial HTTP response rejected")
                            if resume_offset and not resumed:
                                previous_checkpoint = None
                                staging.path.write_bytes(b"")
                                size = 0
                                digest = hashlib.sha256()
                                response.close()
                                continue
                            size = resume_offset if resumed else 0
                            digest = hashlib.sha256()
                            if resumed:
                                with staging.path.open("rb") as partial:
                                    for old_block in iter(lambda: partial.read(1024 * 1024), b""):
                                        digest.update(old_block)
                            else:
                                staging.path.write_bytes(b"")
                            response_meta = {
                                "status": str(response.status_code),
                                "content_type": response.headers.get(
                                    "content-type", "application/octet-stream"
                                ),
                            }
                            for header, field in (
                                ("etag", "etag"),
                                ("last-modified", "last_modified"),
                            ):
                                if value := response.headers.get(header):
                                    response_meta[field] = value
                            if (
                                response.status_code in {408, 425, 429, 500, 502, 503, 504}
                                and attempt < retries
                            ):
                                retry_after = response.headers.get("retry-after")
                                try:
                                    delay = (
                                        min(float(retry_after), 2)
                                        if retry_after
                                        else min(0.25 * (2**attempt), 2)
                                    )
                                except ValueError:
                                    delay = min(0.25 * (2**attempt), 2)
                                time.sleep(max(delay, 0))
                                retry_attempt = True
                                break
                            response.raise_for_status()
                            final_url = urlsplit(str(response.url))
                            if (
                                final_url.scheme not in {"http", "https"}
                                or final_url.username
                                or final_url.password
                                or final_url.hostname is None
                                or final_url.hostname.lower() != parsed.hostname.lower()
                                or (parsed.scheme == "https" and final_url.scheme != "https")
                            ):
                                raise AcquisitionError("Unsafe redirect target")
                            length = response.headers.get("content-length")
                            total_length = (
                                int(range_match.group(3))
                                if resumed and range_match and range_match.group(3) != "*"
                                else (int(length) if length is not None else None)
                            )
                            if total_length is not None and total_length > max_bytes:
                                raise AcquisitionError("Response exceeds configured size limit")
                            with staging.path.open("ab" if resumed else "wb") as target:
                                for block in response.iter_bytes(1024 * 1024):
                                    if time.monotonic() >= deadline:
                                        raise AcquisitionError(
                                            "Acquisition execution time limit exceeded"
                                        )
                                    registry.check_acquisition_cancellation(
                                        connection_factory, acquisition_id
                                    )
                                    size += len(block)
                                    if size > max_bytes:
                                        raise AcquisitionError(
                                            "Response exceeds configured size limit"
                                        )
                                    target.write(block)
                                    digest.update(block)
                                    checkpoint_due = (
                                        current_checkpoint is None
                                        or size - int(current_checkpoint["offset"])
                                        >= checkpoint_interval_bytes
                                    )
                                    response_etag = response.headers.get("etag")
                                    strong_etag = (
                                        response_etag
                                        if response_etag
                                        and not response_etag.lstrip().startswith("W/")
                                        else None
                                    )
                                    checkpoint = {
                                        "eligible": bool(
                                            strong_etag or response.headers.get("last-modified")
                                        ),
                                        "acquisition_identity": acquisition_identity,
                                        "attempt_id": (
                                            previous_checkpoint.get("attempt_id")
                                            if previous_checkpoint is not None
                                            else str(acquisition_id)
                                        ),
                                        "fingerprint": request_fingerprint,
                                        "url": requested_url,
                                        "partial_id": str(staging.operation_id),
                                        "partial_location": (
                                            f".dataris-staging/{staging.operation_id}"
                                        ),
                                        "offset": size,
                                        "committed_offset": size,
                                        "partial_sha256": digest.copy().hexdigest(),
                                        "etag": strong_etag,
                                        "last_modified": response.headers.get("last-modified"),
                                        "expected_length": total_length,
                                        "checkpointed_at": datetime.now(UTC).isoformat(),
                                    }
                                    if checkpoint_due:
                                        target.flush()
                                        os.fsync(target.fileno())
                                        if ownership_check is not None:
                                            ownership_check()
                                        with connection_factory() as connection, connection.begin():
                                            registry.checkpoint_acquisition(
                                                connection,
                                                acquisition_id,
                                                checkpoint_key="http_checkpoint",
                                                checkpoint=checkpoint,
                                            )
                                        current_checkpoint = checkpoint
                                target.flush()
                            headers = {
                                "content_type": response.headers.get(
                                    "content-type", "application/octet-stream"
                                ),
                                "status": str(response.status_code),
                            }
                            if response.headers.get("etag"):
                                headers["etag"] = response.headers["etag"]
                            if response.headers.get("last-modified"):
                                headers["last_modified"] = response.headers["last-modified"]
                            if length and not resumed and size != int(length):
                                raise AcquisitionError(
                                    "Response length does not match its declaration"
                                )
                            if (
                                resumed
                                and range_match is not None
                                and (
                                    int(range_match.group(2)) != size - 1
                                    or (length is not None and size - resume_offset != int(length))
                                    or (
                                        range_match.group(3) != "*"
                                        and size != int(range_match.group(3))
                                    )
                                )
                            ):
                                with staging.path.open("r+b") as partial:
                                    partial.truncate(resume_offset)
                                    partial.flush()
                                    os.fsync(partial.fileno())
                                current_checkpoint = previous_checkpoint
                                raise AcquisitionError("Content-Range length is inconsistent")
                            if expected_size is not None and size != expected_size:
                                raise AcquisitionError(
                                    "Response does not match registered expected size"
                                )
                            if expected_sha and digest.hexdigest() != expected_sha:
                                raise AcquisitionError(
                                    "Response does not match registered expected checksum"
                                )
                            retry_attempt = False
                            break
                if retry_attempt:
                    continue
                break
            except (
                httpx.TimeoutException,
                httpx.NetworkError,
                httpx.RemoteProtocolError,
            ) as error:
                if attempt >= retries:
                    raise AcquisitionError(
                        "Transient HTTP failure after bounded retries"
                    ) from error
                if current_checkpoint is not None:
                    committed_offset = int(current_checkpoint["offset"])
                    with staging.path.open("r+b") as partial:
                        partial.truncate(committed_offset)
                        partial.flush()
                        os.fsync(partial.fileno())
                    previous_checkpoint = current_checkpoint
                time.sleep(min(0.25 * (2**attempt), 2))
            except httpx.HTTPStatusError as error:
                raise AcquisitionError(
                    f"HTTP response status {error.response.status_code}"
                ) from error
        if cancellation_check is not None:
            cancellation_check()
        if ownership_check is not None:
            ownership_check()
        reusable_location = None
        reusable_asset = None
        asset = None
        location = None
        with connection_factory() as connection, connection.begin():
            candidates = registry.find_reusable_assets(
                connection,
                dataset_id=distribution["dataset_id"],
                observed_sha256=digest.hexdigest(),
            )
            for candidate in candidates:
                if candidate.state != "finalized":
                    continue
                for existing_location in registry.list_locations(connection, candidate.id):
                    if (
                        existing_location.storage_id != storage_id
                        or existing_location.integrity_status != "verified"
                    ):
                        continue
                    try:
                        existing_file = inspect_file(
                            resolve_local_path(root, existing_location.relative_path)
                        )
                    except OSError:
                        continue
                    if (
                        existing_file.observed_sha256 != digest.hexdigest()
                        or existing_file.observed_byte_size != size
                    ):
                        continue
                    break
                else:
                    continue
                registry.link_distribution(connection, candidate.id, distribution_id)
                reusable_asset = candidate
                reusable_location = existing_location
                break
            if reusable_asset is None:
                asset = registry.register_asset(
                    connection,
                    {
                        "contract_version": "1.0",
                        "asset_id": str(asset_id),
                        "dataset_ref": str(distribution["dataset_id"]),
                        **(
                            {"release_ref": str(distribution["release_id"])}
                            if distribution["release_id"]
                            else {}
                        ),
                        "acquisition_ref": str(acquisition_id),
                        "role": "original",
                        "original_filename": filename,
                        "media_type": headers["content_type"].split(";", 1)[0],
                        "byte_size": size,
                        "integrity": {
                            "status": "unverified",
                            "verification_scope": "none",
                            **({"expected_sha256": expected_sha} if expected_sha else {}),
                            **(
                                {"expected_byte_size": expected_size}
                                if expected_size is not None
                                else {}
                            ),
                        },
                        "provenance_refs": [f"acquisition://{acquisition_id}"],
                        "relationships": [],
                        "state": "staging",
                    },
                )
                location = registry.register_location(
                    connection,
                    {
                        "contract_version": "1.0",
                        "location_id": str(location_id),
                        "asset_ref": str(asset_id),
                        "storage_ref": str(storage_id),
                        "relative_path": relative_path,
                        "availability": "available",
                        "integrity_status": "unverified",
                    },
                )
                registry.link_distribution(connection, asset_id, distribution_id)
        if reusable_asset is not None and reusable_location is not None:
            registry.check_acquisition_cancellation(connection_factory, acquisition_id)
            registry.finish_acquisition(
                connection_factory,
                acquisition_id,
                status="succeeded",
                completed_at=datetime.now(UTC),
                asset_id=reusable_asset.id,
                byte_size=size,
                sha256=digest.hexdigest(),
                response_metadata=headers,
            )
            discard_staged_file(root, staging)
            return {
                "acquisition_id": acquisition_id,
                "asset_id": reusable_asset.id,
                "location_id": reusable_location.id,
                "dataset_id": distribution["dataset_id"],
                "byte_size": size,
                "sha256": digest.hexdigest(),
                "source_id": source["id"],
                "distribution_id": distribution_id,
                "reused": True,
            }
        if asset is None or location is None:
            raise RegistryError("Acquisition asset reservation was not completed")
        registry.check_acquisition_cancellation(connection_factory, acquisition_id)
        result = finalize_staged_asset(
            registry,
            connection_factory,
            asset_id=asset.id,
            location_id=location.id,
            staged=staging,
            acquisition_id=acquisition_id,
            cancellation_check=lambda: registry.check_acquisition_cancellation(
                connection_factory, acquisition_id
            ),
        )
        registry.finish_acquisition(
            connection_factory,
            acquisition_id,
            status="succeeded",
            completed_at=datetime.now(UTC),
            asset_id=asset_id,
            byte_size=result.observed_byte_size,
            sha256=result.observed_sha256,
            response_metadata=headers,
        )
        return {
            "acquisition_id": acquisition_id,
            "asset_id": asset_id,
            "location_id": location_id,
            "dataset_id": distribution["dataset_id"],
            "byte_size": result.observed_byte_size,
            "sha256": result.observed_sha256,
            "source_id": source["id"],
            "distribution_id": distribution_id,
        }
    except Exception as error:
        retained_checkpoint = current_checkpoint or previous_checkpoint
        eligible_checkpoint = (
            retained_checkpoint is not None and retained_checkpoint.get("eligible") is True
        )
        if not eligible_checkpoint:
            with suppress(OSError):
                discard_staged_file(root, staging)
        with suppress(RegistryError):
            with connection_factory() as connection:
                partial_asset = registry.get_asset(connection, asset_id)
            if partial_asset is not None and partial_asset.state == "staging":
                registry.transition_asset(
                    connection_factory,
                    asset_id,
                    expected_state="staging",
                    state="incomplete",
                )
        cancelled = isinstance(error, AcquisitionCancelledError)
        category = (
            "cancellation"
            if cancelled
            else "http"
            if isinstance(error, (httpx.HTTPError, AcquisitionError))
            else "storage"
        )
        registry.finish_acquisition(
            connection_factory,
            acquisition_id,
            status="cancelled" if cancelled else "failed",
            completed_at=datetime.now(UTC),
            failure_category=category,
            response_metadata={
                **response_meta,
                **({"http_checkpoint": retained_checkpoint} if eligible_checkpoint else {}),
            },
        )
        if isinstance(error, (AcquisitionError, RegistryError)):
            raise
        # Preserve the traceback for internal diagnostics. The exception itself remains
        # sanitized at this boundary, so callers receive no transport or storage details.
        raise AcquisitionError(
            "Acquisition failed; inspect the sanitized attempt record"
        ) from error
