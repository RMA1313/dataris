"""PostgreSQL regressions for organizational units and team leadership."""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import assignments, permissions, role_permissions, roles
from dataris_api.identity import (
    audit_events,
    identity_metadata,
    memberships,
    organizational_unit_memberships,
    organizational_units,
    organizations,
    people,
    team_memberships,
    users,
)
from dataris_api.organizations import router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def organization_context() -> Iterator[tuple[Engine, TestClient, uuid.UUID, list[uuid.UUID]]]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"organization_team_test_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = type(identity_metadata)()
    for table in identity_metadata.sorted_tables:
        table.to_metadata(metadata, schema=schema)
    metadata.create_all(engine)
    db = engine.execution_options(schema_translate_map={None: schema})
    actor_ids = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]
    organization_id = uuid.uuid4()
    now = datetime.now(UTC)
    with db.begin() as connection:
        for index, actor_id in enumerate(actor_ids):
            connection.execute(
                users.insert().values(
                    id=actor_id,
                    issuer="https://id.example",
                    subject=f"unit-team-{actor_id}",
                    display_name=f"Actor {index}",
                    created_at=now,
                    updated_at=now,
                )
            )
        connection.execute(
            organizations.insert().values(
                id=organization_id,
                code="units-teams",
                display_name="Units and Teams",
                organization_type="other",
                created_by=actor_ids[0],
                created_at=now,
                updated_at=now,
            )
        )
        for index, actor_id in enumerate(actor_ids):
            person_id = uuid.uuid4()
            connection.execute(
                people.insert().values(
                    id=person_id,
                    application_user_id=actor_id,
                    display_name=f"Member {index}",
                    created_by=actor_id,
                    created_at=now,
                    updated_at=now,
                )
            )
            connection.execute(
                memberships.insert().values(
                    id=actor_id,
                    organization_id=organization_id,
                    person_id=person_id,
                    status="active",
                    membership_type="employee",
                    created_by=actor_id,
                    created_at=now,
                    updated_at=now,
                )
            )
        role_id = uuid.uuid4()
        connection.execute(
            roles.insert().values(
                id=role_id,
                name="structure_admin",
                organization_id=organization_id,
                scope_type="organization",
                status="active",
                revision=1,
            )
        )
        for permission_name in (
            "organization:members:manage",
            "organization:members:read",
            "organization:read",
        ):
            permission_id = uuid.uuid4()
            connection.execute(
                permissions.insert().values(
                    id=permission_id,
                    name=permission_name,
                    delegable=False,
                    restricted=False,
                )
            )
            connection.execute(
                role_permissions.insert().values(role_id=role_id, permission_id=permission_id)
            )
        connection.execute(
            assignments.insert().values(
                id=uuid.uuid4(),
                user_id=actor_ids[0],
                role_id=role_id,
                scope_type="organization",
                scope_id=str(organization_id),
                created_at=now,
            )
        )

    app = FastAPI()
    app.state.engine = db

    def authenticate(request):
        request.state.session = {"user_id": uuid.UUID(request.cookies["actor"])}

    app.state.authenticate_session = authenticate
    app.include_router(router)
    client = TestClient(app)
    client.cookies.set("actor", str(actor_ids[0]))
    try:
        yield db, client, organization_id, actor_ids
    finally:
        client.close()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_units_and_teams_api_vertical_slice_and_lead_replacement(
    organization_context: tuple[Engine, TestClient, uuid.UUID, list[uuid.UUID]],
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}"

    created_unit = client.post(f"{base}/units", json={"code": "research", "name": "Research"})
    assert created_unit.status_code == 201, created_unit.text
    unit_id = uuid.UUID(created_unit.json()["id"])
    retrieved_unit = client.get(f"{base}/units/{unit_id}")
    assert retrieved_unit.status_code == 200
    assert retrieved_unit.json()["name"] == "Research"
    updated_unit = client.patch(
        f"{base}/units/{unit_id}",
        json={"name": "Applied Research", "revision": retrieved_unit.json()["updated_at"]},
    )
    assert updated_unit.status_code == 200, updated_unit.text
    assert updated_unit.json()["name"] == "Applied Research"

    created_team = client.post(
        f"{base}/teams",
        json={
            "code": "lab",
            "name": "Research Lab",
            "category": "research",
            "unit_id": str(unit_id),
        },
    )
    assert created_team.status_code == 201, created_team.text
    team_id = uuid.UUID(created_team.json()["id"])
    assert client.get(f"{base}/teams/{team_id}").json()["name"] == "Research Lab"
    for actor_id in actor_ids:
        added = client.post(
            f"{base}/teams/{team_id}/members",
            params={
                "membership_id": str(actor_id),
                "responsibility": "lead" if actor_id == actor_ids[0] else "member",
            },
        )
        assert added.status_code == 201, added.text
    promoted = client.patch(
        f"{base}/teams/{team_id}/members/{actor_ids[1]}",
        params={"responsibility": "lead"},
    )
    assert promoted.status_code == 200, promoted.text

    current = client.get(f"{base}/teams/{team_id}/members").json()
    current_by_membership = {uuid.UUID(row["membership_id"]): row for row in current}
    assert current_by_membership[actor_ids[1]]["responsibility"] == "lead"
    assert current_by_membership[actor_ids[0]]["responsibility"] == "member"
    with engine.connect() as connection:
        persisted = connection.execute(
            select(
                team_memberships.c.membership_id,
                team_memberships.c.responsibility,
                team_memberships.c.status,
            )
            .where(team_memberships.c.team_id == team_id)
            .order_by(team_memberships.c.membership_id)
        ).all()
    assert {(row.membership_id, row.responsibility, row.status) for row in persisted} == {
        (actor_ids[0], "member", "active"),
        (actor_ids[1], "lead", "active"),
        (actor_ids[2], "member", "active"),
    }


