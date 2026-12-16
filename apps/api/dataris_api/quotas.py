"""Transactional project storage quota and reservation accounting."""

from __future__ import annotations

import os
import socket
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import distinct, func, select

from dataris.registry import project_storage_quotas, project_storage_reservations


def usage(connection, project_id: UUID) -> dict[str, int | None]:
    quota = (
        connection.execute(
            select(project_storage_quotas).where(project_storage_quotas.c.project_id == project_id)
        )
        .mappings()
        .one_or_none()
    )
    committed = connection.execute(
        select(
            func.coalesce(func.sum(distinct(project_storage_reservations.c.actual_bytes)), 0)
        ).where(
            project_storage_reservations.c.project_id == project_id,
            project_storage_reservations.c.state == "committed",
        )
    ).scalar_one()
    reserved = connection.execute(
        select(func.coalesce(func.sum(project_storage_reservations.c.reserved_bytes), 0)).where(
            project_storage_reservations.c.project_id == project_id,
            project_storage_reservations.c.state == "active",
        )
    ).scalar_one()
    maximum = quota["quota_bytes"] if quota else None
    return {
        "quota_bytes": maximum,
        "committed_bytes": committed,
        "reserved_bytes": reserved,
        "available_bytes": None if maximum is None else max(0, maximum - committed - reserved),
        "operation_limit_bytes": quota["operation_limit_bytes"] if quota else None,
        "temporary_limit_bytes": quota["temporary_limit_bytes"] if quota else None,
    }


def reserve(connection, project_id: UUID, operation_id: str, purpose: str, amount: int) -> UUID:
    if amount < 0:
        raise HTTPException(422, "Reservation size must be non-negative")
    quota = (
        connection.execute(
            select(project_storage_quotas)
            .where(project_storage_quotas.c.project_id == project_id)
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if quota is None:
        raise HTTPException(409, "Project storage quota is not configured")
    limit = (
        quota["temporary_limit_bytes"]
        if purpose == "temporary_workspace"
        else quota["operation_limit_bytes"]
    )
    if amount > min(limit, quota["quota_bytes"]):
        raise HTTPException(413, "Operation exceeds its configured byte limit")
    prior = (
        connection.execute(
            select(project_storage_reservations)
            .where(
                project_storage_reservations.c.project_id == project_id,
                project_storage_reservations.c.operation_id == operation_id,
            )
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if prior:
        if prior["purpose"] != purpose or prior["reserved_bytes"] != amount:
            raise HTTPException(409, "Operation identity is already reserved with different limits")
        if prior["state"] == "released":
            connection.execute(
                project_storage_reservations.update()
                .where(project_storage_reservations.c.id == prior["id"])
                .values(state="active", actual_bytes=None, updated_at=func.now())
            )
        return prior["id"]
    current = usage(connection, project_id)
    if current["available_bytes"] is not None and amount > current["available_bytes"]:
        raise HTTPException(413, "Project storage quota would be exceeded")
    identity = uuid4()
    connection.execute(
        project_storage_reservations.insert().values(
            id=identity,
            project_id=project_id,
            operation_id=operation_id,
            purpose=purpose,
            reserved_bytes=amount,
            state="active",
            owner_pid=os.getpid(),
            owner_host=socket.gethostname(),
        )
    )
    return identity


def extend(connection, reservation_id: UUID, amount: int) -> None:
    project_id = connection.execute(
        select(project_storage_reservations.c.project_id).where(
            project_storage_reservations.c.id == reservation_id
        )
    ).scalar_one_or_none()
    if project_id is None:
        raise HTTPException(404, "Storage reservation not found")
    quota = (
        connection.execute(
            select(project_storage_quotas)
            .where(project_storage_quotas.c.project_id == project_id)
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if quota is None:
        raise HTTPException(409, "Project storage quota is not configured")
    row = (
        connection.execute(
            select(project_storage_reservations)
            .where(project_storage_reservations.c.id == reservation_id)
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if row is None or row["state"] != "active":
        raise HTTPException(409, "Storage reservation is no longer active")
    limit = (
        quota["temporary_limit_bytes"]
        if row["purpose"] == "temporary_workspace"
        else quota["operation_limit_bytes"]
    )
    next_amount = row["reserved_bytes"] + amount
    current = usage(connection, row["project_id"])
    if next_amount > limit or next_amount > current["available_bytes"] + row["reserved_bytes"]:
        raise HTTPException(413, "Project storage quota would be exceeded")
    connection.execute(
        project_storage_reservations.update()
        .where(project_storage_reservations.c.id == reservation_id)
        .values(reserved_bytes=next_amount, updated_at=func.now())
    )


def settle(
    connection,
    reservation_id: UUID,
    actual_bytes: int,
    *,
    commit: bool,
    asset_id: UUID | None = None,
) -> None:
    project_id = connection.execute(
        select(project_storage_reservations.c.project_id).where(
            project_storage_reservations.c.id == reservation_id
        )
    ).scalar_one_or_none()
    if project_id is None:
        raise HTTPException(404, "Storage reservation not found")
    connection.execute(
        select(project_storage_quotas.c.project_id)
        .where(project_storage_quotas.c.project_id == project_id)
        .with_for_update()
    ).scalar_one()
    row = (
        connection.execute(
            select(project_storage_reservations)
            .where(project_storage_reservations.c.id == reservation_id)
            .with_for_update()
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise HTTPException(404, "Storage reservation not found")
    if row["state"] == "committed":
        if row["actual_bytes"] != actual_bytes or row["asset_id"] != asset_id:
            raise HTTPException(409, "Committed operation byte count changed")
        return
    if row["state"] != "active":
        return
    if actual_bytes < 0 or actual_bytes > row["reserved_bytes"]:
        raise HTTPException(413, "Operation exceeded its reserved byte budget")
    connection.execute(
        project_storage_reservations.update()
        .where(project_storage_reservations.c.id == reservation_id)
        .values(
            actual_bytes=actual_bytes if commit else None,
            asset_id=asset_id if commit else None,
            state="committed" if commit else "released",
        )
    )
