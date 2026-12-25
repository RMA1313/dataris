"""Organization authorization and administrator protection regressions."""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import (
    assignments,
    permissions,
    role_permissions,
    roles,
)
from dataris_api.identity import (
    identity_metadata,
    memberships,
    organizations,
    people,
    users,
)
from dataris_api.organizations import _effective_admin_user_ids, router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Engine

pytestmark = pytest.mark.postgres


@pytest.fixture
def organization_engine() -> Iterator[Engine]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"organization_test_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    metadata = identity_metadata
    isolated = type(metadata)()
    for table in metadata.sorted_tables:
        table.to_metadata(isolated, schema=schema)
    isolated.create_all(engine)
    try:
        yield engine.execution_options(schema_translate_map={None: schema})
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def _client(engine: Engine, actors: dict[str, uuid.UUID]) -> TestClient:
    app = FastAPI()
    app.state.engine = engine

    def authenticate(request):
        request.state.session = {"user_id": actors[request.cookies["actor"]]}

    app.state.authenticate_session = authenticate
    app.include_router(router)
    return TestClient(app)


def _organization(connection, actor: uuid.UUID, suffix: str):
    now = datetime.now(UTC)
    organization_id = uuid.uuid4()
    connection.execute(
        organizations.insert().values(
            id=organization_id,
            code=f"org-{suffix}",
            display_name=f"Organization {suffix}",
            organization_type="other",
            created_by=actor,
            created_at=now,
            updated_at=now,
        )
    )
    return organization_id


def _member(connection, actor: uuid.UUID, organization_id: uuid.UUID, suffix: str):
    now = datetime.now(UTC)
    person_id = connection.execute(
        select(people.c.id).where(people.c.application_user_id == actor)
    ).scalar_one_or_none()
    if person_id is None:
        person_id = uuid.uuid4()
        connection.execute(
            people.insert().values(
                id=person_id,
                application_user_id=actor,
                display_name=suffix,
                created_by=actor,
                created_at=now,
                updated_at=now,
            )
        )
    membership_id = uuid.uuid4()
    connection.execute(
        memberships.insert().values(
            id=membership_id,
            organization_id=organization_id,
            person_id=person_id,
            status="active",
            membership_type="employee",
            created_by=actor,
            created_at=now,
            updated_at=now,
        )
    )
    return membership_id


def _role(connection, name: str, codes: tuple[str, ...], *, org_id=None, delegable=()):
    role_id = uuid.uuid4()
    connection.execute(
        roles.insert().values(
            id=role_id,
            name=name,
            organization_id=org_id,
            scope_type="organization" if org_id else "platform",
            status="active",
            revision=1,
        )
    )
    for code in codes:
        permission_id = connection.execute(
            select(permissions.c.id).where(permissions.c.name == code)
        ).scalar_one_or_none()
        if permission_id is None:
            permission_id = uuid.uuid4()
            connection.execute(
                permissions.insert().values(
                    id=permission_id,
                    name=code,
                    delegable=code in delegable,
                    restricted=code.startswith(("instance:", "identity:")),
                )
            )
        connection.execute(
            role_permissions.insert().values(role_id=role_id, permission_id=permission_id)
        )
    return role_id


def _assign(connection, actor, role_id, organization_id):
    connection.execute(
        assignments.insert().values(
            id=uuid.uuid4(),
            user_id=actor,
            role_id=role_id,
            scope_type="organization",
            scope_id=str(organization_id),
            created_at=datetime.now(UTC),
        )
    )


def _seed_admin(connection, actor, organization_id):
    codes = (
        "organization:read",
        "organization:members:read",
        "organization:members:suspend",
        "organization:members:end",
        "organization:roles:read",
        "organization:roles:manage",
        "organization:roles:assign",
        "organization:roles:assign_admin",
        "organization:roles:revoke",
    )
    role_id = _role(
        connection,
        "organization_admin",
        codes,
        delegable=("organization:read", "organization:members:read", "organization:roles:read"),
    )
    _assign(connection, actor, role_id, organization_id)