def test_unit_hierarchy_rejects_cycles_and_stale_revision(
    organization_context: tuple[Engine, TestClient, uuid.UUID, list[uuid.UUID]],
) -> None:
    engine, client, organization_id, _ = organization_context
    base = f"/api/v1/organizations/{organization_id}/units"
    roots = [
        client.post(base, json={"code": f"root-{index}", "name": f"Root {index}"}).json()
        for index in range(2)
    ]
    first, second = (uuid.UUID(row["id"]) for row in roots)
    nested = client.post(
        base,
        json={"code": "child", "name": "Child", "parent_id": str(first)},
    )
    assert nested.status_code == 201, nested.text
    child_id = uuid.UUID(nested.json()["id"])
    leaf = client.post(
        base,
        json={"code": "leaf", "name": "Leaf", "parent_id": str(child_id)},
    )
    assert leaf.status_code == 201, leaf.text
    hierarchy = client.get(f"{base}/hierarchy")
    assert hierarchy.status_code == 200, hierarchy.text
    assert len(hierarchy.json()) == 2
    assert hierarchy.json()[0]["children"][0]["children"][0]["name"] == "Leaf"

    first_revision = client.get(f"{base}/{first}").json()["updated_at"]
    self_parent = client.patch(
        f"{base}/{first}", json={"parent_id": str(first), "revision": first_revision}
    )
    assert self_parent.status_code == 409
    move_first = client.patch(
        f"{base}/{first}", json={"parent_id": str(second), "revision": first_revision}
    )
    assert move_first.status_code == 200, move_first.text
    move_second = client.patch(
        f"{base}/{second}",
        json={
            "parent_id": str(first),
            "revision": client.get(f"{base}/{second}").json()["updated_at"],
        },
    )
    assert move_second.status_code == 409
    stale = client.patch(f"{base}/{first}", json={"name": "Stale", "revision": first_revision})
    assert stale.status_code == 409
    with engine.connect() as connection:
        rows = connection.execute(
            select(organizational_units.c.id, organizational_units.c.parent_id).where(
                organizational_units.c.organization_id == organization_id
            )
        ).all()
    parents = {row.id: row.parent_id for row in rows}
    assert parents[first] == second
    assert parents[second] is None


