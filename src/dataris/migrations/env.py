"""Packaged Alembic environment; invoked only by explicit Alembic commands."""

from __future__ import annotations

import logging.config
import os
import sys
from typing import TYPE_CHECKING

from alembic import context

from dataris.configuration import ConfigurationError, load_yaml
from dataris.database import (
    DatabaseSettings,
    create_postgres_engine,
    dispose_engine,
)
from dataris.registry import registry_metadata_for_schema


def _application_metadata():
    """Load co-deployed API metadata without packaging it into the engine."""
    package = os.environ.get("DATARIS_API_PACKAGE")
    if package:
        sys.path.insert(0, package)
        from dataris_api.authorization import authorization_metadata
        from dataris_api.identity import identity_metadata

        return identity_metadata, authorization_metadata
    application_root = os.environ.get("DATARIS_APPLICATION_ROOT")
    if application_root:
        sys.path.insert(0, application_root)
        from dataris_api.authorization import authorization_metadata
        from dataris_api.identity import identity_metadata

        return identity_metadata, authorization_metadata
    return None


if TYPE_CHECKING:
    from sqlalchemy import Engine

config = context.config
if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
    raise RuntimeError("Dataris migrations require CPython 3.12")
if config.config_file_name:
    logging.config.fileConfig(config.config_file_name, disable_existing_loggers=False)


def _database_engine() -> Engine:
    settings_path = os.environ.get("DATARIS_DATABASE_CONFIG")
    if not settings_path:
        raise RuntimeError("DATARIS_DATABASE_CONFIG must name the database YAML configuration")
    document = load_yaml(settings_path)
    values = document.get("database")
    if not isinstance(values, dict):
        raise ConfigurationError("Database configuration must contain a database mapping")
    settings = DatabaseSettings.from_mapping(values)
    target_schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    if (
        not target_schema
        or not target_schema.replace("_", "a").isalnum()
        or target_schema[0].isdigit()
    ):
        raise ConfigurationError("DATARIS_DATABASE_SCHEMA must be a simple SQL identifier")
    target_database = os.environ.get("DATARIS_MIGRATION_DATABASE")
    if target_database and target_database != settings.database:
        raise ConfigurationError("Migration database target does not match database configuration")
    return create_postgres_engine(settings, pool_size=1, max_overflow=0)


def run_migrations_offline() -> None:
    raise RuntimeError("Offline SQL generation is not supported; use an explicit PostgreSQL target")


def run_migrations_online() -> None:
    engine = _database_engine()
    schema = os.environ.get("DATARIS_DATABASE_SCHEMA", "public")
    target_metadata = registry_metadata_for_schema(schema)
    identity_schema = None if schema == "public" else schema
    app_metadata = _application_metadata()
    app_tables = () if app_metadata is None else app_metadata[0].sorted_tables
    for table in app_tables:
        if identity_schema is None:
            table.to_metadata(target_metadata)
        else:
            table.to_metadata(target_metadata, schema=identity_schema)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                version_table_schema=schema,
                version_table="dataris_alembic_version",
                include_schemas=True,
                compare_type=True,
                compare_server_default=True,
                include_object=_include_object,
                include_name=lambda name, type_, parent_names: (
                    (type_ != "schema" or name == schema or (schema == "public" and name is None))
                    and (
                        type_ != "table"
                        or name
                        not in {
                            "data_requirements",
                            "source_candidates",
                            "requirement_dataset_mappings",
                            "requirement_source_mappings",
                            "requirement_source_candidates",
                            "requirement_coverage_reviews",
                        }
                    )
                ),
            )
            with context.begin_transaction():
                context.run_migrations()
    except Exception as error:
        original = getattr(error, "orig", error)
        diagnostic = str(original).lower()
        category = next(
            (
                label
                for marker, label in (
                    ("connection refused", "connection_refused"),
                    ("timeout", "connection_timeout"),
                    ("server closed", "server_disconnected"),
                    ("does not exist", "missing_database_object"),
                    ("already exists", "duplicate_database_object"),
                    ("permission denied", "permission_denied"),
                )
                if marker in diagnostic
            ),
            "database_operation",
        )
        logging.getLogger("dataris.migrations").error(
            "Migration operation failed (%s, %s)", type(original).__name__, category
        )
        raise RuntimeError("Migration failed; inspect target and revision status") from None
    finally:
        dispose_engine(engine)


def _include_object(object_, name, type_, reflected, compare_to) -> bool:
    """Keep Alembic's own tracking table out of application metadata drift checks."""
    return not (type_ == "table" and name == "dataris_alembic_version")


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
