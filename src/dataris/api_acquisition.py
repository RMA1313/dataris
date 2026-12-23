"""Byte-preserving, bounded HTTP API response acquisition."""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from dataris.network_security import validate_public_url, verifier_http_transport

if TYPE_CHECKING:
    from dataris.asset_registry import AssetRegistry
from dataris.asset_registry import AcquisitionCancelledError
from dataris.local_storage import (
    create_staging_file,
    finalize_staged_asset,
    inspect_file,
    resolve_local_path,
)
from dataris.registry import RegistryError, acquisitions, sources


def _same_api_origin(candidate: str, endpoint: Any) -> bool:
    target = urlsplit(candidate)
    if (
        target.scheme not in {"http", "https"}
        or not target.hostname
        or target.username
        or target.password
        or endpoint.hostname is None
        or target.hostname.lower() != endpoint.hostname.lower()
        or (endpoint.scheme == "https" and target.scheme != "https")
    ):
        return False
    endpoint_port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
    target_port = target.port or (443 if target.scheme == "https" else 80)
    return target_port == endpoint_port or (
        endpoint.scheme == "http"
        and endpoint_port == 80
        and target.scheme == "https"
        and target_port == 443
    )


def _sanitized_params(params: dict[str, Any], secret_references: dict[str, str]) -> dict[str, Any]:
    secret_values = {
        reference[6:] for reference in secret_references.values() if reference.startswith("env://")
    }
    return {
        key: "[REDACTED]"
        if key.lower() in {name.lower() for name in secret_references}
        or any(secret in str(value) for secret in secret_values)
        else value
        for key, value in params.items()
    }


