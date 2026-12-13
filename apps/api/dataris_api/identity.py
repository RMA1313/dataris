"""Persisted local identities, OIDC client configuration and opaque sessions."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from authlib.integrations.starlette_client import OAuth
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    Uuid,
    insert,
    select,
    update,
)

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection

identity_metadata = MetaData()
users = Table(
    "application_users",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("issuer", String(1024), nullable=False),
    Column("subject", String(512), nullable=False),
    Column("display_name", String(255), nullable=False),
    Column("email", String(320)),
    Column("email_verified", Boolean, nullable=False, server_default="false"),
    Column("active", Boolean, nullable=False, server_default="true"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("issuer", "subject", name="uq_application_users_issuer_subject"),
)
sessions = Table(
    "application_sessions",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column(
        "user_id",
        Uuid(as_uuid=True),
        ForeignKey("application_users.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("csrf_hash", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
)
Index("ix_application_sessions_expiry", sessions.c.expires_at)
audit_events = Table(
    "application_security_audit",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("actor_user_id", Uuid(as_uuid=True)),
    Column("target_user_id", Uuid(as_uuid=True)),
    Column("event", String(80), nullable=False),
    Column("outcome", String(24), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index("ix_application_security_audit_created", audit_events.c.created_at)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def resolve_user(connection: Connection, claims: dict[str, Any], now: datetime) -> dict[str, Any]:
    issuer, subject = claims.get("iss"), claims.get("sub")
    if not isinstance(issuer, str) or not isinstance(subject, str) or not issuer or not subject:
        raise ValueError("Verified identity is incomplete")
    found_id = connection.execute(
        select(users.c.id).where(users.c.issuer == issuer, users.c.subject == subject)
    ).scalar_one_or_none()
    email = claims.get("email") if isinstance(claims.get("email"), str) else None
    verified = claims.get("email_verified") is True
    name = claims.get("name")
    display = name if isinstance(name, str) and name else email or "Dataris user"
    if found_id is None:
        identity_id = uuid4()
        connection.execute(
            insert(users).values(
                id=identity_id,
                issuer=issuer,
                subject=subject,
                display_name=display[:255],
                email=email,
                email_verified=verified,
                active=True,
                created_at=now,
                updated_at=now,
            )
        )
        created = (
            connection.execute(select(users).where(users.c.id == identity_id)).mappings().one()
        )
        return dict(created)
    connection.execute(
        update(users)
        .where(users.c.id == found_id)
        .values(display_name=display[:255], email=email, email_verified=verified, updated_at=now)
    )
    updated = connection.execute(select(users).where(users.c.id == found_id)).mappings().one()
    return dict(updated)


@dataclass
class OIDCClient:
    oauth: OAuth
    enabled: bool
    redirect_uri: str

    @classmethod
    def from_settings(cls, settings: Any) -> OIDCClient:
        oauth = OAuth()
        if settings.oidc_issuer:
            oauth.register(
                "dataris",
                server_metadata_url=f"{settings.oidc_issuer.rstrip('/')}/.well-known/openid-configuration",
                client_id=settings.oidc_client_id,
                client_secret=settings.oidc_client_secret,
                client_kwargs={"scope": "openid profile email"},
                code_challenge_method="S256",
            )
        return cls(oauth, bool(settings.oidc_issuer), settings.oidc_redirect_uri)

    def provider(self):
        return self.oauth.create_client("dataris")


def create_session(
    connection: Connection, user_id: UUID, now: datetime, lifetime: int
) -> tuple[str, str, UUID]:
    raw, csrf = new_secret(), new_secret()
    session_id = uuid4()
    connection.execute(
        insert(sessions).values(
            id=session_id,
            token_hash=digest(raw),
            user_id=user_id,
            csrf_hash=digest(csrf),
            created_at=now,
            expires_at=now + timedelta(seconds=lifetime),
            revoked_at=None,
        )
    )
    return raw, csrf, session_id


def current_session(
    connection: Connection, raw: str | None, now: datetime
) -> dict[str, Any] | None:
    if not raw:
        return None
    row = (
        connection.execute(
            select(
                sessions.c.id.label("session_id"),
                sessions.c.user_id,
                sessions.c.csrf_hash,
                users.c.display_name,
                users.c.email,
                users.c.email_verified,
            )
            .join(users, sessions.c.user_id == users.c.id)
            .where(
                sessions.c.token_hash == digest(raw),
                sessions.c.revoked_at.is_(None),
                sessions.c.expires_at > now,
                users.c.active.is_(True),
            )
        )
        .mappings()
        .one_or_none()
    )
    return dict(row) if row else None


def audit(
    connection: Connection,
    actor: UUID | None,
    event: str,
    outcome: str,
    now: datetime,
    *,
    target: UUID | None = None,
) -> None:
    connection.execute(
        insert(audit_events).values(
            id=uuid4(),
            actor_user_id=actor,
            target_user_id=target,
            event=event,
            outcome=outcome,
            created_at=now,
        )
    )
