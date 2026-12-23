"""Bounded discovery of public web resources with Scrapy."""

from __future__ import annotations

import hashlib
import multiprocessing
import os
import tempfile
import time
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urldefrag, urlsplit
from uuid import UUID, uuid4

from scrapy import Request, Spider
from scrapy.crawler import CrawlerRunner
from scrapy.http import HtmlResponse, Response
from scrapy.linkextractors import LinkExtractor
from scrapy.settings import Settings
from sqlalchemy import select
from twisted.internet.threads import deferToThread

from dataris.asset_registry import AcquisitionCancelledError
from dataris.local_storage import (
    create_staging_file,
    discard_staged_file,
    finalize_staged_asset,
    stage_stream,
)
from dataris.network_security import (
    PublicHTTPTransport,
    validate_public_url,
    verifier_fixture_http_enabled,
    verifier_http_transport,
)
from dataris.registry import RegistryError, distributions, sources
from dataris.web_acquisition_worker import crawl_worker_entrypoint


class _RequestBudgetMiddleware:
    """Count actual downloader attempts, including retries and robots requests."""

    def __init__(self, max_attempts: int, crawler: Any) -> None:
        self.max_attempts = max_attempts
        self.attempts = 0
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler):  # type: ignore[no-untyped-def]
        return cls(crawler.settings.getint("DATARIS_MAX_HTTP_ATTEMPTS"), crawler)

    def process_request(self, request):  # type: ignore[no-untyped-def]
        spider = self.crawler.spider
        if spider is None:
            return None
        if self.attempts >= self.max_attempts:
            from scrapy.exceptions import IgnoreRequest

            raise IgnoreRequest("Configured actual HTTP request budget exhausted")
        self.attempts += 1
        spider.actual_request_count = self.attempts
        return None


class SecureHTTPDownloadHandler:
    """Scrapy handler backed exclusively by the DNS-pinned HTTP transport."""

    lazy = True

    def __init__(self, settings: Settings, crawler: Any = None) -> None:
        import httpx

        self._httpx = httpx
        self.timeout = settings.getfloat("DOWNLOAD_TIMEOUT")
        self.max_bytes = settings.getint("DOWNLOAD_MAXSIZE")
        factory = (
            settings.get("DATARIS_TEST_TRANSPORT_FACTORY")
            or (
                verifier_http_transport
                if os.environ.get("DATARIS_VERIFY_HTTP_FIXTURE") == "enabled"
                else PublicHTTPTransport
            )
            if settings.getbool("DATARIS_TEST_LOOPBACK_TRANSPORT", False)
            else PublicHTTPTransport
        )
        self._client = httpx.Client(
            transport=factory(),
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(self.timeout),
        )

    @classmethod
    def from_crawler(cls, crawler):  # type: ignore[no-untyped-def]
        return cls(crawler.settings, crawler)

    async def download_request(self, request, spider=None):  # type: ignore[no-untyped-def]

        return await deferToThread(self._download, request)

    def _download(self, request) -> Response:  # type: ignore[no-untyped-def]
        headers = [
            (key.decode("latin-1"), value.decode("latin-1"))
            for key, values in request.headers.items()
            for value in values
        ]
        with self._client.stream(
            request.method, request.url, headers=headers, content=request.body or None
        ) as response:
            body = bytearray()
            for block in response.iter_bytes():
                body.extend(block)
                if len(body) > self.max_bytes:
                    raise self._httpx.HTTPError("Crawl response exceeds configured byte limit")
            raw_headers = {
                k.encode("latin-1"): v.encode("latin-1") for k, v in response.headers.items()
            }
            kwargs = {
                "url": str(response.url),
                "status": response.status_code,
                "headers": raw_headers,
                "body": bytes(body),
                "request": request,
            }
            if "html" in response.headers.get("content-type", "").lower():
                return HtmlResponse(**kwargs, encoding=response.encoding or "utf-8")
            return Response(**kwargs)

    async def close(self) -> None:
        self._client.close()