def test_primary_placement_transfer_preserves_history_and_additional_roles(
    organization_context: tuple[Engine, TestClient, uuid.UUID, list[uuid.UUID]],
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}/units"
    unit_ids = []
    for code in ("primary", "secondary", "responsibility"):
        response = client.post(base, json={"code": code, "name": code.title()})
        assert response.status_code == 201, response.text
        unit_ids.append(uuid.UUID(response.json()["id"]))
    primary_unit, secondary_unit, responsibility_unit = unit_ids
    placed = client.post(
        f"{base}/{primary_unit}/placements",
        json={"membership_id": str(actor_ids[1]), "is_primary": True},
    )
    assert placed.status_code == 201, placed.text
    additional = client.post(
        f"{base}/{responsibility_unit}/placements",
        json={
            "membership_id": str(actor_ids[1]),
            "is_primary": False,
            "responsibility": "reviewer",
        },
    )
    assert additional.status_code == 201, additional.text
    transferred = client.post(
        f"/api/v1/organizations/{organization_id}/placements/transfer",
        json={
            "membership_id": str(actor_ids[1]),
            "destination_unit_id": str(secondary_unit),
            "reason": "reassignment",
        },
    )
    assert transferred.status_code == 200, transferred.text
    stale_transfer = client.post(
        f"/api/v1/organizations/{organization_id}/placements/transfer",
        json={
            "membership_id": str(actor_ids[1]),
            "destination_unit_id": str(primary_unit),
            "revision": placed.json()["starts_on"],
        },
    )
    assert stale_transfer.status_code == 409
    with engine.connect() as connection:
        rows = connection.execute(
            select(
                organizational_unit_memberships.c.unit_id,
                organizational_unit_memberships.c.is_primary,
                organizational_unit_memberships.c.responsibility,
                organizational_unit_memberships.c.status,
            ).where(organizational_unit_memberships.c.membership_id == actor_ids[1])
        ).all()
    assert sum(row.is_primary and row.status == "active" for row in rows) == 1
    assert sum(row.is_primary and row.status == "ended" for row in rows) == 1
    assert any(
        row.unit_id == responsibility_unit
        and not row.is_primary
        and row.responsibility == "reviewer"
        and row.status == "active"
        for row in rows
    )
    archived = client.post(f"{base}/{responsibility_unit}/archive")
    assert archived.status_code == 409
    assert client.get(f"{base}/{responsibility_unit}").json()["status"] == "active"


