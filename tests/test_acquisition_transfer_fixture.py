from __future__ import annotations

import hashlib
import threading

import httpx
import pytest

from scripts.acquisition_transfer_fixture import AcquisitionTransferFixture


def get(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    response = httpx.get(url, headers=headers, timeout=1)
    return response.status_code, dict(response.headers), response.content


def test_full_integrity_range_if_range_failure_reset_and_cleanup() -> None:
    with AcquisitionTransferFixture(timeout=1) as fixture:
        status, headers, body = get(fixture.url)
        assert status == 200 and body == fixture.content
        assert hashlib.sha256(body).hexdigest() == fixture.sha256
        assert headers["etag"] == fixture.etag
        offset = 12345
        status, headers, body = get(
            fixture.url, {"Range": f"bytes={offset}-", "If-Range": fixture.etag}
        )
        assert status == 206 and body == fixture.content[offset:]
        assert (
            headers["content-range"]
            == f"bytes {offset}-{len(fixture.content) - 1}/{len(fixture.content)}"
        )
        fixture.configure(failures=1)
        assert get(fixture.url)[0] == 503
        assert get(fixture.url)[2] == fixture.content
        assert [item.status for item in fixture.history] == [200, 206, 503, 200]
        assert fixture.history[1].range_header == f"bytes={offset}-"
        assert fixture.history[1].if_range == fixture.etag
        fixture.reset()
        assert fixture.history == ()
        assert get(fixture.url)[2] == fixture.content


def test_interrupted_transfer_can_continue_with_range() -> None:
    with AcquisitionTransferFixture(timeout=1) as fixture:
        offset = 8192
        fixture.configure(interrupt_at=offset)
        with pytest.raises(httpx.RemoteProtocolError):
            response = httpx.get(fixture.url, timeout=1)
            _ = response.content
        assert fixture.history[0].transferred_bytes == offset
        fixture.configure()
        status, _, tail = get(fixture.url, {"Range": f"bytes={offset}-", "If-Range": fixture.etag})
        assert status == 206
        assert fixture.content[:offset] + tail == fixture.content
        assert fixture.history[-1].transferred_bytes == len(fixture.content) - offset


def test_pause_release_barriers_and_bounded_waits() -> None:
    with AcquisitionTransferFixture(timeout=0.2) as fixture:
        fixture.pause()
        results: list[bytes] = []
        worker = threading.Thread(target=lambda: results.append(get(fixture.url)[2]))
        worker.start()
        assert fixture.wait_started(0.5)
        assert not fixture.wait_progress(0.05)
        fixture.release()
        assert fixture.wait_progress(0.5)
        worker.join(1)
        assert not worker.is_alive()
        assert results == [fixture.content]
    with AcquisitionTransferFixture(timeout=0.05) as fixture:
        assert not fixture.wait_started(0.01)