def test_role_delegation_denies_escalation_and_is_atomic(organization_engine: Engine) -> None:
    now = datetime.now(UTC)
    actors = {name: uuid.uuid4() for name in ("admin", "unauthorized", "other")}
    with organization_engine.begin() as connection:
        for name, actor in actors.items():
            connection.execute(
                users.insert().values(
                    id=actor,
                    issuer="https://id.example",
                    subject=name,
                    display_name=name,
                    created_at=now,
                    updated_at=now,
                )
            )
        org_id = _organization(connection, actors["admin"], "delegation")
        _member(connection, actors["admin"], org_id, "Admin")
        _member(connection, actors["unauthorized"], org_id, "Unauthorized")
        admin_role_id = _role(
            connection,
            "organization_admin",
            (
                "organization:roles:manage",
                "organization:roles:assign",
                "organization:roles:assign_admin",
                "organization:roles:revoke",
            ),
            delegable=(),
        )
        read_id = _role(
            connection,
            "delegable_admin",
            ("organization:roles:manage", "organization:read", "organization:roles:assign"),
            org_id=org_id,
            delegable=("organization:read",),
        )
        _assign(connection, actors["admin"], admin_role_id, org_id)
        _assign(connection, actors["admin"], read_id, org_id)
        connection.execute(
            permissions.insert().values(
                id=uuid.uuid4(),
                name="instance:admin",
                delegable=False,
                restricted=True,
            )
        )
        manager_role_id = _role(
            connection,
            "delegation_manager",
            ("organization:roles:manage", "organization:roles:assign", "organization:read"),
            delegable=("organization:read",),
        )
        _assign(connection, actors["unauthorized"], manager_role_id, org_id)
        other_org_id = _organization(connection, actors["other"], "other-org")
        other_role_id = _role(
            connection,
            "other_org_role",
            ("organization:read",),
            org_id=other_org_id,
            delegable=("organization:read",),
        )
    clients = {key: _client(organization_engine, actors) for key in actors}
    for key, client in clients.items():
        client.cookies.set("actor", key)
    base = f"/api/v1/organizations/{org_id}/roles"
    allowed = clients["admin"].post(
        base,
        json={
            "code": "read_only",
            "display_name": "Read only",
            "permission_codes": ["organization:read"],
        },
    )
    assert allowed.status_code == 201, allowed.text
    denied = clients["unauthorized"].post(
        base,
        json={
            "code": "unsafe",
            "display_name": "Unsafe",
            "permission_codes": ["organization:roles:assign"],
        },
    )
    assert denied.status_code == 403
    cross_organization_read = clients["admin"].get(f"/api/v1/organizations/{other_org_id}/roles")
    assert cross_organization_read.status_code == 403
    unauthorized_membership = _membership_for(organization_engine, actors["unauthorized"], org_id)
    self_grant = clients["unauthorized"].post(
        f"/api/v1/organizations/{org_id}/members/{unauthorized_membership}/roles/organization_admin"
    )
    assert self_grant.status_code == 403
    for code in ("permission:unknown", "instance:admin", "organization:roles:assign"):
        response = clients["admin"].post(
            base,
            json={
                "code": f"bad_{len(code)}",
                "display_name": "Bad",
                "permission_codes": ["organization:read", code],
            },
        )
        assert response.status_code in {403, 422}
    with organization_engine.connect() as connection:
        assert (
            connection.execute(select(roles.c.id).where(roles.c.name == "unsafe")).first() is None
        )
        assert (
            connection.execute(select(roles.c.id).where(roles.c.name.like("bad_%"))).first() is None
        )
    role_id = uuid.UUID(allowed.json()["id"])
    cross_org = clients["admin"].put(
        f"{base}/{other_role_id}",
        json={
            "code": "stolen",
            "display_name": "Stolen",
            "revision": 1,
            "permission_codes": ["organization:read"],
        },
    )
    assert cross_org.status_code == 404
    protected = clients["admin"].put(
        f"{base}/{admin_role_id}",
        json={
            "code": "changed_admin",
            "display_name": "Changed",
            "revision": 1,
            "permission_codes": ["organization:read"],
        },
    )
    assert protected.status_code == 404
    replacement = clients["admin"].put(
        f"{base}/{role_id}",
        json={
            "code": "read_only",
            "display_name": "Read only",
            "revision": 1,
            "permission_codes": ["organization:read", "organization:roles:assign"],
        },
    )
    assert replacement.status_code == 403
    with organization_engine.connect() as connection:
        assert (
            connection.execute(
                select(role_permissions.c.permission_id).where(
                    role_permissions.c.role_id == role_id
                )
            )
            .all()
            .__len__()
            == 1
        )
    for client in clients.values():
        client.close()