@dataclass(frozen=True)
class WebCrawlLimits:
    """Operational bounds and access policy for one crawl."""

    allowed_domains: tuple[str, ...]
    max_depth: int = 2
    max_requests: int = 20
    max_attempts: int = 100
    concurrency: int = 2
    download_delay: float = 1.0
    timeout_seconds: float = 20.0
    retries: int = 2
    obey_robots_txt: bool = True
    max_response_bytes: int = 20_000_000
    allow_private_destinations: bool = False

    def validate(self) -> None:
        if not self.allowed_domains or any(not domain.strip() for domain in self.allowed_domains):
            raise ValueError("Explicit allowed domains are required")
        if not 0 <= self.max_depth <= 10 or not 1 <= self.max_requests <= 1000:
            raise ValueError("Crawl depth or request limit is outside supported bounds")
        if not self.max_requests <= self.max_attempts <= 5000:
            raise ValueError("Actual HTTP request budget must cover scheduled requests")
        if not 1 <= self.concurrency <= 16 or not 0 <= self.download_delay <= 60:
            raise ValueError("Concurrency and request delay are outside supported bounds")
        if self.timeout_seconds <= 0 or not 0 <= self.retries <= 5:
            raise ValueError("Timeout and retry limit are outside supported bounds")
        if not 1 <= self.max_response_bytes <= 100_000_000:
            raise ValueError("Maximum response size is outside supported bounds")


class _ResourceSpider(Spider):
    name = "dataris_resource_discovery"
    handle_httpstatus_all = True

    def __init__(
        self, seeds: tuple[str, ...], limits: WebCrawlLimits, output_directory: str
    ) -> None:
        super().__init__()
        self.seeds = seeds
        self.limits = limits
        self.output_directory = Path(output_directory)
        self.resources: dict[str, dict[str, Any]] = {}
        self.visited: set[str] = set()
        self.pages = 0
        self.request_count = 0
        self.requested: set[str] = set()
        self.actual_request_count = 0
        self.link_extractor = LinkExtractor(unique=True)

    async def start(self):  # type: ignore[no-untyped-def]
        for seed in self.seeds:
            request = self._request(seed, depth=0)
            if request is not None:
                yield request

    def _request(self, url: str, *, depth: int):  # type: ignore[no-untyped-def]
        canonical = urldefrag(url)[0]
        try:
            validate_public_url(canonical, allow_private=self.limits.allow_private_destinations)
        except ValueError:
            return None
        if canonical in self.requested or len(self.requested) >= self.limits.max_requests:
            return None
        self.requested.add(canonical)
        return Request(
            canonical,
            callback=self.parse,
            errback=self.failed,
            meta={"depth": depth, "dont_redirect": True},
        )

    def parse(self, response):  # type: ignore[no-untyped-def]
        canonical = urldefrag(response.url)[0]
        hostname = urlsplit(canonical).hostname
        if hostname is None or not any(
            hostname.lower() == domain.lower() or hostname.lower().endswith("." + domain.lower())
            for domain in self.limits.allowed_domains
        ):
            self.resources[canonical] = {
                "url": canonical,
                "status": response.status,
                "content_type": response.headers.get(b"Content-Type", b"").decode(
                    "latin-1", errors="replace"
                ),
                "resource_type": "blocked",
                "depth": response.meta.get("depth", 0),
                "failure": "redirect_outside_allowed_domains",
            }
            return
        if canonical in self.visited:
            return
        self.visited.add(canonical)
        self.pages += 1
        content_type = response.headers.get(b"Content-Type", b"").decode(
            "latin-1", errors="replace"
        )
        disposition = response.headers.get(b"Content-Disposition", b"").decode(
            "latin-1", errors="replace"
        )
        resource_type = (
            "download" if _is_download(response.url, content_type, disposition) else "page"
        )
        if len(response.body) > self.limits.max_response_bytes:
            self.resources[canonical] = {
                "url": canonical,
                "status": response.status,
                "content_type": content_type,
                "resource_type": resource_type,
                "depth": response.meta.get("depth", 0),
                "response_bytes": len(response.body),
                "limited": "max_response_bytes",
            }
            return
        entry = {
            "url": canonical,
            "status": response.status,
            "content_type": content_type,
            "content_length": response.headers.get(b"Content-Length", b"").decode(
                "ascii", errors="replace"
            ),
            "content_disposition": disposition,
            "resource_type": resource_type,
            "depth": response.meta.get("depth", 0),
            "response_bytes": len(response.body),
        }
        if resource_type == "download":
            response_file = self.output_directory / f"{self.pages:06d}.response"
            response_file.write_bytes(response.body)
            entry["response_path"] = str(response_file)
        self.resources[canonical] = entry
        redirect = response.headers.get(b"Location")
        if response.status in {301, 302, 303, 307, 308} and redirect:
            hops = response.meta.get("redirect_hops", 0)
            current_url = urlsplit(response.url)
            target = urldefrag(response.urljoin(redirect.decode("latin-1")))[0]
            try:
                validate_public_url(target, allow_private=self.limits.allow_private_destinations)
            except ValueError:
                self.resources[canonical]["failure"] = "unsafe_redirect_target"
                self.resources[canonical]["resource_type"] = "blocked"
                return
            target_url = urlsplit(target)
            target_host = target_url.hostname
            original_port = current_url.port or (443 if current_url.scheme == "https" else 80)
            target_port = target_url.port or (443 if target_url.scheme == "https" else 80)
            allowed = (
                target_host is not None
                and any(
                    target_host.lower() == domain.lower()
                    or target_host.lower().endswith("." + domain.lower())
                    for domain in self.limits.allowed_domains
                )
                and target_url.scheme in {"http", "https"}
                and not (target_url.username or target_url.password)
                and (
                    target_port == original_port
                    or (
                        current_url.scheme == "http"
                        and original_port == 80
                        and target_url.scheme == "https"
                        and target_port == 443
                    )
                )
            )
            if not allowed:
                self.resources[canonical]["failure"] = "redirect_outside_allowed_domains"
                self.resources[canonical]["resource_type"] = "blocked"
                return
            if hops >= 5 or target in self.visited:
                self.resources[canonical]["failure"] = "redirect_limit_or_cycle"
                self.resources[canonical]["resource_type"] = "blocked"
                return
            self.requested.discard(canonical)
            request = self._request(target, depth=response.meta.get("depth", 0))
            if request is not None:
                request.meta["redirect_hops"] = hops + 1
                yield request
            return
        if content_type.split(";", 1)[0].strip().lower() not in {
            "text/html",
            "application/xhtml+xml",
        }:
            return
        response = response.replace(encoding="utf-8")
        for link in self.link_extractor.extract_links(response):
            target = urldefrag(link.url)[0]
            hostname = urlsplit(target).hostname
            if hostname is None or not any(
                hostname.lower() == domain.lower()
                or hostname.lower().endswith("." + domain.lower())
                for domain in self.limits.allowed_domains
            ):
                continue
            request = self._request(target, depth=response.meta.get("depth", 0) + 1)
            if request is not None:
                yield request

    def failed(self, failure):  # type: ignore[no-untyped-def]
        request = failure.request
        url = urldefrag(request.url)[0]
        self.resources.setdefault(
            url,
            {
                "url": url,
                "status": None,
                "content_type": None,
                "content_length": None,
                "content_disposition": None,
                "resource_type": "unknown",
                "depth": request.meta.get("depth", 0),
                "failure": f"{failure.value.__class__.__name__}: {failure.value}",
            },
        )


