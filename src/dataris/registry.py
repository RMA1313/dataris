"""Typed PostgreSQL operations for canonical source and dataset identities."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import parse_qsl, urlsplit
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    and_,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError

from dataris.validation import SchemaRegistry

if TYPE_CHECKING:
    from sqlalchemy.engine import Connection
    from sqlalchemy.engine.row import RowMapping

EntityKind = Literal[
    "publisher", "source", "collector", "dataset", "release", "snapshot", "distribution", "project"
]
ProjectEntityKind = Literal["source", "dataset"]
_PROJECT_REFERENCE_FIELDS: tuple[tuple[ProjectEntityKind, str], ...] = (
    ("source", "sources"),
    ("dataset", "datasets"),
)
ENTITY_CONTRACTS: dict[EntityKind, str] = {
    "publisher": "https://dataris.invalid/schemas/publisher.schema.json",
    "source": "https://dataris.invalid/schemas/source.schema.json",
    "collector": "https://dataris.invalid/schemas/collector.schema.json",
    "dataset": "https://dataris.invalid/schemas/dataset.schema.json",
    "project": "https://dataris.invalid/schemas/project.schema.json",
}
_MAX_PAGE_SIZE = 200
_MAX_RESOLUTION_CANDIDATES = 50


registry_metadata = MetaData()

registry_identities = Table(
    "registry_identities",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("kind", String(32), nullable=False),
)

publishers = Table(
    "publishers",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("name", String(255), nullable=False),
    Column("description", String),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
sources = Table(
    "sources",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("publisher_id", Uuid(as_uuid=True), ForeignKey("publishers.id", ondelete="RESTRICT")),
    Column("name", String(255), nullable=False),
    Column("description", String),
    Column("configuration", JSONB, nullable=False),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
collectors = Table(
    "collectors",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("name", String(255), nullable=False),
    Column("version", String(255), nullable=False),
    Column("descriptor", JSONB, nullable=False),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("name", "version", name="uq_collectors_name_version"),
)
datasets = Table(
    "datasets",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("name", String(255)),
    Column("description", String),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
dataset_releases = Table(
    "dataset_releases",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("version", String(512)),
    Column("version_known", Boolean, nullable=False),
    Column("published_at", DateTime(timezone=True)),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("registered_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("supersedes_id", Uuid(as_uuid=True)),
    UniqueConstraint("dataset_id", "version", name="uq_dataset_releases_dataset_version"),
    UniqueConstraint("dataset_id", "id", name="uq_dataset_releases_dataset_id"),
    CheckConstraint(
        "(version_known AND version IS NOT NULL) OR (NOT version_known AND version IS NULL)",
        name="ck_dataset_releases_version_state",
    ),
    ForeignKeyConstraint(
        ["dataset_id", "supersedes_id"],
        ["dataset_releases.dataset_id", "dataset_releases.id"],
        name="fk_dataset_releases_supersedes_same_dataset",
    ),
)
dataset_snapshots = Table(
    "dataset_snapshots",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("release_id", Uuid(as_uuid=True)),
    Column("observed_at", DateTime(timezone=True), nullable=False),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("registered_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("dataset_id", "id", name="uq_dataset_snapshots_dataset_id"),
    ForeignKeyConstraint(
        ["dataset_id", "release_id"],
        ["dataset_releases.dataset_id", "dataset_releases.id"],
        name="fk_dataset_snapshots_release_same_dataset",
    ),
)
distributions = Table(
    "distributions",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("release_id", Uuid(as_uuid=True)),
    Column("source_id", Uuid(as_uuid=True), ForeignKey("sources.id", ondelete="RESTRICT")),
    Column("access_url", String(2048), nullable=False),
    Column("media_type", String(255)),
    Column("format", String(255)),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("registered_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(
        ["dataset_id", "release_id"],
        ["dataset_releases.dataset_id", "dataset_releases.id"],
        name="fk_distributions_release_same_dataset",
    ),
    ForeignKeyConstraint(
        ["source_id", "dataset_id"],
        ["source_datasets.source_id", "source_datasets.dataset_id"],
        name="fk_distributions_source_dataset",
    ),
    UniqueConstraint("dataset_id", "id", name="uq_distributions_dataset_id"),
)
source_datasets = Table(
    "source_datasets",
    registry_metadata,
    Column(
        "source_id",
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    UniqueConstraint("source_id", "dataset_id", name="uq_source_datasets_pair"),
)
source_collectors = Table(
    "source_collectors",
    registry_metadata,
    Column(
        "source_id",
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "collector_id",
        Uuid(as_uuid=True),
        ForeignKey("collectors.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
)
external_identifiers = Table(
    "external_identifiers",
    registry_metadata,
    Column("scheme", String(255), primary_key=True),
    Column("value", String(2048), primary_key=True),
    Column("entity_kind", String(32), nullable=False),
    Column("entity_id", Uuid(as_uuid=True), nullable=False),
    Column("verified", Boolean, nullable=False, server_default="false"),
    UniqueConstraint(
        "entity_kind", "entity_id", "scheme", "value", name="uq_external_identifiers_entity"
    ),
)
projects = Table(
    "projects",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("name", String(255), nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
packages = Table(
    "packages",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("fingerprint", String(64), nullable=False, unique=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("subject", JSONB, nullable=False),
    Column("asset_ids", JSONB, nullable=False),
    Column("location", String, nullable=False),
    Column("manifest_sha256", String(64), nullable=False),
    Column("validation", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("fingerprint ~ '^[a-f0-9]{64}$'", name="ck_packages_fingerprint_sha256"),
    CheckConstraint("manifest_sha256 ~ '^[a-f0-9]{64}$'", name="ck_packages_manifest_sha256"),
)
delivery_publications = Table(
    "delivery_publications",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "package_id",
        Uuid(as_uuid=True),
        ForeignKey("packages.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("destination_id", Uuid(as_uuid=True), nullable=False),
    Column("destination_configuration", JSONB, nullable=False, server_default="{}"),
    Column("subject", JSONB, nullable=False),
    Column("destination", String, nullable=False),
    Column("status", String(24), nullable=False),
    Column("evidence", JSONB, nullable=False),
    Column("acknowledgment", String(24), nullable=False, server_default="not_requested"),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("status IN ('complete', 'failed')", name="ck_delivery_publications_status"),
    CheckConstraint(
        "acknowledgment IN ('not_requested', 'pending', 'acknowledged', 'rejected')",
        name="ck_delivery_publications_ack",
    ),
)
delivery_destinations = Table(
    "delivery_destinations",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("name", String(255), nullable=False),
    Column("destination_type", String(32), nullable=False),
    Column("uri", String, nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("redistribution_policy", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "destination_type IN ('local_archive', 's3')", name="ck_delivery_destinations_type"
    ),
    UniqueConstraint("project_id", "name", name="uq_delivery_destinations_project_name"),
)
delivery_attempts = Table(
    "delivery_attempts",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "publication_id",
        Uuid(as_uuid=True),
        ForeignKey("delivery_publications.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("outcome", String(24), nullable=False),
    Column("evidence", JSONB, nullable=False),
    Column("failure", String),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("completed_at", DateTime(timezone=True)),
    CheckConstraint(
        "outcome IN ('running', 'succeeded', 'no_change', 'failed', 'blocked', 'partial')",
        name="ck_delivery_attempts_outcome",
    ),
)
# Asset/storage tables are declared here so the registry metadata remains the single
# Alembic drift target. Typed operations live in asset_registry.py.
storage_roots = Table(
    "storage_roots",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("storage_type", String(32), nullable=False),
    Column("role", String(32), nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "storage_type IN ('local_filesystem', 'network_filesystem', 'object_storage', "
        "'rclone_remote')",
        name="ck_storage_roots_type",
    ),
)
assets = Table(
    "assets",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("dataset_id", Uuid(as_uuid=True)),
    Column("release_id", Uuid(as_uuid=True)),
    Column("snapshot_id", Uuid(as_uuid=True)),
    Column("role", String(32), nullable=False),
    Column("original_filename", String),
    Column("media_type", String(255)),
    Column("byte_size", BigInteger, nullable=False),
    Column("integrity", JSONB, nullable=False),
    Column("provenance_refs", JSONB, nullable=False),
    Column("relationships", JSONB, nullable=False),
    Column("state", String(32), nullable=False),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="RESTRICT"),
    ForeignKeyConstraint(
        ["dataset_id", "release_id"],
        ["dataset_releases.dataset_id", "dataset_releases.id"],
        name="fk_assets_release_same_dataset",
    ),
    ForeignKeyConstraint(
        ["dataset_id", "snapshot_id"],
        ["dataset_snapshots.dataset_id", "dataset_snapshots.id"],
        name="fk_assets_snapshot_same_dataset",
    ),
    CheckConstraint("byte_size >= 0", name="ck_assets_byte_size"),
    CheckConstraint(
        "role IN ('original', 'extracted', 'derived', 'supporting_evidence')", name="ck_assets_role"
    ),
    CheckConstraint("state IN ('staging', 'finalized', 'incomplete')", name="ck_assets_state"),
    CheckConstraint(
        "(release_id IS NULL OR dataset_id IS NOT NULL) AND "
        "(snapshot_id IS NULL OR dataset_id IS NOT NULL)",
        name="ck_assets_version_requires_dataset",
    ),
    UniqueConstraint("dataset_id", "id", name="uq_assets_dataset_id"),
)
asset_distributions = Table(
    "asset_distributions",
    registry_metadata,
    Column("dataset_id", Uuid(as_uuid=True), nullable=False),
    Column("asset_id", Uuid(as_uuid=True), nullable=False, primary_key=True),
    Column("distribution_id", Uuid(as_uuid=True), nullable=False, primary_key=True),
    ForeignKeyConstraint(
        ["dataset_id", "asset_id"],
        ["assets.dataset_id", "assets.id"],
        name="fk_asset_distributions_asset_same_dataset",
    ),
    ForeignKeyConstraint(
        ["dataset_id", "distribution_id"],
        ["distributions.dataset_id", "distributions.id"],
        name="fk_asset_distributions_distribution_same_dataset",
    ),
)
asset_locations = Table(
    "asset_locations",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    ),
    Column(
        "storage_id",
        Uuid(as_uuid=True),
        ForeignKey("storage_roots.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("relative_path", String(4096), nullable=False),
    Column("availability", String(32), nullable=False),
    Column("integrity_status", String(32), nullable=False),
    Column("verification", JSONB),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("storage_id", "relative_path", name="uq_asset_locations_root_path"),
    CheckConstraint(
        "availability IN ('available', 'missing', 'inaccessible', 'deleted')",
        name="ck_asset_locations_availability",
    ),
    CheckConstraint(
        "integrity_status IN ('unverified', 'verified', 'corrupted')",
        name="ck_asset_locations_integrity",
    ),
)
project_storage_policies = Table(
    "project_storage_policies",
    registry_metadata,
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("purpose", String(32), primary_key=True),
    Column(
        "storage_id",
        Uuid(as_uuid=True),
        ForeignKey("storage_roots.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "purpose IN ('preserved_data','derived_outputs','temporary_workspace','archive',"
        "'bronze_outputs','silver_outputs','gold_outputs','supporting_evidence','packages','delivery')",
        name="ck_project_storage_policy_purpose",
    ),
)
project_storage_locations = Table(
    "project_storage_locations",
    registry_metadata,
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "storage_id",
        Uuid(as_uuid=True),
        ForeignKey("storage_roots.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
project_storage_quotas = Table(
    "project_storage_quotas",
    registry_metadata,
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("quota_bytes", BigInteger, nullable=False),
    Column("operation_limit_bytes", BigInteger, nullable=False),
    Column("temporary_limit_bytes", BigInteger, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "quota_bytes >= 0 AND operation_limit_bytes >= 0 AND temporary_limit_bytes >= 0",
        name="ck_project_storage_quota_nonnegative",
    ),
)
project_storage_reservations = Table(
    "project_storage_reservations",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("operation_id", String(128), nullable=False),
    Column("purpose", String(32), nullable=False),
    Column("reserved_bytes", BigInteger, nullable=False),
    Column("actual_bytes", BigInteger),
    Column("asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="SET NULL")),
    Column("state", String(16), nullable=False),
    Column("owner_pid", BigInteger),
    Column("owner_host", String(255)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("project_id", "operation_id", name="uq_project_storage_reservation_operation"),
    CheckConstraint(
        "reserved_bytes >= 0 AND (actual_bytes IS NULL OR actual_bytes >= 0)",
        name="ck_project_storage_reservation_bytes",
    ),
    CheckConstraint(
        "state IN ('active','committed','released')", name="ck_project_storage_reservation_state"
    ),
    CheckConstraint(
        "(state = 'committed' AND actual_bytes IS NOT NULL AND asset_id IS NOT NULL) "
        "OR (state <> 'committed' AND actual_bytes IS NULL AND asset_id IS NULL)",
        name="ck_project_storage_reservation_commit_evidence",
    ),
)
application_upload_sessions = Table(
    "application_upload_sessions",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("user_id", Uuid(as_uuid=True), nullable=False),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "storage_id",
        Uuid(as_uuid=True),
        ForeignKey("storage_roots.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "reservation_id",
        Uuid(as_uuid=True),
        ForeignKey("project_storage_reservations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("filename", String(180), nullable=False),
    Column("media_type", String(255), nullable=False),
    Column("description", String(4000), nullable=False, server_default=""),
    Column("expected_size", BigInteger, nullable=False),
    Column("expected_sha256", String(64), nullable=False),
    Column("committed_offset", BigInteger, nullable=False, server_default="0"),
    Column(
        "committed_sha256",
        String(64),
        nullable=False,
        server_default="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    ),
    Column("status", String(16), nullable=False, server_default="active"),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("asset_id", Uuid(as_uuid=True)),
    Column("location_id", Uuid(as_uuid=True), nullable=False),
    Column("sha256", String(64)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "expected_size > 0 AND committed_offset >= 0 AND committed_offset <= expected_size",
        name="ck_upload_session_offsets",
    ),
    CheckConstraint(
        "status IN ('active','finalizing','finalized','cancelled','expired','failed')",
        name="ck_upload_session_status",
    ),
    Index("ix_upload_sessions_project", "project_id", "user_id", "status"),
)
storage_transfers = Table(
    "storage_transfers",
    registry_metadata,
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
    Column(
        "source_location_id",
        Uuid(as_uuid=True),
        ForeignKey("asset_locations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "destination_storage_id",
        Uuid(as_uuid=True),
        ForeignKey("storage_roots.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("destination_path", String(4096), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("status", String(16), nullable=False),
    Column("attempts", BigInteger, nullable=False, server_default="0"),
    Column("owner_pid", BigInteger),
    Column("owner_host", String(255)),
    Column("integrity", JSONB, nullable=False, server_default="{}"),
    Column("recovery", JSONB, nullable=False, server_default="{}"),
    Column(
        "destination_location_id",
        Uuid(as_uuid=True),
        ForeignKey("asset_locations.id", ondelete="RESTRICT"),
    ),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("kind IN ('replicate','relocate')", name="ck_storage_transfer_kind"),
    CheckConstraint(
        "status IN ('pending','running','failed','verified','completed')",
        name="ck_storage_transfer_status",
    ),
)
acquisitions = Table(
    "acquisitions",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "source_id",
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("distribution_id", Uuid(as_uuid=True)),
    Column(
        "storage_id",
        Uuid(as_uuid=True),
        ForeignKey("storage_roots.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="RESTRICT")),
    Column("requested_url", String(2048), nullable=False),
    Column("status", String(24), nullable=False),
    Column("failure_category", String(32)),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True)),
    Column("byte_size", BigInteger),
    Column("sha256", String(64)),
    Column("response_metadata", JSONB, nullable=False, server_default="{}"),
    Column("owner_host", String(255)),
    Column("owner_boot_id", String(128)),
    Column("owner_pid", BigInteger),
    Column("owner_started_at", Float),
    Column("cancellation_requested_at", DateTime(timezone=True)),
    Column("cancellation_requested_by", Uuid(as_uuid=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(
        ["dataset_id", "distribution_id"],
        ["distributions.dataset_id", "distributions.id"],
        name="fk_acquisitions_distribution_same_dataset",
    ),
    CheckConstraint(
        "status IN ('running', 'succeeded', 'failed', 'cancelled')", name="ck_acquisitions_status"
    ),
    CheckConstraint(
        "(cancellation_requested_at IS NULL) = (cancellation_requested_by IS NULL)",
        name="ck_acquisitions_cancellation_actor",
    ),
    CheckConstraint("byte_size IS NULL OR byte_size >= 0", name="ck_acquisitions_byte_size"),
    CheckConstraint("sha256 IS NULL OR sha256 ~ '^[a-f0-9]{64}$'", name="ck_acquisitions_sha256"),
)
api_checkpoints = Table(
    "api_checkpoints",
    registry_metadata,
    Column(
        "source_id",
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("scope_key", String(512), primary_key=True),
    Column("cursor", String(2048)),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
processing_executions = Table(
    "processing_executions",
    registry_metadata,
    Column(
        "id",
        Uuid(as_uuid=True),
        ForeignKey("registry_identities.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("configuration_identity", String(64), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("status", String(24), nullable=False),
    Column("application_operation_id", Uuid(as_uuid=True)),
    Column("application_attempt", BigInteger),
    Column("stage_outcomes", JSONB, nullable=False),
    Column("evidence_refs", JSONB, nullable=False, server_default="[]"),
    Column("result", JSONB, nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "status IN ('running', 'succeeded', 'failed', 'cancelled')",
        name="ck_processing_executions_status",
    ),
    CheckConstraint(
        "configuration_identity ~ '^[a-f0-9]{64}$'", name="ck_processing_executions_config_sha256"
    ),
    CheckConstraint(
        "fingerprint ~ '^[a-f0-9]{64}$'", name="ck_processing_executions_fingerprint_sha256"
    ),
)

gold_recipe_revisions = Table(
    "gold_recipe_revisions",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("recipe_id", Uuid(as_uuid=True), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("input_dependencies", JSONB, nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("recipe_id", "revision", name="uq_gold_recipe_revision"),
)
Index(
    "ix_gold_recipe_revisions_recipe",
    gold_recipe_revisions.c.recipe_id,
    gold_recipe_revisions.c.revision,
)

application_operations = Table(
    "application_operations",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("submitted_by", Uuid(as_uuid=True), nullable=False),
    Column("kind", String(32), nullable=False),
    Column("requested_url", Text),
    Column("request_configuration", JSONB),
    Column("request_fingerprint", String(64)),
    Column("recipe_id", Uuid(as_uuid=True)),
    Column("recipe_revision", Integer),
    Column("configuration_fingerprint", String(64)),
    Column("reference_asset_ids", JSONB, nullable=False, server_default="[]"),
    Column("source_id", Uuid(as_uuid=True), ForeignKey("sources.id", ondelete="RESTRICT")),
    Column("dataset_id", Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT")),
    Column(
        "product_version_id",
        Uuid(as_uuid=True),
        ForeignKey("data_product_versions.id", ondelete="RESTRICT"),
    ),
    Column(
        "delivery_destination_id",
        Uuid(as_uuid=True),
        ForeignKey("delivery_destinations.id", ondelete="RESTRICT"),
    ),
    Column(
        "input_asset_id",
        Uuid(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=True,
    ),
    Column(
        "output_storage_id",
        Uuid(as_uuid=True),
        ForeignKey("storage_roots.id", ondelete="RESTRICT"),
        nullable=True,
    ),
    Column("airflow_run_id", String(250), nullable=False, unique=True),
    Column("status", String(24), nullable=False),
    Column("cancellation_requested_at", DateTime(timezone=True)),
    Column("cancellation_requested_by", Uuid(as_uuid=True)),
    Column("dispatch_handed_off_at", DateTime(timezone=True)),
    Column("attempt", BigInteger, nullable=False, server_default="0"),
    Column("owner_host", String(255)),
    Column("owner_boot_id", String(128)),
    Column("owner_pid", BigInteger),
    Column("owner_started_at", Float),
    Column(
        "execution_id",
        Uuid(as_uuid=True),
        ForeignKey("processing_executions.id", ondelete="RESTRICT"),
    ),
    Column("output_asset_ids", JSONB, nullable=False, server_default="[]"),
    Column("failure", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "kind IN ('bronze','url','api','crawl','silver','gold','package','publication')",
        name="ck_application_operations_kind",
    ),
    CheckConstraint(
        "kind <> 'silver' OR (recipe_id IS NOT NULL AND recipe_revision IS NOT NULL "
        "AND configuration_fingerprint IS NOT NULL AND input_asset_id IS NOT NULL "
        "AND output_storage_id IS NOT NULL)",
        name="ck_application_operations_silver_binding",
    ),
    CheckConstraint(
        "kind <> 'gold' OR (recipe_id IS NOT NULL AND recipe_revision IS NOT NULL "
        "AND configuration_fingerprint IS NOT NULL AND request_configuration IS NOT NULL "
        "AND output_storage_id IS NOT NULL)",
        name="ck_application_operations_gold_binding",
    ),
    CheckConstraint(
        "status IN ('queued','running','succeeded','failed','cancelled')",
        name="ck_application_operations_status",
    ),
    CheckConstraint("attempt >= 0", name="ck_application_operations_attempt"),
    CheckConstraint(
        "(cancellation_requested_at IS NULL) = (cancellation_requested_by IS NULL)",
        name="ck_application_operations_cancellation_actor",
    ),
    Index("ix_application_operations_project_created", "project_id", "created_at"),
    Index("ix_application_operations_recipe", "recipe_id", "recipe_revision"),
)

web_crawl_configurations = Table(
    "web_crawl_configurations",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "source_id",
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("name", String(255), nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("project_id", "name", name="uq_web_crawl_configurations_project_name"),
)
web_crawl_runs = Table(
    "web_crawl_runs",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "configuration_id",
        Uuid(as_uuid=True),
        ForeignKey("web_crawl_configurations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "operation_id",
        Uuid(as_uuid=True),
        ForeignKey("application_operations.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    ),
    Column("status", String(24), nullable=False),
    Column("started_at", DateTime(timezone=True)),
    Column("completed_at", DateTime(timezone=True)),
    Column("progress", JSONB, nullable=False, server_default="{}"),
    Column("failure", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "status IN ('queued','running','succeeded','failed','cancelled')",
        name="ck_web_crawl_runs_status",
    ),
)
web_crawl_candidates = Table(
    "web_crawl_candidates",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "run_id",
        Uuid(as_uuid=True),
        ForeignKey("web_crawl_runs.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("url", Text, nullable=False),
    Column("url_sha256", String(64), nullable=False),
    Column("resource_type", String(32), nullable=False),
    Column("title", Text),
    Column("content_type", String(255)),
    Column("status_code", Integer),
    Column("depth", Integer, nullable=False, server_default="0"),
    Column("provenance", JSONB, nullable=False, server_default="{}"),
    Column("selected_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("run_id", "url_sha256", name="uq_web_crawl_candidates_run_url"),
)
Index(
    "ix_web_crawl_runs_configuration_created",
    web_crawl_runs.c.configuration_id,
    web_crawl_runs.c.created_at,
)

acquisition_schedules = Table(
    "acquisition_schedules",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("created_by", Uuid(as_uuid=True), nullable=False),
    Column("execution_principal_id", Uuid(as_uuid=True), nullable=False),
    Column("name", String(255), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("schedule_type", String(16), nullable=False),
    Column("schedule_value", String(255), nullable=False),
    Column("timezone", String(64), nullable=False),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("next_run_at", DateTime(timezone=True)),
    Column("next_dispatch_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("kind IN ('url','api','crawl')", name="ck_acquisition_schedules_kind"),
    CheckConstraint(
        "schedule_type IN ('once','interval','cron')", name="ck_acquisition_schedules_type"
    ),
    UniqueConstraint("project_id", "name", name="uq_acquisition_schedules_project_name"),
)
acquisition_schedule_runs = Table(
    "acquisition_schedule_runs",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "schedule_id",
        Uuid(as_uuid=True),
        ForeignKey("acquisition_schedules.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("scheduled_for", DateTime(timezone=True), nullable=False),
    Column(
        "operation_id",
        Uuid(as_uuid=True),
        ForeignKey("application_operations.id", ondelete="RESTRICT"),
    ),
    Column("status", String(16), nullable=False),
    Column("claimed_at", DateTime(timezone=True)),
    Column("claim_token", Uuid(as_uuid=True)),
    Column("failure", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("schedule_id", "scheduled_for", name="uq_acquisition_schedule_runs_tick"),
)
Index(
    "ix_acquisition_schedules_due",
    acquisition_schedules.c.enabled,
    acquisition_schedules.c.next_dispatch_at,
)
Index(
    "ix_web_crawl_candidates_run_created",
    web_crawl_candidates.c.run_id,
    web_crawl_candidates.c.created_at,
)
application_operation_checkpoints = Table(
    "application_operation_checkpoints",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "operation_id",
        Uuid(as_uuid=True),
        ForeignKey("application_operations.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("attempt", BigInteger, nullable=False),
    Column(
        "execution_id",
        Uuid(as_uuid=True),
        ForeignKey("processing_executions.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("stage", String(64), nullable=False),
    Column(
        "input_asset_id",
        Uuid(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("input_sha256", String(64), nullable=False),
    Column("configuration_identity", String(64), nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("committed_progress", JSONB, nullable=False),
    Column("verified_outputs", JSONB, nullable=False),
    Column("resume_eligible", Boolean, nullable=False),
    Column("diagnostics", JSONB, nullable=False, server_default="{}"),
    Column("version", Integer, nullable=False, server_default="1"),
    Column("checkpointed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint(
        "operation_id", "attempt", "stage", name="uq_operation_checkpoint_attempt_stage"
    ),
    CheckConstraint("attempt > 0", name="ck_operation_checkpoint_attempt"),
    CheckConstraint("input_sha256 ~ '^[a-f0-9]{64}$'", name="ck_operation_checkpoint_input_sha256"),
    CheckConstraint(
        "configuration_identity ~ '^[a-f0-9]{64}$'", name="ck_operation_checkpoint_config_sha256"
    ),
    CheckConstraint(
        "fingerprint ~ '^[a-f0-9]{64}$'", name="ck_operation_checkpoint_fingerprint_sha256"
    ),
    Index(
        "ix_operation_checkpoints_operation",
        "operation_id",
        "attempt",
        "checkpointed_at",
    ),
)
layer_acceptance_decisions = Table(
    "layer_acceptance_decisions",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    ),
    Column("fingerprint", String(64), nullable=False),
    Column("decision", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("asset_id", "fingerprint", name="uq_layer_acceptance_fingerprint"),
)
data_products = Table(
    "data_products",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("name", String(255), nullable=False),
    Column("description", String(4000), nullable=False, server_default=""),
    Column("license", String(255)),
    Column("metadata", JSONB, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("archived_at", DateTime(timezone=True)),
    UniqueConstraint("project_id", "name", name="uq_data_products_project_name"),
)
data_product_versions = Table(
    "data_product_versions",
    registry_metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("product_ref", Uuid(as_uuid=True), nullable=False),
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("version", String(255), nullable=False),
    Column(
        "asset_id", Uuid(as_uuid=True), ForeignKey("assets.id", ondelete="RESTRICT"), nullable=False
    ),
    Column(
        "acceptance_id",
        Uuid(as_uuid=True),
        ForeignKey("layer_acceptance_decisions.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("document", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("product_ref", "version", name="uq_data_product_version"),
    UniqueConstraint("product_ref", "asset_id", name="uq_data_product_asset_version"),
    Index("ix_data_product_product", "product_ref", "created_at"),
)
Index(
    "ix_processing_executions_reuse",
    processing_executions.c.asset_id,
    processing_executions.c.fingerprint,
    processing_executions.c.status,
    processing_executions.c.completed_at,
)
project_sources = Table(
    "project_sources",
    registry_metadata,
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "source_id",
        Uuid(as_uuid=True),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("scope", String(32), nullable=False, server_default="project"),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("configuration", JSONB, nullable=False, server_default="{}"),
    CheckConstraint("scope IN ('project', 'source')", name="ck_project_sources_scope"),
)
project_datasets = Table(
    "project_datasets",
    registry_metadata,
    Column(
        "project_id",
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column(
        "dataset_id",
        Uuid(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
    Column("scope", String(32), nullable=False, server_default="project"),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("configuration", JSONB, nullable=False, server_default="{}"),
    CheckConstraint("scope IN ('project', 'dataset')", name="ck_project_datasets_scope"),
)
Index(
    "ix_project_sources_source_project", project_sources.c.source_id, project_sources.c.project_id
)
Index(
    "ix_project_datasets_dataset_project",
    project_datasets.c.dataset_id,
    project_datasets.c.project_id,
)
Index(
    "ix_external_identifiers_entity",
    external_identifiers.c.entity_kind,
    external_identifiers.c.entity_id,
)


def registry_metadata_for_schema(schema: str | None = None) -> MetaData:
    """Copy registry definitions into metadata for Alembic's configured schema."""
    selected_schema = None if schema == "public" else schema
    selected = MetaData(schema=selected_schema)
    for table in registry_metadata.sorted_tables:
        if selected_schema is None:
            table.to_metadata(selected)
        else:
            table.to_metadata(selected, schema=selected_schema)
    return selected


