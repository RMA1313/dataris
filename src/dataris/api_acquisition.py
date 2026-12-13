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

if TYPE_CHECKING:
    from dataris.asset_registry import AssetRegistry
from dataris.local_storage import (
    create_staging_file,
    finalize_staged_asset,
)
from dataris.registry import RegistryError, sources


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
    max_bytes: int = 100_000_000,
    client_factory: Any = httpx.Client,
) -> dict[str, Any]:
    if not 1 <= max_pages <= 1000 or not 0 <= retries <= 5:
        raise ValueError("Page or retry limit is outside supported bounds")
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
    }:
        raise ValueError("Pagination must use none, offset, or next_link")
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
    cursor_rule = query.get("cursor")
    strategy = query.get("strategy", "snapshot")
    if strategy not in {"snapshot", "incremental"} or (
        strategy == "incremental" and not isinstance(cursor_rule, dict)
    ):
        raise ValueError("Incremental mode requires an explicit cursor rule")
    scope = json.dumps(
        {"endpoint": endpoint, "params": params, "pagination": pagination, "cursor": cursor_rule},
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
        checkpoint = (
            registry.get_api_checkpoint(connection, source_id, dataset_id, scope_key)
            if strategy == "incremental"
            else None
        )
    if source is None or root is None:
        raise RegistryError("Source or storage root is not registered")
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
    next_cursor = checkpoint
    page_offset = start_offset
    current_url: str | httpx.URL = endpoint
    current_params = dict(params)
    has_next_link = False
    seen_requests: set[str] = set()
    acquired_bytes = 0
    request_attempts = 0
    try:
        with client_factory(
            timeout=httpx.Timeout(60, connect=10),
            follow_redirects=False,
            trust_env=False,
            headers=secret_headers,
        ) as client:
            for page_number in range(max_pages):
                request_params = dict(current_params)
                if pagination["type"] == "offset":
                    request_params[pagination.get("offset_parameter", "offset")] = page_offset
                    request_params[pagination.get("limit_parameter", "limit")] = page_size
                request_key = str(httpx.Request("GET", current_url, params=request_params).url)
                if request_key in seen_requests:
                    raise ValueError("API pagination cycle detected")
                seen_requests.add(request_key)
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
                            request_attempts += 1
                            if request_attempts > max_pages * (retries + 1) * 6:
                                raise ValueError("API HTTP request attempt limit exceeded")
                            with client.stream(
                                "GET", request_url, params=current_params
                            ) as response:
                                if response.is_redirect:
                                    if redirect_hops >= 5:
                                        raise ValueError("API redirect limit exceeded")
                                    location = response.headers.get("location")
                                    if not location:
                                        raise ValueError("API redirect has no target")
                                    target = response.url.join(location)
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
                                content_length = response.headers.get("content-length")
                                if content_length is not None and int(content_length) > (
                                    max_bytes - acquired_bytes
                                ):
                                    raise ValueError(
                                        "API acquisition exceeds configured byte limit"
                                    )
                                page_body = bytearray()
                                for block in response.iter_bytes():
                                    if acquired_bytes + len(page_body) + len(block) > max_bytes:
                                        raise ValueError(
                                            "API acquisition exceeds configured byte limit"
                                        )
                                    page_body.extend(block)
                                body = bytes(page_body)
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
                with connection_factory() as connection, connection.begin():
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
                )
                pages.append(
                    {
                        "page": page_number + 1,
                        "asset_id": page_id,
                        "location_id": location_id,
                        "byte_size": finalized.observed_byte_size,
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
                if pagination["type"] == "offset":
                    page_offset += page_size
                    if _page_is_empty(body):
                        break
                elif pagination["type"] == "next_link":
                    link = response_metadata["links"].get("next", {}).get("url")
                    has_next_link = bool(link)
                    if not link:
                        break
                    next_url = str(httpx.URL(current_url).join(link))
                    if not _same_api_origin(next_url, parsed):
                        raise ValueError("API pagination link leaves its configured origin")
                    current_url, current_params = next_url, {}
                else:
                    break
            else:
                if pagination["type"] != "none":
                    raise ValueError("API pagination exceeded configured maximum pages")
        if not pages:
            raise ValueError("API returned no response pages")
        if pagination["type"] == "next_link" and has_next_link:
            raise ValueError("API pagination exceeded configured maximum pages")
        with connection_factory() as connection, connection.begin():
            if strategy == "incremental" and next_cursor != checkpoint:
                registry.set_api_checkpoint(
                    connection,
                    source_id=source_id,
                    dataset_id=dataset_id,
                    scope_key=scope_key,
                    cursor=next_cursor,
                    expected_cursor=checkpoint,
                )
            summary = {
                "strategy": strategy,
                "scope_key": scope_key,
                "pages": _json_safe(pages),
                "cursor_before": checkpoint,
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
            "cursor_before": checkpoint,
            "cursor_after": next_cursor if strategy == "incremental" else None,
        }
    except Exception:
        registry.finish_acquisition(
            connection_factory,
            acquisition_id,
            status="failed",
            completed_at=datetime.now(UTC),
            failure_category="api",
            response_metadata={
                "strategy": strategy,
                "scope_key": scope_key,
                "completed_pages": _json_safe(pages),
                "checkpoint_unchanged": True,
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