def _is_download(url: str, content_type: str, disposition: str) -> bool:
    if "attachment" in disposition.lower():
        return True
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type not in {"", "text/html", "application/xhtml+xml", "text/plain"} or urlsplit(
        url
    ).path.lower().endswith(
        (".csv", ".tsv", ".json", ".jsonl", ".xml", ".zip", ".gz", ".parquet", ".xlsx", ".pdf")
    )


def _crawler_settings(limits: WebCrawlLimits) -> Settings:
    return Settings(
        {
            "BOT_NAME": "dataris",
            "USER_AGENT": "Dataris/0.1 (+public-data-acquisition; contact: administrator)",
            "ROBOTSTXT_OBEY": limits.obey_robots_txt,
            "CONCURRENT_REQUESTS": limits.concurrency,
            "CONCURRENT_REQUESTS_PER_DOMAIN": limits.concurrency,
            "DOWNLOAD_DELAY": limits.download_delay,
            "DOWNLOAD_TIMEOUT": limits.timeout_seconds,
            "DOWNLOAD_MAXSIZE": limits.max_response_bytes,
            "RETRY_ENABLED": True,
            "RETRY_TIMES": limits.retries,
            "REDIRECT_ENABLED": False,
            "REDIRECT_MAX_TIMES": 5,
            "DEPTH_LIMIT": limits.max_depth,
            "DEPTH_PRIORITY": 1,
            "CLOSESPIDER_PAGECOUNT": limits.max_requests,
            "CLOSESPIDER_ITEMCOUNT": limits.max_requests,
            "HTTPERROR_ALLOW_ALL": True,
            "LOG_ENABLED": False,
            "TELNETCONSOLE_ENABLED": False,
            "TWISTED_REACTOR": "twisted.internet.selectreactor.SelectReactor",
            "DATARIS_MAX_HTTP_ATTEMPTS": limits.max_attempts,
            "DOWNLOADER_MIDDLEWARES": {
                "dataris.web_acquisition._RequestBudgetMiddleware": 900,
            },
            "DOWNLOAD_HANDLERS": {
                "http": "dataris.web_acquisition.SecureHTTPDownloadHandler",
                "https": "dataris.web_acquisition.SecureHTTPDownloadHandler",
            },
        }
    )


