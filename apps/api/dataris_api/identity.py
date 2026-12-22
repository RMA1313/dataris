"""Persisted local identities, OIDC client configuration and opaque sessions."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID, uuid4

from authlib.integrations.starlette_client import OAuth
from authlib.integrations.starlette_client.apps import StarletteOAuth2App
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB

from dataris.registry import (
    assets as registry_assets,
)
from dataris.registry import (
    dataset_releases as registry_dataset_releases,
)
from dataris.registry import (
    dataset_snapshots as registry_dataset_snapshots,
)
from dataris.registry import (
    datasets as registry_datasets,
)
from dataris.registry import (
    projects,
    registry_identities,
)

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection

identity_metadata = MetaData()
registry_identities.to_metadata(identity_metadata)
registry_assets.to_metadata(identity_metadata)
registry_datasets.to_metadata(identity_metadata)
registry_dataset_releases.to_metadata(identity_metadata)
registry_dataset_snapshots.to_metadata(identity_metadata)
projects.to_metadata(identity_metadata)
recipes = Table(
    "transformation_recipes",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("workspace_id", Uuid(as_uuid=True), nullable=False),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("name", String(255), nullable=False),
    Column("description", String(4000), nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("updated_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("archived_at", DateTime(timezone=True)),
)
Index("ix_transformation_recipes_project", recipes.c.project_id, recipes.c.archived_at)
pipelines = Table(
    "pipelines",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("workspace_id", Uuid(as_uuid=True), nullable=False),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("name", String(255), nullable=False),
    Column("description", String(4000), nullable=False),
    Column("status", String(16), nullable=False),
    Column("current_revision", Integer, nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("updated_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("archived_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('draft','active','archived')", name="ck_pipelines_status"),
)
Index("ix_pipelines_project", pipelines.c.project_id, pipelines.c.archived_at)
quality_rules = Table(
    "quality_rules",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("name", String(255), nullable=False),
    Column("description", String(4000), nullable=False),
    Column("current_revision", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("updated_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("archived_at", DateTime(timezone=True)),
    UniqueConstraint("project_id", "name", name="uq_quality_rules_project_name"),
)
quality_rule_revisions = Table(
    "quality_rule_revisions",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "rule_id",
        Uuid(as_uuid=True),
        ForeignKey("quality_rules.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("revision", Integer, nullable=False),
    Column("rule_type", String(80), nullable=False),
    Column("scope", String(24), nullable=False),
    Column("column_name", String(255)),
    Column("severity", String(16), nullable=False),
    Column("parameters", JSONB, nullable=False),
    Column("threshold", JSONB),
    Column("fingerprint", String(64), nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("rule_id", "revision", name="uq_quality_rule_revision"),
)
quality_rule_sets = Table(
    "quality_rule_sets",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("name", String(255), nullable=False),
    Column("description", String(4000), nullable=False),
    Column("current_revision", Integer, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("updated_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("archived_at", DateTime(timezone=True)),
    UniqueConstraint("project_id", "name", name="uq_quality_rule_sets_project_name"),
)
quality_rule_set_revisions = Table(
    "quality_rule_set_revisions",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "rule_set_id",
        Uuid(as_uuid=True),
        ForeignKey("quality_rule_sets.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("revision", Integer, nullable=False),
    Column("bindings", JSONB, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("rule_set_id", "revision", name="uq_quality_rule_set_revision"),
)
quality_rule_set_assignments = Table(
    "quality_rule_set_assignments",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "rule_set_id",
        Uuid(as_uuid=True),
        ForeignKey("quality_rule_sets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("rule_set_revision", Integer, nullable=False),
    Column("dataset_id", Uuid(as_uuid=True)),
    Column("asset_id", Uuid(as_uuid=True)),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("rule_set_id", "dataset_id", "asset_id", name="uq_quality_assignment_subject"),
    CheckConstraint(
        "(dataset_id IS NULL) <> (asset_id IS NULL)", name="ck_quality_assignment_subject"
    ),
)
quality_evaluations = Table(
    "quality_evaluations",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column(
        "asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    ),
    Column(
        "rule_set_id",
        Uuid(as_uuid=True),
        ForeignKey("quality_rule_sets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("rule_set_revision", Integer, nullable=False),
    Column("input_checksum", String(64), nullable=False),
    Column("configuration_fingerprint", String(64), nullable=False),
    Column("evaluator_version", String(32), nullable=False),
    Column("status", String(24), nullable=False),
    Column("outcome", String(16), nullable=False),
    Column("submitted_by", Uuid(as_uuid=True), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("status IN ('succeeded','failed')", name="ck_quality_evaluation_status"),
    CheckConstraint(
        "outcome IN ('passed','failed','unknown')", name="ck_quality_evaluation_outcome"
    ),
)
quality_evaluation_results = Table(
    "quality_evaluation_results",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "evaluation_id",
        Uuid(as_uuid=True),
        ForeignKey("quality_evaluations.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("rule_id", Uuid(as_uuid=True), nullable=False),
    Column("rule_revision", Integer, nullable=False),
    Column("rule_type", String(80), nullable=False),
    Column("severity", String(16), nullable=False),
    Column("outcome", String(16), nullable=False),
    Column("evaluated_rows", Integer, nullable=False),
    Column("violation_count", Integer),
    Column("coverage", String(16), nullable=False),
    Column("evidence", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint(
        "evaluation_id", "rule_id", "rule_revision", name="uq_quality_evaluation_rule"
    ),
    CheckConstraint(
        "outcome IN ('passed','failed','unknown','unevaluated')", name="ck_quality_result_outcome"
    ),
)
quality_acceptance_decisions = Table(
    "quality_acceptance_decisions",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("asset_checksum", String(64), nullable=False),
    Column(
        "evaluation_id",
        Uuid(as_uuid=True),
        ForeignKey("quality_evaluations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("policy_ref", String(255), nullable=False),
    Column("policy_revision", String(128), nullable=False),
    Column("decision", String(16), nullable=False),
    Column("reason", String(4000), nullable=False),
    Column("actor_id", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "decision IN ('accepted','rejected','review')", name="ck_quality_acceptance_decision"
    ),
)
pipeline_revisions = Table(
    "pipeline_revisions",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "pipeline_id",
        Uuid(as_uuid=True),
        ForeignKey("pipelines.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("revision", Integer, nullable=False),
    Column("definition", JSONB, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("pipeline_id", "revision", name="uq_pipeline_revision"),
)
Index(
    "ix_pipeline_revisions_pipeline",
    pipeline_revisions.c.pipeline_id,
    pipeline_revisions.c.revision,
)
pipeline_runs = Table(
    "pipeline_runs",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "pipeline_id",
        Uuid(as_uuid=True),
        ForeignKey("pipelines.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("revision", Integer, nullable=False),
    Column("plan", JSONB, nullable=False),
    Column("status", String(24), nullable=False),
    Column("submitted_by", Uuid(as_uuid=True), nullable=False),
    Column("submission_key", String(128)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("id", "pipeline_id", name="uq_pipeline_run_scope"),
    UniqueConstraint("pipeline_id", "submission_key", name="uq_pipeline_run_submission_key"),
    CheckConstraint(
        "status IN ('queued','running','succeeded','failed','cancelled')",
        name="ck_pipeline_runs_status",
    ),
)
Index("ix_pipeline_runs_pipeline_created", pipeline_runs.c.pipeline_id, pipeline_runs.c.created_at)
pipeline_run_nodes = Table(
    "pipeline_run_nodes",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "run_id",
        Uuid(as_uuid=True),
        ForeignKey("pipeline_runs.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("node_id", String(128), nullable=False),
    Column("node_type", String(64), nullable=False),
    Column("status", String(24), nullable=False),
    Column("operation_id", Uuid(as_uuid=True)),
    Column("output_asset_ids", JSONB, nullable=False),
    Column("failure", JSONB, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("run_id", "node_id", name="uq_pipeline_run_node"),
    CheckConstraint(
        "status IN ('blocked','pending','queued','running','succeeded','failed','cancelled')",
        name="ck_pipeline_run_nodes_status",
    ),
)
Index("ix_pipeline_run_nodes_run_status", pipeline_run_nodes.c.run_id, pipeline_run_nodes.c.status)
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
    Column("resource_type", String(32)),
    Column("resource_id", String(128)),
    Column("scope_id", String(128)),
    Column("details", JSONB, nullable=False, server_default="{}"),
)
Index("ix_application_security_audit_created", audit_events.c.created_at)

workspaces = Table(
    "application_workspaces",
    identity_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("name", String(160), nullable=False),
    Column("description", Text),
    Column("status", String(16), nullable=False, server_default="active"),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
workspace_projects = Table(
    "application_workspace_projects",
    identity_metadata,
    Column(
        "workspace_id",
        Uuid(as_uuid=True),
        ForeignKey("application_workspaces.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("status", String(16), nullable=False, server_default="active"),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index("ix_application_workspace_projects_project", workspace_projects.c.project_id)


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
            registration: dict[str, Any] = {}
            if settings.oidc_metadata_url and settings.oidc_internal_origin:
                registration["client_cls"] = _DockerEndpointOIDCApp
                registration["external_issuer"] = settings.oidc_issuer
                registration["internal_origin"] = settings.oidc_internal_origin
            oauth.register(
                "dataris",
                server_metadata_url=settings.oidc_metadata_url
                or f"{settings.oidc_issuer.rstrip('/')}/.well-known/openid-configuration",
                client_id=settings.oidc_client_id,
                client_secret=settings.oidc_client_secret,
                client_kwargs={"scope": "openid profile email"},
                code_challenge_method="S256",
                **registration,
            )
        return cls(oauth, bool(settings.oidc_issuer), settings.oidc_redirect_uri)

    def provider(self):
        return self.oauth.create_client("dataris")


class _DockerEndpointOIDCApp(StarletteOAuth2App):
    def __init__(
        self,
        framework: Any,
        name: str,
        *,
        external_issuer: str,
        internal_origin: str,
        **kwargs: Any,
    ):
        super().__init__(framework, name, **kwargs)
        self.external_issuer = external_issuer
        self.internal_origin = internal_origin

    async def load_server_metadata(self) -> dict[str, Any]:
        metadata = await super().load_server_metadata()
        public = urlsplit(self.external_issuer)
        internal = urlsplit(self.internal_origin)
        metadata["issuer"] = self.external_issuer
        for key in ("token_endpoint", "jwks_uri", "userinfo_endpoint"):
            endpoint = metadata.get(key)
            if isinstance(endpoint, str):
                parsed = urlsplit(endpoint)
                metadata[key] = urlunsplit(
                    (internal.scheme, internal.netloc, parsed.path, parsed.query, parsed.fragment)
                )
        endpoint = metadata.get("authorization_endpoint")
        if isinstance(endpoint, str):
            parsed = urlsplit(endpoint)
            metadata["authorization_endpoint"] = urlunsplit(
                (public.scheme, public.netloc, parsed.path, parsed.query, parsed.fragment)
            )
        return metadata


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
    resource_type: str | None = None,
    resource_id: str | None = None,
    scope_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    connection.execute(
        insert(audit_events).values(
            id=uuid4(),
            actor_user_id=actor,
            target_user_id=target,
            event=event,
            outcome=outcome,
            created_at=now,
            resource_type=resource_type,
            resource_id=resource_id,
            scope_id=scope_id,
            details=details or {},
        )
    )
