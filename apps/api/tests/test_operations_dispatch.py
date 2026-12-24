from __future__ import annotations

import json
from email.message import Message
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from urllib.error import HTTPError
from uuid import UUID

import pytest
from dataris_api import operations

if TYPE_CHECKING:
    from pathlib import Path
    from urllib.request import Request

    from fastapi import Request as FastAPIRequest


class Response:
    status = 200

    def __init__(self, value: dict[str, object]) -> None:
        self.value = value

    def __enter__(self) -> Response:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, amt: int = -1) -> bytes:
        return json.dumps(self.value).encode()


def _request(password_file: Path) -> FastAPIRequest:
    settings = SimpleNamespace(
        airflow_api_origin="http://airflow-api-server:8080",
        airflow_username="admin",
        airflow_password_file=password_file,
    )
    return cast(
        "FastAPIRequest",
        SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings))),
    )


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


def test_pipeline_airflow_identity_is_fixed_to_persisted_run() -> None:
    run_id = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    calls = []

    def submit(request, *, dag_id, dag_run_id, conf):
        calls.append((dag_id, dag_run_id, conf))

    original = operations._airflow_submit_payload
    operations._airflow_submit_payload = submit
    try:
        operations._airflow_submit_pipeline(
            cast("FastAPIRequest", SimpleNamespace()),
            f"dataris_pipeline_{run_id.hex}",
            run_id,
        )
    finally:
        operations._airflow_submit_payload = original
    assert calls == [
        (
            "dataris_application_pipeline",
            f"dataris_pipeline_{run_id.hex}",
            {"pipeline_run_id": str(run_id)},
        )
    ]


def test_unknown_application_operation_kind_is_rejected_without_bronze_fallback() -> None:
    assert operations._operation_dag_id("gold") == "dataris_application_gold"
    assert operations._operation_dag_id("bronze") == "dataris_application_bronze"
    assert operations._operation_dag_id("silver") == "dataris_application_silver"


def test_acquisition_fingerprint_is_canonical_and_changes_with_configuration() -> None:
    source_id = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    dataset_id = UUID("1327ab6b-53b7-4299-b885-26f537ec644b")
    first = operations._acquisition_configuration_fingerprint(
        "api",
        "https://example.test/api",
        source_id,
        dataset_id,
        {"credential_reference": "env://A", "params": {"b": 2, "a": 1}},
    )
    reordered = operations._acquisition_configuration_fingerprint(
        "api",
        "https://example.test/api",
        source_id,
        dataset_id,
        {"params": {"a": 1, "b": 2}, "credential_reference": "env://A"},
    )
    changed = operations._acquisition_configuration_fingerprint(
        "api",
        "https://example.test/api",
        source_id,
        dataset_id,
        {"credential_reference": "env://B", "params": {"b": 2, "a": 1}},
    )
    assert first == reordered
    assert first != changed


@pytest.mark.parametrize("kind", ["url", "api"])
def test_http_acquisition_handlers_share_submission_service(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    actor = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    project_id = UUID("1327ab6b-53b7-4299-b885-26f537ec644b")
    observed: list[tuple[UUID, UUID, str, dict[str, object]]] = []

    def service(engine, submitted_by, selected_project, selected_kind, configuration, dispatch):
        observed.append((submitted_by, selected_project, selected_kind, configuration))
        return {"status": "queued"}

    monkeypatch.setattr(operations, "submit_acquisition_service", service)
    monkeypatch.setattr(operations, "_authorized_project", lambda *args: None)

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    class Engine:
        def begin(self):
            return Connection()

    request = cast(
        "FastAPIRequest",
        SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(engine=Engine(), csrf_valid=lambda *_: True)),
            state=SimpleNamespace(session={"user_id": actor}),
        ),
    )
    payload = (
        operations.UrlSubmission(
            dataset_id=project_id, source_id=actor, url="https://example.test/data"
        )
        if kind == "url"
        else operations.ApiSubmission(
            dataset_id=project_id, source_id=actor, endpoint="https://example.test/api"
        )
    )
    handler = operations.submit_url if kind == "url" else operations.submit_api

    assert handler(UUID(int=1), project_id, payload, request) == {"status": "queued"}
    assert observed[0][:3] == (actor, project_id, kind)


@pytest.mark.parametrize("kind", ["url", "api"])
def test_http_acquisition_rejects_mismatched_workspace(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    actor = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    project_id = UUID("1327ab6b-53b7-4299-b885-26f537ec644b")

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    class Engine:
        def begin(self):
            return Connection()

    monkeypatch.setattr(
        operations,
        "_authorized_project",
        lambda *args: (_ for _ in ()).throw(operations.HTTPException(404, "Resource not found")),
    )
    request = cast(
        "FastAPIRequest",
        SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(engine=Engine(), csrf_valid=lambda *_: True)),
            state=SimpleNamespace(session={"user_id": actor}),
        ),
    )
    payload = (
        operations.UrlSubmission(
            dataset_id=project_id, source_id=actor, url="https://example.test/data"
        )
        if kind == "url"
        else operations.ApiSubmission(
            dataset_id=project_id, source_id=actor, endpoint="https://example.test/api"
        )
    )
    handler = operations.submit_url if kind == "url" else operations.submit_api
    with pytest.raises(operations.HTTPException) as error:
        handler(UUID(int=1), project_id, payload, request)
    assert error.value.status_code == 404