def discover_web_resources(
    seed_urls: list[str] | tuple[str, ...],
    *,
    limits: WebCrawlLimits,
    _test_transport_factory: Any = None,
) -> dict[str, Any]:
    """Crawl explicit public web scope and return candidate metadata and raw responses."""
    limits.validate()
    seeds = tuple(dict.fromkeys(urldefrag(url)[0] for url in seed_urls))
    if not seeds:
        raise ValueError("At least one seed URL is required")
    allowed = {domain.lower() for domain in limits.allowed_domains}
    for seed in seeds:
        parsed = urlsplit(seed)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Seed URLs must be absolute HTTP or HTTPS URLs")
        if parsed.hostname.lower() not in allowed:
            raise ValueError("Every seed URL must be inside the explicitly allowed domains")
        if verifier_fixture_http_enabled():
            _validate_verifier_fixture_url(seed)
        elif limits.allow_private_destinations:
            validate_public_url(seed, allow_private=True)
        else:
            validate_public_url(seed, allow_private=limits.allow_private_destinations)
    if _test_transport_factory is not None and not (
        limits.allow_private_destinations or verifier_fixture_http_enabled()
    ):
        raise ValueError("Transport override is restricted to private test destinations")
    if (
        _test_transport_factory is None
        and os.environ.get("DATARIS_WEB_CRAWL_SECURITY_ACCEPTED") != "true"
    ):
        raise RuntimeError("Web discovery is disabled until security acceptance passes")

    # Airflow tasks run under the airflow CLI, which spawn would re-execute as
    # __main__ in the child and initialize an unrelated metadata database.
    context = multiprocessing.get_context("fork" if os.name == "posix" else "spawn")
    temp_directory = tempfile.TemporaryDirectory(prefix="dataris-web-")
    output = context.Queue(maxsize=1)
    process = context.Process(
        target=crawl_worker_entrypoint,
        args=(seeds, limits, temp_directory.name, output, _test_transport_factory),
    )
    process.start()
    try:
        process.join(timeout=min(max(limits.timeout_seconds * 2, 60), 300))
    except BaseException:
        if process.is_alive():
            process.terminate()
            process.join()
        temp_directory.cleanup()
        output.close()
        raise
    if process.is_alive():
        process.terminate()
        process.join()
        temp_directory.cleanup()
        output.close()
        raise TimeoutError("Web crawl exceeded its overall execution bound")
    try:
        result = output.get(timeout=2)
    except Exception:
        result = None
    output.close()
    if process.exitcode != 0 or result is None:
        temp_directory.cleanup()
        if isinstance(result, dict) and isinstance(result.get("worker_error"), str):
            raise RuntimeError(f"Web crawler worker failed: {result['worker_error']}")
        raise RuntimeError("Web crawler failed before returning acquisition evidence")
    result["_temporary_directory"] = temp_directory
    return result


def _validate_verifier_fixture_url(url: str) -> None:
    """Permit only the fixed synthetic host in a verifier environment."""
    if os.environ.get("DATARIS_VERIFY_HTTP_FIXTURE") != "enabled":
        validate_public_url(url)
        return
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "synthetic-http-fixture"
        or parsed.port != 8765
    ):
        raise ValueError("Verifier acquisition URL is outside the synthetic fixture")


