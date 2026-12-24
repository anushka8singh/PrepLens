"""Parse a resume in the background, after the upload request has ended."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.database import new_session
from app.ingest.resume import parse_resume
from app.llm.client import get_llm_client
from app.llm.errors import LLMLimitError
from app.models import Resume, ResumeStatus

logger = logging.getLogger(__name__)

# A server restart stops background work without a trace.
STUCK_AFTER = timedelta(minutes=10)

LIMIT_MESSAGE = "The AI limit is reached. Please try again in a while."
FAILED_MESSAGE = "We could not read this resume. Please try again."
STUCK_MESSAGE = "This took too long. Please try again."


def run_parsing(resume_id: UUID, started_at: datetime) -> None:
    """Move the resume from `processing` to `ready` or `failed`."""
    try:
        with new_session() as db:
            resume = db.get(Resume, resume_id)
            if resume is None:  # deleted in the meantime
                return
            text = resume.raw_text
        # No database connection is held during the slow LLM call.
        parsed = parse_resume(text, get_llm_client())
        result = {"status": ResumeStatus.READY, "parsed": parsed.model_dump()}
    except Exception as error:
        # Only the type: the message could hold resume text.
        logger.error("Parsing resume %s failed: %s", resume_id, type(error).__name__)
        limit = isinstance(error, LLMLimitError)
        result = {
            "status": ResumeStatus.FAILED,
            "error": LIMIT_MESSAGE if limit else FAILED_MESSAGE,
        }
    with new_session() as db:
        _finish(db, resume_id, started_at, result)


def fail_if_stuck(db: Session, resume: Resume) -> None:
    started_at = resume.processing_started_at
    if (
        resume.status == ResumeStatus.PROCESSING
        and datetime.now(UTC) - started_at > STUCK_AFTER
    ):
        failed = {"status": ResumeStatus.FAILED, "error": STUCK_MESSAGE}
        _finish(db, resume.id, started_at, failed)
        db.refresh(resume)


def _finish(
    db: Session, resume_id: UUID, started_at: datetime, result: dict[str, Any]
) -> None:
    """Save the result, but only for the run that is still the current one.

    A slow old run must not overwrite the result of a retry.
    """
    db.execute(
        update(Resume)
        .where(
            Resume.id == resume_id,
            Resume.status == ResumeStatus.PROCESSING,
            Resume.processing_started_at == started_at,
        )
        .values(**result)
    )
    db.commit()
