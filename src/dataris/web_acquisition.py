"""Bounded discovery of public web resources with Scrapy."""

from __future__ import annotations

import multiprocessing
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urldefrag, urlsplit

from scrapy import Request, Spider
from scrapy.crawler import CrawlerRunner
from scrapy.linkextractors import LinkExtractor
from scrapy.settings import Settings


@dataclass(frozen=True)
class WebCrawlLimits:
    """Operational bounds and access policy for one crawl."""

    allowed_domains: tuple[str, ...]
    max_depth: int = 2
    max_requests: int = 20
    concurrency: int = 2
    download_delay: float = 1.0
    timeout_seconds: float = 20.0
    retries: int = 2
    obey_robots_txt: bool = True
    max_response_bytes: int = 20_000_000

    def validate(self) -> None:
        if not self.allowed_domains or any(not domain.strip() for domain in self.allowed_domains):
            raise ValueError("Explicit allowed domains are required")
        if not 0 <= self.max_depth <= 10 or not 1 <= self.max_requests <= 1000:
            raise ValueError("Crawl depth or request limit is outside supported bounds")
        if not 1 <= self.concurrency <= 16 or self.download_delay < 0:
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
        self.link_extractor = LinkExtractor(unique=True)

    async def start(self):  # type: ignore[no-untyped-def]
        for seed in self.seeds:
            request = self._request(seed, depth=0)
            if request is not None:
                yield request

    def _request(self, url: str, *, depth: int):  # type: ignore[no-untyped-def]
        canonical = urldefrag(url)[0]
        if canonical in self.requested or len(self.requested) >= self.limits.max_requests:
            return None
        self.requested.add(canonical)
        return Request(
            canonical,
            callback=self.parse,
            errback=self.failed,
            meta={"depth": depth},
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
            target = urldefrag(response.urljoin(redirect.decode("latin-1")))[0]
            target_host = urlsplit(target).hostname
            allowed = target_host is not None and any(
                target_host.lower() == domain.lower()
                or target_host.lower().endswith("." + domain.lower())
                for domain in self.limits.allowed_domains
            )
            if not allowed:
                self.resources[canonical]["failure"] = "redirect_outside_allowed_domains"
                self.resources[canonical]["resource_type"] = "blocked"
                return
            if hops >= 5 or target in self.visited:
                self.resources[canonical]["failure"] = "redirect_limit_or_cycle"
                self.resources[canonical]["resource_type"] = "blocked"
                return
            yield Request(
                target,
                callback=self.parse,
                errback=self.failed,
                meta={
                    "depth": response.meta.get("depth", 0),
                    "redirect_hops": hops + 1,
                },
            )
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
                "failure": failure.value.__class__.__name__,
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
            "HTTPERROR_ALLOW_ALL": True,
            "LOG_ENABLED": False,
            "TELNETCONSOLE_ENABLED": False,
            "TWISTED_REACTOR": "twisted.internet.selectreactor.SelectReactor",
        }
    )


def discover_web_resources(
    seed_urls: list[str] | tuple[str, ...], *, limits: WebCrawlLimits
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

    context = multiprocessing.get_context("spawn")
    temp_directory = tempfile.TemporaryDirectory(prefix="dataris-web-")
    output = context.Queue(maxsize=1)
    process = context.Process(
        target=_crawl_worker, args=(seeds, limits, temp_directory.name, output)
    )
    process.start()
    process.join(timeout=min(max(limits.timeout_seconds * 2, 60), 300))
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
        raise RuntimeError("Web crawler failed before returning acquisition evidence")
    result["_temporary_directory"] = temp_directory
    return result


def _crawl_worker(
    seed_urls: tuple[str, ...], limits: WebCrawlLimits, output_directory: str, output: Any
) -> None:
    from twisted.internet import defer
    from twisted.internet.task import react

    runner = CrawlerRunner(settings=_crawler_settings(limits))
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
            request_count=int(crawler.stats.get_value("downloader/request_count", 0)),
            response_count=int(crawler.stats.get_value("downloader/response_count", 0)),
            visited_urls=sorted(spider.visited),
            outcome="succeeded" if spider.pages else "failed",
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
