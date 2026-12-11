"""Validation and transactional application of declarative registry bundles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select

from dataris.registry import (
    EntityKind,
    IdentityConflictError,
    Registry,
    RegistryError,
    external_identifiers,
    registry_identities,
)
from dataris.validation import SchemaRegistry

if TYPE_CHECKING:
    from collections.abc import Mapping

CONTRACT = "https://dataris.invalid/schemas/registry-configuration.schema.json"
ORDER = ("publishers", "collectors", "datasets", "sources", "releases", "distributions", "projects")
KIND_BY_SECTION: dict[str, EntityKind] = {
    "publishers": "publisher",
    "collectors": "collector",
    "datasets": "dataset",
    "sources": "source",
    "releases": "release",
    "distributions": "distribution",
    "projects": "project",
}
PROJECT_REFERENCE_KINDS: tuple[tuple[str, EntityKind], ...] = (
    ("sources", "source"),
    ("datasets", "dataset"),
)


@dataclass(frozen=True)
class ConfigurationPlan:
    document: Mapping[str, Any]
    results: tuple[dict[str, Any], ...]


def validate_configuration(document: Any, validator: SchemaRegistry | None = None) -> None:
    """Validate bundle structure and each entity against its existing contract."""
    schemas = validator or SchemaRegistry()
    schemas.validate(CONTRACT, document)
    for section in ORDER:
        for item in _section_items(section, document):
            _validate_entity(schemas, section, item)
    _validate_unique_ids(document)


def preview_configuration(
    registry: Registry, connection: Any, document: Mapping[str, Any]
) -> ConfigurationPlan:
    """Resolve references and report planned changes without persisting records."""
    validate_configuration(document)
    declarations = {
        (KIND_BY_SECTION[section], str(item["id"])): item
        for section in ORDER
        for item in document.get(section, ())
    }
    results: list[dict[str, Any]] = []
    for section in ORDER:
        kind = KIND_BY_SECTION[section]
        for item in _section_items(section, document):
            identity = UUID(item["id"])
            missing = _unresolved_references(registry, connection, section, item, declarations)
            normalized = (
                _materialize(registry, connection, section, item, declarations)
                if not missing
                else item
            )
            conflict = _known_conflict(registry, connection, kind, normalized)
            outcome = "unresolved" if missing else "conflicting" if conflict else "created"
            if outcome == "created" and _exists(registry, connection, kind, identity):
                outcome = "unchanged"
                if kind == "project":
                    existing_project = registry.get_project(connection, identity)
                    if (
                        existing_project is not None
                        and dict(existing_project.configuration or {}) != normalized
                    ):
                        outcome = "updated"
            results.append(
                {
                    "outcome": outcome,
                    "entity_kind": kind,
                    "identity": identity,
                    "detail": missing or conflict or "Configuration validated",
                }
            )
    return ConfigurationPlan(dict(document), tuple(results))


def apply_configuration(
    registry: Registry, connection: Any, plan: ConfigurationPlan
) -> tuple[dict[str, Any], ...]:
    """Revalidate state, then register the complete bundle in its caller transaction."""
    current = preview_configuration(registry, connection, plan.document)
    if any(result["outcome"] in {"unresolved", "conflicting"} for result in current.results):
        return current.results
    with connection.begin_nested():
        declarations = {
            (KIND_BY_SECTION[section], str(item["id"])): item
            for section in ORDER
            for item in current.document.get(section, ())
        }
        for section in ORDER:
            for raw in _section_items(section, current.document):
                item = _materialize(registry, connection, section, raw, declarations)
                kind = KIND_BY_SECTION[section]
                if section == "releases":
                    registry.register_release(connection, item)
                elif section == "distributions":
                    registry.register_distribution(connection, item)
                elif section == "projects":
                    project_plan = registry.preview_project_reconciliation(connection, item)
                    registry.apply_project_reconciliation(connection, project_plan)
                else:
                    registry.register(connection, kind, item)
        return current.results


def _validate_entity(schemas: SchemaRegistry, section: str, item: Mapping[str, Any]) -> None:
    kind = KIND_BY_SECTION[section]
    if section in {"releases", "distributions"}:
        return
    contract = {
        "publishers": "publisher",
        "collectors": "collector",
        "datasets": "dataset",
        "sources": "source",
        "projects": "project",
    }[section]
    schemas.validate(f"https://dataris.invalid/schemas/{contract}.schema.json", item)
    if item.get("kind") != kind:
        raise RegistryError(f"{kind} document has an incompatible kind")


def _validate_unique_ids(document: Mapping[str, Any]) -> None:
    seen: dict[str, str] = {}
    external_identities: dict[tuple[str, str], str] = {}
    for section in ORDER:
        for item in _section_items(section, document):
            identity = str(item.get("id", ""))
            if identity in seen:
                raise IdentityConflictError("Canonical UUID is declared more than once")
            seen[identity] = section
            for external_id in item.get("external_ids", ()):
                key = (external_id["scheme"], external_id["value"])
                owner = external_identities.get(key)
                if owner is not None and owner != identity:
                    raise IdentityConflictError(
                        "External identifier is declared for multiple entities"
                    )
                external_identities[key] = identity


def _unresolved_references(
    registry: Registry,
    connection: Any,
    section: str,
    item: Mapping[str, Any],
    declarations: Mapping[tuple[str, str], Any],
) -> str:
    references: list[tuple[EntityKind, Mapping[str, Any]]] = []
    if section == "sources":
        publisher = item.get("publisher")
        if publisher:
            references.append(("publisher", publisher))
        if item.get("collector"):
            references.append(("collector", item["collector"]))
        references.extend(("dataset", ref) for ref in item.get("datasets", ()))
    elif section == "releases":
        references.append(("dataset", {"id": item["dataset_id"]}))
        if item.get("supersedes_id"):
            references.append(("release", {"id": item["supersedes_id"]}))
    elif section == "distributions":
        references.append(("dataset", {"id": item["dataset_id"]}))
        if item.get("release_id"):
            references.append(("release", {"id": item["release_id"]}))
        if item.get("source_id"):
            references.append(("source", {"id": item["source_id"]}))
    elif section == "projects":
        for field, kind in PROJECT_REFERENCE_KINDS:
            references.extend((kind, ref) for ref in item.get(field, ()))
    for kind, reference in references:
        if _resolve_reference(registry, connection, kind, reference, declarations) is None:
            return f"Unresolved {kind} reference"
    return ""


def _resolve_reference(
    registry: Registry,
    connection: Any,
    kind: EntityKind,
    reference: Mapping[str, Any],
    declarations: Mapping[tuple[str, str], Any],
) -> UUID | None:
    if reference.get("id"):
        identity = str(reference["id"])
        if (kind, identity) in declarations or _exists(registry, connection, kind, UUID(identity)):
            return UUID(identity)
        return None
    external_ids = reference.get("external_ids", ())
    if external_ids:
        resolution = registry.resolve_identity(connection, kind, external_ids=external_ids)
        if resolution.outcome == "exact" and resolution.entity:
            return resolution.entity.id
    return None


def _materialize(
    registry: Registry,
    connection: Any,
    section: str,
    raw: Mapping[str, Any],
    declarations: Mapping[tuple[str, str], Any],
) -> dict[str, Any]:
    item = dict(raw)
    if section == "sources":
        if item.get("publisher"):
            item["publisher"] = {
                key: value
                for key, value in item["publisher"].items()
                if key in {"contract_version", "id", "kind", "external_ids", "aliases"}
            }
        item["datasets"] = [
            dict(
                reference,
                id=str(_declared_id(registry, connection, "dataset", reference, declarations)),
            )
            for reference in item.get("datasets", ())
        ]
    if section == "projects":
        for field, kind in PROJECT_REFERENCE_KINDS:
            item[field] = [
                dict(
                    reference,
                    id=str(_declared_id(registry, connection, kind, reference, declarations)),
                )
                for reference in item.get(field, ())
            ]
    return item


def _declared_id(
    registry: Registry,
    connection: Any,
    kind: EntityKind,
    reference: Mapping[str, Any],
    declarations: Mapping[tuple[str, str], Any],
) -> UUID:
    if reference.get("id"):
        return UUID(str(reference["id"]))
    external_ids = reference.get("external_ids", ())
    resolution = registry.resolve_identity(connection, kind, external_ids=external_ids)
    if resolution.outcome == "exact" and resolution.entity:
        return resolution.entity.id
    raise RegistryError(f"Unresolved {kind} reference")


def _known_conflict(
    registry: Registry, connection: Any, kind: EntityKind, item: Mapping[str, Any]
) -> str:
    identity = UUID(str(item["id"]))
    owner = connection.execute(
        select(registry_identities.c.kind).where(registry_identities.c.id == identity)
    ).scalar_one_or_none()
    if owner is not None and owner != kind:
        return f"Canonical UUID is already registered as {owner}"
    external_ids = item.get("external_ids", ())
    if external_ids:
        for external_id in external_ids:
            stored_identifier = (
                connection.execute(
                    select(external_identifiers).where(
                        external_identifiers.c.scheme == external_id["scheme"],
                        external_identifiers.c.value == external_id["value"],
                    )
                )
                .mappings()
                .one_or_none()
            )
            if stored_identifier is not None and (
                stored_identifier["entity_kind"] != kind
                or stored_identifier["entity_id"] != identity
            ):
                return "External identifier is already assigned to a different registry entity"
        resolution = registry.resolve_identity(connection, kind, external_ids=external_ids)
        if resolution.outcome == "conflict":
            return "External identifiers resolve to conflicting entities"
        if resolution.entity is not None and resolution.entity.id != identity:
            return "External identifier belongs to a different canonical entity"
    if kind == "release":
        existing_release = registry.get_versioned(connection, "release", identity)
        if existing_release is not None and (
            existing_release.dataset_id != UUID(str(item["dataset_id"]))
            or existing_release.version != item["version"]
            or existing_release.metadata != item.get("metadata", {})
        ):
            return "Canonical release identity has conflicting registration"
        version = item["version"]
        if version is not None and any(
            release.id != identity and release.version == version
            for release in registry.list_releases(connection, UUID(str(item["dataset_id"])))
        ):
            return "Publisher release version is already assigned within this dataset"
    if kind == "distribution":
        existing_distribution = registry.get_versioned(connection, "distribution", identity)
        if existing_distribution is not None and (
            existing_distribution.dataset_id != UUID(str(item["dataset_id"]))
            or existing_distribution.release_id
            != (UUID(str(item["release_id"])) if item.get("release_id") else None)
            or existing_distribution.source_id
            != (UUID(str(item["source_id"])) if item.get("source_id") else None)
            or existing_distribution.format != item.get("format")
            or existing_distribution.media_type != item.get("media_type")
            or existing_distribution.metadata != item.get("metadata", {})
        ):
            return "Canonical distribution identity has conflicting registration"
    if not _exists(registry, connection, kind, identity):
        return ""
    record = registry.get(connection, kind, identity)
    if record is None:
        return ""
    if kind == "publisher" and item.get("name") not in (None, record.name):
        return "Canonical publisher has a different name"
    if kind == "collector" and item.get("version") != (record.descriptor or {}).get("version"):
        return "Canonical collector has a different version"
    if kind == "dataset" and item.get("name") not in (None, record.name):
        return "Canonical dataset has a different name"
    if kind == "source" and dict(record.configuration or {}) != dict(item):
        return "Canonical source has different configuration"
    return ""


def _exists(registry: Registry, connection: Any, kind: EntityKind, identity: UUID) -> bool:
    if kind == "release":
        return registry.get_versioned(connection, "release", identity) is not None
    if kind == "snapshot":
        return registry.get_versioned(connection, "snapshot", identity) is not None
    if kind == "distribution":
        return registry.get_versioned(connection, "distribution", identity) is not None
    if kind == "project":
        return registry.get_project(connection, identity) is not None
    return registry.get(connection, kind, identity) is not None


def _section_items(section: str, document: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    items: list[Mapping[str, Any]] = list(document.get(section, ()))
    items.sort(key=lambda item: str(item["id"]))
    if section != "releases":
        return items
    pending = {str(item["id"]): item for item in items}
    ordered: list[Mapping[str, Any]] = []
    while pending:
        ready = sorted(
            identity
            for identity, item in pending.items()
            if str(item.get("supersedes_id", "")) not in pending
        )
        if not ready:
            raise RegistryError("Release supersession references contain a cycle")
        ordered.extend(pending.pop(identity) for identity in ready)
    return ordered
