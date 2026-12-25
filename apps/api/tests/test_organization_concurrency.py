"""PostgreSQL concurrency regressions for organizational structures."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from threading import Barrier
from typing import TYPE_CHECKING

import pytest
from dataris_api.identity import (
    audit_events,
    organizational_unit_memberships,
    organizational_units,
    team_memberships,
)
from fastapi.testclient import TestClient
from sqlalchemy import select

from apps.api.tests.test_organization_teams import organization_context as _organization_context

if TYPE_CHECKING:
    from collections.abc import Callable

    from httpx import Response

pytestmark = pytest.mark.postgres


@pytest.fixture
def organization_context(request):
    return request.getfixturevalue(f"_{_organization_context.__name__}")


def _compete(actions: list[Callable[[], Response]]) -> list[Response]:
    gate = Barrier(len(actions))

    def run(action: Callable[[], Response]) -> Response:
        gate.wait(timeout=10)
        return action()

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(run, actions))


def _clients(client: TestClient, actor_ids: list[uuid.UUID], count: int) -> list[TestClient]:
    result = []
    for index in range(count):
        competing = TestClient(client.app)
        competing.cookies.set("actor", str(actor_ids[index % len(actor_ids)]))
        result.append(competing)
    return result


def _close(clients: list[TestClient]) -> None:
    for client in clients:
        client.close()


def _unit(client: TestClient, base: str, code: str, parent_id: uuid.UUID | None = None) -> dict:
    response = client.post(
        base,
        json={"code": code, "name": code, "parent_id": str(parent_id) if parent_id else None},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_concurrent_hierarchy_cycle_is_serialized(
    organization_context,
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}/units"
    for repetition in range(20):
        first = _unit(client, base, f"cycle-a-{repetition}")
        second = _unit(client, base, f"cycle-b-{repetition}")
        first_id = uuid.UUID(first["id"])
        second_id = uuid.UUID(second["id"])
        first_revision = client.get(f"{base}/{first['id']}").json()["updated_at"]
        second_revision = client.get(f"{base}/{second['id']}").json()["updated_at"]
        clients = _clients(client, [actor_ids[0]], 2)
        move_a_under_b = partial(
            clients[0].patch,
            f"{base}/{first_id}",
            json={"parent_id": str(second_id), "revision": first_revision},
        )
        move_b_under_a = partial(
            clients[1].patch,
            f"{base}/{second_id}",
            json={"parent_id": str(first_id), "revision": second_revision},
        )
        actions = [move_a_under_b, move_b_under_a]
        expected_moves = [(first_id, second_id), (second_id, first_id)]
        if repetition % 2:
            actions.reverse()
            expected_moves.reverse()
        try:
            responses = _compete(actions)
        finally:
            _close(clients)
        assert sorted(response.status_code for response in responses) == [200, 409], [
            (response.status_code, response.text) for response in responses
        ]
        winners = [
            expected_moves[index]
            for index, response in enumerate(responses)
            if response.status_code == 200
        ]
        assert len(winners) == 1
        winner_id, winner_parent_id = winners[0]
        assert next(
            response.json()["id"] for response in responses if response.status_code == 200
        ) == str(winner_id)
        with engine.connect() as connection:
            rows = connection.execute(
                select(organizational_units.c.id, organizational_units.c.parent_id).where(
                    organizational_units.c.id.in_([first_id, second_id])
                )
            ).all()
        parents = {row.id: row.parent_id for row in rows}
        expected_parents = {
            first_id: second_id if winner_id == first_id else None,
            second_id: first_id if winner_id == second_id else None,
        }
        assert parents == expected_parents
        successful_response = next(
            response for response in responses if response.status_code == 200
        )
        assert uuid.UUID(successful_response.json()["parent_id"]) == winner_parent_id


def test_concurrent_indirect_hierarchy_cycle_is_rejected(
    organization_context,
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}/units"
    for repetition in range(5):
        first = _unit(client, base, f"indirect-a-{repetition}")
        first_id = uuid.UUID(first["id"])
        second = _unit(client, base, f"indirect-b-{repetition}", first_id)
        second_id = uuid.UUID(second["id"])
        third = _unit(client, base, f"indirect-c-{repetition}")
        third_id = uuid.UUID(third["id"])
        revisions = {
            unit_id: client.get(f"{base}/{unit_id}").json()["updated_at"]
            for unit_id in (first_id, third_id)
        }
        clients = _clients(client, [actor_ids[0]], 2)
        move_a_under_c = partial(
            clients[0].patch,
            f"{base}/{first_id}",
            json={"parent_id": str(third_id), "revision": revisions[first_id]},
        )
        move_c_under_b = partial(
            clients[1].patch,
            f"{base}/{third_id}",
            json={"parent_id": str(second_id), "revision": revisions[third_id]},
        )
        actions = [move_a_under_c, move_c_under_b]
        expected_moves = [(first_id, third_id), (third_id, second_id)]
        if repetition % 2:
            actions.reverse()
            expected_moves.reverse()
        try:
            responses = _compete(actions)
        finally:
            _close(clients)
        assert sorted(response.status_code for response in responses) == [200, 409], [
            (response.status_code, response.text) for response in responses
        ]
        winner_index = next(
            index for index, response in enumerate(responses) if response.status_code == 200
        )
        winner_id, winner_parent_id = expected_moves[winner_index]
        successful_response = responses[winner_index]
        assert uuid.UUID(successful_response.json()["id"]) == winner_id
        assert uuid.UUID(successful_response.json()["parent_id"]) == winner_parent_id
        with engine.connect() as connection:
            rows = connection.execute(
                select(organizational_units.c.id, organizational_units.c.parent_id).where(
                    organizational_units.c.id.in_([first_id, second_id, third_id])
                )
            ).all()
        parents = {row.id: row.parent_id for row in rows}
        assert parents[second_id] == first_id
        if winner_id == first_id:
            assert parents == {first_id: third_id, second_id: first_id, third_id: None}
        else:
            assert parents == {first_id: None, second_id: first_id, third_id: second_id}


def test_concurrent_primary_placements_allow_one_effective_assignment(
    organization_context,
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}/units"
    units = [_unit(client, base, "primary-a"), _unit(client, base, "primary-b")]
    for repetition in range(3):
        member_id = actor_ids[repetition]
        clients = _clients(client, [actor_ids[0]], 2)

        actions = [
            partial(
                clients[index].post,
                f"{base}/{units[index]['id']}/placements",
                json={"membership_id": str(member_id), "is_primary": True},
            )
            for index in range(2)
        ]

        try:
            responses = _compete(actions)
        finally:
            _close(clients)
        assert sorted(response.status_code for response in responses) == [201, 409], [
            (response.status_code, response.text) for response in responses
        ]
        with engine.connect() as connection:
            rows = (
                connection.execute(
                    select(organizational_unit_memberships).where(
                        organizational_unit_memberships.c.membership_id == member_id,
                        organizational_unit_memberships.c.status == "active",
                    )
                )
                .mappings()
                .all()
            )
        assert len(rows) == 1
        assert rows[0]["is_primary"] is True


def test_concurrent_duplicate_team_participation_is_rejected(
    organization_context,
) -> None:
    engine, client, organization_id, actor_ids = organization_context
    base = f"/api/v1/organizations/{organization_id}"
    for repetition in range(5):
        team_response = client.post(
            f"{base}/teams",
            json={"code": f"dupe-{repetition}", "name": "Duplicate", "category": "test"},
        )
        assert team_response.status_code == 201, team_response.text
        team_id = uuid.UUID(team_response.json()["id"])
        member_id = actor_ids[repetition % len(actor_ids)]
        clients = _clients(client, [actor_ids[0]], 2)

        actions = [
            partial(
                competing.post,
                f"{base}/teams/{team_id}/members",
                params={"membership_id": str(member_id)},
            )
            for competing in clients
        ]

        try:
            responses = _compete(actions)
        finally:
            _close(clients)
        assert sorted(response.status_code for response in responses) == [201, 409], [
            (response.status_code, response.text) for response in responses
        ]
        winner = next(response for response in responses if response.status_code == 201)
        conflict = next(response for response in responses if response.status_code == 409)
        assert conflict.json() == {"detail": "Active team membership already exists"}
        with engine.connect() as connection:
            rows = (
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
        assert len(rows) == 1
        assert rows[0]["id"] == uuid.UUID(winner.json()["id"])
        assert rows[0]["responsibility"] == "member"
        assert rows[0]["starts_on"] is not None
        assert rows[0]["ends_on"] is None
        with engine.connect() as connection:
            events = connection.execute(
                select(audit_events).where(
                    audit_events.c.event == "team.membership.add",
                    audit_events.c.resource_id == str(rows[0]["id"]),
                )
            ).all()
        assert len(events) == 1


def test_unit_and_team_mutations_advance_and_reject_stale_revisions(
    organization_context,
) -> None:
    _, client, organization_id, _ = organization_context
    base = f"/api/v1/organizations/{organization_id}"
    unit_response = client.post(f"{base}/units", json={"code": "revision", "name": "Before"})
    assert unit_response.status_code == 201, unit_response.text
    unit_id = uuid.UUID(unit_response.json()["id"])
    unit_revision = client.get(f"{base}/units/{unit_id}").json()["updated_at"]
    first = client.patch(
        f"{base}/units/{unit_id}", json={"name": "After", "revision": unit_revision}
    )
    stale = client.patch(
        f"{base}/units/{unit_id}", json={"name": "Stale", "revision": unit_revision}
    )
    assert first.status_code == 200, first.text
    assert first.json()["updated_at"] != unit_revision
    assert stale.status_code == 409

    team_response = client.post(
        f"{base}/teams",
        json={"code": "teamrev", "name": "Before", "category": "test"},
    )
    assert team_response.status_code == 201, team_response.text
    team_id = uuid.UUID(team_response.json()["id"])
    team_revision = client.get(f"{base}/teams/{team_id}").json()["updated_at"]
    first_team = client.patch(
        f"{base}/teams/{team_id}", json={"name": "After", "revision": team_revision}
    )
    stale_team = client.patch(
        f"{base}/teams/{team_id}", json={"name": "Stale", "revision": team_revision}
    )
    assert first_team.status_code == 200, first_team.text
    assert first_team.json()["updated_at"] != team_revision
    assert stale_team.status_code == 409
