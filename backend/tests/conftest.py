import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

# Set before the app is imported. These win over .env: tests get a fixed secret
# and can never use a real AI key or send a real email.
os.environ |= {
    "APP_ENV": "development",
    "JWT_SECRET": "test-secret-with-more-than-32-characters",
    "GEMINI_API_KEY": "",
    "GROQ_API_KEY": "",
    "PROXY_SECRET": "",
    "BREVO_API_KEY": "",
    "EMAIL_FROM": "",
    "APP_URL": "http://localhost:5173",
}

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.auth.limiter import login_limiter, reset_limiter, resume_limiter, signup_limiter
from app.core.database import database_url, get_db
from app.ingest import resume_tasks
from app.interview import tasks as interview_tasks
from app.llm.fake import FakeLLMClient
from app.main import app

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"


def migrate(engine: Engine, revision: str) -> None:
    """Run the real migrations. "base" goes back to an empty database."""
    config = Config(ALEMBIC_INI)
    run = command.downgrade if revision == "base" else command.upgrade
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        run(config, revision)


@contextmanager
def temporary_database(suffix: str) -> Iterator[URL]:
    """A new, empty database on the local Postgres. Never the one the app uses."""
    app_url = database_url()
    name = f"{app_url.database}{suffix}"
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
    yield app_url.set(database=name)
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="session")
def empty_engine() -> Iterator[Engine]:
    # A suffix lets two test runs work side by side, each with its own database.
    with temporary_database(f"_test{os.environ.get('TEST_DB_SUFFIX', '')}") as url:
        engine = create_engine(url)
        yield engine
        engine.dispose()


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
    signup_limiter.clear()
    reset_limiter.clear()
    resume_limiter.clear()
    yield lambda: TestClient(app, headers={"Origin": ORIGIN})
    app.dependency_overrides.clear()


@pytest.fixture
def client(new_client: Callable[[], TestClient]) -> TestClient:
    return new_client()


@pytest.fixture
def new_user(new_client: Callable[[], TestClient]) -> Callable[[str], TestClient]:
    def sign_up(name: str) -> TestClient:
        client = new_client()
        body = {"username": name, "email": f"{name}@example.com", "password": "12345678"}
        assert client.post("/api/auth/signup", json=body).status_code == 201
        return client

    return sign_up


@pytest.fixture
def asha(new_user: Callable[[str], TestClient]) -> TestClient:
    return new_user("asha")


@pytest.fixture
def llm(open_session: Callable[[], Session], monkeypatch: pytest.MonkeyPatch):
    """Queue what the LLM answers in the background: llm(PARSED, some_error)."""
    for module in (resume_tasks, interview_tasks):
        monkeypatch.setattr(module, "new_session", open_session)

    def use(*replies: BaseModel | Exception) -> FakeLLMClient:
        fake = FakeLLMClient(*replies)
        for module in (resume_tasks, interview_tasks):
            monkeypatch.setattr(module, "llm_for_user", lambda *ids: fake)
        return fake

    return use