def _crawl_worker(
    seed_urls: tuple[str, ...],
    limits: WebCrawlLimits,
    output_directory: str,
    output: Any,
    transport_factory: Any = None,
) -> None:
    from twisted.internet import defer
    from twisted.internet.task import react

    settings = _crawler_settings(limits)
    if transport_factory is not None:
        settings.set("DATARIS_TEST_LOOPBACK_TRANSPORT", transport_factory is not None)
        settings.set("DATARIS_TEST_TRANSPORT_FACTORY", transport_factory)
    runner = CrawlerRunner(settings=settings)
    result: dict[str, Any] = {}

    async def run_crawl(reactor):  # type: ignore[no-untyped-def]
        crawler = runner.create_crawler(_ResourceSpider)
        await runner.crawl(
            crawler, seeds=seed_urls, limits=limits, output_directory=output_directory
        )
        spider = crawler.spider
        if not isinstance(spider, _ResourceSpider):
            raise RuntimeError("Crawler did not create the resource discovery spider")
        if crawler.stats is None:
            raise RuntimeError("Crawler did not produce request statistics")
        result.update(
            resources=list(spider.resources.values()),
            request_count=spider.actual_request_count,
            response_count=int(crawler.stats.get_value("downloader/response_count", 0)),
            visited_urls=sorted(spider.visited),
            outcome="succeeded" if spider.pages else "failed",
            requested_urls=sorted(spider.requested),
        )

    try:
        react(lambda reactor: defer.ensureDeferred(run_crawl(reactor)))
    except SystemExit as error:
        if error.code != 0:
            raise
    output.put(result)


