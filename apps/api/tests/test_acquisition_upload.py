"""Focused application acquisition boundary checks."""

from __future__ import annotations

import uuid

import pytest
from dataris_api.acquisition import MAX_REQUEST_BYTES, MAX_UPLOAD_BYTES, _safe_filename
from dataris_api.config import ApplicationSettings
from dataris_api.main import create_app
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("supplied", "expected"),
    [
        ("../../escape.csv", "escape.csv"),
        ("C:\\temp\\data.csv", "data.csv"),
        ("..", "upload.bin"),
        ("bad name?.csv", "bad_name_.csv"),
    ],
)
def test_upload_filename_is_confined_and_portable(supplied: str, expected: str) -> None:
    assert _safe_filename(supplied) == expected


def test_upload_limits_fit_documented_form_overhead() -> None:
    assert MAX_UPLOAD_BYTES == 100_000_000
    assert MAX_REQUEST_BYTES > MAX_UPLOAD_BYTES
    assert MAX_REQUEST_BYTES - MAX_UPLOAD_BYTES <= 1_000_000


def test_upload_route_requires_authenticated_application_session() -> None:
    app = create_app(ApplicationSettings(None))
    path = f"/api/v1/workspaces/{uuid.uuid4()}/projects/{uuid.uuid4()}/acquisitions/upload"
    with TestClient(app) as client:
        response = client.post(
            path,
            data={"dataset_id": str(uuid.uuid4())},
            files={"file": ("tiny.csv", b"a,b\n1,2\n")},
        )
    assert response.status_code == 503


def test_upload_route_uses_fastapi_sync_worker_boundary() -> None:
    from dataris_api.acquisition import upload_asset

    assert not __import__("inspect").iscoroutinefunction(upload_asset)
