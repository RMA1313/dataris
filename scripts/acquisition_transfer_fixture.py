"""Execution-scoped local HTTP fixture for deterministic acquisition transfers."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self, cast


@dataclass(frozen=True)
class TransferRequest:
    range_header: str | None
    if_range: str | None
    status: int
    transferred_bytes: int


class AcquisitionTransferFixture:
    """Local Range server with explicit gates and bounded observer waits."""

    def __init__(self, content: bytes | None = None, *, timeout: float = 5.0) -> None:
        self.content = content if content is not None else bytes(range(256)) * 8192
        self.timeout = timeout
        self.etag = '"dataris-transfer-v1"'
        self.sha256 = hashlib.sha256(self.content).hexdigest()
        self._lock = threading.Lock()
        self._started = threading.Event()
        self._progress = threading.Event()
        self._release = threading.Event()
        self._release.set()
        self._requests: list[TransferRequest] = []
        self._interrupt_at: int | None = None
        self._failures = 0
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> Self:
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_GET(self) -> None:
                requested = self.headers.get("Range")
                if_range = self.headers.get("If-Range")
                with fixture._lock:
                    fail = fixture._failures > 0
                    if fail:
                        fixture._failures -= 1
                if fail:
                    self.send_response(503)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    fixture._record(requested, if_range, 503, 0)
                    return
                fixture._started.set()
                start = 0
                if (
                    requested
                    and requested.startswith("bytes=")
                    and if_range in (None, fixture.etag)
                ):
                    try:
                        start = int(requested[6:].split("-", 1)[0])
                    except ValueError:
                        self.send_error(416)
                        fixture._record(requested, if_range, 416, 0)
                        return
                status = 206 if start else 200
                end = len(fixture.content) - 1
                cap = fixture._interrupt_at
                sent = max(
                    0,
                    min(len(fixture.content) - start, cap - start if cap else len(fixture.content)),
                )
                body = fixture.content[start : start + sent]
                if sent < len(fixture.content) - start:
                    self.close_connection = True
                self.send_response(status)
                self.send_header("ETag", fixture.etag)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(fixture.content) - start))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(fixture.content)}")
                self.end_headers()
                try:
                    for offset in range(0, len(body), 65536):
                        if not fixture._release.wait(fixture.timeout):
                            break
                        chunk = body[offset : offset + 65536]
                        self.wfile.write(chunk)
                        self.wfile.flush()
                        fixture._progress.set()
                    fixture._record(requested, if_range, status, min(len(body), sent))
                except (BrokenPipeError, ConnectionResetError):
                    fixture._record(requested, if_range, status, 0)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def url(self) -> str:
        if self._server is None:
            raise RuntimeError("Fixture is not running")
        return f"http://127.0.0.1:{self._server.server_port}/file"

    @property
    def history(self) -> tuple[TransferRequest, ...]:
        with self._lock:
            return tuple(self._requests)

    def configure(self, *, interrupt_at: int | None = None, failures: int = 0) -> None:
        if interrupt_at is not None and not 0 < interrupt_at < len(self.content):
            raise ValueError("interrupt_at must be within the content")
        if failures < 0:
            raise ValueError("failures must be non-negative")
        with self._lock:
            self._interrupt_at, self._failures = interrupt_at, failures

    def pause(self) -> None:
        self._release.clear()

    def release(self) -> None:
        self._release.set()

    def wait_started(self, timeout: float | None = None) -> bool:
        return self._started.wait(self.timeout if timeout is None else timeout)

    def wait_progress(self, timeout: float | None = None) -> bool:
        return self._progress.wait(self.timeout if timeout is None else timeout)

    def reset(self) -> None:
        self.release()
        with self._lock:
            self._requests.clear()
            self._interrupt_at = None
            self._failures = 0
        self._started.clear()
        self._progress.clear()

    def close(self) -> None:
        self.release()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(self.timeout)
            self._thread = None

    def _record(
        self, requested: str | None, if_range: str | None, status: int, transferred: int
    ) -> None:
        with self._lock:
            self._requests.append(TransferRequest(requested, if_range, status, transferred))


def serve_verifier_fixture() -> None:
    """Serve the containerized synthetic endpoints with secret-gated verifier controls."""
    content = bytes(range(256)) * 18432
    token = os.environ["VERIFY_FIXTURE_CONTROL_TOKEN"]
    lock = threading.Lock()
    release_transfer = threading.Event()
    release_transfer.set()
    state: dict[str, object] = {
        "failures": 0,
        "history": [],
        "active": False,
        "interrupt_after": 0,
    }

    class Handler(BaseHTTPRequestHandler):
        def _respond(self, status: int, payload: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _authorized(self) -> bool:
            return self.headers.get("X-Verify-Control") == token

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path.startswith("/__verify/"):
                if not self._authorized():
                    self.send_error(404)
                    return
                with lock:
                    if path == "/__verify/history":
                        result = {
                            "history": list(cast("list[dict[str, int | str]]", state["history"]))
                        }
                    elif path == "/__verify/reset":
                        state["failures"] = 0
                        state["history"] = []
                        state["interrupt_after"] = 0
                        release_transfer.set()
                        result = {"reset": True}
                    elif path == "/__verify/succeed":
                        state["failures"] = 0
                        state["interrupt_after"] = 0
                        result = {"configured_failures": 0}
                    elif path == "/__verify/interrupt":
                        state["interrupt_after"] = 4 * 1024 * 1024 + 128 * 1024
                        result = {"interrupt_after": state["interrupt_after"]}
                    elif path == "/__verify/pause":
                        release_transfer.clear()
                        result = {"paused": True}
                    elif path == "/__verify/release":
                        release_transfer.set()
                        result = {"released": True}
                    elif path == "/__verify/state":
                        result = {
                            "requests": list(cast("list[dict[str, int | str]]", state["history"])),
                            "paused": not release_transfer.is_set(),
                            "active": state["active"],
                        }
                    else:
                        self.send_error(404)
                        return
                self._respond(200, json.dumps(result).encode())
                return
            if path == "/file.csv":
                requested = self.headers.get("Range", "")
                start = int(requested[6:].split("-", 1)[0]) if requested.startswith("bytes=") else 0
                with lock:
                    remaining = state["failures"]
                    if not isinstance(remaining, int):
                        raise RuntimeError("Transfer failure state is invalid")
                    fail = remaining > 0
                    if fail:
                        state["failures"] = remaining - 1
                if fail:
                    self._respond(503, b"")
                    self._record(503, 0, requested)
                    return
                with lock:
                    state["active"] = True
                if not release_transfer.wait(30):
                    with lock:
                        state["active"] = False
                    self._respond(504, b"")
                    self._record(504, 0, requested)
                    return
                body = content[start:]
                interrupt_after = state.get("interrupt_after", 0)
                if isinstance(interrupt_after, int) and interrupt_after > start:
                    body = content[start:interrupt_after]
                status = 206 if start else 200
                self.send_response(status)
                self.send_header("Content-Type", "text/csv")
                self.send_header("ETag", '"synthetic-v1"')
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(content) - start))
                if start:
                    self.send_header(
                        "Content-Range", f"bytes {start}-{len(content) - 1}/{len(content)}"
                    )
                self.end_headers()
                if len(body) < len(content) - start:
                    self.close_connection = True
                self.wfile.write(body)
                with lock:
                    state["active"] = False
                self._record(status, len(body), requested)
                return
            if path == "/api/page/1":
                self._respond(
                    200,
                    json.dumps(
                        {"items": [{"id": 1, "value": "alpha"}], "next": "/api/page/2"}
                    ).encode(),
                )
                return
            if path == "/api/page/2":
                self._respond(200, json.dumps({"items": [{"id": 2, "value": "beta"}]}).encode())
                return
            if path == "/robots.txt":
                self._respond(200, b"User-agent: *\nAllow: /\n")
                return
            pages = {
                "/crawl/": (
                    (
                        b'<html><a href="/crawl/data.csv">data</a>'
                        b'<a href="/crawl/child">child</a></html>'
                    ),
                    "text/html",
                ),
                "/crawl/child": (b'<html><a href="/crawl/data.csv">data</a></html>', "text/html"),
                "/crawl/data.csv": (content, "text/csv"),
            }
            if path not in pages:
                self.send_error(404)
                return
            body, kind = pages[path]
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            if not self._authorized() or self.path.split("?", 1)[0] not in {
                "/__verify/fail",
                "/__verify/interrupt",
            }:
                self.send_error(404)
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                raw_count = body["failures"]
                if not isinstance(raw_count, int):
                    raise ValueError
                count = raw_count
                if count < 0:
                    raise ValueError
            except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                self.send_error(400)
                return
            with lock:
                if self.path.split("?", 1)[0] == "/__verify/interrupt":
                    state["interrupt_after"] = count
                else:
                    state["failures"] = count
            self._respond(200, json.dumps({"configured_failures": count}).encode())

        def _record(self, status: int, transferred: int, requested: str) -> None:
            with lock:
                history = state["history"]
                if not isinstance(history, list):
                    raise RuntimeError("Transfer history state is invalid")
                history.append({"status": status, "bytes": transferred, "range": requested})

        def log_message(self, format: str, *args: object) -> None:
            return

    ThreadingHTTPServer(("0.0.0.0", 8765), Handler).serve_forever()  # noqa: S104 - isolated verifier network only.


if __name__ == "__main__":
    serve_verifier_fixture()