def _membership_for(engine: Engine, actor: uuid.UUID, org_id: uuid.UUID) -> uuid.UUID:
    with engine.connect() as connection:
        return connection.execute(
            select(memberships.c.id)
            .join(people, people.c.id == memberships.c.person_id)
            .where(
                memberships.c.organization_id == org_id,
                people.c.application_user_id == actor,
            )
        ).scalar_one()


def test_revocation_and_suspension_are_immediate_and_org_scoped(
    organization_engine: Engine,
) -> None:
    now = datetime.now(UTC)
    actors = {name: uuid.uuid4() for name in ("first", "second")}
    with organization_engine.begin() as connection:
        for name, actor in actors.items():
            connection.execute(
                users.insert().values(
                    id=actor,
                    issuer="https://id.example",
                    subject=f"fresh-{name}",
                    display_name=name,
                    created_at=now,
                    updated_at=now,
                )
            )
        org_id = _organization(connection, actors["first"], "fresh")
        other_org_id = _organization(connection, actors["first"], "fresh-other")
        first_member = _member(connection, actors["first"], org_id, "First")
        second_member = _member(connection, actors["second"], org_id, "Second")
        _member(connection, actors["first"], other_org_id, "First Other")
        admin_role_id = _role(
            connection,
            "organization_admin",
            (
                "organization:roles:manage",
                "organization:read",
                "organization:roles:revoke",
                "organization:roles:assign",
                "organization:roles:assign_admin",
                "organization:members:suspend",
            ),
            delegable=("organization:read",),
        )
        for actor in actors.values():
            _assign(connection, actor, admin_role_id, org_id)
        _assign(connection, actors["first"], admin_role_id, other_org_id)
    clients = {key: _client(organization_engine, actors) for key in actors}
    for key, client in clients.items():
        client.cookies.set("actor", key)
    revoked = clients["second"].delete(
        f"/api/v1/organizations/{org_id}/members/{first_member}/roles/organization_admin"
    )
    assert revoked.status_code == 200
    denied = clients["first"].post(
        f"/api/v1/organizations/{org_id}/roles",
        json={
            "code": "after_revoke",
            "display_name": "After revoke",
            "permission_codes": ["organization:read"],
        },
    )
    assert denied.status_code == 403
    suspended = clients["second"].post(
        f"/api/v1/organizations/{org_id}/members/{first_member}/suspend"
    )
    assert suspended.status_code == 200
    still_allowed = clients["first"].post(
        f"/api/v1/organizations/{other_org_id}/roles",
        json={
            "code": "other_org_read",
            "display_name": "Other org",
            "permission_codes": ["organization:read"],
        },
    )
    assert still_allowed.status_code == 201, still_allowed.text
    with organization_engine.connect() as connection:
        assert (
            connection.execute(select(roles.c.id).where(roles.c.name == "after_revoke")).first()
            is None
        )
        assert (
            connection.execute(
                select(memberships.c.status).where(memberships.c.id == second_member)
            ).scalar_one()
            == "active"
        )
    for client in clients.values():
        client.close()


