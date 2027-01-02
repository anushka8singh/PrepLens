"""Index a repo in the background: fetch, chunk, embed, describe."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.background import STUCK_AFTER, STUCK_MESSAGE
from app.core.config import get_settings
from app.core.database import new_session
from app.core.errors import AppError
from app.ingest.chunker import chunk_files
from app.ingest.personal_details import remove_contact_details
from app.ingest.repo import RepoCode, RepoCommit, RepoError, get_github, read_code
from app.ingest.repo_schemas import RepoSummary
from app.ingest.tech_stack import find_tech_stack
from app.llm.client import LLMClient
from app.llm.errors import LLMError, LLMLimitError
from app.llm.limits import check_ai_limit
from app.llm.prompts import render_prompt
from app.llm.usage import llm_for_user, save_usage
from app.models import LLMUsage, Repo, RepoChunk, RepoStatus, User
from app.retrieval.embeddings import add_chunks, embed_missing, get_embedder

logger = logging.getLogger(__name__)

WORKING = (RepoStatus.FETCHING, RepoStatus.CHUNKING, RepoStatus.EMBEDDING)

FAILED_MESSAGE = "We could not read this repo. Please try again."
LIMIT_MESSAGE = (
    "The AI limit is reached. The work so far is saved. "
    "Please try again in a while, or tomorrow."
)

MAX_README_CHARS = 5_000
MAX_LISTED_FILES = 150
MAX_DESCRIPTION_CHARS = 1_000


class RepoDescription(BaseModel):
    """What the LLM returns."""

    description: str


def claim_repo(db: Session, user: User, commit: RepoCommit) -> tuple[Repo, bool]:
    """Return the user's repo for this commit, and whether it needs a run.

    A commit never changes, so one index per user and commit is enough.
    """
    # Lock the user, so a double click cannot start the same work twice.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    repo = db.scalar(
        select(Repo)
        .where(
            Repo.user_id == user.id,
            Repo.url == commit.url,
            Repo.commit_sha == commit.sha,
        )
        .order_by(Repo.created_at)
        .limit(1)
        .execution_options(populate_existing=True)
    )
    if repo is None:
        _check_daily_limit(db, user)
        check_ai_limit(db, embeddings=True)
        repo = Repo(
            user_id=user.id,
            url=commit.url,
            owner=commit.owner,
            name=commit.name,
            commit_sha=commit.sha,
        )
        db.add(repo)
    else:
        is_done = repo.status == RepoStatus.READY and repo.summary is not None
        if is_done or (repo.status in WORKING and not _is_stuck(repo)):
            db.commit()
            return repo, False
        check_ai_limit(db, embeddings=True)
    start_again(repo)
    db.commit()
    return repo, True


def start_again(repo: Repo) -> None:
    repo.status = RepoStatus.FETCHING
    repo.error = None
    repo.processing_started_at = datetime.now(UTC)


def _check_daily_limit(db: Session, user: User) -> None:
    since = datetime.now(UTC) - timedelta(days=1)
    added = select(Repo.id).where(Repo.user_id == user.id, Repo.created_at > since)
    # Deleted repos are gone from `repos` but their cost is still in `llm_usage`.
    paid = select(LLMUsage.repo_id).where(
        LLMUsage.user_id == user.id,
        LLMUsage.created_at > since,
        LLMUsage.repo_id.is_not(None),
    )
    # A retry of an older repo also makes usage rows. That repo is not new.
    older = select(Repo.id).where(Repo.user_id == user.id, Repo.created_at <= since)
    new = added.union(paid.except_(older)).subquery()
    limit = get_settings().repos_per_day
    if db.scalar(select(func.count()).select_from(new)) >= limit:
        raise AppError(
            429,
            "DAILY_LIMIT",
            f"You can add {limit} new repos in 24 hours. Please try again later.",
        )


class _ReplacedError(Exception):
    """The repo was deleted, or a retry took over from this slow old run."""


class _Run:
    """The right to change one repo.

    `processing_started_at` works as a ticket. Every step gets a new one, which
    also shows that the work is alive: many chunks take more than the 10 minutes
    after which work counts as stuck.
    """

    def __init__(self, repo_id: UUID, started_at: datetime) -> None:
        self.repo_id = repo_id
        self._ticket = started_at

    def save(self, db: Session, **changes: Any) -> None:
        """Change the repo, or stop this run. The caller commits."""
        now = datetime.now(UTC)
        result = db.execute(
            update(Repo)
            .where(
                Repo.id == self.repo_id,
                Repo.status.in_(WORKING),
                Repo.processing_started_at == self._ticket,
            )
            .values(processing_started_at=now, **changes)
        )
        if result.rowcount == 0:
            db.rollback()
            raise _ReplacedError
        self._ticket = now


def run_indexing(repo_id: UUID, started_at: datetime) -> None:
    """Move the repo from `fetching` to `ready` or `failed`."""
    run = _Run(repo_id, started_at)
    try:
        _index(run)
    except _ReplacedError:
        return
    except Exception as error:
        # Only the type: the message could hold code.
        logger.error("Indexing repo %s failed: %s", repo_id, type(error).__name__)
        message = FAILED_MESSAGE
        if isinstance(error, RepoError):
            message = error.message
        elif isinstance(error, LLMLimitError):
            message = LIMIT_MESSAGE
        with new_session() as db:
            try:
                run.save(db, status=RepoStatus.FAILED, error=message)
                db.commit()
            except _ReplacedError:
                return


def _index(run: _Run) -> None:
    """No database connection is held during the slow calls."""
    with new_session() as db:
        repo = db.get(Repo, run.repo_id)
        if repo is None:  # deleted in the meantime
            return
        user_id = repo.user_id
        commit = RepoCommit(repo.owner, repo.name, repo.commit_sha)
        # After a failure the chunks may be there already, some with a vector.
        has_chunks = db.scalar(
            select(RepoChunk.id).where(RepoChunk.repo_id == repo.id).limit(1)
        )
    embedder = get_embedder(on_call=save_usage(user_id, repo_id=run.repo_id))
    code = read_code(get_github().download(commit))

    chunks = []
    if not has_chunks:
        with new_session() as db:
            run.save(db, status=RepoStatus.CHUNKING)
            db.commit()
        chunks = chunk_files(code.files).chunks
    with new_session() as db:
        run.save(db, status=RepoStatus.EMBEDDING)
        add_chunks(db, run.repo_id, chunks)
        db.commit()
        embed_missing(db, run.repo_id, embedder, on_batch=lambda: run.save(db))

    summary = _summarise(code, llm_for_user(user_id, repo_id=run.repo_id))
    with new_session() as db:
        run.save(db, status=RepoStatus.READY, summary=summary.model_dump())
        db.commit()


def _summarise(code: RepoCode, llm: LLMClient) -> RepoSummary:
    tech_stack = find_tech_stack(code.paths, code.manifests)
    prompt = render_prompt(
        "summarise_repo_v1",
        # Cut twice: cleaning a huge file takes long and makes it shorter.
        readme=remove_contact_details(code.readme[: 4 * MAX_README_CHARS])[
            :MAX_README_CHARS
        ],
        tech_stack=", ".join(tech_stack),
        files="\n".join(file.path for file in code.files[:MAX_LISTED_FILES]),
    )
    try:
        reply = llm.generate_json(prompt, RepoDescription, purpose="summarise_repo")
        description = reply.description.replace("\x00", "").strip()
    except LLMError as error:
        # The index is worth minutes of work. The user can write two sentences.
        logger.warning("No description for a repo: %s", type(error).__name__)
        description = ""
    return RepoSummary(
        description=description[:MAX_DESCRIPTION_CHARS], tech_stack=tech_stack
    )


def _is_stuck(repo: Repo) -> bool:
    return (
        repo.status in WORKING
        and datetime.now(UTC) - repo.processing_started_at > STUCK_AFTER
    )


def fail_stuck_repos(db: Session, user_id: UUID) -> None:
    """The same as `fail_if_stuck` for all repos of a user, before listing them."""
    db.execute(
        update(Repo)
        .where(
            Repo.user_id == user_id,
            Repo.status.in_(WORKING),
            Repo.processing_started_at < datetime.now(UTC) - STUCK_AFTER,
        )
        .values(status=RepoStatus.FAILED, error=STUCK_MESSAGE)
    )
    db.commit()


def fail_if_stuck(db: Session, repo: Repo) -> None:
    if _is_stuck(repo):
        try:
            run = _Run(repo.id, repo.processing_started_at)
            run.save(db, status=RepoStatus.FAILED, error=STUCK_MESSAGE)
            db.commit()
        except _ReplacedError:
            pass  # it moved on in this moment
        db.refresh(repo)
