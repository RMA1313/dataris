"""Identity, session and OIDC security-boundary regressions."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from dataris_api.authorization import (
    applicable_permissions,
    bootstrap_admin,
)
from dataris_api.identity import (
    audit_events,
    create_session,
    current_session,
    digest,
    identity_metadata,
    memberships,
    organizations,
    people,
    resolve_user,
    sessions,
    users,
)
from joserfc.errors import JoseError
from joserfc.jwk import generate_key
from joserfc.jwt import JWTClaimsRegistry, decode, encode
from sqlalchemy import create_engine, select, text, update

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.engine import Connection

pytestmark = pytest.mark.postgres


@pytest.fixture
def identity_connection() -> Iterator[Connection]:
    dsn = os.environ.get("DATARIS_TEST_DSN")
    if not dsn:
        pytest.skip("requires verifier-owned PostgreSQL")
    engine = create_engine(dsn)
    schema = f"identity_test_{uuid.uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    connection = engine.connect()
    transaction = connection.begin()
    connection.execute(text(f'SET search_path TO "{schema}"'))
    identity_metadata.create_all(connection)
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()
        with engine.begin() as cleanup:
            cleanup.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_verified_issuer_subject_resolves_stably_and_email_is_mutable(
    identity_connection: Connection,
) -> None:
    now = datetime.now(UTC)
    claims = {
        "iss": "https://identity.example/realm",
        "sub": "subject-1",
        "name": "First Name",
        "email": "person@example.invalid",
        "email_verified": False,
    }
    first = resolve_user(identity_connection, claims, now)
    updated = resolve_user(
        identity_connection,
        {**claims, "name": "Updated Name", "email": "new@example.invalid", "email_verified": True},
        now + timedelta(minutes=1),
    )
    other = resolve_user(
        identity_connection,
        {**claims, "sub": "subject-2", "email": "new@example.invalid"},
        now,
    )
    assert updated["id"] == first["id"]
    assert updated["display_name"] == "Updated Name"
    assert updated["email_verified"] is True
    assert other["id"] != first["id"]


def test_sessions_are_hashed_expiring_revocable_and_disabled_accounts_fail_closed(
    identity_connection: Connection,
) -> None:
    now = datetime.now(UTC)
    user = resolve_user(
        identity_connection,
        {"iss": "https://id.example", "sub": "active-user"},
        now,
    )
    raw, _csrf, session_id = create_session(identity_connection, user["id"], now, 600)
    session_row = (
        identity_connection.execute(select(sessions).where(sessions.c.id == session_id))
        .mappings()
        .one()
    )
    assert session_row["token_hash"] == digest(raw)
    assert session_row["token_hash"] != raw
    current = current_session(identity_connection, raw, now + timedelta(seconds=1))
    assert current is not None and current["user_id"] == user["id"]
    assert current_session(identity_connection, raw, now + timedelta(seconds=601)) is None
    identity_connection.execute(
        update(sessions)
        .where(sessions.c.id == session_id)
        .values(revoked_at=now + timedelta(seconds=2))
    )
    assert current_session(identity_connection, raw, now + timedelta(seconds=3)) is None
    raw, _csrf, _session_id = create_session(identity_connection, user["id"], now, 600)
    identity_connection.execute(update(users).where(users.c.id == user["id"]).values(active=False))
    assert current_session(identity_connection, raw, now + timedelta(seconds=2)) is None


def test_persisted_platform_grant_is_deny_by_default_and_bootstrap_is_audited(
    identity_connection: Connection,
) -> None:
    now = datetime.now(UTC)
    user = resolve_user(identity_connection, {"iss": "https://id.example", "sub": "operator"}, now)
    assert applicable_permissions(identity_connection, user["id"]) == []
    assignment = bootstrap_admin(identity_connection, user["id"], now)
    assert applicable_permissions(identity_connection, user["id"]) == [
        "authorization:probe",
        "identity:read",
        "instance:admin",
    ]
    event = identity_connection.execute(select(audit_events)).mappings().one()
    assert event["event"] == "administrator_bootstrap"
    assert event["actor_user_id"] is None
    assert event["target_user_id"] == user["id"]
    assert event["outcome"] == "succeeded"
    repeated = bootstrap_admin(identity_connection, user["id"], now)
    assert repeated == assignment
    assert len(identity_connection.execute(select(audit_events)).all()) == 2


def test_suspended_or_ended_membership_revokes_organization_permissions(
    identity_connection: Connection,
) -> None:
    from dataris_api.authorization import (
        permissions as authorization_permissions,
    )
    from dataris_api.authorization import (
        role_permissions,
        scoped_permissions,
    )
    from dataris_api.authorization import (
        roles as authorization_roles,
    )

    now = datetime.now(UTC)
    actor = resolve_user(identity_connection, {"iss": "https://id.example", "sub": "member"}, now)
    organization_id, person_id, membership_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    identity_connection.execute(
        organizations.insert().values(
            id=organization_id,
            code="org",
            display_name="Org",
            organization_type="other",
            status="active",
            created_at=now,
            updated_at=now,
        )
    )
    identity_connection.execute(
        people.insert().values(
            id=person_id,
            application_user_id=actor["id"],
            display_name="Member",
            status="active",
            created_at=now,
            updated_at=now,
        )
    )
    identity_connection.execute(
        memberships.insert().values(
            id=membership_id,
            organization_id=organization_id,
            person_id=person_id,
            status="active",
            membership_type="employee",
            starts_on=now,
            created_by=actor["id"],
            created_at=now,
            updated_at=now,
        )
    )
    role_id, permission_id = uuid.uuid4(), uuid.uuid4()
    identity_connection.execute(
        authorization_roles.insert().values(id=role_id, name="organization_member")
    )
    identity_connection.execute(
        authorization_permissions.insert().values(id=permission_id, name="organization:read")
    )
    identity_connection.execute(
        role_permissions.insert().values(role_id=role_id, permission_id=permission_id)
    )
    from dataris_api.authorization import assignments

    identity_connection.execute(
        assignments.insert().values(
            id=uuid.uuid4(),
            user_id=actor["id"],
            role_id=role_id,
            scope_type="organization",
            scope_id=str(organization_id),
            created_at=now,
        )
    )
    assert "organization:read" in scoped_permissions(
        identity_connection, actor["id"], "organization", str(organization_id)
    )
    identity_connection.execute(
        memberships.update().where(memberships.c.id == membership_id).values(status="suspended")
    )
    assert "organization:read" not in scoped_permissions(
        identity_connection, actor["id"], "organization", str(organization_id)
    )
    identity_connection.execute(
        memberships.update().where(memberships.c.id == membership_id).values(status="ended")
    )
    assert "organization:read" not in scoped_permissions(
        identity_connection, actor["id"], "organization", str(organization_id)
    )


def test_authlib_rejects_invalid_signature_issuer_audience_nonce_and_expiry() -> None:
    issuer = "https://identity.example/realm"
    now = datetime.now(UTC)
    claims = {
        "iss": issuer,
        "sub": "subject",
        "aud": "dataris-web",
        "nonce": "expected-nonce",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }
    key = generate_key("RSA", 2048, auto_kid=True)
    other_key = generate_key("RSA", 2048, auto_kid=True)
    token = encode({"alg": "RS256"}, claims, key)
    registry = JWTClaimsRegistry(
        iss={"essential": True, "value": issuer},
        aud={"essential": True, "value": "dataris-web"},
        nonce={"essential": True, "value": "expected-nonce"},
    )
    verified = decode(token, key, algorithms=["RS256"])
    registry.validate(verified.claims)
    with pytest.raises(JoseError):
        decode(token, other_key, algorithms=["RS256"])
    for invalid_claims in (
        {**claims, "iss": "https://attacker.invalid"},
        {**claims, "aud": "other-client"},
        {**claims, "nonce": "wrong-nonce"},
        {**claims, "exp": int((now - timedelta(seconds=1)).timestamp())},
    ):
        invalid = encode({"alg": "RS256"}, invalid_claims, key)
        evidence = decode(invalid, key, algorithms=["RS256"])
        with pytest.raises(JoseError):
            registry.validate(evidence.claims)