def test_role_replacement_cannot_remove_the_final_admin_authority(
    organization_engine: Engine,
) -> None:
    actor = uuid.uuid4()
    now = datetime.now(UTC)
    with organization_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://id.example",
                subject="admin-role-replacement",
                display_name="Admin",
                created_at=now,
                updated_at=now,
            )
        )
        org_id = _organization(connection, actor, "replace-admin")
        _member(connection, actor, org_id, "Admin")
        manager_id = _role(
            connection,
            "organization_manager",
            ("organization:roles:manage",),
        )
        _assign(connection, actor, manager_id, org_id)
        connection.execute(
            permissions.insert().values(
                id=uuid.uuid4(),
                name="organization:roles:assign_admin",
                delegable=False,
                restricted=False,
            )
        )
        connection.execute(
            permissions.insert().values(
                id=uuid.uuid4(),
                name="organization:read",
                delegable=True,
                restricted=False,
            )
        )
        platform_id = _role(connection, "platform_admin", ("instance:admin",))
        connection.execute(
            assignments.insert().values(
                id=uuid.uuid4(),
                user_id=actor,
                role_id=platform_id,
                scope_type="platform",
                scope_id="*",
                created_at=now,
            )
        )
    client = _client(organization_engine, {"admin": actor})
    client.cookies.set("actor", "admin")
    base = f"/api/v1/organizations/{org_id}/roles"
    created = client.post(
        base,
        json={
            "code": "custom_admin",
            "display_name": "Custom admin",
            "permission_codes": ["organization:roles:assign_admin"],
        },
    )
    assert created.status_code == 201, created.text
    role_id = uuid.UUID(created.json()["id"])
    with organization_engine.begin() as connection:
        _assign(connection, actor, role_id, org_id)
    replaced = client.put(
        f"{base}/{role_id}",
        json={
            "code": "custom_admin",
            "display_name": "Custom admin",
            "revision": 1,
            "permission_codes": ["organization:read"],
        },
    )
    assert replaced.status_code == 409
    with organization_engine.connect() as connection:
        assert (
            connection.execute(select(roles.c.revision).where(roles.c.id == role_id)).scalar_one()
            == 1
        )
        assert (
            connection.execute(
                select(role_permissions.c.permission_id)
                .join(permissions, permissions.c.id == role_permissions.c.permission_id)
                .where(
                    role_permissions.c.role_id == role_id,
                    permissions.c.name == "organization:roles:assign_admin",
                )
            ).first()
            is not None
        )
    client.close()


@pytest.mark.parametrize("mode", ["revoke", "suspend", "mixed"])
def test_concurrent_admin_removal_preserves_one_administrator(
    organization_engine: Engine, mode: str
) -> None:
    now = datetime.now(UTC)
    actors = {name: uuid.uuid4() for name in ("first", "second")}
    with organization_engine.begin() as connection:
        for name, actor in actors.items():
            connection.execute(
                users.insert().values(
                    id=actor,
                    issuer="https://id.example",
                    subject=f"{mode}-{name}",
                    display_name=name,
                    created_at=now,
                    updated_at=now,
                )
            )
        org_id = _organization(connection, actors["first"], mode)
        member_ids = {
            name: _member(connection, actor, org_id, name) for name, actor in actors.items()
        }
        admin_role_id = _role(
            connection,
            "organization_admin",
            (
                "organization:roles:revoke",
                "organization:members:suspend",
                "organization:members:end",
                "organization:roles:assign_admin",
            ),
        )
        for actor in actors.values():
            _assign(connection, actor, admin_role_id, org_id)
    clients = {key: _client(organization_engine, actors) for key in actors}
    for key, client in clients.items():
        client.cookies.set("actor", key)
    gate = Barrier(2)

    def mutate(name):
        client = clients[name]
        member_id = member_ids[name]
        gate.wait(timeout=5)
        if mode == "revoke":
            return client.delete(
                f"/api/v1/organizations/{org_id}/members/{member_id}/roles/organization_admin"
            )
        action = "suspend" if mode == "suspend" or name == "first" else "end"
        return client.post(f"/api/v1/organizations/{org_id}/members/{member_id}/{action}")

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(mutate, name) for name in actors]
        responses = [future.result(timeout=10) for future in futures]
    assert sorted(response.status_code for response in responses) == [200, 409]
    with organization_engine.connect() as connection:
        assert len(_effective_admin_user_ids(connection, org_id, datetime.now(UTC))) == 1
    for client in clients.values():
        client.close()


