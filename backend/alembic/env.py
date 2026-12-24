"""Alembic runs this file for every migration command."""

from alembic import context
from sqlalchemy import Connection, create_engine

import app.models  # noqa: F401  (registers the tables on Base.metadata)
from app.core.database import Base, database_url


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline mode (--sql) is not set up for this project.")

# Tests pass their own connection. The command line uses DATABASE_URL.
given_connection = context.config.attributes.get("connection")
if given_connection is not None:
    run(given_connection)
else:
    engine = create_engine(database_url())
    with engine.connect() as connection:
        run(connection)
    engine.dispose()
