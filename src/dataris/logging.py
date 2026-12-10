"""Explicit CLI-boundary logging configuration and safe formatters."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any, TextIO

_HANDLER_NAME = "dataris-cli"


class _UtcFormatter(logging.Formatter):
    converter = staticmethod(lambda timestamp: datetime.fromtimestamp(timestamp, UTC).timetuple())


class _StructuredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        values = getattr(record, "dataris", {})
        if not isinstance(values, dict):
            values = {}
        event = values.get("event", record.name)
        output: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": event,
            "message": record.getMessage(),
        }
        output.update(values)
        return json.dumps(output, ensure_ascii=False, separators=(",", ":"), default=str)


class _HumanFormatter(_UtcFormatter):
    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        values = getattr(record, "dataris", {})
        if not isinstance(values, dict):
            return base
        details = " ".join(f"{key}={value}" for key, value in values.items() if value is not None)
        return f"{base} {details}" if details else base


def configure_logging(
    *,
    level: str | int = "WARNING",
    json_output: bool = False,
    stream: TextIO | None = None,
) -> None:
    """Configure only the Dataris CLI logger; safe to invoke repeatedly."""
    normalized = logging.getLevelName(level.upper()) if isinstance(level, str) else level
    if not isinstance(normalized, int):
        raise ValueError(f"Unsupported logging level: {level}")
    target = logging.getLogger("dataris")
    owned_handlers = [
        handler
        for handler in tuple(target.handlers)
        if getattr(handler, "_dataris_cli_handler", False)
    ]
    if any(handler not in owned_handlers for handler in target.handlers):
        # Respect host application logging configuration (for example, Airflow).
        target.setLevel(normalized)
        return
    target.setLevel(normalized)
    target.propagate = False
    for handler in tuple(target.handlers):
        if getattr(handler, "_dataris_cli_handler", False):
            target.removeHandler(handler)
            handler.close()
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler._dataris_cli_handler = True  # type: ignore[attr-defined]
    handler.setLevel(normalized)
    handler.setFormatter(
        _StructuredFormatter()
        if json_output
        else _HumanFormatter("%(asctime)sZ %(levelname)s %(name)s %(message)s", "%Y-%m-%dT%H:%M:%S")
    )
    target.addHandler(handler)