def test_role_listing_detail_catalog_and_lifecycle_routes(organization_engine: Engine) -> None:
    now = datetime.now(UTC)
    actor = uuid.uuid4()
    with organization_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://id.example",
                subject="role-route-admin",
                display_name="Admin",
                created_at=now,
                updated_at=now,
            )
        )
        org_id = _organization(connection, actor, "role-routes")
        _member(connection, actor, org_id, "Admin")
        _seed_admin(connection, actor, org_id)
        role_id = _role(
            connection,
            "reviewer_custom",
            ("organization:read",),
            org_id=org_id,
            delegable=("organization:read",),
        )
    client = _client(organization_engine, {"admin": actor})
    client.cookies.set("actor", "admin")
    response = client.get(f"/api/v1/organizations/{org_id}/roles")
    assert response.status_code == 200
    assert str(role_id) in {row["id"] for row in response.json()}
    detail = client.get(f"/api/v1/organizations/{org_id}/roles/{role_id}")
    assert detail.status_code == 200
    assert detail.json()["permission_codes"] == ["organization:read"]
    catalog = client.get(f"/api/v1/organizations/{org_id}/permissions")
    assert catalog.status_code == 200
    assert any(item["code"] == "organization:read" for item in catalog.json())
    archived = client.post(f"/api/v1/organizations/{org_id}/roles/{role_id}/archive")
    assert archived.status_code == 200
    assert (
        client.get(f"/api/v1/organizations/{org_id}/roles/{role_id}").json()["status"] == "archived"
    )
    restored = client.post(f"/api/v1/organizations/{org_id}/roles/{role_id}/restore")
    assert restored.status_code == 200
    assert restored.json()["status"] == "active"
    client.close()


def test_role_duplication_and_active_assignment_block_archival(organization_engine: Engine) -> None:
    now = datetime.now(UTC)
    actor = uuid.uuid4()
    with organization_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://id.example",
                subject="role-duplicate-admin",
                display_name="Admin",
                created_at=now,
                updated_at=now,
            )
        )
        org_id = _organization(connection, actor, "role-duplicate")
        _member(connection, actor, org_id, "Admin")
        _seed_admin(connection, actor, org_id)
        source_id = _role(
            connection,
            "source_custom",
            ("organization:read",),
            org_id=org_id,
            delegable=("organization:read",),
        )
    client = _client(organization_engine, {"admin": actor})
    client.cookies.set("actor", "admin")
    base = f"/api/v1/organizations/{org_id}/roles"
    response = client.post(
        f"{base}/{source_id}/duplicate",
        json={"code": "copied_custom", "display_name": "Copied role"},
    )
    assert response.status_code == 201, response.text
    copied_id = uuid.UUID(response.json()["id"])
    with organization_engine.begin() as connection:
        assert (
            connection.execute(
                select(assignments.c.id).where(assignments.c.role_id == copied_id)
            ).first()
            is None
        )
        _assign(connection, actor, copied_id, org_id)
    blocked = client.post(f"{base}/{copied_id}/archive")
    assert blocked.status_code == 409
    with organization_engine.begin() as connection:
        connection.execute(
            assignments.update()
            .where(assignments.c.role_id == copied_id)
            .values(revoked_at=datetime.now(UTC))
        )
    assert client.post(f"{base}/{copied_id}/archive").status_code == 200
    assert client.post(f"{base}/{copied_id}/restore").status_code == 200
    with organization_engine.connect() as connection:
        assert (
            connection.execute(
                select(assignments.c.id).where(
                    assignments.c.role_id == copied_id, assignments.c.revoked_at.is_(None)
                )
            ).first()
            is None
        )
    client.close()


