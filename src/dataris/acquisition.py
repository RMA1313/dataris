"""Direct HTTP file acquisition into registered local storage."""

from __future__ import annotations

import hashlib
import re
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
    create_staging_file,
    discard_staged_file,
    finalize_staged_asset,
    inspect_file,
    resolve_local_path,
)
from dataris.registry import RegistryError, distributions, sources

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.engine import Connection

    from dataris.asset_registry import AssetRegistry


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
    max_bytes: int = 100_000_000,
    client_factory: Any = httpx.Client,
) -> dict[str, Any]:
    if not 0 <= retries <= 5 or connect_timeout <= 0 or read_timeout <= 0:
        raise ValueError("Timeouts and retry limit are outside supported bounds")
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
        staging = create_staging_file(root)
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
                ) as client:
                    while True:
                        request_attempts += 1
                        if request_attempts > (retries + 1) * 6:
                            raise AcquisitionError("HTTP request attempt limit exceeded")
                        with client.stream("GET", current_url) as response:
                            if response.is_redirect:
                                if redirects >= 5:
                                    raise AcquisitionError("Redirect limit exceeded")
                                location = response.headers.get("location")
                                if not location:
                                    raise AcquisitionError("Redirect has no target")
                                target = response.url.join(location)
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
                            size = 0
                            digest = hashlib.sha256()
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
                            if length is not None and int(length) > max_bytes:
                                raise AcquisitionError("Response exceeds configured size limit")
                            with staging.path.open("wb") as target:
                                for block in response.iter_bytes(1024 * 1024):
                                    size += len(block)
                                    if size > max_bytes:
                                        raise AcquisitionError(
                                            "Response exceeds configured size limit"
                                        )
                                    target.write(block)
                                    digest.update(block)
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
                            if length and size != int(length):
                                raise AcquisitionError(
                                    "Response length does not match its declaration"
                                )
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
                time.sleep(min(0.25 * (2**attempt), 2))
            except httpx.HTTPStatusError as error:
                raise AcquisitionError(
                    f"HTTP response status {error.response.status_code}"
                ) from error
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
        result = finalize_staged_asset(
            registry, connection_factory, asset_id=asset.id, location_id=location.id, staged=staging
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
        category = "http" if isinstance(error, (httpx.HTTPError, AcquisitionError)) else "storage"
        registry.finish_acquisition(
            connection_factory,
            acquisition_id,
            status="failed",
            completed_at=datetime.now(UTC),
            failure_category=category,
            response_metadata=response_meta,
        )
        if isinstance(error, (AcquisitionError, RegistryError)):
            raise
        raise AcquisitionError("Acquisition failed; inspect the sanitized attempt record") from None
