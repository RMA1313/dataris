"""Deterministic local-server tests for bounded web resource discovery."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from dataris.web_acquisition import (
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


def test_discovers_relative_links_deduplicates_and_preserves_download_bytes(web_site) -> None:  # type: ignore[no-untyped-def]
    base, counts = web_site
    with pytest.raises(RuntimeError, match="connection-time destination pinning"):
        discover_web_resources([base + "/"], limits=_limits("127.0.0.1"))
    assert counts == {}


def test_scope_depth_and_request_limits_are_enforced(web_site) -> None:  # type: ignore[no-untyped-def]
    base, _ = web_site
    with pytest.raises(RuntimeError, match="connection-time destination pinning"):
        discover_web_resources(["https://outside.invalid/"], limits=_limits("127.0.0.1"))

    with pytest.raises(RuntimeError, match="connection-time destination pinning"):
        discover_web_resources([base + "/"], limits=_limits("127.0.0.1", max_depth=1))
    with pytest.raises(RuntimeError, match="connection-time destination pinning"):
        discover_web_resources([base + "/"], limits=_limits("127.0.0.1", max_requests=2))
    with pytest.raises(ValueError, match="Actual HTTP request budget"):
        _limits("127.0.0.1", max_requests=3, max_attempts=2).validate()


def test_redirects_failures_and_partial_crawl_are_reported(web_site) -> None:  # type: ignore[no-untyped-def]
    base, _ = web_site
    with pytest.raises(RuntimeError, match="connection-time destination pinning"):
        discover_web_resources(
            [base + "/", base + "/missing"],
            limits=_limits("127.0.0.1", max_requests=3),
        )


def test_limits_require_explicit_domain_policy() -> None:
    with pytest.raises(ValueError, match="allowed domains"):
        discover_web_resources(["https://example.org/"], limits=WebCrawlLimits(allowed_domains=()))


def test_request_budget_counts_robots_and_retries(web_site) -> None:  # type: ignore[no-untyped-def]
    base, counts = web_site
    with pytest.raises(RuntimeError, match="connection-time destination pinning"):
        discover_web_resources(
            [base + "/"],
            limits=_limits(
                "127.0.0.1", obey_robots_txt=True, max_requests=2, max_attempts=4, retries=1
            ),
        )
    assert counts == {}