def discovered_downloads(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Return candidate resources classified as downloads; no registry changes occur."""
    return [item for item in result["resources"] if item["resource_type"] == "download"]


def read_candidate_body(candidate: dict[str, Any]) -> bytes:
    """Read exact collected bytes for a downloadable candidate."""
    path = candidate.get("response_path")
    if not isinstance(path, str):
        raise ValueError("Candidate has no preserved response body")
    return Path(path).read_bytes()


def close_web_crawl(result: dict[str, Any]) -> None:
    """Remove this crawl's temporary response files after review or handoff."""
    temporary_directory = result.get("_temporary_directory")
    if isinstance(temporary_directory, tempfile.TemporaryDirectory):
        temporary_directory.cleanup()


def acquire_registered_distribution(
    registry: Any,
    connection_factory: Any,
    *,
    distribution_id: Any,
    storage_id: Any,
    **limits: Any,
) -> dict[str, Any]:
    """Hand off a caller-selected registered distribution to direct acquisition."""
    from dataris.acquisition import acquire_distribution

    return acquire_distribution(
        registry,
        connection_factory,
        distribution_id=distribution_id,
        storage_id=storage_id,
        **limits,
    )


def acquire_selected_candidate(
    registry: Any,
    connection_factory: Any,
    *,
    candidate: dict[str, Any],
    source_id: UUID,
    dataset_id: UUID,
    storage_id: UUID,
    distribution_id: UUID | None = None,
    max_bytes: int = 100_000_000,
    retries: int = 2,
    timeout_seconds: float = 30,
    cancellation_check: Any = None,
    transport_factory: Any = PublicHTTPTransport,
    url_validator: Any = validate_public_url,
) -> dict[str, Any]:
    """Persist one explicitly selected candidate through acquisition and asset finalization."""
    selected_url = candidate.get("url")
    parsed = urlsplit(selected_url) if isinstance(selected_url, str) else None
    if (
        parsed is None
        or parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Selected candidate must have a credential-free HTTP(S) URL")
    if not isinstance(selected_url, str):
        raise ValueError("Selected candidate URL is required")
    if not isinstance(candidate.get("response_path"), str):
        url_validator(selected_url)
    if not 1 <= max_bytes <= 100_000_000 or not 0 <= retries <= 5 or timeout_seconds <= 0:
        raise ValueError("Acquisition limits are outside supported bounds")
    if candidate.get("resource_type") != "download":
        raise ValueError("Only an explicitly selected download candidate can be acquired")
    with connection_factory() as connection:
        source = (
            connection.execute(select(sources).where(sources.c.id == source_id))
            .mappings()
            .one_or_none()
        )
        root = registry.get_storage_root(connection, storage_id)
        distribution = None
        if distribution_id is not None:
            distribution = (
                connection.execute(
                    select(distributions).where(distributions.c.id == distribution_id)
                )
                .mappings()
                .one_or_none()
            )
    if source is None or root is None:
        raise RegistryError("Selected source or storage root is unknown")
    if distribution_id is not None and (
        distribution is None
        or distribution["dataset_id"] != dataset_id
        or distribution["source_id"] != source_id
    ):
        raise RegistryError("Selected distribution must belong to the selected source and dataset")
    selected_host = parsed.hostname.lower()
    if distribution is not None and distribution["access_url"] != selected_url:
        raise RegistryError("Selected candidate URL does not match the associated distribution")

    acquisition_id, asset_id, location_id = uuid4(), uuid4(), uuid4()
    filename = PurePosixPath(parsed.path).name or f"{asset_id}.bin"
    relative_path = f"web/{source_id}/{asset_id}/{filename}"
    started = datetime.now(UTC)
    source_reference = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    with connection_factory() as connection, connection.begin():
        registry.start_acquisition(
            connection,
            identity=acquisition_id,
            source_id=source_id,
            dataset_id=dataset_id,
            distribution_id=distribution_id,
            storage_id=storage_id,
            requested_url=source_reference,
            started_at=started,
        )
    staging = None
    response_metadata: dict[str, Any] = {
        "method": "scrapy_response" if candidate.get("response_path") else "direct_http",
        "status": candidate.get("status"),
        "content_type": candidate.get("content_type", "application/octet-stream"),
        "candidate_url": source_reference,
        "request_count": 0,
    }
    for header, field in (("etag", "etag"), ("last_modified", "last_modified")):
        value = candidate.get(header)
        if isinstance(value, str):
            response_metadata[field] = value
    try:
        request_attempts = 0
        if cancellation_check is not None:
            cancellation_check()
        registry.check_acquisition_cancellation(connection_factory, acquisition_id)
        staging = create_staging_file(root)
        candidate_path = candidate.get("response_path")
        if isinstance(candidate_path, str):
            with Path(candidate_path).open("rb") as stream:
                size = stage_stream(staging, stream, max_bytes=max_bytes)
        else:
            import httpx

            size = 0
            attempt = 0
            redirects = 0
            current_url = httpx.URL(selected_url)
            max_request_attempts = (retries + 1) * 6
            while attempt <= retries:
                try:
                    with (
                        httpx.Client(
                            timeout=timeout_seconds,
                            follow_redirects=False,
                            trust_env=False,
                            headers={"Accept-Encoding": "identity"},
                            transport=transport_factory(),
                        ) as client,
                        client.stream("GET", current_url) as response,
                    ):
                        request_attempts += 1
                        if request_attempts > max_request_attempts:
                            raise ValueError("Selected resource exceeds HTTP request attempt limit")
                        if cancellation_check is not None:
                            cancellation_check()
                        if response.is_redirect:
                            resolved = response.url.join(response.headers["location"])
                            url_validator(str(resolved))
                            target_host = resolved.host.lower() if resolved.host else ""
                            original_port = current_url.port or (
                                443 if current_url.scheme == "https" else 80
                            )
                            target_port = resolved.port or (
                                443 if resolved.scheme == "https" else 80
                            )
                            if (
                                target_host != selected_host
                                or (current_url.scheme == "https" and resolved.scheme != "https")
                                or not (
                                    target_port == original_port
                                    or (
                                        current_url.scheme == "http"
                                        and original_port == 80
                                        and resolved.scheme == "https"
                                        and target_port == 443
                                    )
                                )
                            ):
                                raise ValueError(
                                    "Selected resource redirects outside its allowed host"
                                )
                            redirects += 1
                            if redirects > 5:
                                raise ValueError("Selected resource exceeds redirect limit")
                            current_url = resolved
                            continue
                        if (
                            response.status_code in {408, 425, 429, 500, 502, 503, 504}
                            and attempt < retries
                        ):
                            time.sleep(min(0.25 * (2**attempt), 2))
                            attempt += 1
                            continue
                        response.raise_for_status()
                        length = response.headers.get("content-length")
                        if length is not None and int(length) > max_bytes:
                            raise ValueError("Selected response exceeds configured size limit")
                        with staging.path.open("wb") as destination:
                            for block in response.iter_bytes(1024 * 1024):
                                if cancellation_check is not None:
                                    cancellation_check()
                                registry.check_acquisition_cancellation(
                                    connection_factory, acquisition_id
                                )
                                size += len(block)
                                if size > max_bytes:
                                    raise ValueError(
                                        "Selected response exceeds configured size limit"
                                    )
                                destination.write(block)
                            destination.flush()
                            os.fsync(destination.fileno())
                        response_metadata.update(
                            status=response.status_code,
                            content_type=response.headers.get(
                                "content-type", "application/octet-stream"
                            ),
                        )
                        response_metadata["request_count"] = request_attempts
                        for header, field in (
                            ("etag", "etag"),
                            ("last-modified", "last_modified"),
                        ):
                            if value := response.headers.get(header):
                                response_metadata[field] = value
                        break
                except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                    if attempt >= retries:
                        raise
                    time.sleep(min(0.25 * (2**attempt), 2))
                    attempt += 1
            else:
                raise ValueError("Selected resource exceeded redirect or retry limits")
        digest = hashlib.sha256()
        observed_size = 0
        with staging.path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                observed_size += len(block)
                digest.update(block)
        response_metadata["acquisition_ref"] = str(acquisition_id)
        response_metadata["byte_size"] = observed_size
        response_metadata["sha256"] = digest.hexdigest()
        registry.check_acquisition_cancellation(connection_factory, acquisition_id)
        with connection_factory() as connection, connection.begin():
            registry.register_asset(
                connection,
                {
                    "contract_version": "1.0",
                    "asset_id": str(asset_id),
                    "dataset_ref": str(dataset_id),
                    "acquisition_ref": str(acquisition_id),
                    "role": "original",
                    "original_filename": filename,
                    "media_type": str(response_metadata["content_type"]).split(";", 1)[0],
                    "byte_size": observed_size,
                    "integrity": {"status": "unverified", "verification_scope": "none"},
                    "provenance_refs": [f"acquisition://{acquisition_id}"],
                    "relationships": [],
                    "state": "staging",
                },
            )
            registry.register_location(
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
            if distribution_id is not None:
                registry.link_distribution(connection, asset_id, distribution_id)
        finalized = finalize_staged_asset(
            registry,
            connection_factory,
            asset_id=asset_id,
            location_id=location_id,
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
            byte_size=finalized.observed_byte_size,
            sha256=finalized.observed_sha256,
            response_metadata=response_metadata,
        )
        return {
            "acquisition_id": acquisition_id,
            "asset_id": asset_id,
            "location_id": location_id,
            "byte_size": finalized.observed_byte_size,
            "sha256": finalized.observed_sha256,
            "integrity_status": finalized.integrity_status,
            "source_id": source_id,
            "dataset_id": dataset_id,
            "distribution_id": distribution_id,
            "request_count": request_attempts,
            "reused": False,
        }
    except Exception as error:
        if staging is not None:
            with suppress(OSError):
                discard_staged_file(root, staging)
        with suppress(Exception):
            with connection_factory() as connection:
                partial = registry.get_asset(connection, asset_id)
            if partial is not None and partial.state == "staging":
                registry.transition_asset(
                    connection_factory, asset_id, expected_state="staging", state="incomplete"
                )
        cancelled = isinstance(error, AcquisitionCancelledError)
        failure_category = (
            "cancellation"
            if cancelled
            else "http"
            if isinstance(error, ValueError)
            else "registry"
            if isinstance(error, RegistryError)
            else "storage"
        )
        with suppress(Exception):
            registry.finish_acquisition(
                connection_factory,
                acquisition_id,
                status="cancelled" if cancelled else "failed",
                completed_at=datetime.now(UTC),
                failure_category=failure_category,
                response_metadata=response_metadata,
            )
        if isinstance(error, (ValueError, RegistryError)):
            raise
        sanitized_error = RuntimeError(
            "Web candidate acquisition failed "
            f"({type(error).__name__}); inspect the sanitized attempt record"
        )
        raise sanitized_error from RuntimeError(type(error).__name__)