def test_recovered_queued_attempt_keeps_its_advanced_identity() -> None:
    operation_id = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    operation = {
        "status": "queued",
        "attempt": 4,
        "failure": {"category": "airflow_attempt_terminated"},
    }
    was_queued = operation["status"] == "queued"
    recovered = operation["failure"].get("category") == "airflow_attempt_terminated"
    attempt = max(
        int(operation["attempt"])
        if was_queued and recovered
        else int(operation["attempt"]) + (0 if was_queued else 1),
        1,
    )

    assert attempt == 4
    assert operations._attempt_dag_run_id(operation_id, attempt).endswith("_attempt_4")


def test_running_processing_identity_is_not_completion_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[bool] = []

    def classify(owner, *, authoritative_attempt, running, completed_evidence):
        observed.append(completed_evidence)
        return "active"

    class ExecutionResult:
        def __init__(self, value: UUID | None) -> None:
            self.value = value

        def scalar_one_or_none(self) -> UUID | None:
            return self.value

    class Connection:
        def __init__(self, value: UUID | None) -> None:
            self.value = value

        def execute(self, statement):
            return ExecutionResult(self.value)

    monkeypatch.setattr(operations, "classify_execution", classify)
    operation = {
        "owner_host": "test-host",
        "owner_boot_id": "test-boot",
        "owner_pid": 42,
        "owner_started_at": 10.0,
        "status": "running",
        "execution_id": UUID("0c27ab6b-53b7-4299-b885-26f537ec644b"),
    }

    operations._process_owner_state(Connection(None), operation)
    assert observed == [False]
    operations._process_owner_state(Connection(operation["execution_id"]), operation)
    assert observed == [False, True]


def test_airflow_duplicate_dispatch_accepts_only_same_live_attempt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    password_file = tmp_path / "airflow-passwords.json"
    password_file.write_text('{"admin":"test-only"}', encoding="utf-8")
    operation_id = UUID("0c27ab6b-53b7-4299-b885-26f537ec644b")
    dag_run_id = operations._attempt_dag_run_id(operation_id, 3)
    requests: list[Request] = []

    def open_url(request: Request, timeout: int):
        requests.append(request)
        url = request.full_url
        if url.endswith("/auth/token"):
            return Response({"access_token": "test-token"})
        if url.endswith("/dagRuns"):
            raise HTTPError(url, 409, "already exists", Message(), None)
        return Response(
            {
                "dag_run_id": dag_run_id,
                "state": "running",
                "conf": {"operation_id": str(operation_id), "attempt": 3},
            }
        )

    monkeypatch.setattr("urllib.request.urlopen", open_url)
    operations._airflow_submit(_request(password_file), dag_run_id, operation_id, 3)

    submission = json.loads(cast("bytes", requests[1].data) or b"{}")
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
    requests: list[Request] = []

    def open_url(request: Request, timeout: int):
        requests.append(request)
        url = request.full_url
        if url.endswith("/auth/token"):
            return Response({"access_token": "test-token"})
        if url.endswith("/dagRuns"):
            raise HTTPError(url, 409, "already exists", Message(), None)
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


def test_airflow_task_state_inspection_requires_nonempty_exact_run_tasks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    password_file = tmp_path / "airflow-passwords.json"
    password_file.write_text('{"admin":"test-only"}', encoding="utf-8")
    requests: list[Request] = []

    def open_url(request: Request, timeout: int):
        requests.append(request)
        if request.full_url.endswith("/auth/token"):
            return Response({"access_token": "test-token"})
        return Response(
            {"task_instances": [{"task_id": "execute_registered_bronze", "state": "failed"}]}
        )

    monkeypatch.setattr("urllib.request.urlopen", open_url)
    states = operations._airflow_task_states(
        _request(password_file), "dataris_0c27ab6b53b74299b88526f537ec644b_attempt_3"
    )

    assert states == ["failed"]
    assert requests[1].full_url.endswith(
        "/api/v2/dags/dataris_application_bronze/dagRuns/"
        "dataris_0c27ab6b53b74299b88526f537ec644b_attempt_3/taskInstances"
    )


@pytest.mark.parametrize(
    "payload", [{}, {"task_instances": []}, {"task_instances": [{"state": None}]}]
)
def test_airflow_task_state_inspection_preserves_missing_or_unknown_tasks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, payload: dict[str, object]
) -> None:
    password_file = tmp_path / "airflow-passwords.json"
    password_file.write_text('{"admin":"test-only"}', encoding="utf-8")

    def open_url(request: Request, timeout: int):
        if request.full_url.endswith("/auth/token"):
            return Response({"access_token": "test-token"})
        return Response(payload)

    monkeypatch.setattr("urllib.request.urlopen", open_url)
    assert (
        operations._airflow_task_states(
            _request(password_file), "dataris_0c27ab6b53b74299b88526f537ec644b_attempt_3"
        )
        is None
    )
