from collections.abc import Sequence
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks
from sqlalchemy import Row, func, select

from app.auth.dependencies import CurrentUser
from app.core.database import DbSession
from app.core.errors import AppError
from app.ingest.repo import RepoError, get_github
from app.ingest.repo_schemas import (
    RepoCreate,
    RepoListItem,
    RepoResponse,
    RepoStarted,
    RepoUpdate,
)
from app.ingest.repo_tasks import (
    claim_repo,
    fail_if_stuck,
    fail_stuck_repos,
    run_indexing,
    start_again,
)
from app.llm.limits import check_ai_limit
from app.models import Repo, RepoChunk, RepoStatus, User

router = APIRouter(prefix="/repos", tags=["repos"])


@router.post("", status_code=202, response_model=RepoStarted)
def add_repo(
    data: RepoCreate, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> Repo:
    """Index the latest commit. If this user has it already, it is ready at once."""
    db.commit()  # give the connection back while we wait for GitHub
    try:
        commit = get_github().latest_commit(data.url)
    except RepoError as error:
        status = 503 if error.code.startswith("GITHUB_") else 422
        raise AppError(status, error.code, error.message) from None

    repo, needs_run = claim_repo(db, user, commit)
    if needs_run:
        tasks.add_task(run_indexing, repo.id, repo.processing_started_at)
    return repo


@router.get("", response_model=list[RepoListItem])
def list_repos(user: CurrentUser, db: DbSession) -> Sequence[Row]:
    fail_stuck_repos(db, user.id)
    query = (
        select(Repo.id, Repo.owner, Repo.name, Repo.status, Repo.created_at)
        .where(Repo.user_id == user.id)
        .order_by(Repo.created_at.desc(), Repo.id)
    )
    return db.execute(query).all()


@router.get("/{repo_id}", response_model=RepoResponse)
def get_repo(repo_id: UUID, user: CurrentUser, db: DbSession) -> RepoResponse:
    repo = get_own_repo(db, user, repo_id)
    fail_if_stuck(db, repo)
    return _response(db, repo)


@router.patch("/{repo_id}", response_model=RepoResponse)
def update_repo(
    repo_id: UUID, changes: RepoUpdate, user: CurrentUser, db: DbSession
) -> RepoResponse:
    repo = get_own_repo(db, user, repo_id, lock=True)
    if repo.status != RepoStatus.READY or repo.summary is None:
        raise AppError(409, "REPO_NOT_READY", "This repo is not ready yet.")
    # A new dict: SQLAlchemy does not notice changes inside the old one.
    repo.summary = repo.summary | changes.model_dump(exclude_none=True)
    db.commit()
    return _response(db, repo)


@router.post("/{repo_id}/retry", status_code=202, response_model=RepoStarted)
def retry_repo(
    repo_id: UUID, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> Repo:
    """Continue where the last run stopped: finished vectors are kept."""
    fail_if_stuck(db, get_own_repo(db, user, repo_id))
    # The lock makes a double click start the work only once.
    repo = get_own_repo(db, user, repo_id, lock=True)
    if repo.status != RepoStatus.FAILED:
        raise AppError(409, "CANNOT_RETRY", "Only a failed repo can be retried.")
    check_ai_limit(db, embeddings=True)
    start_again(repo)
    db.commit()
    tasks.add_task(run_indexing, repo.id, repo.processing_started_at)
    return repo


@router.delete("/{repo_id}", status_code=204)
def delete_repo(repo_id: UUID, user: CurrentUser, db: DbSession) -> None:
    db.delete(get_own_repo(db, user, repo_id))
    db.commit()


def get_own_repo(
    db: DbSession, user: User, repo_id: UUID, *, lock: bool = False
) -> Repo:
    """Someone else's repo gives the same 404 as one that does not exist."""
    query = select(Repo).where(Repo.id == repo_id, Repo.user_id == user.id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    repo = db.scalar(query)
    if repo is None:
        raise AppError(404, "REPO_NOT_FOUND", "Repo not found.")
    return repo


def _response(db: DbSession, repo: Repo) -> RepoResponse:
    # count(column) leaves out the rows where it is empty.
    total, done = db.execute(
        select(func.count(), func.count(RepoChunk.embedding)).where(
            RepoChunk.repo_id == repo.id
        )
    ).one()
    return RepoResponse(
        id=repo.id,
        status=repo.status,
        url=repo.url,
        owner=repo.owner,
        name=repo.name,
        commit_sha=repo.commit_sha,
        created_at=repo.created_at,
        chunks_done=done,
        chunks_total=total,
        summary=repo.summary,
        error=repo.error,
    )
