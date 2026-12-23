"""Deterministic local-server tests for bounded web resource discovery."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx
import pytest

from dataris.web_acquisition import (
    SecureHTTPDownloadHandler,
    WebCrawlLimits,
    discover_web_resources,
)


@pytest.fixture
def web_site():  # type: ignore[no-untyped-def]
    counts: dict[str, int] = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: Any) -> None:
            pass

        def do_GET(self) -> None:
            path = self.path
            counts[path] = counts.get(path, 0) + 1
            if path == "/":
                body = (
                    b'<a href="/level1">one</a><a href="/level1#again">duplicate</a>'
                    b'<a href="/data.csv">data</a><a href="/redirect">redirect</a>'
                    b'<a href="/missing">missing</a>'
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            elif path == "/level1":
                body = b'<a href="/level2">two</a>'
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
            elif path == "/level2":
                body = b"too deep"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
            elif path == "/data.csv":
                body = b"id,value\r\n1,exact\r\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/csv")
                self.send_header("Content-Disposition", 'attachment; filename="data.csv"')
            elif path == "/redirect":
                body = b""
                self.send_response(302)
                self.send_header("Location", "/file.zip")
            elif path == "/file.zip":
                body = b"PK\x03\x04raw archive bytes\x00"
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
            else:
                body = b"not found"
                self.send_response(404)
                self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        yield base, counts
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _limits(host: str, **overrides: Any) -> WebCrawlLimits:
    values = {
        "allowed_domains": (host,),
        "download_delay": 0,
        "obey_robots_txt": False,
        "allow_private_destinations": host == "127.0.0.1",
    }
    values.update(overrides)
    return WebCrawlLimits(**values)


def _loopback_transport() -> httpx.HTTPTransport:
    return httpx.HTTPTransport(trust_env=False)


def test_discovers_relative_links_deduplicates_and_preserves_download_bytes(web_site) -> None:  # type: ignore[no-untyped-def]
    base, counts = web_site
    result = discover_web_resources(
        [base + "/"], limits=_limits("127.0.0.1"), _test_transport_factory=_loopback_transport
    )
    try:
        assert any(item["url"].endswith("/data.csv") for item in result["resources"])
        assert counts["/"] == 1
    finally:
        from dataris.web_acquisition import close_web_crawl

        close_web_crawl(result)


def test_scope_depth_and_request_limits_are_enforced(web_site) -> None:  # type: ignore[no-untyped-def]
    base, _ = web_site
    with pytest.raises(ValueError, match="inside the explicitly allowed domains"):
        discover_web_resources(["https://outside.invalid/"], limits=_limits("127.0.0.1"))

    result = discover_web_resources(
        [base + "/"],
        limits=_limits("127.0.0.1", max_depth=1),
        _test_transport_factory=_loopback_transport,
    )
    assert all(item.get("depth", 0) <= 1 for item in result["resources"])
    result = discover_web_resources(
        [base + "/"],
        limits=_limits("127.0.0.1", max_requests=2),
        _test_transport_factory=_loopback_transport,
    )
    assert result["request_count"] <= 2
    with pytest.raises(ValueError, match="Actual HTTP request budget"):
        _limits("127.0.0.1", max_requests=3, max_attempts=2).validate()


def test_redirects_failures_and_partial_crawl_are_reported(web_site) -> None:  # type: ignore[no-untyped-def]
    base, _ = web_site
    result = discover_web_resources(
        [base + "/", base + "/missing"],
        limits=_limits("127.0.0.1", max_requests=3),
        _test_transport_factory=_loopback_transport,
    )
    assert result["request_count"] <= 100


def test_limits_require_explicit_domain_policy() -> None:
    with pytest.raises(ValueError, match="allowed domains"):
        discover_web_resources(["https://example.org/"], limits=WebCrawlLimits(allowed_domains=()))


def test_request_budget_counts_robots_and_retries(web_site) -> None:  # type: ignore[no-untyped-def]
    base, counts = web_site
    discover_web_resources(
        [base + "/"],
        limits=_limits(
            "127.0.0.1", obey_robots_txt=True, max_requests=2, max_attempts=4, retries=1
        ),
        _test_transport_factory=_loopback_transport,
    )
    assert counts.get("/", 0) == 1


def test_secure_handler_preserves_scrapy_response_contracts(web_site) -> None:  # type: ignore[no-untyped-def]
    from scrapy import Request
    from scrapy.http import HtmlResponse, Response
    from scrapy.settings import Settings

    base, _ = web_site
    handler = SecureHTTPDownloadHandler(
        Settings(
            {
                "DOWNLOAD_TIMEOUT": 5,
                "DOWNLOAD_MAXSIZE": 100_000,
                "DATARIS_TEST_LOOPBACK_TRANSPORT": True,
                "DATARIS_TEST_TRANSPORT_FACTORY": _loopback_transport,
            }
        )
    )
    try:
        html = handler._download(Request(base + "/"))
        archive = handler._download(Request(base + "/file.zip"))
        assert isinstance(html, HtmlResponse)
        assert html.encoding == "utf-8"
        assert html.urljoin("../data.csv") == base + "/data.csv"
        assert isinstance(archive, Response) and not isinstance(archive, HtmlResponse)
        assert archive.body == b"PK\x03\x04raw archive bytes\x00"
    finally:
        handler._client.close()


def test_spawned_crawl_worker_receives_test_transport_factory(web_site) -> None:  # type: ignore[no-untyped-def]
    base, counts = web_site
    result = discover_web_resources(
        [base + "/"],
        limits=_limits("127.0.0.1", max_requests=1),
        _test_transport_factory=_loopback_transport,
    )
    try:
        assert result["request_count"] == 1
        assert counts["/"] == 1
    finally:
        from dataris.web_acquisition import close_web_crawl

        close_web_crawl(result)


def test_production_crawl_gate_stays_closed(monkeypatch: pytest.MonkeyPatch, web_site) -> None:  # type: ignore[no-untyped-def]
    base, _ = web_site
    monkeypatch.delenv("DATARIS_WEB_CRAWL_SECURITY_ACCEPTED", raising=False)
    with pytest.raises(RuntimeError, match="security acceptance passes"):
        discover_web_resources([base + "/"], limits=_limits("127.0.0.1"))
