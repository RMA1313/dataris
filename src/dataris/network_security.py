"""Fail-closed public HTTP destination validation and connection pinning."""

from __future__ import annotations

import ipaddress
import socket
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import httpx

if TYPE_CHECKING:
    from collections.abc import Callable


def validate_public_url(url: str, *, allow_private: bool = False) -> tuple[str, ...]:
    """Resolve an HTTP(S) URL and reject any non-public destination address."""
    try:
        parts = urlsplit(url)
        if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
            raise ValueError
        if parts.username is not None or parts.password is not None:
            raise ValueError
        port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
        if not 1 <= port <= 65535:
            raise ValueError
        host = parts.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        try:
            addresses = (str(ipaddress.ip_address(host)),)
        except ValueError:
            records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            addresses = tuple(dict.fromkeys(record[4][0] for record in records))
        if not addresses:
            raise ValueError
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if not ip.is_global and not allow_private:
                raise ValueError
        return addresses
    except (OSError, UnicodeError, ValueError, TypeError):
        raise ValueError("Outbound URL destination is invalid or not publicly routable") from None


class _PinnedBackend:
    def __init__(self, backend: object, addresses: tuple[str, ...]) -> None:
        self._backend = backend
        self._addresses = addresses

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: object = None,
    ) -> object:
        last_error: Exception | None = None
        for address in self._addresses:
            try:
                return self._backend.connect_tcp(
                    address,
                    port,
                    timeout,
                    local_address,
                    socket_options,
                )
            except Exception as error:
                last_error = error
        if last_error is not None:
            raise last_error
        raise OSError("No validated destination address")

    def __getattr__(self, name: str) -> object:
        return getattr(self._backend, name)


class _PinnedNetworkBackend:
    def __init__(self, backend: object, resolver: Callable[[str, int], tuple[str, ...]]) -> None:
        self._backend = backend
        self._resolver = resolver

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: object = None,
    ) -> object:
        return _PinnedBackend(self._backend, self._resolver(host, port)).connect_tcp(
            host,
            port,
            timeout,
            local_address,
            socket_options,
        )

    def __getattr__(self, name: str) -> object:
        return getattr(self._backend, name)


class PublicHTTPTransport(httpx.HTTPTransport):
    """httpx transport that validates and pins each resolved connection target."""

    def __init__(
        self,
        *,
        resolver: Callable[[str, int], tuple[str, ...]] | None = None,
    ) -> None:
        super().__init__(retries=0, trust_env=False)
        self._resolver = resolver or self._resolve_host
        self._pool._network_backend = _PinnedNetworkBackend(
            self._pool._network_backend,
            self._resolver,
        )

    @staticmethod
    def _resolve_host(host: str, port: int) -> tuple[str, ...]:
        scheme = "https" if port == 443 else "http"
        return validate_public_url(f"{scheme}://{host}:{port}")


def public_http_client(
    *, timeout: httpx.Timeout | float, headers: dict[str, str] | None = None
) -> httpx.Client:
    return httpx.Client(
        timeout=timeout,
        follow_redirects=False,
        trust_env=False,
        headers=headers,
        transport=PublicHTTPTransport(),
    )