def test_team_participation_duplicate_conflict_and_historical_rejoin(
    organization_context: tuple[Engine, TestClient, uuid.UUID, list[uuid.UUID]],
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}"
    created = client.post(
        f"{base}/teams", json={"code": "participation", "name": "Participation", "category": "test"}
    )
    assert created.status_code == 201, created.text
    team_id = uuid.UUID(created.json()["id"])
    member_id = actor_ids[1]

    added = client.post(f"{base}/teams/{team_id}/members", params={"membership_id": str(member_id)})
    assert added.status_code == 201, added.text
    duplicate = client.post(
        f"{base}/teams/{team_id}/members",
        params={"membership_id": str(member_id), "responsibility": "lead"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Active team membership already exists"}
    with engine.connect() as connection:
        active = (
            connection.execute(
                select(team_memberships).where(
                    team_memberships.c.team_id == team_id,
                    team_memberships.c.membership_id == member_id,
                    team_memberships.c.status == "active",
                )
            )
            .mappings()
            .all()
        )
    assert len(active) == 1
    assert active[0]["id"] == uuid.UUID(added.json()["id"])
    assert active[0]["responsibility"] == "member"

    unauthorized = TestClient(client.app)
    unauthorized.cookies.set("actor", str(member_id))
    try:
        denied = unauthorized.post(
            f"{base}/teams/{team_id}/members", params={"membership_id": str(member_id)}
        )
    finally:
        unauthorized.close()
    assert denied.status_code == 403

    ended = client.delete(f"{base}/teams/{team_id}/members/{member_id}")
    assert ended.status_code == 204, ended.text
    rejoined = client.post(
        f"{base}/teams/{team_id}/members", params={"membership_id": str(member_id)}
    )
    assert rejoined.status_code == 201, rejoined.text
    with engine.connect() as connection:
        history = (
            connection.execute(
                select(team_memberships)
                .where(
                    team_memberships.c.team_id == team_id,
                    team_memberships.c.membership_id == member_id,
                )
                .order_by(team_memberships.c.created_at)
            )
            .mappings()
            .all()
        )
    assert len(history) == 2
    assert {row["status"] for row in history} == {"ended", "active"}
    assert {row["id"] for row in history} == {
        uuid.UUID(added.json()["id"]),
        uuid.UUID(rejoined.json()["id"]),
    }


@pytest.mark.parametrize("_run", range(3))
def test_competing_team_lead_replacements_keep_all_participants_active(
    _run: int,
    organization_context: tuple[Engine, TestClient, uuid.UUID, list[uuid.UUID]],
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}"
    team_response = client.post(
        f"{base}/teams", json={"code": "race", "name": "Race", "category": "test"}
    )
    assert team_response.status_code == 201, team_response.text
    team_id = uuid.UUID(team_response.json()["id"])
    for index, membership_id in enumerate(actor_ids):
        response = client.post(
            f"{base}/teams/{team_id}/members",
            params={
                "membership_id": str(membership_id),
                "responsibility": "lead" if index == 0 else "member",
            },
        )
        assert response.status_code == 201, response.text

    clients = []
    for _ in range(2):
        replacement_client = TestClient(client.app)
        replacement_client.cookies.set("actor", str(actor_ids[0]))
        clients.append(replacement_client)
    gate = Barrier(2)

    def replace_lead(index: int):
        gate.wait(timeout=5)
        return clients[index].patch(
            f"{base}/teams/{team_id}/members/{actor_ids[index + 1]}",
            params={"responsibility": "lead"},
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(replace_lead, range(2)))
    finally:
        for replacement_client in clients:
            replacement_client.close()
    assert all(response.status_code == 200 for response in responses)
    with engine.connect() as connection:
        rows = connection.execute(
            select(
                team_memberships.c.membership_id,
                team_memberships.c.responsibility,
                team_memberships.c.status,
            ).where(team_memberships.c.team_id == team_id)
        ).all()
    assert len(rows) == 3
    assert sum(row.responsibility == "lead" and row.status == "active" for row in rows) == 1
    assert all(row.status == "active" for row in rows)


def test_unit_leadership_history_and_reassignment_discovery(
    organization_context: tuple[Engine, TestClient, uuid.UUID, list[uuid.UUID]],
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}"
    created = client.post(
        f"/api/v1/organizations/{organization_id}/units", json={"code": "owned", "name": "Owned"}
    )
    assert created.status_code == 201, created.text
    unit_id = uuid.UUID(created.json()["id"])

    initial_history = client.get(f"{base}/units/{unit_id}/leadership-history")
    assert initial_history.status_code == 200, initial_history.text
    assert initial_history.json() == []
    unit_revision = client.get(f"{base}/units/{unit_id}").json()["updated_at"]
    assigned = client.put(
        f"{base}/units/{unit_id}/leadership",
        json={"membership_id": str(actor_ids[1]), "revision": unit_revision},
    )
    assert assigned.status_code == 200, assigned.text
    replaced = client.put(
        f"{base}/units/{unit_id}/leadership",
        json={"membership_id": str(actor_ids[2]), "revision": assigned.json()["updated_at"]},
    )
    assert replaced.status_code == 200, replaced.text
    with engine.begin() as connection:
        connection.execute(
            memberships.update()
            .where(memberships.c.id == actor_ids[2])
            .values(status="suspended", updated_at=datetime.now(UTC))
        )

    history = client.get(f"{base}/units/{unit_id}/leadership-history")
    assert history.status_code == 200, history.text
    assert [entry["membership_id"] for entry in history.json()] == [
        str(actor_ids[1]),
        str(actor_ids[2]),
    ]
    assert history.json()[0]["ended_at"] is not None
    assert history.json()[1]["ended_at"] is None
    assert history.json()[0]["assigned_by"] == str(actor_ids[0])
    assert history.json()[0]["ended_by"] == str(actor_ids[0])
    discovery = client.get(f"{base}/leadership/reassignments")
    assert discovery.status_code == 200, discovery.text
    assert discovery.json() == [
        {
            "resource_type": "organizational_unit",
            "resource_id": str(unit_id),
            "reason_code": "unit_lead_membership_ineligible",
        }
    ]
    with engine.connect() as connection:
        events = connection.execute(
            select(audit_events.c.event, audit_events.c.details).where(
                audit_events.c.resource_type == "organizational_unit",
                audit_events.c.resource_id == str(unit_id),
                audit_events.c.event == "unit.leadership.change",
            )
        ).all()
    assert len(events) == 2
    assert events[1].details["before"]["membership_id"] == str(actor_ids[1])
    assert events[1].details["after"]["membership_id"] == str(actor_ids[2])

    unauthorized = TestClient(client.app)
    unauthorized.cookies.set("actor", str(actor_ids[1]))
    try:
        assert unauthorized.get(f"{base}/units/{unit_id}/leadership-history").status_code == 403
        assert unauthorized.get(f"{base}/leadership/reassignments").status_code == 403
    finally:
        unauthorized.close()