class RegistryError(ValueError):
    """Base class for safe registry domain errors."""


class IdentityConflictError(RegistryError):
    """A canonical or verified external identity is already assigned elsewhere."""


class RegistryValidationError(RegistryError):
    """A registry record did not meet its authoritative structural contract."""


@dataclass(frozen=True)
class RegistryRecord:
    kind: EntityKind
    id: UUID
    name: str | None
    description: str | None
    metadata: Mapping[str, Any]
    configuration: Mapping[str, Any] | None = None
    descriptor: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ProjectAssociation:
    project_id: UUID
    entity_kind: ProjectEntityKind
    entity_id: UUID
    scope: str
    enabled: bool
    configuration: Mapping[str, Any]


@dataclass(frozen=True)
class ReconciliationResult:
    outcome: Literal["created", "unchanged", "updated", "conflicting", "unresolved"]
    entity_kind: str
    identity: UUID | None
    detail: str


@dataclass(frozen=True)
class ReconciliationPlan:
    project: Mapping[str, Any]
    results: tuple[ReconciliationResult, ...]


@dataclass(frozen=True)
class DatasetVersionRecord:
    """A publisher release, observed snapshot, or dataset distribution."""

    kind: Literal["release", "snapshot", "distribution"]
    id: UUID
    dataset_id: UUID
    release_id: UUID | None
    version: str | None
    version_known: bool | None
    published_at: Any | None
    observed_at: Any | None
    access_url: str | None
    source_id: UUID | None
    media_type: str | None
    format: str | None
    metadata: Mapping[str, Any]