def test_stale_role_revision_is_rejected_without_overwriting(organization_engine: Engine) -> None:
    now = datetime.now(UTC)
    actor = uuid.uuid4()
    with organization_engine.begin() as connection:
        connection.execute(
            users.insert().values(
                id=actor,
                issuer="https://id.example",
                subject="role-revision-admin",
                display_name="Admin",
                created_at=now,
                updated_at=now,
            )
        )
        org_id = _organization(connection, actor, "role-revision")
        _member(connection, actor, org_id, "Admin")
        _seed_admin(connection, actor, org_id)
    client = _client(organization_engine, {"admin": actor})
    client.cookies.set("actor", "admin")
    base = f"/api/v1/organizations/{org_id}/roles"
    created = client.post(
        base,
        json={"code": "revision_custom", "display_name": "Revision role", "permission_codes": []},
    )
    role_id = created.json()["id"]
    body = {
        "code": "revision_custom",
        "display_name": "Changed role",
        "revision": 1,
        "permission_codes": [],
    }
    assert client.put(f"{base}/{role_id}", json=body).status_code == 200
    stale = client.put(f"{base}/{role_id}", json={**body, "display_name": "Stale overwrite"})
    assert stale.status_code == 409
    with organization_engine.connect() as connection:
        row = (
            connection.execute(select(roles).where(roles.c.id == uuid.UUID(role_id)))
            .mappings()
            .one()
        )
        assert row["display_name"] == "Changed role"
        assert row["revision"] == 2
    client.close()


def test_custom_role_assignment_routes_are_scoped_and_revocable(
    organization_engine: Engine,
) -> None:
    now = datetime.now(UTC)
    actors = {"admin": uuid.uuid4(), "member": uuid.uuid4()}
    with organization_engine.begin() as connection:
        for name, actor in actors.items():
            connection.execute(
                users.insert().values(
                    id=actor,
                    issuer="https://id.example",
                    subject=f"custom-grant-{name}",
                    display_name=name,
                    created_at=now,
                    updated_at=now,
                )
            )
        org_id = _organization(connection, actors["admin"], "custom-grant")
        _member(connection, actors["admin"], org_id, "Admin")
        member_id = _member(connection, actors["member"], org_id, "Member")
        _seed_admin(connection, actors["admin"], org_id)
        role_id = _role(
            connection,
            "read_custom",
            ("organization:read",),
            org_id=org_id,
            delegable=("organization:read",),
        )
    client = _client(organization_engine, {"admin": actors["admin"]})
    client.cookies.set("actor", "admin")
    path = f"/api/v1/organizations/{org_id}/members/{member_id}/role-assignments/{role_id}"
    granted = client.post(path)
    assert granted.status_code == 201, granted.text
    revoked = client.delete(path)
    assert revoked.status_code == 200, revoked.text
    with organization_engine.connect() as connection:
        assert (
            connection.execute(
                select(assignments.c.revoked_at).where(
                    assignments.c.role_id == role_id,
                    assignments.c.user_id == actors["member"],
                )
            ).scalar_one()
            is not None
        )
    client.close()


