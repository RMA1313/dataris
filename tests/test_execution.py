"""Tests for explicit operation context and CLI diagnostic logging."""

import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pytest

from dataris import cli
from dataris.execution import ExecutionContext, operation_boundary
from dataris.logging import configure_logging


def test_operation_boundary_logs_result_duration_and_preserves_exception(
    caplog: pytest.LogCaptureFixture,
) -> None:
    context = ExecutionContext(operation="synthetic", correlation_id="airflow-run-1")
    ticks = iter((10.0, 12.5))
    logger = logging.getLogger("test.operation")
    with (
        caplog.at_level(logging.INFO, logger="test.operation"),
        operation_boundary(context, logger=logger, clock=lambda: next(ticks)),
    ):
        pass
    event = caplog.records[-1].dataris
    assert event["event"] == "operation.succeeded"
    assert event["duration_seconds"] == 2.5
    assert event["correlation_id"] == "airflow-run-1"

    ticks = iter((20.0, 21.0))
    failure = ValueError("safe failure")
    with (
        pytest.raises(ValueError, match="safe failure") as raised,
        operation_boundary(context, logger=logger, clock=lambda: next(ticks)),
    ):
        raise failure
    assert raised.value is failure
    assert caplog.records[-1].dataris["error_type"] == "ValueError"


def test_json_logging_uses_utc_and_reconfiguration_has_one_handler() -> None:
    import io

    stream = io.StringIO()
    configure_logging(level="INFO", json_output=True, stream=stream)
    configure_logging(level="INFO", json_output=True, stream=stream)
    logger = logging.getLogger("dataris.test")
    logger.info("safe event", extra={"dataris": {"event": "test.event", "operation": "test"}})
    parsed = json.loads(stream.getvalue())
    assert parsed["level"] == "INFO"
    assert parsed["event"] == "test.event"
    assert datetime.fromisoformat(parsed["timestamp"]).utcoffset().total_seconds() == 0
    owned_handlers = [
        handler
        for handler in logging.getLogger("dataris").handlers
        if getattr(handler, "_dataris_cli_handler", False)
    ]
    assert len(owned_handlers) == 1


def test_configuration_respects_host_handlers() -> None:
    logger = logging.getLogger("dataris")
    existing_owned = [
        handler
        for handler in tuple(logger.handlers)
        if getattr(handler, "_dataris_cli_handler", False)
    ]
    host_handler = logging.NullHandler()
    logger.addHandler(host_handler)
    try:
        configure_logging(level="INFO")
        assert host_handler in logger.handlers
        owned = [
            handler
            for handler in logger.handlers
            if getattr(handler, "_dataris_cli_handler", False)
        ]
        assert owned == existing_owned
    finally:
        logger.removeHandler(host_handler)


def test_human_formatter_is_utc_and_contexts_are_independent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="INFO", stream=sys.stderr)
    logger = logging.getLogger("dataris.context")

    def record(name: str) -> tuple[str, str]:
        context = ExecutionContext(operation=name)
        with operation_boundary(context, logger=logger):
            return context.operation, context.attempt_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        contexts = list(pool.map(record, ("alpha", "beta")))
    assert contexts[0][0] == "alpha" and contexts[1][0] == "beta"
    assert contexts[0][1] != contexts[1][1]
    lines = capsys.readouterr().err.splitlines()
    assert all("event=operation." in line for line in lines)
    assert all("Z INFO dataris.context operation " in line for line in lines)


def test_safe_boundary_never_formats_exception_message(caplog: pytest.LogCaptureFixture) -> None:
    context = ExecutionContext(operation="synthetic", metadata={"credential_ref": "env:API_TOKEN"})
    logger = logging.getLogger("test.secret")
    with (
        caplog.at_level(logging.ERROR, logger="test.secret"),
        pytest.raises(RuntimeError, match="synthetic-password-and-token"),
        operation_boundary(context, logger=logger),
    ):
        raise RuntimeError("synthetic-password-and-token")
    assert "synthetic-password-and-token" not in caplog.text
    assert "API_TOKEN_VALUE" not in caplog.text


def test_context_rejects_naive_start_time() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        ExecutionContext(operation="synthetic", started_at=datetime(2024, 1, 1))


def test_cli_json_diagnostics_are_separate_from_validation_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    identity = "https://dataris.invalid/schemas/identity.schema.json"
    document = tmp_path / "identity.json"
    document.write_text(
        '{"contract_version":"1.0","id":"01890f3e-7b2c-7abc-8def-0123456789ab","kind":"dataset"}',
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "dataris",
            "--log-json",
            "--log-level",
            "INFO",
            "validate",
            "--schema",
            identity,
            "--file",
            str(document),
        ],
    )
    assert cli.main() == 0
    captured = capsys.readouterr()
    assert captured.out == f"Valid: {identity}\n"
    assert [json.loads(line)["event"] for line in captured.err.splitlines()] == [
        "operation.started",
        "operation.succeeded",
    ]
