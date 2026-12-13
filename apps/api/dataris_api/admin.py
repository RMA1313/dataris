"""Auditable explicit administrator bootstrap and grant operations."""

from __future__ import annotations

import argparse
import os
from datetime import UTC, datetime

from sqlalchemy import select

from dataris.configuration import load_yaml
from dataris.database import DatabaseSettings, create_postgres_engine, dispose_engine

from .authorization import bootstrap_admin
from .identity import users


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Grant platform administration to an existing OIDC identity"
    )
    parser.add_argument("--issuer", required=True, help="Exact verified OIDC issuer URL")
    parser.add_argument("--subject", required=True, help="Exact OIDC subject (sub) value")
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
            bootstrap_admin(connection, user_id, datetime.now(UTC))
    finally:
        dispose_engine(engine)
    print("Platform administrator grant recorded.")


if __name__ == "__main__":
    main()
