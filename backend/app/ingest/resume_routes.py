import re
from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, UploadFile
from sqlalchemy import Row, select

from app.auth.dependencies import CurrentUser
from app.auth.limiter import resume_limiter
from app.core.config import get_settings
from app.core.database import DbSession
from app.core.errors import AppError
from app.ingest.resume import ResumeError, extract_text
from app.ingest.resume_schemas import (
    ResumeListItem,
    ResumeResponse,
    ResumeStarted,
    ResumeUpdate,
)
from app.ingest.resume_tasks import fail_if_stuck, fail_stuck_resumes, run_parsing
from app.llm.limits import check_ai_limit
from app.models import Resume, ResumeStatus, User

router = APIRouter(prefix="/resumes", tags=["resumes"])


@router.post("", status_code=202, response_model=ResumeStarted)
def upload_resume(
    file: UploadFile, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> Resume:
    """Save the clean text of the PDF and parse it in the background.

    The PDF and the personal details in it are not kept.
    """
    check_ai_limit(db)
    try:
        text = extract_text(file.file.read())
    except ResumeError as error:
        raise AppError(422, error.code, error.message) from None
    _check_daily_limit(user)

    resume = Resume(
        user_id=user.id,
        file_name=_clean_file_name(file.filename),
        raw_text=text,
        status=ResumeStatus.PROCESSING,
        processing_started_at=datetime.now(UTC),
    )
    db.add(resume)
    db.commit()
    tasks.add_task(run_parsing, resume.id, resume.processing_started_at)
    return resume


@router.get("", response_model=list[ResumeListItem])
def list_resumes(user: CurrentUser, db: DbSession) -> Sequence[Row]:
    fail_stuck_resumes(db, user.id)
    # Only these columns, so the text of the resumes is not even loaded.
    query = (
        select(Resume.id, Resume.file_name, Resume.status, Resume.created_at)
        .where(Resume.user_id == user.id)
        .order_by(Resume.created_at.desc(), Resume.id)
    )
    return db.execute(query).all()


@router.get("/{resume_id}", response_model=ResumeResponse)
def get_resume(resume_id: UUID, user: CurrentUser, db: DbSession) -> Resume:
    resume = get_own_resume(db, user, resume_id)
    fail_if_stuck(db, resume)
    return resume


@router.patch("/{resume_id}", response_model=ResumeResponse)
def update_resume(
    resume_id: UUID, changes: ResumeUpdate, user: CurrentUser, db: DbSession
) -> Resume:
    resume = get_own_resume(db, user, resume_id, lock=True)
    if resume.status != ResumeStatus.READY:
        raise AppError(409, "RESUME_NOT_READY", "This resume is not ready yet.")
    # A new dict: SQLAlchemy does not notice changes inside the old one.
    resume.parsed = resume.parsed | changes.model_dump(exclude_none=True)
    db.commit()
    return resume


@router.post("/{resume_id}/retry", status_code=202, response_model=ResumeStarted)
def retry_resume(
    resume_id: UUID, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> Resume:
    fail_if_stuck(db, get_own_resume(db, user, resume_id))
    # The lock makes a double click start the work only once.
    resume = get_own_resume(db, user, resume_id, lock=True)
    if resume.status != ResumeStatus.FAILED:
        raise AppError(409, "CANNOT_RETRY", "Only a failed resume can be retried.")
    check_ai_limit(db)
    _check_daily_limit(user)
    resume.status = ResumeStatus.PROCESSING
    resume.error = None
    resume.processing_started_at = datetime.now(UTC)
    db.commit()
    tasks.add_task(run_parsing, resume.id, resume.processing_started_at)
    return resume


@router.delete("/{resume_id}", status_code=204)
def delete_resume(resume_id: UUID, user: CurrentUser, db: DbSession) -> None:
    db.delete(get_own_resume(db, user, resume_id))
    db.commit()


def get_own_resume(
    db: DbSession, user: User, resume_id: UUID, *, lock: bool = False
) -> Resume:
    """Someone else's resume gives the same 404 as one that does not exist."""
    query = select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    resume = db.scalar(query)
    if resume is None:
        raise AppError(404, "RESUME_NOT_FOUND", "Resume not found.")
    return resume


def _check_daily_limit(user: User) -> None:
    """Call this last: a file that is refused must not count."""
    if not resume_limiter.start(user.id):
        limit = get_settings().resumes_per_day
        raise AppError(
            429,
            "DAILY_LIMIT",
            f"You can add or retry {limit} resumes in 24 hours. "
            "Please use a saved one or try again later.",
        )


def _clean_file_name(name: str | None) -> str:
    """Only for showing to the user. It is never used as a path."""
    last_part = re.split(r"[\\/]", name or "")[-1]
    return re.sub(r"[\x00-\x1f\x7f]", "", last_part).strip()[:255] or "resume.pdf"
