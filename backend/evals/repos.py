"""Index the repos of the evals in a database of their own.

It is made new for every run from the cached zip and vectors. So it always shows
what the code of today does, and the data of the app is never touched.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import database_url
from app.ingest.chunker import chunk_files
from app.ingest.repo import RepoCode, RepoCommit, get_github, parse_link, read_code
from app.models import Repo, RepoChunk, User
from app.retrieval.embeddings import Embedder, add_chunks, embed_missing
from evals.files import EvalError, RepoEntry

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"


@dataclass(frozen=True)
class IndexedRepo:
    id: UUID
    url: str
    code: RepoCode


@contextmanager
def eval_database() -> Iterator[Session]:
    if get_settings().app_env == "production":
        raise EvalError("Run the evals on your own computer, not in production.")
    url = database_url()
    name = f"{url.database}_evals"
    admin = create_engine(url, isolation_level="AUTOCOMMIT", hide_parameters=True)
    engine = create_engine(url.set(database=name), hide_parameters=True)
    drop = text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    try:
        with admin.connect() as connection:
            connection.execute(drop)
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        try:
            config = Config(ALEMBIC_INI)
            with engine.connect() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
            with Session(engine, expire_on_commit=False) as db:
                yield db
        finally:
            engine.dispose()
            with admin.connect() as connection:
                connection.execute(drop)
    finally:
        admin.dispose()


def latest_commit(url: str) -> str:
    return get_github().latest_commit(url).sha


def index_repo(
    db: Session, entry: RepoEntry, embedder: Embedder, cache: Path
) -> IndexedRepo:
    """The steps of the app's own indexing, for one fixed commit."""
    commit = RepoCommit(*parse_link(entry.url), entry.commit)
    code = read_code(_download(commit, cache))
    user = User(username=entry.id, email=f"{entry.id}@example.com", password_hash="-")
    db.add(user)
    db.flush()
    repo = Repo(
        user_id=user.id,
        url=commit.url,
        owner=commit.owner,
        name=commit.name,
        commit_sha=commit.sha,
    )
    db.add(repo)
    db.flush()
    add_chunks(db, repo.id, chunk_files(code.files).chunks)
    for chunk in db.new:
        if isinstance(chunk, RepoChunk):
            # The ids are part of the question prompt. Random ones would make
            # every prompt new, and the cache useless.
            place = f"{commit.url}/{commit.sha}/{chunk.file_path}#{chunk.start_line}"
            chunk.id = uuid5(NAMESPACE_URL, place)
    db.commit()
    embed_missing(db, repo.id, embedder)
    return IndexedRepo(repo.id, commit.url, code)


def _download(commit: RepoCommit, cache: Path) -> bytes:
    path = cache / f"{commit.owner}-{commit.name}-{commit.sha}.zip"
    if not path.exists():
        data = get_github().download(commit)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(path)
    return path.read_bytes()