def acquire_api(
    registry: AssetRegistry,
    connection_factory: Any,
    *,
    source_id: UUID,
    dataset_id: UUID,
    storage_id: UUID,
    query: dict[str, Any],
    max_pages: int = 100,
    retries: int = 2,
    resume_cancelled: bool = False,
    max_bytes: int = 100_000_000,
    timeout_seconds: int = 60,
    client_factory: Any = httpx.Client,
    transport_factory: Any = verifier_http_transport,
    url_validator: Any = validate_public_url,
) -> dict[str, Any]:
    """Acquire paginated API pages; set ``resume_cancelled`` to continue a cancelled checkpoint."""
    if not 1 <= max_pages <= 1000 or not 0 <= retries <= 5:
        raise ValueError("Page or retry limit is outside supported bounds")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, int)
        or not 1 <= timeout_seconds <= 120
    ):
        raise ValueError("API timeout is outside supported bounds")
    if (
        isinstance(max_bytes, bool)
        or not isinstance(max_bytes, int)
        or not 1 <= max_bytes <= 100_000_000
    ):
        raise ValueError("Maximum API acquisition size must be between 1 and 100 MB")
    endpoint = query.get("endpoint")
    parsed = urlsplit(endpoint) if isinstance(endpoint, str) else None
    if (
        parsed is None
        or parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("API endpoint must be credential-free HTTP or HTTPS")
    if not isinstance(endpoint, str):
        raise ValueError("API endpoint must be credential-free HTTP or HTTPS")
    params = query.get("params", {})
    if not isinstance(params, dict) or any(not isinstance(k, str) for k in params):
        raise ValueError("API params must be a string-keyed object")
    pagination = query.get("pagination", {"type": "none"})
    if not isinstance(pagination, dict) or pagination.get("type") not in {
        "none",
        "offset",
        "next_link",
        "page",
        "cursor",
    }:
        raise ValueError("Pagination type is unsupported")
    page_size = pagination.get("page_size", 100)
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 10000:
        raise ValueError("Page size must be between 1 and 10000")
    start_offset = pagination.get("start_offset", 0)
    if (
        isinstance(start_offset, bool)
        or not isinstance(start_offset, int)
        or not 0 <= start_offset <= 1_000_000_000
    ):
        raise ValueError("Pagination start offset must be a bounded nonnegative integer")
    page_number = pagination.get("start_page", 1)
    if (
        isinstance(page_number, bool)
        or not isinstance(page_number, int)
        or not 1 <= page_number <= 1_000_000_000
    ):
        raise ValueError("Pagination start page must be a bounded positive integer")
    rate_limit_seconds = pagination.get("rate_limit_seconds", 0)
    if (
        isinstance(rate_limit_seconds, bool)
        or not isinstance(rate_limit_seconds, (int, float))
        or not 0 <= rate_limit_seconds <= 60
    ):
        raise ValueError("API request interval must be between 0 and 60 seconds")
    deadline_seconds = query.get("deadline_seconds", 1800)
    if (
        isinstance(deadline_seconds, bool)
        or not isinstance(deadline_seconds, int)
        or not 1 <= deadline_seconds <= 86400
    ):
        raise ValueError("API acquisition deadline must be between 1 second and 24 hours")
    cursor_value = pagination.get("start_cursor")
    cursor_rule = query.get("cursor")
    strategy = query.get("strategy", "snapshot")
    if strategy not in {"snapshot", "incremental"} or (
        strategy == "incremental" and not isinstance(cursor_rule, dict)
    ):
        raise ValueError("Incremental mode requires an explicit cursor rule")
    scope = json.dumps(
        {
            "endpoint": endpoint,
            "params": params,
            "pagination": pagination,
            "cursor": cursor_rule,
            "strategy": strategy,
            "secret_headers": query.get("secret_headers", {}),
            "max_bytes": max_bytes,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    scope_key = hashlib.sha256(scope.encode()).hexdigest()
    with connection_factory() as connection:
        source = (
            connection.execute(select(sources).where(sources.c.id == source_id))
            .mappings()
            .one_or_none()
        )
        root = registry.get_storage_root(connection, storage_id)
        registry.claim_interrupted_acquisition(
            connection,
            source_id=source_id,
            dataset_id=dataset_id,
            distribution_id=None,
            storage_id=storage_id,
            requested_url=f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
        )
        connection.commit()
        checkpoint = (
            registry.get_api_checkpoint(connection, source_id, dataset_id, scope_key)
            if strategy == "incremental"
            else None
        )
        prior = (
            connection.execute(
                select(acquisitions)
                .where(
                    acquisitions.c.source_id == source_id,
                    acquisitions.c.dataset_id == dataset_id,
                    acquisitions.c.storage_id == storage_id,
                    acquisitions.c.requested_url
                    == f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
                    acquisitions.c.distribution_id.is_(None),
                    acquisitions.c.status.in_({"failed", "cancelled"})
                    if resume_cancelled
                    else acquisitions.c.status == "failed",
                )
                .order_by(acquisitions.c.started_at.desc())
            )
            .mappings()
            .first()
        )
        prior_progress = (
            prior["response_metadata"].get("api_checkpoint") if prior is not None else None
        )
        if (
            isinstance(prior_progress, dict)
            and prior_progress.get("scope_key") == scope_key
            and prior_progress.get("invalid_continuation") is True
        ):
            raise RegistryError(
                "Saved API continuation expired; change request configuration to start a fresh run"
            )
        if (
            not isinstance(prior_progress, dict)
            or prior_progress.get("scope_key") != scope_key
            or prior_progress.get("eligible") is not True
        ):
            prior_progress = None
    if source is None or root is None:
        raise RegistryError("Source or storage root is not registered")
    if prior_progress is not None:
        _verify_checkpoint_pages(registry, connection_factory, root, prior_progress)
    secret_headers: dict[str, str] = {}
    secret_references = query.get("secret_headers", {})
    if not isinstance(secret_references, dict):
        raise ValueError("Secret headers must be an object of environment references")
    for header, reference in secret_references.items():
        if (
            not isinstance(header, str)
            or not header
            or header.lower() in {"host", "content-length", "transfer-encoding", "connection"}
        ):
            raise ValueError("Secret header name is invalid")
        if not isinstance(reference, str) or not reference.startswith("env://"):
            raise ValueError("Secret header values must reference env:// variables")
        value = os.environ.get(reference[6:])
        if not value:
            raise ValueError("A referenced API credential is unavailable")
        secret_headers[header] = value
    cursor_param = cursor_rule.get("parameter") if cursor_rule else None
    if checkpoint is not None and cursor_param:
        params = {**params, cursor_param: checkpoint}
    acquisition_id = uuid4()
    started = datetime.now(UTC)
    distribution_id = None
    with connection_factory() as connection, connection.begin():
        registry.start_acquisition(
            connection,
            identity=acquisition_id,
            source_id=source_id,
            dataset_id=dataset_id,
            distribution_id=distribution_id,
            storage_id=storage_id,
            requested_url=f"{parsed.scheme}://{parsed.netloc}{parsed.path}",
            started_at=started,
        )
    pages: list[dict[str, Any]] = []
    if prior_progress is not None:
        pages = [
            {
                **entry,
                "asset_id": UUID(entry["asset_id"]),
                "location_id": UUID(entry["location_id"]),
            }
            for entry in prior_progress.get("pages", [])
        ]
    next_cursor = checkpoint
    cursor_before = checkpoint
    page_offset = (
        int(prior_progress.get("next_offset", start_offset)) if prior_progress else start_offset
    )
    current_url: str | httpx.URL = (
        prior_progress.get("next_url") or endpoint if prior_progress else endpoint
    )
    current_params = (
        dict(params) if not prior_progress or not prior_progress.get("next_url") else {}
    )
    has_next_link = bool(prior_progress and prior_progress.get("has_next_link"))
    seen_requests: set[str] = set(
        prior_progress.get("requested_request_hashes", []) if prior_progress else []
    )
    acquired_bytes = sum(int(page.get("byte_size", 0)) for page in pages)
    request_attempts = 0
    deadline = time.monotonic() + deadline_seconds
    last_request_at: float | None = None
    continuation_complete = bool(
        prior_progress
        and (
            prior_progress.get("complete") is True
            or (
                pagination["type"] == "next_link"
                and prior_progress.get("has_next_link") is False
                and not prior_progress.get("next_url")
            )
        )
    )
    try:
        with client_factory(
            timeout=httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 10)),
            follow_redirects=False,
            trust_env=False,
            headers=secret_headers,
            transport=transport_factory(),
        ) as client:
            page_limit = (
                len(pages)
                if pages and (pagination["type"] == "none" or continuation_complete)
                else max_pages
            )
            for page_number in range(len(pages), page_limit):
                registry.check_acquisition_cancellation(connection_factory, acquisition_id)
                request_params = dict(current_params)
                if pagination["type"] == "offset":
                    request_params[pagination.get("offset_parameter", "offset")] = page_offset
                    request_params[pagination.get("limit_parameter", "limit")] = page_size
                elif pagination["type"] == "page":
                    request_params[pagination.get("page_parameter", "page")] = (
                        int(pagination.get("start_page", 1)) + page_number
                    )
                    request_params[pagination.get("limit_parameter", "limit")] = page_size
                elif pagination["type"] == "cursor" and cursor_value is not None:
                    request_params[pagination.get("cursor_parameter", "cursor")] = cursor_value
                request_key = str(
                    httpx.Request("GET", current_url, params=request_params or None).url
                )
                request_identity = hashlib.sha256(request_key.encode()).hexdigest()
                if request_identity in seen_requests:
                    raise ValueError("API pagination cycle detected")
                seen_requests.add(request_identity)
                if pagination["type"] == "offset":
                    current_params[pagination.get("offset_parameter", "offset")] = page_offset
                    current_params[pagination.get("limit_parameter", "limit")] = page_size
                response_metadata: dict[str, Any] | None = None
                body = b""
                for attempt in range(retries + 1):
                    request_url = str(current_url)
                    redirect_hops = 0
                    retry_attempt = False
                    try:
                        while True:
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                raise TimeoutError("API acquisition deadline exceeded")
                            if last_request_at is not None and rate_limit_seconds:
                                wait = rate_limit_seconds - (time.monotonic() - last_request_at)
                                if wait > 0:
                                    if wait >= remaining:
                                        raise TimeoutError("API acquisition deadline exceeded")
                                    time.sleep(wait)
                            last_request_at = time.monotonic()
                            request_attempts += 1
                            if request_attempts > max_pages * (retries + 1) * 6:
                                raise ValueError("API HTTP request attempt limit exceeded")
                            with client.stream(
                                "GET", request_url, params=current_params or None
                            ) as response:
                                if time.monotonic() >= deadline:
                                    raise TimeoutError("API acquisition deadline exceeded")
                                if response.is_redirect:
                                    if redirect_hops >= 5:
                                        raise ValueError("API redirect limit exceeded")
                                    location = response.headers.get("location")
                                    if not location:
                                        raise ValueError("API redirect has no target")
                                    target = response.url.join(location)
                                    url_validator(str(target))
                                    if not _same_api_origin(str(target), parsed):
                                        raise ValueError(
                                            "API redirect leaves its configured origin"
                                        )
                                    request_url = str(target)
                                    redirect_hops += 1
                                    continue
                                if attempt < retries and response.status_code in {
                                    408,
                                    425,
                                    429,
                                    500,
                                    502,
                                    503,
                                    504,
                                }:
                                    retry = response.headers.get("retry-after", "")
                                    try:
                                        delay = min(float(retry), 2.0)
                                    except ValueError:
                                        try:
                                            retry_at = datetime.strptime(
                                                retry, "%a, %d %b %Y %H:%M:%S GMT"
                                            ).replace(tzinfo=UTC)
                                            delay = min(
                                                max(
                                                    (retry_at - datetime.now(UTC)).total_seconds(),
                                                    0,
                                                ),
                                                2.0,
                                            )
                                        except ValueError:
                                            delay = min(0.25 * (2**attempt), 2.0)
                                    time.sleep(max(delay, 0))
                                    retry_attempt = True
                                    break
                                response.raise_for_status()
                                content_type = response.headers.get("content-type", "").lower()
                                content_length = response.headers.get("content-length")
                                if content_length is not None and int(content_length) > (
                                    max_bytes - acquired_bytes
                                ):
                                    raise ValueError(
                                        "API acquisition exceeds configured byte limit"
                                    )
                                page_body = bytearray()
                                for block in response.iter_bytes():
                                    if time.monotonic() >= deadline:
                                        raise TimeoutError("API acquisition deadline exceeded")
                                    registry.check_acquisition_cancellation(
                                        connection_factory, acquisition_id
                                    )
                                    if acquired_bytes + len(page_body) + len(block) > max_bytes:
                                        raise ValueError(
                                            "API acquisition exceeds configured byte limit"
                                        )
                                    page_body.extend(block)
                                body = bytes(page_body)
                                if (
                                    query.get("require_json")
                                    and content_type
                                    and "json" not in content_type
                                ):
                                    raise ValueError("API response must use a JSON content type")
                                response_metadata = {
                                    "status": response.status_code,
                                    "headers": dict(response.headers),
                                    "links": response.links,
                                }
                                break
                        if retry_attempt:
                            continue
                        break
                    except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                        if attempt >= retries:
                            raise
                        time.sleep(min(0.25 * 2**attempt, 2))
                if response_metadata is None:
                    raise RuntimeError("HTTP client returned no response")
                acquired_bytes += len(body)
                decoded: Any = None
                if (
                    query.get("require_json")
                    or query.get("record_path")
                    or pagination["type"] in {"page", "cursor"}
                ):
                    try:
                        decoded = json.loads(body)
                    except (UnicodeDecodeError, json.JSONDecodeError) as error:
                        raise ValueError("API response is not valid JSON") from error
                record_path = query.get("record_path")
                if record_path:
                    extracted: Any = decoded
                    for part in str(record_path).split("."):
                        if not isinstance(extracted, dict) or part not in extracted:
                            raise ValueError("JSON record path was not found")
                        extracted = extracted[part]
                    if not isinstance(extracted, list):
                        raise ValueError("JSON record path must select an array")
                page_id = uuid4()
                staging = create_staging_file(root, operation_id=page_id)
                staging.path.write_bytes(body)
                response_headers = response_metadata["headers"]
                media = response_headers.get("content-type", "application/octet-stream").split(
                    ";", 1
                )[0]
                extension = {
                    "text/csv": ".csv",
                    "application/json": ".json",
                    "application/x-ndjson": ".jsonl",
                }.get(media.lower(), ".bin")
                filename = f"api-{source_id}-{scope_key[:12]}-page-{page_number + 1}{extension}"
                rel = (
                    f"api/{source_id}/{scope_key[:12]}/{acquisition_id}/"
                    f"{page_number + 1:06d}{extension}"
                )
                location_id = uuid4()
                registry.check_acquisition_cancellation(connection_factory, acquisition_id)
                with connection_factory() as connection, connection.begin():
                    registry.assert_acquisition_running(connection, acquisition_id)
                    registry.register_asset(
                        connection,
                        {
                            "contract_version": "1.0",
                            "asset_id": str(page_id),
                            "dataset_ref": str(dataset_id),
                            "acquisition_ref": str(acquisition_id),
                            "role": "original",
                            "original_filename": filename,
                            "media_type": media,
                            "byte_size": len(body),
                            "integrity": {"status": "unverified", "verification_scope": "none"},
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
                            "asset_ref": str(page_id),
                            "storage_ref": str(storage_id),
                            "relative_path": rel,
                            "availability": "available",
                            "integrity_status": "unverified",
                        },
                    )
                finalized = finalize_staged_asset(
                    registry,
                    connection_factory,
                    asset_id=page_id,
                    location_id=location.id,
                    staged=staging,
                    acquisition_id=acquisition_id,
                    cancellation_check=lambda: registry.check_acquisition_cancellation(
                        connection_factory, acquisition_id
                    ),
                )
                pages.append(
                    {
                        "page": page_number + 1,
                        "asset_id": page_id,
                        "location_id": location_id,
                        "byte_size": finalized.observed_byte_size,
                        "record_count": _record_count(body),
                        "sha256": finalized.observed_sha256,
                        "status": response_metadata["status"],
                        "media_type": media,
                        "etag": response_headers.get("etag"),
                    }
                )
                if cursor_rule:
                    try:
                        document = json.loads(body)
                        observed = document
                        for key in cursor_rule.get("path", []):
                            observed = observed[key]
                        if observed is not None and str(observed) != str(next_cursor):
                            next_cursor = str(observed)
                    except (ValueError, KeyError, TypeError):
                        raise ValueError(
                            "Response did not contain the configured cursor field"
                        ) from None
                if strategy == "incremental" and next_cursor != checkpoint:
                    with connection_factory() as connection, connection.begin():
                        registry.set_api_checkpoint(
                            connection,
                            source_id=source_id,
                            dataset_id=dataset_id,
                            scope_key=scope_key,
                            cursor=next_cursor,
                            expected_cursor=checkpoint,
                            acquisition_id=acquisition_id,
                        )
                    checkpoint = next_cursor
                next_url_checkpoint = None
                should_stop = False
                if pagination["type"] == "offset":
                    page_offset += page_size
                    if _page_is_empty(body):
                        should_stop = True
                elif pagination["type"] == "page":
                    page_number += 1
                    if _page_is_empty(body):
                        should_stop = True
                elif pagination["type"] == "cursor":
                    cursor_path = pagination.get("response_path")
                    if not isinstance(cursor_path, str) or not cursor_path:
                        raise ValueError("Cursor pagination requires a response path")
                    cursor_response: Any = decoded
                    for part in cursor_path.split("."):
                        if not isinstance(cursor_response, dict) or part not in cursor_response:
                            cursor_response = None
                            break
                        cursor_response = cursor_response[part]
                    if cursor_response in (None, ""):
                        should_stop = True
                    else:
                        cursor_value = cursor_response
                elif pagination["type"] == "next_link":
                    link = response_metadata["links"].get("next", {}).get("url")
                    has_next_link = bool(link)
                    if not link:
                        should_stop = True
                    else:
                        next_url = str(httpx.URL(current_url).join(link))
                        if not _same_api_origin(next_url, parsed):
                            raise ValueError("API pagination link leaves its configured origin")
                        current_url, current_params = next_url, {}
                        next_url_checkpoint = next_url
                else:
                    should_stop = True
                progress = {
                    "eligible": True,
                    "acquisition_identity": scope_key,
                    "attempt_id": str(acquisition_id),
                    "scope_key": scope_key,
                    "pagination_mode": pagination["type"],
                    "pages": _json_safe(pages),
                    "last_committed_page": page_number + 1,
                    "next_offset": page_offset,
                    "next_url": next_url_checkpoint,
                    "has_next_link": bool(next_url_checkpoint),
                    "complete": should_stop,
                    "next_cursor": next_cursor,
                    "committed_records": sum(int(page.get("record_count", 0)) for page in pages),
                    "requested_request_hashes": sorted(seen_requests),
                    "source_consistency": "provider_not_established",
                    "checkpointed_at": datetime.now(UTC).isoformat(),
                }
                registry.check_acquisition_cancellation(connection_factory, acquisition_id)
                with connection_factory() as connection, connection.begin():
                    registry.checkpoint_acquisition(
                        connection,
                        acquisition_id,
                        checkpoint_key="api_checkpoint",
                        checkpoint=progress,
                    )
                prior_progress = progress
                if should_stop:
                    break
            else:
                if pagination["type"] != "none" and not (continuation_complete):
                    raise ValueError("API pagination exceeded configured maximum pages")
        if not pages:
            raise ValueError("API returned no response pages")
        if pagination["type"] == "next_link" and has_next_link:
            raise ValueError("API pagination exceeded configured maximum pages")
        with connection_factory() as connection, connection.begin():
            summary = {
                "strategy": strategy,
                "scope_key": scope_key,
                "pages": _json_safe(pages),
                "cursor_before": cursor_before,
                "cursor_after": next_cursor if strategy == "incremental" else None,
            }
            registry.finish_acquisition_in_transaction(
                connection,
                acquisition_id,
                status="succeeded",
                completed_at=datetime.now(UTC),
                asset_id=pages[0]["asset_id"],
                byte_size=sum(p["byte_size"] for p in pages),
                sha256=hashlib.sha256("".join(p["sha256"] for p in pages).encode()).hexdigest(),
                response_metadata=summary,
            )
        return {
            "acquisition_id": acquisition_id,
            "source_id": source_id,
            "dataset_id": dataset_id,
            "strategy": strategy,
            "pages": pages,
            "cursor_before": cursor_before,
            "cursor_after": next_cursor if strategy == "incremental" else None,
        }
    except Exception as error:
        cancelled = isinstance(error, AcquisitionCancelledError)
        invalid_continuation = isinstance(
            error, httpx.HTTPStatusError
        ) and error.response.status_code in {400, 404, 410, 422}
        failed_progress = {
            **(prior_progress or {}),
            "eligible": bool(
                prior_progress is not None and not invalid_continuation and not cancelled
            ),
            "pages": _json_safe(pages),
            "invalid_continuation": invalid_continuation,
            "checkpointed_at": datetime.now(UTC).isoformat(),
        }
        registry.finish_acquisition(
            connection_factory,
            acquisition_id,
            status="cancelled" if cancelled else "failed",
            completed_at=datetime.now(UTC),
            failure_category="cancellation" if cancelled else "api",
            response_metadata={
                "api_checkpoint": prior_progress
                if cancelled and prior_progress
                else failed_progress
            },
        )
        raise


def _json_safe(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_json_safe(child) for child in value]
    return value


def _page_is_empty(body: bytes) -> bool:
    try:
        document = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return not body
    if isinstance(document, list):
        return not document
    if isinstance(document, dict):
        for key in ("data", "results", "items"):
            value = document.get(key)
            if isinstance(value, list):
                return not value
    return not body


def _record_count(body: bytes) -> int:
    try:
        document = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return 0
    if isinstance(document, list):
        return len(document)
    if isinstance(document, dict):
        for key in ("data", "results", "items", "rows"):
            value = document.get(key)
            if isinstance(value, list):
                return len(value)
        return 1
    return 0


def _verify_checkpoint_pages(
    registry: AssetRegistry,
    connection_factory: Any,
    root: Any,
    checkpoint: dict[str, Any],
) -> None:
    """Require every persisted page reference to retain its verified raw bytes."""
    from dataris.asset_registry import StorageRootRecord

    if not isinstance(root, StorageRootRecord):
        raise RegistryError("API page checkpoint storage identity is invalid")
    for page in checkpoint.get("pages", []):
        try:
            asset_id = UUID(page["asset_id"])
            location_id = UUID(page["location_id"])
            expected_sha256 = page["sha256"]
            expected_size = int(page["byte_size"])
        except (KeyError, TypeError, ValueError):
            raise RegistryError("API page checkpoint identity is invalid") from None
        with connection_factory() as connection:
            asset = registry.get_asset(connection, asset_id)
            locations = registry.list_locations(connection, asset_id)
        location = next((item for item in locations if item.id == location_id), None)
        if (
            asset is None
            or asset.state != "finalized"
            or location is None
            or location.storage_id != root.id
            or location.integrity_status != "verified"
        ):
            raise RegistryError("Saved API page output is no longer verified")
        try:
            if root.storage_type == "object_storage":
                from dataris.storage_backends import S3StorageBackend

                inspection = S3StorageBackend(root).inspect(location.relative_path)
            else:
                inspection = inspect_file(resolve_local_path(root, location.relative_path))
        except OSError:
            raise RegistryError("Saved API page output is unavailable") from None
        if (
            inspection.observed_sha256 != expected_sha256
            or inspection.observed_byte_size != expected_size
        ):
            raise RegistryError("Saved API page output integrity changed")
