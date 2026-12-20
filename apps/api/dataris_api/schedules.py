"""Project-scoped recurring acquisition schedule management."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from dataris.registry import acquisition_schedule_runs, acquisition_schedules

from .catalog import _authorized_project
from .operations import _edit

router = APIRouter(prefix="/api/v1")


class ScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)
    kind: str
    configuration: dict
    schedule_type: str
    schedule_value: str = Field(min_length=1, max_length=255)
    timezone: str = "UTC"
    enabled: bool = True

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.kind not in {"url", "api", "crawl"}:
            raise ValueError("Unsupported acquisition kind")
        if self.schedule_type not in {"once", "interval", "cron"}:
            raise ValueError("Unsupported schedule type")
        try:
            zone = ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError("Unknown timezone") from error
        if self.schedule_type == "once":
            datetime.fromisoformat(self.schedule_value).replace(tzinfo=zone)
        elif self.schedule_type == "interval":
            if not 60 <= int(self.schedule_value) <= 31_536_000:
                raise ValueError("Interval must be 60 seconds to one year")
        else:
            if len(self.schedule_value.split()) != 5:
                raise ValueError("Cron expression must have five fields")
            if not croniter.is_valid(self.schedule_value):
                raise ValueError("Cron expression is invalid")
        return self


def _next_run(body: ScheduleInput, after: datetime | None = None) -> datetime:
    zone = ZoneInfo(body.timezone)
    now = (after or datetime.now(UTC)).astimezone(zone)
    if body.schedule_type == "once":
        return datetime.fromisoformat(body.schedule_value).replace(tzinfo=zone).astimezone(UTC)
    if body.schedule_type == "interval":
        return now + timedelta(seconds=int(body.schedule_value))
    return croniter(body.schedule_value, now).get_next(datetime).astimezone(UTC)


def _auth(request: Request) -> None:
    request.app.state.authenticate_session(request)


router.dependencies.append(Depends(_auth))


def dispatch_due_schedules(engine, airflow_submit, *, now: datetime | None = None) -> int:
    """Claim due schedule ticks transactionally and submit their persisted operations."""
    from dataris.registry import application_operations

    instant = (now or datetime.now(UTC)).astimezone(UTC)
    dispatched = 0
    while True:
        with engine.begin() as connection:
            schedule = (
                connection.execute(
                    select(acquisition_schedules)
                    .where(
                        acquisition_schedules.c.enabled.is_(True),
                        acquisition_schedules.c.next_dispatch_at <= instant,
                    )
                    .order_by(acquisition_schedules.c.next_dispatch_at)
                    .with_for_update(skip_locked=True)
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if schedule is None:
                break
            scheduled_for = schedule["next_dispatch_at"]
            run_id = uuid4()
            connection.execute(
                acquisition_schedule_runs.insert().values(
                    id=run_id,
                    schedule_id=schedule["id"],
                    scheduled_for=scheduled_for,
                    status="queued",
                    claimed_at=instant,
                )
            )
            next_run = (
                None
                if schedule["schedule_type"] == "once"
                else _next_run(
                    ScheduleInput(
                        name=schedule["name"],
                        kind=schedule["kind"],
                        configuration=schedule["configuration"],
                        schedule_type=schedule["schedule_type"],
                        schedule_value=schedule["schedule_value"],
                        timezone=schedule["timezone"],
                    ),
                    after=scheduled_for,
                )
            )
            connection.execute(
                acquisition_schedules.update()
                .where(acquisition_schedules.c.id == schedule["id"])
                .values(
                    enabled=False if next_run is None else schedule["enabled"],
                    next_run_at=next_run,
                    next_dispatch_at=next_run,
                    updated_at=instant,
                )
            )
            active = connection.execute(
                select(func.count())
                .select_from(application_operations)
                .where(
                    application_operations.c.project_id == schedule["project_id"],
                    application_operations.c.status.in_(("queued", "running")),
                )
            ).scalar_one()
            if active:
                connection.execute(
                    acquisition_schedule_runs.update()
                    .where(acquisition_schedule_runs.c.id == run_id)
                    .values(status="skipped", failure={"reason": "overlap"})
                )
                continue
            operation_id = uuid4()
            run_name = f"dataris_{operation_id.hex}_attempt_1"
            config = dict(schedule["configuration"])
            if schedule["kind"] == "crawl":
                connection.execute(
                    acquisition_schedule_runs.update()
                    .where(acquisition_schedule_runs.c.id == run_id)
                    .values(status="skipped", failure={"reason": "crawl_security_gate_closed"})
                )
                continue
            connection.execute(
                application_operations.insert().values(
                    id=operation_id,
                    project_id=schedule["project_id"],
                    submitted_by=schedule["created_by"],
                    kind=schedule["kind"],
                    requested_url=config.get("url") or config.get("endpoint"),
                    source_id=config.get("source_id"),
                    dataset_id=config.get("dataset_id"),
                    request_configuration=config,
                    airflow_run_id=run_name,
                    status="queued",
                )
            )
            connection.execute(
                acquisition_schedule_runs.update()
                .where(acquisition_schedule_runs.c.id == run_id)
                .values(operation_id=operation_id)
            )
        try:
            airflow_submit(run_name, operation_id, 1, schedule["kind"])
            with engine.begin() as connection:
                connection.execute(
                    acquisition_schedule_runs.update()
                    .where(acquisition_schedule_runs.c.id == run_id)
                    .values(status="queued")
                )
            dispatched += 1
        except Exception as error:
            with engine.begin() as connection:
                connection.execute(
                    acquisition_schedule_runs.update()
                    .where(acquisition_schedule_runs.c.id == run_id)
                    .values(status="failed", failure={"reason": type(error).__name__})
                )
    return dispatched


@router.get("/workspaces/{workspace_id}/projects/{project_id}/schedules")
def list_schedules(workspace_id: UUID, project_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        rows = (
            connection.execute(
                select(acquisition_schedules)
                .where(acquisition_schedules.c.project_id == project_id)
                .order_by(acquisition_schedules.c.created_at.desc())
            )
            .mappings()
            .all()
        )
        result = []
        for row in rows:
            item = dict(row)
            item["id"] = str(item["id"])
            item["project_id"] = str(item["project_id"])
            result.append(item)
    return {"items": result}


@router.get("/workspaces/{workspace_id}/projects/{project_id}/schedules/{schedule_id}/history")
def schedule_history(workspace_id: UUID, project_id: UUID, schedule_id: UUID, request: Request):
    actor = request.state.session["user_id"]
    with request.app.state.engine.begin() as connection:
        _authorized_project(connection, actor, workspace_id, project_id)
        row = connection.execute(
            select(acquisition_schedules.c.id).where(
                acquisition_schedules.c.project_id == project_id,
                acquisition_schedules.c.id == schedule_id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(404, "Schedule not found")
        items = (
            connection.execute(
                select(acquisition_schedule_runs)
                .where(acquisition_schedule_runs.c.schedule_id == schedule_id)
                .order_by(acquisition_schedule_runs.c.created_at.desc())
                .limit(100)
            )
            .mappings()
            .all()
        )
    return {
        "items": [
            {
                **dict(item),
                "id": str(item["id"]),
                "operation_id": str(item["operation_id"]) if item["operation_id"] else None,
            }
            for item in items
        ]
    }


@router.post("/workspaces/{workspace_id}/projects/{project_id}/schedules", status_code=201)
def create_schedule(workspace_id: UUID, project_id: UUID, body: ScheduleInput, request: Request):
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    actor = request.state.session["user_id"]
    schedule_id = uuid4()
    next_run = _next_run(body)
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        connection.execute(
            acquisition_schedules.insert().values(
                id=schedule_id,
                project_id=project_id,
                created_by=actor,
                name=body.name,
                kind=body.kind,
                configuration=body.configuration,
                schedule_type=body.schedule_type,
                schedule_value=body.schedule_value,
                timezone=body.timezone,
                enabled=body.enabled,
                next_run_at=next_run,
                next_dispatch_at=next_run,
            )
        )
    return {"id": str(schedule_id), "next_run_at": next_run.isoformat()}


@router.put("/workspaces/{workspace_id}/projects/{project_id}/schedules/{schedule_id}")
def update_schedule(
    workspace_id: UUID, project_id: UUID, schedule_id: UUID, body: ScheduleInput, request: Request
):
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    actor = request.state.session["user_id"]
    next_run = _next_run(body)
    with request.app.state.engine.begin() as connection:
        _edit(connection, actor, workspace_id, project_id)
        result = connection.execute(
            acquisition_schedules.update()
            .where(
                acquisition_schedules.c.project_id == project_id,
                acquisition_schedules.c.id == schedule_id,
            )
            .values(
                name=body.name,
                kind=body.kind,
                configuration=body.configuration,
                schedule_type=body.schedule_type,
                schedule_value=body.schedule_value,
                timezone=body.timezone,
                enabled=body.enabled,
                next_run_at=next_run,
                next_dispatch_at=next_run,
                updated_at=datetime.now(UTC),
            )
        )
        if not result.rowcount:
            raise HTTPException(404, "Schedule not found")
    return {"id": str(schedule_id), "next_run_at": next_run.isoformat()}


@router.delete(
    "/workspaces/{workspace_id}/projects/{project_id}/schedules/{schedule_id}", status_code=204
)
def delete_schedule(workspace_id: UUID, project_id: UUID, schedule_id: UUID, request: Request):
    if not request.app.state.csrf_valid(request, request.state.session):
        raise HTTPException(403, "CSRF validation failed")
    with request.app.state.engine.begin() as connection:
        _edit(connection, request.state.session["user_id"], workspace_id, project_id)
        result = connection.execute(
            acquisition_schedules.delete().where(
                acquisition_schedules.c.project_id == project_id,
                acquisition_schedules.c.id == schedule_id,
            )
        )
        if not result.rowcount:
            raise HTTPException(404, "Schedule not found")
    return None
