"""Small explicit invocation context for reusable Dataris operations."""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, TypeVar
from uuid import UUID, uuid4

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping

T = TypeVar("T")


@dataclass(frozen=True)
class ExecutionContext:
    """Correlation metadata for one call; not a domain execution record."""

    operation: str
    attempt_id: str = field(default_factory=lambda: str(uuid4()))
    correlation_id: str | None = None
    source_ref: str | None = None
    dataset_ref: str | None = None
    project_ref: str | None = None
    asset_ref: str | None = None
    metadata: Mapping[str, str | int | float | bool | None] = field(default_factory=dict)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if not self.operation.strip():
            raise ValueError("operation must not be empty")
        if str(UUID(self.attempt_id)) != self.attempt_id:
            raise ValueError("attempt_id must be a canonical lowercase UUID")
        if self.started_at.tzinfo is None or self.started_at.utcoffset() is None:
            raise ValueError("started_at must be timezone-aware")
        if any(not isinstance(key, str) for key in self.metadata):
            raise ValueError("metadata keys must be strings")

    def log_fields(self) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "operation": self.operation,
            "attempt_id": self.attempt_id,
            "started_at": self.started_at.astimezone(UTC).isoformat(),
        }
        for name in ("correlation_id", "source_ref", "dataset_ref", "project_ref", "asset_ref"):
            value = getattr(self, name)
            if value is not None:
                fields[name] = value
        # Metadata is intentionally opt-in, scalar-only, and must be sanitized by its caller.
        fields.update({f"meta_{key}": value for key, value in self.metadata.items()})
        return fields


@contextmanager
def operation_boundary(
    context: ExecutionContext,
    *,
    logger: logging.Logger | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Iterator[None]:
    """Log call lifecycle, propagate the original exception, and measure elapsed time."""
    selected_logger = logger or logging.getLogger("dataris.operation")
    fields = context.log_fields()
    started = clock()
    selected_logger.info(
        "operation started",
        extra={"dataris": {**fields, "event": "operation.started"}},
    )
    try:
        yield
    except Exception as error:
        diagnostic = getattr(error, "diagnostic", None)
        category = getattr(diagnostic, "category", type(error).__name__)
        selected_logger.error(
            "operation failed",
            extra={
                "dataris": {
                    **fields,
                    "event": "operation.failed",
                    "duration_seconds": max(0.0, clock() - started),
                    "error_type": type(error).__name__,
                    "error_category": category,
                }
            },
        )
        raise
    else:
        selected_logger.info(
            "operation completed",
            extra={
                "dataris": {
                    **fields,
                    "event": "operation.succeeded",
                    "duration_seconds": max(0.0, clock() - started),
                }
            },
        )