def test_permission_origins_and_read_only_impact_preview(organization_engine: Engine) -> None:
    now = datetime.now(UTC)
    actors = {name: uuid.uuid4() for name in ("admin", "one", "two")}
    with organization_engine.begin() as connection:
        for name, actor in actors.items():
            connection.execute(
                users.insert().values(
                    id=actor,
                    issuer="https://id.example",
                    subject=f"impact-{name}",
                    display_name=name,
                    created_at=now,
                    updated_at=now,
                )
            )
        org_id = _organization(connection, actors["admin"], "impact")
        _member(connection, actors["admin"], org_id, "Admin")
        one_membership = _member(connection, actors["one"], org_id, "One")
        two_membership = _member(connection, actors["two"], org_id, "Two")
        _seed_admin(connection, actors["admin"], org_id)
        authority = _role(
            connection,
            "impact_authority",
            ("organization:widgets:read", "organization:widgets:update"),
            org_id=org_id,
            delegable=("organization:widgets:read", "organization:widgets:update"),
        )
        _assign(connection, actors["admin"], authority, org_id)
        role_a = _role(
            connection,
            "impact_role_a",
            ("organization:widgets:read", "organization:widgets:update"),
            org_id=org_id,
            delegable=("organization:widgets:read", "organization:widgets:update"),
        )
        role_b = _role(
            connection,
            "impact_role_b",
            ("organization:widgets:read",),
            org_id=org_id,
            delegable=("organization:widgets:read",),
        )
        _assign(connection, actors["one"], role_a, org_id)
        _assign(connection, actors["two"], role_a, org_id)
        _assign(connection, actors["two"], role_b, org_id)
    client = _client(organization_engine, {"admin": actors["admin"], "one": actors["one"]})
    client.cookies.set("actor", "one")
    own = client.get(
        f"/api/v1/organizations/{org_id}/members/{one_membership}/effective-permissions"
    )
    assert own.status_code == 200, own.text
    assert (
        len(
            [
                item
                for item in own.json()["permissions"]
                if item["permission_code"] == "organization:widgets:read"
            ][0]["origins"]
        )
        == 1
    )
    client.cookies.set("actor", "admin")
    target = client.get(
        f"/api/v1/organizations/{org_id}/members/{two_membership}/effective-permissions"
    )
    assert target.status_code == 200, target.text
    p = next(
        item
        for item in target.json()["permissions"]
        if item["permission_code"] == "organization:widgets:read"
    )
    assert len(p["origins"]) == 2
    preview = client.post(
        f"/api/v1/organizations/{org_id}/roles/{role_a}/permission-impact",
        json={"permission_codes": ["organization:widgets:update"], "revision": 1},
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()
    by_user = {row["user_id"]: row for row in body["items"]}
    assert "organization:widgets:read" in by_user[str(actors["one"])]["lost_permissions"]
    assert "organization:widgets:read" in by_user[str(actors["two"])]["retained_permissions"]
    assert body["members_losing"] == 1
    with organization_engine.connect() as connection:
        assert (
            connection.execute(select(roles.c.revision).where(roles.c.id == role_a)).scalar_one()
            == 1
        )
        assert set(
            connection.execute(
                select(permissions.c.name)
                .join(role_permissions, role_permissions.c.permission_id == permissions.c.id)
                .where(role_permissions.c.role_id == role_a)
            ).scalars()
        ) == {"organization:widgets:read", "organization:widgets:update"}
    revoke_a = client.delete(
        f"/api/v1/organizations/{org_id}/members/{two_membership}/role-assignments/{role_a}"
    )
    assert revoke_a.status_code == 200, revoke_a.text
    retained = client.get(
        f"/api/v1/organizations/{org_id}/members/{two_membership}/effective-permissions"
    )
    retained_permission = next(
        item
        for item in retained.json()["permissions"]
        if item["permission_code"] == "organization:widgets:read"
    )
    assert len(retained_permission["origins"]) == 1
    revoke_b = client.delete(
        f"/api/v1/organizations/{org_id}/members/{two_membership}/role-assignments/{role_b}"
    )
    assert revoke_b.status_code == 200, revoke_b.text
    removed = client.get(
        f"/api/v1/organizations/{org_id}/members/{two_membership}/effective-permissions"
    )
    assert "organization:widgets:read" not in {
        item["permission_code"] for item in removed.json()["permissions"]
    }
    metadata = client.patch(
        f"/api/v1/organizations/{org_id}/roles/{role_a}/metadata",
        json={"display_name": "Renamed for display", "description": "Updated", "revision": 1},
    )
    assert metadata.status_code == 200, metadata.text
    with organization_engine.connect() as connection:
        assert (
            connection.execute(
                select(assignments.c.id).where(
                    assignments.c.role_id == role_a,
                    assignments.c.user_id == actors["one"],
                    assignments.c.revoked_at.is_(None),
                )
            ).first()
            is not None
        )
        assert (
            connection.execute(select(roles.c.name).where(roles.c.id == role_a)).scalar_one()
            == "impact_role_a"
        )
    client.close()
