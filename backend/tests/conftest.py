import os
from collections.abc import Callable, Iterator
from pathlib import Path

# Set before the app is imported. These win over .env: tests get a fixed secret
# and can never use a real Gemini key.
os.environ |= {
    "APP_ENV": "development",
    "JWT_SECRET": "test-secret-with-more-than-32-characters",
    "GEMINI_API_KEY": "",
}

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.auth.limiter import login_limiter
from app.core.database import database_url, get_db
from app.main import app

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"


def migrate(engine: Engine, revision: str) -> None:
    """Run the real migrations. "base" goes back to an empty database."""
    config = Config(ALEMBIC_INI)
    run = command.downgrade if revision == "base" else command.upgrade
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        run(config, revision)


@pytest.fixture(scope="session")
def empty_engine() -> Iterator[Engine]:
    """A new, empty database on the local Postgres. Never the one the app uses."""
    app_url = database_url()
    name = f"{app_url.database}_test"
    admin = create_engine(app_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{name}"'))
    except DBAPIError as error:
        pytest.fail(
            "Could not create the test database. Is Postgres running? "
            f"Try: docker compose up -d --wait ({type(error.orig).__name__})"
        )
    engine = create_engine(app_url.set(database=name))
    yield engine
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def engine(empty_engine: Engine) -> Engine:
    migrate(empty_engine, "head")
    return empty_engine


@pytest.fixture
def open_session(engine: Engine) -> Iterator[Callable[[], Session]]:
    """Open sessions whose changes are undone after the test, even after a commit."""
    with engine.connect() as connection:
        transaction = connection.begin()
        yield lambda: Session(
            connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        transaction.rollback()


@pytest.fixture
def db(open_session: Callable[[], Session]) -> Iterator[Session]:
    with open_session() as session:
        yield session


ORIGIN = "http://localhost:5173"


@pytest.fixture
def new_client(
    open_session: Callable[[], Session],
) -> Iterator[Callable[[], TestClient]]:
    """Make browsers, each with its own cookies, that share the test database."""

    def session_per_request() -> Iterator[Session]:
        with open_session() as session:
            yield session

    app.dependency_overrides[get_db] = session_per_request
    login_limiter.clear()
    yield lambda: TestClient(app, headers={"Origin": ORIGIN})
    app.dependency_overrides.clear()


@pytest.fixture
def client(new_client: Callable[[], TestClient]) -> TestClient:
    return new_client()
