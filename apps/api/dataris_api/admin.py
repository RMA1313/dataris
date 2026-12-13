"""Auditable explicit administrator bootstrap and grant operations."""

from __future__ import annotations

import argparse
import os
from uuid import uuid4

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine, dispose_engine

from .authorization import assignments, bootstrap_admin, ensure_role, permissions, role_permissions
from .identity import audit, users


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Grant platform administration to an existing OIDC identity"
    )
    parser.add_argument("--issuer", required=True, help="Exact verified OIDC issuer URL")
    parser.add_argument("--subject", required=True, help="Exact OIDC subject (sub) value")
    parser.add_argument(
        "--grant-project-association",
        action="store_true",
        help="Also authorize association of existing registry projects with workspaces",
    )
    args = parser.parse_args()
    config_path = os.environ.get("DATARIS_DATABASE_CONFIG")
    if not config_path:
        parser.error("DATARIS_DATABASE_CONFIG must identify the application database")
    database = load_yaml(config_path).get("database")
    engine = create_postgres_engine(DatabaseSettings.from_mapping(database))
    try:
        with engine.begin() as connection:
            user_id = connection.execute(
                select(users.c.id).where(
                    users.c.issuer == args.issuer,
                    users.c.subject == args.subject,
                    users.c.active.is_(True),
                )
            ).scalar_one_or_none()
            if user_id is None:
                raise SystemExit("No active persisted identity matches the issuer and subject")
            if args.grant_project_association:
                from datetime import UTC, datetime

                now = datetime.now(UTC)
                bootstrap_admin(connection, user_id, now)
                role = ensure_role(connection, "platform_admin")
                permission_id = connection.execute(
                    select(permissions.c.id).where(permissions.c.name == "project:associate")
                ).scalar_one_or_none()
                if permission_id is None:
                    permission_id = uuid4()
                    connection.execute(
                        insert(permissions).values(id=permission_id, name="project:associate")
                    )
                connection.execute(
                    pg_insert(role_permissions)
                    .values(role_id=role, permission_id=permission_id)
                    .on_conflict_do_nothing(index_elements=["role_id", "permission_id"])
                )
                exists = connection.execute(
                    select(assignments.c.id).where(
                        assignments.c.user_id == user_id,
                        assignments.c.role_id == role,
                        assignments.c.scope_type == "platform",
                        assignments.c.scope_id == "*",
                    )
                ).scalar_one_or_none()
                if exists is None:
                    connection.execute(
                        insert(assignments).values(
                            id=uuid4(),
                            user_id=user_id,
                            role_id=role,
                            scope_type="platform",
                            scope_id="*",
                            created_at=now,
                        )
                    )
                audit(
                    connection,
                    None,
                    "platform.project_association_grant",
                    "succeeded",
                    now,
                    target=user_id,
                    resource_type="permission",
                    resource_id="project:associate",
                    scope_id="platform",
                )
            else:
                from datetime import UTC, datetime

                bootstrap_admin(connection, user_id, datetime.now(UTC))
    finally:
        dispose_engine(engine)
    print("Platform administrator grant recorded.")


if __name__ == "__main__":
    main()