@dataclass(frozen=True)
class IdentityEvidence:
    """A verified external identifier that supports an exact resolution."""

    scheme: str
    value: str
    authority: str
    entity_kind: EntityKind
    scope: str


@dataclass(frozen=True)
class IdentityCandidate:
    """A descriptive similarity suggestion that does not establish identity."""

    entity: RegistryRecord
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class IdentityResolution:
    """Read-only exact, candidate, none, or conflicting identity evidence."""

    outcome: Literal["exact", "candidate", "none", "conflict"]
    entity: RegistryRecord | None
    matched_identifiers: tuple[IdentityEvidence, ...]
    candidates: tuple[IdentityCandidate, ...]
    conflicting_entities: tuple[RegistryRecord, ...]
    limitations: tuple[str, ...]


class Registry:
    """Persistence operations using caller-owned SQLAlchemy transactions."""

    def __init__(self, validator: SchemaRegistry | None = None) -> None:
        self._validator = validator if validator is not None else SchemaRegistry()

    def register_package(
        self,
        connection: Connection,
        *,
        identity: UUID,
        project_id: UUID,
        subject: Mapping[str, Any],
        asset_ids: Sequence[UUID],
        location: str,
        fingerprint: str,
        manifest_sha256: str,
        validation: Mapping[str, Any],
    ) -> Mapping[str, Any]:
        values = {
            "id": identity,
            "fingerprint": fingerprint,
            "project_id": project_id,
            "subject": dict(subject),
            "asset_ids": [str(item) for item in asset_ids],
            "location": location,
            "manifest_sha256": manifest_sha256,
            "validation": dict(validation),
        }
        connection.execute(pg_insert(packages).values(**values).on_conflict_do_nothing())
        row = (
            connection.execute(select(packages).where(packages.c.fingerprint == fingerprint))
            .mappings()
            .one_or_none()
        )
        if row is None or any(row[key] != value for key, value in values.items() if key != "id"):
            raise IdentityConflictError("Package fingerprint conflicts with registered evidence")
        return dict(row)

    def get_package(self, connection: Connection, identity: UUID) -> Mapping[str, Any] | None:
        row = (
            connection.execute(select(packages).where(packages.c.id == identity))
            .mappings()
            .one_or_none()
        )
        return None if row is None else dict(row)

    def register_delivery_destination(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> Mapping[str, Any]:
        project_id = UUID(str(document["project_id"]))
        identity = UUID(str(document["id"]))
        policy = dict(document.get("redistribution_policy", {}))
        allowed_fields = {
            "id",
            "project_id",
            "name",
            "type",
            "uri",
            "configuration",
            "redistribution_policy",
        }
        if set(document) - allowed_fields:
            raise RegistryValidationError(
                "Destination contains unsupported or secret-bearing fields"
            )
        values = {
            "id": identity,
            "project_id": project_id,
            "name": document["name"],
            "destination_type": document["type"],
            "uri": document["uri"],
            "configuration": dict(document.get("configuration", {})),
            "redistribution_policy": policy,
        }
        safe_configuration = dict(values["configuration"])
        self._reject_secrets(safe_configuration)
        endpoint = urlsplit(str(values["uri"]))
        if (
            endpoint.username
            or endpoint.password
            or any(
                term in key.lower()
                for key, _ in parse_qsl(endpoint.query, keep_blank_values=True)
                for term in ("password", "token", "secret", "credential", "signature", "key")
            )
        ):
            raise RegistryValidationError("Destination URI cannot contain credentials or tokens")
        if set(safe_configuration) - {"rclone_config_env"}:
            raise RegistryValidationError(
                "Destination configuration may contain only credential references"
            )
        environment_ref = safe_configuration.get("rclone_config_env")
        if environment_ref is not None and (
            not isinstance(environment_ref, str)
            or not environment_ref
            or not environment_ref.replace("_", "a").isalnum()
            or environment_ref[0].isdigit()
        ):
            raise RegistryValidationError("rclone_config_env must name an environment variable")
        policy_contract = "https://dataris.invalid/schemas/delivery.schema.json"
        try:
            self._validator.validate(policy_contract, policy)
        except (ValueError, KeyError) as error:
            raise RegistryValidationError("Delivery policy does not meet its contract") from error
        if (
            policy.get("kind") != "delivery_policy"
            or str(policy.get("project_ref")) != str(project_id)
            or str(policy.get("destination_ref")) != str(identity)
        ):
            raise RegistryValidationError("Delivery policy identity does not match destination")
        project = self.get_project(connection, project_id)
        if project is None or not project.configuration or not project.configuration.get("enabled"):
            raise RegistryValidationError("Destination project is unknown or disabled")
        configured = project.configuration.get("delivery_destinations", [])
        if not any(
            str(item.get("id")) == str(identity)
            and item.get("type") == document["type"]
            and item.get("uri") == document["uri"]
            for item in configured
        ):
            raise RegistryValidationError("Destination is not explicitly configured for project")
        connection.execute(
            pg_insert(delivery_destinations).values(**values).on_conflict_do_nothing()
        )
        row = (
            connection.execute(
                select(delivery_destinations).where(delivery_destinations.c.id == identity)
            )
            .mappings()
            .one_or_none()
        )
        if row is None or any(row[key] != value for key, value in values.items()):
            raise IdentityConflictError(
                "Delivery destination identity conflicts with stored configuration"
            )
        return dict(row)

    def get_delivery_destination(
        self, connection: Connection, identity: UUID
    ) -> Mapping[str, Any] | None:
        row = (
            connection.execute(
                select(delivery_destinations).where(delivery_destinations.c.id == identity)
            )
            .mappings()
            .one_or_none()
        )
        return None if row is None else dict(row)

    def start_delivery(
        self,
        connection: Connection,
        *,
        package_id: UUID,
        project_id: UUID,
        destination_id: UUID,
        subject: Mapping[str, Any],
        destination: str,
        destination_configuration: Mapping[str, Any],
    ) -> tuple[UUID, UUID]:
        package = connection.execute(
            select(packages.c.fingerprint).where(packages.c.id == package_id)
        ).scalar_one_or_none()
        if package is None:
            raise RegistryError("Unknown package identity")
        publication_id = uuid5(
            NAMESPACE_URL,
            f"{project_id}:{destination_id}:{subject['id']}:{subject['version']}:{package}",
        )
        connection.execute(
            pg_insert(delivery_publications)
            .values(
                id=publication_id,
                package_id=package_id,
                project_id=project_id,
                destination_id=destination_id,
                subject=dict(subject),
                destination=destination,
                destination_configuration=dict(destination_configuration),
                status="failed",
                evidence={},
            )
            .on_conflict_do_nothing(index_elements=[delivery_publications.c.id])
        )
        attempt_id = uuid4()
        connection.execute(
            insert(delivery_attempts).values(
                id=attempt_id,
                publication_id=publication_id,
                outcome="running",
                evidence={},
                started_at=datetime.now(UTC),
            )
        )
        return publication_id, attempt_id

    def finish_delivery(
        self,
        connection: Connection,
        *,
        publication_id: UUID,
        attempt_id: UUID,
        outcome: str,
        evidence: Mapping[str, Any],
        failure: str | None = None,
    ) -> None:
        completed = datetime.now(UTC)
        connection.execute(
            update(delivery_attempts)
            .where(delivery_attempts.c.id == attempt_id)
            .values(
                outcome=outcome,
                evidence=dict(evidence),
                failure=failure,
                completed_at=completed,
            )
        )
        connection.execute(
            update(delivery_publications)
            .where(delivery_publications.c.id == publication_id)
            .values(
                status="complete" if outcome in {"succeeded", "no_change"} else "failed",
                evidence=dict(evidence),
                updated_at=completed,
            )
        )

    def get_delivery(
        self, connection: Connection, publication_id: UUID
    ) -> Mapping[str, Any] | None:
        publication = (
            connection.execute(
                select(delivery_publications).where(delivery_publications.c.id == publication_id)
            )
            .mappings()
            .one_or_none()
        )
        if publication is None:
            return None
        attempts = (
            connection.execute(
                select(delivery_attempts)
                .where(delivery_attempts.c.publication_id == publication_id)
                .order_by(delivery_attempts.c.started_at)
            )
            .mappings()
            .all()
        )
        return {"publication": dict(publication), "attempts": [dict(item) for item in attempts]}

    def register_project(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> RegistryRecord:
        """Register project configuration and its explicit canonical associations."""
        self._validate("project", document)
        self._reject_secrets(document)
        identity = UUID(str(document["id"]))
        with connection.begin_nested():
            connection.execute(
                pg_insert(registry_identities)
                .values(id=identity, kind="project")
                .on_conflict_do_nothing(index_elements=[registry_identities.c.id])
            )
            owner = connection.execute(
                select(registry_identities.c.kind)
                .where(registry_identities.c.id == identity)
                .with_for_update()
            ).scalar_one()
            if owner != "project":
                raise IdentityConflictError(
                    f"Canonical identity {identity} is already registered as {owner}"
                )
            values = {"name": document["name"], "configuration": dict(document)}
            connection.execute(
                pg_insert(projects)
                .values(id=identity, **values)
                .on_conflict_do_nothing(index_elements=[projects.c.id])
            )
            row = (
                connection.execute(
                    select(projects).where(projects.c.id == identity).with_for_update()
                )
                .mappings()
                .one()
            )
            if (
                row["name"] != values["name"]
                or UUID(str(row["configuration"].get("id"))) != identity
            ):
                raise IdentityConflictError(
                    f"Project identity {identity} has conflicting identity data"
                )
            if row["configuration"] != values["configuration"]:
                raise IdentityConflictError(
                    f"Project identity {identity} has existing configuration; use reconciliation"
                )
            for kind, table, field in (
                ("source", project_sources, "sources"),
                ("dataset", project_datasets, "datasets"),
            ):
                project_kind: ProjectEntityKind = "source" if kind == "source" else "dataset"
                for reference in document.get(field, ()):
                    entity_id = _resolve_project_reference(
                        self, connection, project_kind, reference
                    )
                    if entity_id is None:
                        raise RegistryError(f"Unresolved {kind} reference in project {identity}")
                    connection.execute(
                        pg_insert(table)
                        .values(project_id=identity, **{f"{kind}_id": entity_id})
                        .on_conflict_do_nothing(
                            index_elements=[table.c.project_id, table.c[f"{kind}_id"]]
                        )
                    )
        return RegistryRecord(
            "project", identity, row["name"], None, {}, configuration=row["configuration"]
        )

    def get_project(self, connection: Connection, identity: UUID) -> RegistryRecord | None:
        row = (
            connection.execute(select(projects).where(projects.c.id == identity))
            .mappings()
            .one_or_none()
        )
        return (
            None
            if row is None
            else RegistryRecord(
                "project", row["id"], row["name"], None, {}, configuration=row["configuration"]
            )
        )

    def list_project_associations(
        self,
        connection: Connection,
        project_id: UUID,
        kind: ProjectEntityKind,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ProjectAssociation]:
        if (
            isinstance(limit, bool)
            or not 1 <= limit <= _MAX_PAGE_SIZE
            or isinstance(offset, bool)
            or offset < 0
        ):
            raise ValueError(
                f"Pagination requires limit 1..{_MAX_PAGE_SIZE} and a non-negative offset"
            )
        table = project_sources if kind == "source" else project_datasets
        key = table.c.source_id if kind == "source" else table.c.dataset_id
        rows = connection.execute(
            select(table)
            .where(table.c.project_id == project_id)
            .order_by(key)
            .limit(limit)
            .offset(offset)
        ).mappings()
        return [
            ProjectAssociation(
                row["project_id"],
                kind,
                row[key.name],
                row["scope"],
                row["enabled"],
                row["configuration"],
            )
            for row in rows
        ]

    def update_project_association(
        self,
        connection: Connection,
        project_id: UUID,
        kind: ProjectEntityKind,
        entity_id: UUID,
        *,
        scope: str | None = None,
        enabled: bool | None = None,
        configuration: Mapping[str, Any] | None = None,
    ) -> ProjectAssociation:
        table = project_sources if kind == "source" else project_datasets
        key = table.c.source_id if kind == "source" else table.c.dataset_id
        values: dict[str, Any] = {}
        if scope is not None:
            if scope not in ({"project", "source"} if kind == "source" else {"project", "dataset"}):
                raise RegistryValidationError("Association scope is invalid")
            values["scope"] = scope
        if enabled is not None:
            if not isinstance(enabled, bool):
                raise RegistryValidationError("Association enabled must be boolean")
            values["enabled"] = enabled
        if configuration is not None:
            self._reject_secrets(configuration)
            values["configuration"] = dict(configuration)
        if not values:
            raise ValueError("At least one association field must be supplied")
        row = (
            connection.execute(
                update(table)
                .where(table.c.project_id == project_id, key == entity_id)
                .values(**values)
                .returning(table)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise RegistryError("Unknown project association")
        return ProjectAssociation(
            project_id, kind, entity_id, row["scope"], row["enabled"], row["configuration"]
        )

    def remove_project_association(
        self,
        connection: Connection,
        project_id: UUID,
        kind: ProjectEntityKind,
        entity_id: UUID,
    ) -> None:
        table = project_sources if kind == "source" else project_datasets
        key = table.c.source_id if kind == "source" else table.c.dataset_id
        connection.execute(table.delete().where(table.c.project_id == project_id, key == entity_id))

    def preview_project_reconciliation(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> ReconciliationPlan:
        self._validate("project", document)
        self._reject_secrets(document)
        identity = UUID(str(document["id"]))
        existing = self.get_project(connection, identity)
        if existing is None:
            state = "created"
        elif dict(existing.configuration or {}) == dict(document):
            state = "unchanged"
        else:
            state = "updated"
        results = [ReconciliationResult(state, "project", identity, "Project configuration")]
        for kind, field in _PROJECT_REFERENCE_FIELDS:
            for reference in document.get(field, ()):
                entity_id = _resolve_project_reference(self, connection, kind, reference)
                results.append(
                    ReconciliationResult(
                        "unresolved" if entity_id is None else "unchanged",
                        kind,
                        entity_id,
                        "Reference missing" if entity_id is None else "Reference resolved",
                    )
                )
        return ReconciliationPlan(dict(document), tuple(results))

    def apply_project_reconciliation(
        self, connection: Connection, plan: ReconciliationPlan
    ) -> tuple[ReconciliationResult, ...]:
        # A preview is advisory. Re-resolve every configured reference and inspect
        # the current project identity before making any writes.
        plan = self.preview_project_reconciliation(connection, plan.project)
        if any(item.outcome == "unresolved" for item in plan.results):
            return plan.results
        try:
            with connection.begin_nested():
                identity = UUID(str(plan.project["id"]))
                existing = self.get_project(connection, identity)
                if existing is None:
                    self.register_project(connection, plan.project)
                    return self._project_reconciliation_results(plan, "created")
                old = dict(existing.configuration or {})
                new = dict(plan.project)
                if old.get("id") != new.get("id"):
                    raise IdentityConflictError("Project canonical identity cannot be changed")
                # Project-owned settings and associations are isolated to this project.
                connection.execute(
                    update(projects)
                    .where(projects.c.id == identity)
                    .values(name=new["name"], configuration=new, updated_at=func.now())
                )
                for kind, table, field in (
                    ("source", project_sources, "sources"),
                    ("dataset", project_datasets, "datasets"),
                ):
                    project_kind: ProjectEntityKind = "source" if kind == "source" else "dataset"
                    for reference in new.get(field, ()):
                        entity_id = _resolve_project_reference(
                            self, connection, project_kind, reference
                        )
                        if entity_id is None:
                            raise RegistryError(
                                f"Unresolved {kind} reference in project {identity}"
                            )
                        connection.execute(
                            pg_insert(table)
                            .values(project_id=identity, **{f"{kind}_id": entity_id})
                            .on_conflict_do_nothing(
                                index_elements=[table.c.project_id, table.c[f"{kind}_id"]]
                            )
                        )
                    key = table.c.source_id if kind == "source" else table.c.dataset_id
                    current_ids = {
                        _resolve_project_reference(self, connection, project_kind, reference)
                        for reference in new.get(field, ())
                    }
                    current_ids.discard(None)
                    connection.execute(
                        update(table)
                        .where(table.c.project_id == identity)
                        .where(key.not_in(current_ids) if current_ids else key.is_not(None))
                        .values(enabled=False)
                    )
        except IdentityConflictError:
            return tuple(
                ReconciliationResult(
                    "conflicting",
                    item.entity_kind,
                    item.identity,
                    "Canonical project configuration conflicts",
                )
                if item.entity_kind == "project"
                else item
                for item in plan.results
            )
        outcome = (
            "unchanged" if all(item.outcome == "unchanged" for item in plan.results) else "updated"
        )
        return self._project_reconciliation_results(plan, outcome)

    @staticmethod
    def _project_reconciliation_results(
        plan: ReconciliationPlan,
        project_outcome: Literal["created", "unchanged", "updated"],
    ) -> tuple[ReconciliationResult, ...]:
        return tuple(
            ReconciliationResult(
                project_outcome if item.entity_kind == "project" else item.outcome,
                item.entity_kind,
                item.identity,
                item.detail,
            )
            for item in plan.results
        )

    def register(
        self,
        connection: Connection,
        kind: EntityKind,
        document: Mapping[str, Any],
        *,
        verified_external_ids: Sequence[Mapping[str, str]] = (),
        original_metadata: Mapping[str, Any] | None = None,
    ) -> RegistryRecord:
        """Register atomically within the caller's transaction."""
        with connection.begin_nested():
            return self._register(
                connection,
                kind,
                document,
                verified_external_ids=verified_external_ids,
                original_metadata=original_metadata,
            )

    def _register(
        self,
        connection: Connection,
        kind: EntityKind,
        document: Mapping[str, Any],
        *,
        verified_external_ids: Sequence[Mapping[str, str]] = (),
        original_metadata: Mapping[str, Any] | None = None,
    ) -> RegistryRecord:
        """Register idempotently by canonical identity, preserving source configuration."""
        self._validate(kind, document)
        self._reject_secrets(document)
        identity = UUID(str(document["id"]))
        verified_matches = (
            self.resolve_identity(connection, kind, external_ids=verified_external_ids, limit=1)
            if verified_external_ids
            else None
        )
        if verified_matches is not None and verified_matches.outcome == "conflict":
            raise IdentityConflictError(
                "Verified external identifiers resolve to conflicting entities"
            )
        if (
            verified_matches is not None
            and verified_matches.entity is not None
            and verified_matches.entity.id != identity
        ):
            raise IdentityConflictError(
                "Verified external identity belongs to canonical entity "
                f"{verified_matches.entity.id}"
            )
        table = _entity_table(kind)
        payload = _entity_payload(kind, document, original_metadata or {})
        try:
            with connection.begin_nested():
                connection.execute(
                    pg_insert(registry_identities)
                    .values(id=identity, kind=kind)
                    .on_conflict_do_nothing(index_elements=[registry_identities.c.id])
                )
                owner = connection.execute(
                    select(registry_identities.c.kind)
                    .where(registry_identities.c.id == identity)
                    .with_for_update()
                ).scalar_one()
                if owner != kind:
                    raise IdentityConflictError(
                        f"Canonical identity {identity} is already registered as {owner}"
                    )
                connection.execute(
                    pg_insert(table)
                    .values(id=identity, **payload)
                    .on_conflict_do_nothing(index_elements=[table.c.id])
                )
                existing = (
                    connection.execute(
                        select(table).where(table.c.id == identity).with_for_update()
                    )
                    .mappings()
                    .one()
                )
                if not _same_canonical_record(kind, existing, payload):
                    raise IdentityConflictError(
                        f"Canonical {kind} identity {identity} has conflicting registration"
                    )
        except IntegrityError as error:
            raise IdentityConflictError(
                f"Canonical {kind} identity {identity} conflicts with stored data"
            ) from error
        _register_relationships(connection, kind, document)
        _register_external_ids(
            connection, kind, identity, document.get("external_ids", ()), verified=False
        )
        for external_id in verified_external_ids:
            _register_external_ids(connection, kind, identity, (external_id,), verified=True)
        return _record(kind, existing)

    def get(
        self, connection: Connection, kind: EntityKind, identity: UUID
    ) -> RegistryRecord | None:
        """Retrieve a record by canonical UUID identity."""
        row = (
            connection.execute(
                select(_entity_table(kind)).where(_entity_table(kind).c.id == identity)
            )
            .mappings()
            .one_or_none()
        )
        return None if row is None else _record(kind, row)

    def resolve_identity(
        self,
        connection: Connection,
        kind: EntityKind,
        *,
        identity: UUID | None = None,
        external_ids: Sequence[Mapping[str, str]] = (),
        name: str | None = None,
        publisher: str | None = None,
        source: str | None = None,
        endpoint: str | None = None,
        limit: int = 20,
    ) -> IdentityResolution:
        """Resolve by canonical UUID/verified IDs, or return bounded descriptive suggestions."""
        if isinstance(limit, bool) or not 1 <= limit <= _MAX_RESOLUTION_CANDIDATES:
            raise ValueError(f"Candidate limit must be 1..{_MAX_RESOLUTION_CANDIDATES}")
        exact_by_id = self.get(connection, kind, identity) if identity is not None else None
        matched: list[IdentityEvidence] = []
        owners: dict[UUID, RegistryRecord] = {}
        for identifier in external_ids:
            row = (
                connection.execute(
                    select(external_identifiers).where(
                        external_identifiers.c.scheme == identifier["scheme"],
                        external_identifiers.c.value == identifier["value"],
                        external_identifiers.c.verified.is_(True),
                        external_identifiers.c.entity_kind == kind,
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                continue
            owner_kind = row["entity_kind"]
            owner = self.get(connection, owner_kind, row["entity_id"])
            if owner is None:
                continue
            owners[owner.id] = owner
            scheme = row["scheme"]
            matched.append(
                IdentityEvidence(
                    scheme,
                    row["value"],
                    urlsplit(scheme).netloc,
                    owner_kind,
                    urlsplit(scheme).path or "/",
                )
            )
        if exact_by_id is not None:
            owners[exact_by_id.id] = exact_by_id
        if len(owners) > 1 or any(owner.kind != kind for owner in owners.values()):
            entities = tuple(
                sorted(owners.values(), key=lambda record: (record.kind, str(record.id)))
            )
            return IdentityResolution(
                "conflict",
                None,
                tuple(matched),
                (),
                entities,
                ("Verified identifiers or UUID point to distinct entities/kinds.",),
            )
        if owners:
            entity = next(iter(owners.values()))
            return IdentityResolution("exact", entity, tuple(matched), (), (), ())

        candidates = self._descriptive_candidates(
            connection,
            kind,
            name=name,
            publisher=publisher,
            source=source,
            endpoint=endpoint,
            limit=limit,
        )
        limitations = ("No canonical UUID or verified external identifier matched.",)
        if candidates:
            limitations += ("Descriptive matches are suggestions and do not establish identity.",)
            return IdentityResolution("candidate", None, (), tuple(candidates), (), limitations)
        return IdentityResolution("none", None, (), (), (), limitations)

    def _descriptive_candidates(
        self,
        connection: Connection,
        kind: EntityKind,
        *,
        name: str | None,
        publisher: str | None,
        source: str | None,
        endpoint: str | None,
        limit: int,
    ) -> list[IdentityCandidate]:
        table = _entity_table(kind)
        requested: dict[str, str] = {}
        if name:
            requested["name"] = _normalize_text(name)
        if publisher:
            requested["publisher"] = _normalize_text(publisher)
        if source:
            requested["source"] = _normalize_text(source)
        if endpoint:
            requested["endpoint"] = endpoint.strip()
        if not requested:
            return []
        rows = connection.execute(select(table).order_by(table.c.id)).mappings()
        found: list[IdentityCandidate] = []
        for row in rows:
            record = _record(kind, row)
            metadata = record.metadata
            comparisons = {
                "name": _normalize_text(record.name or ""),
                "publisher": _normalize_text(str(metadata.get("publisher", ""))),
                "source": _normalize_text(str(metadata.get("source", ""))),
                "endpoint": str(metadata.get("endpoint", "")).strip(),
            }
            reasons = tuple(
                key for key, value in requested.items() if value and value == comparisons[key]
            )
            if reasons:
                found.append(IdentityCandidate(record, reasons))
                if len(found) == limit:
                    break
        return found

    def by_verified_external_id(
        self, connection: Connection, kind: EntityKind, scheme: str, value: str
    ) -> RegistryRecord | DatasetVersionRecord | None:
        """Resolve only verified scheme/value identities assigned to the requested kind."""
        row = (
            connection.execute(
                select(_entity_table(kind))
                .join(
                    external_identifiers,
                    and_(
                        external_identifiers.c.entity_id == _entity_table(kind).c.id,
                        external_identifiers.c.entity_kind == kind,
                    ),
                )
                .where(
                    and_(
                        external_identifiers.c.scheme == scheme,
                        external_identifiers.c.value == value,
                        external_identifiers.c.verified.is_(True),
                    )
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if kind in ("release", "snapshot", "distribution"):
            return _versioned_record(kind, row)
        return _record(kind, row)

    def list(
        self, connection: Connection, kind: EntityKind, *, limit: int = 50, offset: int = 0
    ) -> list[RegistryRecord]:
        """List records in stable canonical order with bounded pagination."""
        if (
            isinstance(limit, bool)
            or not 1 <= limit <= _MAX_PAGE_SIZE
            or isinstance(offset, bool)
            or offset < 0
        ):
            raise ValueError(
                f"Pagination requires limit 1..{_MAX_PAGE_SIZE} and a non-negative offset"
            )
        rows = connection.execute(
            select(_entity_table(kind))
            .order_by(_entity_table(kind).c.id)
            .limit(limit)
            .offset(offset)
        ).mappings()
        return [_record(kind, row) for row in rows]

    def update_descriptive_metadata(
        self,
        connection: Connection,
        kind: EntityKind,
        identity: UUID,
        *,
        name: str | None = None,
        description: str | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> RegistryRecord:
        """Update descriptive fields while keeping canonical identity immutable."""
        table = _entity_table(kind)
        values: dict[str, Any] = {"updated_at": func.now()}
        if name is not None and "name" in table.c:
            values["name"] = name
        if description is not None and "description" in table.c:
            values["description"] = description
        if metadata is not None:
            self._reject_secrets(metadata)
            values["metadata"] = dict(metadata)
        if len(values) == 1:
            raise ValueError("At least one descriptive field must be supplied")
        updated = (
            connection.execute(
                update(table).where(table.c.id == identity).values(**values).returning(table)
            )
            .mappings()
            .one_or_none()
        )
        if updated is None:
            raise RegistryError(f"Unknown canonical {kind} identity {identity}")
        return _record(kind, updated)

    def register_release(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> DatasetVersionRecord:
        """Register an immutable publisher release, including explicitly unknown versions."""
        return _register_versioned(connection, "release", document)

    def register_snapshot(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> DatasetVersionRecord:
        """Record a dated observation, optionally associated with a publisher release."""
        return _register_versioned(connection, "snapshot", document)

    def register_distribution(
        self, connection: Connection, document: Mapping[str, Any]
    ) -> DatasetVersionRecord:
        """Register a distribution endpoint independently from release identity."""
        return _register_versioned(connection, "distribution", document)

    def get_versioned(
        self,
        connection: Connection,
        kind: Literal["release", "snapshot", "distribution"],
        identity: UUID,
    ) -> DatasetVersionRecord | None:
        table = _version_table(kind)
        row = (
            connection.execute(select(table).where(table.c.id == identity)).mappings().one_or_none()
        )
        return None if row is None else _versioned_record(kind, row)

    def list_releases(self, connection: Connection, dataset_id: UUID) -> list[DatasetVersionRecord]:
        rows = connection.execute(
            select(dataset_releases)
            .where(dataset_releases.c.dataset_id == dataset_id)
            .order_by(dataset_releases.c.registered_at, dataset_releases.c.id)
        ).mappings()
        return [_versioned_record("release", row) for row in rows]

    def list_snapshots(
        self, connection: Connection, dataset_id: UUID
    ) -> list[DatasetVersionRecord]:
        rows = connection.execute(
            select(dataset_snapshots)
            .where(dataset_snapshots.c.dataset_id == dataset_id)
            .order_by(dataset_snapshots.c.observed_at, dataset_snapshots.c.id)
        ).mappings()
        return [_versioned_record("snapshot", row) for row in rows]

    def list_distributions(
        self, connection: Connection, dataset_id: UUID, *, release_id: UUID | None = None
    ) -> list[DatasetVersionRecord]:
        query = select(distributions).where(distributions.c.dataset_id == dataset_id)
        if release_id is not None:
            query = query.where(distributions.c.release_id == release_id)
        rows = connection.execute(
            query.order_by(distributions.c.registered_at, distributions.c.id)
        ).mappings()
        return [_versioned_record("distribution", row) for row in rows]

    def _validate(self, kind: EntityKind, document: Mapping[str, Any]) -> None:
        try:
            self._validator.validate(ENTITY_CONTRACTS[kind], dict(document))
        except (ValueError, KeyError) as error:
            raise RegistryValidationError(str(error)) from error

    @classmethod
    def _reject_secrets(cls, value: Any, path: tuple[str, ...] = ()) -> None:
        if isinstance(value, Mapping):
            for key, child in value.items():
                lowered = str(key).lower()
                if any(term in lowered for term in ("password", "token", "authorization")):
                    raise RegistryValidationError(
                        f"Secret-bearing field is prohibited at {'.'.join((*path, str(key)))}"
                    )
                if (
                    any(term in lowered for term in ("secret", "credential"))
                    and child
                    not in (
                        None,
                        "",
                    )
                    and (
                        not isinstance(child, str)
                        or not (child.startswith("${") and child.endswith("}"))
                    )
                ):
                    raise RegistryValidationError(
                        f"Secret value is prohibited at {'.'.join((*path, str(key)))}"
                    )
                cls._reject_secrets(child, (*path, str(key)))
        elif isinstance(value, (list, tuple)):
            for index, child in enumerate(value):
                cls._reject_secrets(child, (*path, str(index)))


def _entity_table(kind: EntityKind) -> Table:
    tables = {
        "publisher": publishers,
        "source": sources,
        "collector": collectors,
        "dataset": datasets,
        "project": projects,
    }
    if kind in tables:
        return tables[kind]
    return _version_table(kind)  # type: ignore[arg-type]


def _version_table(kind: Literal["release", "snapshot", "distribution"]) -> Table:
    return {
        "release": dataset_releases,
        "snapshot": dataset_snapshots,
        "distribution": distributions,
    }[kind]


def _register_versioned(
    connection: Connection,
    kind: Literal["release", "snapshot", "distribution"],
    document: Mapping[str, Any],
) -> DatasetVersionRecord:
    required = {"id", "dataset_id"}
    if not required.issubset(document):
        raise RegistryValidationError(f"{kind} requires id and dataset_id")
    Registry._reject_secrets(document)
    identity = UUID(str(document["id"]))
    dataset_id = UUID(str(document["dataset_id"]))
    if (
        connection.execute(
            select(datasets.c.id).where(datasets.c.id == dataset_id)
        ).scalar_one_or_none()
        is None
    ):
        raise RegistryError(f"Unknown dataset reference {dataset_id}")
    if kind == "release":
        if "version" not in document:
            raise RegistryValidationError(
                "release version must be supplied; use None when explicitly unknown"
            )
        known = document["version"] is not None
        if known and (not isinstance(document["version"], str) or not document["version"].strip()):
            raise RegistryValidationError("release version must be a non-empty string or None")
        values = {
            "dataset_id": dataset_id,
            "version": document["version"],
            "version_known": known,
            "published_at": _datetime_value(document.get("published_at")),
            "metadata": dict(document.get("metadata", {})),
            "supersedes_id": UUID(str(document["supersedes_id"]))
            if document.get("supersedes_id")
            else None,
        }
    elif kind == "snapshot":
        if document.get("observed_at") is None:
            raise RegistryValidationError("snapshot requires observed_at")
        values = {
            "dataset_id": dataset_id,
            "release_id": UUID(str(document["release_id"])) if document.get("release_id") else None,
            "observed_at": _datetime_value(document["observed_at"]),
            "metadata": dict(document.get("metadata", {})),
        }
    else:
        url = document.get("access_url")
        if not isinstance(url, str) or not url.strip():
            raise RegistryValidationError("distribution requires access_url")
        parsed_url = urlsplit(url)
        if (
            parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise RegistryValidationError(
                "distribution URL must not contain credentials, query values, or fragments"
            )
        source_id = UUID(str(document["source_id"])) if document.get("source_id") else None
        if (
            source_id is not None
            and connection.execute(
                select(source_datasets.c.source_id).where(
                    source_datasets.c.source_id == source_id,
                    source_datasets.c.dataset_id == dataset_id,
                )
            ).scalar_one_or_none()
            is None
        ):
            raise RegistryError("Distribution source is not associated with the dataset")
        values = {
            "dataset_id": dataset_id,
            "release_id": UUID(str(document["release_id"])) if document.get("release_id") else None,
            "source_id": source_id,
            "access_url": url,
            "media_type": document.get("media_type"),
            "format": document.get("format"),
            "metadata": dict(document.get("metadata", {})),
        }
    table = _version_table(kind)
    try:
        with connection.begin_nested():
            connection.execute(
                pg_insert(registry_identities)
                .values(id=identity, kind=kind)
                .on_conflict_do_nothing(index_elements=[registry_identities.c.id])
            )
            owner = connection.execute(
                select(registry_identities.c.kind)
                .where(registry_identities.c.id == identity)
                .with_for_update()
            ).scalar_one()
            if owner != kind:
                raise IdentityConflictError(
                    f"Canonical identity {identity} is already registered as {owner}"
                )
            connection.execute(
                pg_insert(table)
                .values(id=identity, **values)
                .on_conflict_do_nothing(index_elements=[table.c.id])
            )
            row = (
                connection.execute(select(table).where(table.c.id == identity).with_for_update())
                .mappings()
                .one()
            )
            distribution_endpoint_changed = (
                kind == "distribution" and row["access_url"] != values["access_url"]
            )
            if distribution_endpoint_changed:
                connection.execute(
                    update(table)
                    .where(table.c.id == identity)
                    .values(access_url=values["access_url"])
                )
                row = (
                    connection.execute(select(table).where(table.c.id == identity)).mappings().one()
                )
            if any(
                row[key] != value
                for key, value in values.items()
                if not (distribution_endpoint_changed and key == "access_url")
            ):
                raise IdentityConflictError(
                    f"Canonical {kind} identity {identity} has conflicting registration"
                )
            if kind == "release" and values["version_known"]:
                existing = connection.execute(
                    select(table.c.id).where(
                        table.c.dataset_id == dataset_id,
                        table.c.version == values["version"],
                        table.c.id != identity,
                    )
                ).scalar_one_or_none()
                if existing is not None:
                    raise IdentityConflictError(
                        "Publisher release version is already assigned within this dataset"
                    )
    except IntegrityError as error:
        raise IdentityConflictError(
            f"Canonical {kind} identity {identity} conflicts with stored data"
        ) from error
    _register_external_ids(
        connection, kind, identity, document.get("external_ids", ()), verified=False
    )
    for external_id in document.get("verified_external_ids", ()):
        _register_external_ids(connection, kind, identity, (external_id,), verified=True)
    row = connection.execute(select(table).where(table.c.id == identity)).mappings().one()
    return _versioned_record(kind, row)


def _versioned_record(
    kind: Literal["release", "snapshot", "distribution"], row: RowMapping
) -> DatasetVersionRecord:
    return DatasetVersionRecord(
        kind,
        row["id"],
        row["dataset_id"],
        row.get("release_id"),
        row.get("version"),
        row.get("version_known"),
        row.get("published_at"),
        row.get("observed_at"),
        row.get("access_url"),
        row.get("source_id"),
        row.get("media_type"),
        row.get("format"),
        row.get("metadata", {}),
    )


def _datetime_value(value: Any | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    raise RegistryValidationError("Timestamp must be a datetime or ISO 8601 string")


def _entity_payload(
    kind: EntityKind, document: Mapping[str, Any], metadata: Mapping[str, Any]
) -> dict[str, Any]:
    if kind == "publisher":
        return {
            "name": str(document.get("name", f"Publisher {document['id']}")),
            "description": document.get("description"),
            "metadata": dict(metadata),
        }
    if kind == "source":
        publisher = document.get("publisher")
        return {
            "publisher_id": UUID(publisher["id"]) if publisher else None,
            "name": document["name"],
            "description": document.get("description"),
            "configuration": _without_secrets(document),
            "metadata": dict(metadata),
        }
    if kind == "collector":
        return {
            "name": document["name"],
            "version": document["version"],
            "descriptor": dict(document),
            "metadata": dict(metadata),
        }
    return {
        "name": document.get("name"),
        "description": document.get("description"),
        "metadata": dict(metadata),
    }


def _normalize_text(value: str) -> str:
    """Normalize descriptive text for deterministic comparisons, preserving stored values."""
    return " ".join(value.casefold().split())


def _without_secrets(document: Mapping[str, Any]) -> dict[str, Any]:
    def clean(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {str(key): clean(child) for key, child in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(child) for child in value]
        return value

    return clean(document)


def _same_canonical_record(kind: EntityKind, row: RowMapping, payload: Mapping[str, Any]) -> bool:
    if kind == "source":
        return row["configuration"] == payload["configuration"]
    if kind == "collector":
        return row["descriptor"] == payload["descriptor"]
    if kind == "publisher":
        return row["name"] == payload["name"]
    # Dataset identity is stable; later descriptive assertions may enrich it.
    return True


def _register_relationships(
    connection: Connection, kind: EntityKind, document: Mapping[str, Any]
) -> None:
    if kind == "source":
        publisher = document.get("publisher")
        if publisher:
            publisher_id = UUID(publisher["id"])
            if (
                connection.execute(
                    select(publishers.c.id).where(publishers.c.id == publisher_id)
                ).scalar_one_or_none()
                is None
            ):
                raise RegistryError(f"Unknown publisher reference {publisher_id}")
        collector = document.get("collector", {}).get("id")
        if collector:
            collector_id = UUID(collector)
            if (
                connection.execute(
                    select(collectors.c.id).where(collectors.c.id == collector_id)
                ).scalar_one_or_none()
                is None
            ):
                raise RegistryError(f"Unknown collector reference {collector_id}")
            connection.execute(
                pg_insert(source_collectors)
                .values(source_id=UUID(document["id"]), collector_id=collector_id)
                .on_conflict_do_nothing()
            )
        for reference in document.get("datasets", ()):
            if reference.get("id"):
                dataset_id = UUID(reference["id"])
                if (
                    connection.execute(
                        select(datasets.c.id).where(datasets.c.id == dataset_id)
                    ).scalar_one_or_none()
                    is None
                ):
                    raise RegistryError(f"Unknown dataset reference {dataset_id}")
                connection.execute(
                    pg_insert(source_datasets)
                    .values(source_id=UUID(document["id"]), dataset_id=dataset_id)
                    .on_conflict_do_nothing()
                )
                _register_external_ids(
                    connection,
                    "dataset",
                    dataset_id,
                    reference.get("external_ids", ()),
                    verified=False,
                )


def _register_external_ids(
    connection: Connection,
    kind: EntityKind,
    identity: UUID,
    identifiers: Sequence[Mapping[str, str]],
    *,
    verified: bool,
) -> None:
    for identifier in identifiers:
        values = {
            "scheme": identifier["scheme"],
            "value": identifier["value"],
            "entity_kind": kind,
            "entity_id": identity,
            "verified": verified,
        }
        try:
            with connection.begin_nested():
                connection.execute(
                    pg_insert(external_identifiers)
                    .values(**values)
                    .on_conflict_do_nothing(
                        index_elements=[external_identifiers.c.scheme, external_identifiers.c.value]
                    )
                )
                existing = (
                    connection.execute(
                        select(external_identifiers)
                        .where(
                            and_(
                                external_identifiers.c.scheme == values["scheme"],
                                external_identifiers.c.value == values["value"],
                            )
                        )
                        .with_for_update()
                    )
                    .mappings()
                    .one()
                )
        except IntegrityError as error:
            raise IdentityConflictError(
                "External identifier could not be assigned consistently"
            ) from error
        if existing is not None:
            if existing["entity_kind"] != kind or existing["entity_id"] != identity:
                if verified or existing["verified"]:
                    raise IdentityConflictError(
                        "External identifier is already assigned to another canonical entity"
                    )
                return
            if verified and not existing["verified"]:
                connection.execute(
                    update(external_identifiers)
                    .where(
                        and_(
                            external_identifiers.c.scheme == values["scheme"],
                            external_identifiers.c.value == values["value"],
                        )
                    )
                    .values(verified=True)
                )
            continue
        connection.execute(insert(external_identifiers).values(**values))


def _record(kind: EntityKind, row: RowMapping) -> RegistryRecord:
    return RegistryRecord(
        kind=kind,
        id=row["id"],
        name=row.get("name"),
        description=row.get("description"),
        metadata=row.get("metadata", {}),
        configuration=row.get("configuration"),
        descriptor=row.get("descriptor"),
    )


def _resolve_project_reference(
    registry: Registry,
    connection: Connection,
    kind: ProjectEntityKind,
    reference: Mapping[str, Any],
) -> UUID | None:
    if "id" in reference:
        identity = UUID(str(reference["id"]))
        return identity if registry.get(connection, kind, identity) is not None else None
    external_ids = reference.get("external_ids", ())
    if not external_ids:
        return None
    resolution = registry.resolve_identity(connection, kind, external_ids=external_ids)
    return resolution.entity.id if resolution.outcome == "exact" and resolution.entity else None
