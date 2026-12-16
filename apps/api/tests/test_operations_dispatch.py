from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING
from urllib.error import HTTPError
from uuid import UUID

import pytest
from dataris_api import operations

if TYPE_CHECKING:
    from pathlib import Path


class Response:
    status = 200

    def __init__(self, value: dict[str, object]) -> None:
        self.value = value

    def __enter__(self) -> Response:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.value).encode()


def _request(password_file: Path) -> SimpleNamespace:
    settings = SimpleNamespace(
        airflow_api_origin="http://airflow-api-server:8080",
        airflow_username="admin",
        airflow_password_file=password_file,
    )
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))


def test_attempt_dag_run_id_is_stable_and_distinct_per_attempt() -> None:
    operation_id = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")

    assert operations._attempt_dag_run_id(operation_id, 3) == (
        "dataris_0c27ab6b53b74299b88526f537ec644b_attempt_3"
    )
    assert operations._attempt_dag_run_id(operation_id, 2) != operations._attempt_dag_run_id(
        operation_id, 3
    )
    with pytest.raises(ValueError, match="must be positive"):
        operations._attempt_dag_run_id(operation_id, 0)


def test_airflow_duplicate_dispatch_accepts_only_same_live_attempt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    password_file = tmp_path / "airflow-passwords.json"
    password_file.write_text('{"admin":"test-only"}', encoding="utf-8")
    operation_id = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    dag_run_id = operations._attempt_dag_run_id(operation_id, 3)
    requests: list[object] = []

    def open_url(request: object, timeout: int):
        requests.append(request)
        url = request.full_url
        if url.endswith("/auth/token"):
            return Response({"access_token": "test-token"})
        if url.endswith("/dagRuns"):
            raise HTTPError(url, 409, "already exists", None, None)
        return Response(
            {
                "dag_run_id": dag_run_id,
                "state": "running",
                "conf": {"operation_id": str(operation_id), "attempt": 3},
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", open_url)
    operations._airflow_submit(_request(password_file), dag_run_id, operation_id, 3)

    submission = json.loads(requests[1].data)
    assert submission["dag_run_id"] == dag_run_id
    assert submission["conf"] == {"operation_id": str(operation_id), "attempt": 3}
    assert len(requests) == 3


def test_airflow_duplicate_dispatch_never_clears_a_completed_attempt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    password_file = tmp_path / "airflow-passwords.json"
    password_file.write_text('{"admin":"test-only"}', encoding="utf-8")
    operation_id = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    dag_run_id = operations._attempt_dag_run_id(operation_id, 3)
    requests: list[object] = []

    def open_url(request: object, timeout: int):
        requests.append(request)
        url = request.full_url
        if url.endswith("/auth/token"):
            return Response({"access_token": "test-token"})
        if url.endswith("/dagRuns"):
            raise HTTPError(url, 409, "already exists", None, None)
        return Response(
            {
                "dag_run_id": dag_run_id,
                "state": "failed",
                "conf": {"operation_id": str(operation_id), "attempt": 3},
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", open_url)
    with pytest.raises(RuntimeError, match="Attempt-specific Airflow run already exists"):
        operations._airflow_submit(_request(password_file), dag_run_id, operation_id, 3)

    assert len(requests) == 3
    assert all(not request.full_url.endswith("/clear") for request in requests)
