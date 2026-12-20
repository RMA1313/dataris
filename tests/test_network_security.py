from __future__ import annotations

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from dataris.network_security import PublicHTTPTransport, validate_public_url


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "169.254.169.254",
        "192.0.2.4",
        "::1",
        "fe80::1",
        "fc00::1",
        "2001:db8::1",
    ],
)
def test_rejects_non_public_ip_literals(address: str) -> None:
    with pytest.raises(ValueError, match="not publicly routable"):
        validate_public_url(f"https://[{address}]/file")


def test_rejects_unsafe_scheme_and_embedded_credentials() -> None:
    for url in ("file:///etc/passwd", "ftp://example.com/file", "https://user:pass@example.com/"):
        with pytest.raises(ValueError, match="not publicly routable"):
            validate_public_url(url)


def test_rejects_dns_answer_with_any_private_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443)),
        ],
    )
    with pytest.raises(ValueError, match="not publicly routable"):
        validate_public_url("https://mixed.example/data")


def test_accepts_public_dns_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
        ],
    )
    assert validate_public_url("https://public.example/data") == ("93.184.216.34",)


def test_http_transport_connects_to_pinned_ip_while_preserving_host() -> None:
    requested_hosts: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requested_hosts.append(self.headers["Host"])
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"pinned")

        def log_message(self, *_args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = httpx.Client(
        transport=PublicHTTPTransport(resolver=lambda _host, _port: ("127.0.0.1",)),
        trust_env=False,
    )
    try:
        response = client.get(f"http://pinned.example:{server.server_port}/")
        assert response.content == b"pinned"
        assert requested_hosts == [f"pinned.example:{server.server_port}"]
    finally:
        client.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
