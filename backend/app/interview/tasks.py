"""Make questions and grade answers in the background."""

import logging
from datetime import UTC, datetime
from itertools import batched
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.background import LIMIT_MESSAGE, STUCK_AFTER, STUCK_MESSAGE
from app.core.database import new_session
from app.ingest.repo_schemas import RepoSummary
from app.interview.grading import (
    MAX_ANSWERS_PER_CALL,
    AnswerToGrade,
    grade_answers,
    score_interview,
)
from app.interview.project_questions import ProjectMaterial, find_code
from app.interview.questions import (
    NotEnoughQuestionsError,
    QuestionMaterial,
    ResumeMaterial,
    make_questions,
)
from app.interview.text_match import words
from app.llm.errors import LLMLimitError
from app.llm.schemas import ParsedResume
from app.llm.usage import llm_for_user, save_usage
from app.models import (
    Answer,
    InterviewSession,
    Question,
    Repo,
    Resume,
    SessionStatus,
    SessionType,
)
from app.retrieval.embeddings import get_embedder

logger = logging.getLogger(__name__)

# A practice interview is short and about the weakest topics of an earlier one.
PRACTICE_QUESTIONS = 4
PRACTICE_TOPICS = 3

# About four interviews. More would only make the prompt longer.
MAX_EARLIER_QUESTIONS = 30

WORKING = (SessionStatus.GENERATING, SessionStatus.GRADING)

QUESTIONS_FAILED = "We could not make the questions. Please try again."
NOT_ENOUGH_QUESTIONS = {
    SessionType.RESUME: (
        "We could not make enough good questions from this resume. "
        "Please try again, or add more details to the resume."
    ),
    SessionType.PROJECT: (
        "We could not make enough good questions from this repo. "
        "Please try again with fewer questions, or use a larger project."
    ),
}
NOT_ENOUGH_PRACTICE = (
    "We could not make enough good questions on these topics. Please try again."
)
SOURCE_DELETED = (
    "The resume or repo of this interview was deleted. Please start a new one."
)
GRADING_FAILED = "We could not grade your answers. They are saved. Please try again."


class SourceDeletedError(Exception):
    pass


class TooLittleMaterialError(Exception):
    """Not enough good questions. `message` tells the user what to do."""

    def __init__(self, message: str) -> None:
        super().__init__()
        self.message = message


def run_question_making(interview_id: UUID, started_at: datetime) -> None:
    """Move the interview from `generating` to `ready` or `failed`."""
    try:
        _make_questions(interview_id, started_at)
    except Exception as error:
        message = QUESTIONS_FAILED
        if isinstance(error, TooLittleMaterialError):
            message = error.message
        elif isinstance(error, SourceDeletedError):
            message = SOURCE_DELETED
        _fail(interview_id, SessionStatus.GENERATING, started_at, error, message)


def run_grading(interview_id: UUID, started_at: datetime) -> None:
    """Move the interview from `grading` to `completed` or `failed`."""
    try:
        _grade(interview_id, started_at)
    except Exception as error:
        _fail(interview_id, SessionStatus.GRADING, started_at, error, GRADING_FAILED)


def fail_stuck_interviews(db: Session, user_id: UUID) -> None:
    """Call this before reading a user's interviews."""
    db.execute(
        update(InterviewSession)
        .where(
            InterviewSession.user_id == user_id,
            InterviewSession.status.in_(WORKING),
            InterviewSession.processing_started_at < datetime.now(UTC) - STUCK_AFTER,
        )
        .values(status=SessionStatus.FAILED, error=STUCK_MESSAGE)
    )
    db.commit()


# No database connection is held during the slow LLM calls below.


def _make_questions(interview_id: UUID, started_at: datetime) -> None:
    with new_session() as db:
        interview = db.get(InterviewSession, interview_id)
        if interview is None:  # deleted in the meantime
            return
        user_id, count = interview.user_id, interview.question_count

    if interview.type == SessionType.PROJECT:
        material = _project_material(interview)
    else:
        material = _resume_material(interview)
    earlier = _earlier_questions(interview)
    llm = llm_for_user(user_id, interview_id)
    try:
        if interview.topics is None:
            questions = make_questions(material, count, llm, earlier)
        else:
            questions = make_questions(
                material,
                count,
                llm,
                earlier,
                only_topics=interview.topics,
                max_per_topic=PRACTICE_QUESTIONS,  # there may be only one weak topic
            )
    except NotEnoughQuestionsError:
        practice = interview.topics is not None
        message = NOT_ENOUGH_PRACTICE if practice else NOT_ENOUGH_QUESTIONS[interview.type]
        raise TooLittleMaterialError(message) from None

    with new_session() as db:
        interview = _lock_run(db, interview_id, SessionStatus.GENERATING, started_at)
        if interview is None:
            return
        for position, question in enumerate(questions, start=1):
            db.add(
                Question(
                    session_id=interview_id, position=position, **question.model_dump()
                )
            )
        interview.status = SessionStatus.READY
        db.commit()


def _earlier_questions(interview: InterviewSession) -> list[str]:
    """The user's newest questions on the same resume or repo. Only their texts."""
    query = (
        select(Question.text)
        .join(InterviewSession, Question.session_id == InterviewSession.id)
        .where(InterviewSession.user_id == interview.user_id)
        .order_by(InterviewSession.created_at.desc(), Question.position)
        .limit(MAX_EARLIER_QUESTIONS)
    )
    if interview.type == SessionType.PROJECT:
        # By url, because each commit has its own row in `repos`.
        url = select(Repo.url).where(
            Repo.id == interview.repo_id, Repo.user_id == interview.user_id
        )
        query = query.join(Repo, InterviewSession.repo_id == Repo.id).where(
            Repo.user_id == interview.user_id, Repo.url == url.scalar_subquery()
        )
    else:
        query = query.where(InterviewSession.resume_id == interview.resume_id)
    with new_session() as db:
        return list(db.scalars(query))


def _resume_material(interview: InterviewSession) -> QuestionMaterial:
    with new_session() as db:
        resume = db.scalar(
            select(Resume).where(
                Resume.id == interview.resume_id, Resume.user_id == interview.user_id
            )
        )
    if resume is None:
        raise SourceDeletedError
    return ResumeMaterial(resume.raw_text, ParsedResume(**resume.parsed))


def _project_material(interview: InterviewSession) -> QuestionMaterial:
    with new_session() as db:
        repo = db.scalar(
            select(Repo).where(
                Repo.id == interview.repo_id, Repo.user_id == interview.user_id
            )
        )
    if repo is None:
        raise SourceDeletedError
    embedder = get_embedder(on_call=save_usage(interview.user_id, interview.id))
    with new_session() as db:
        parts = find_code(db, repo.id, embedder)
    return ProjectMaterial(RepoSummary(**repo.summary), parts)


def _grade(interview_id: UUID, started_at: datetime) -> None:
    with new_session() as db:
        user_id = db.scalar(
            select(InterviewSession.user_id).where(InterviewSession.id == interview_id)
        )
        rows = db.execute(
            select(
                Answer.id,
                Answer.text,
                Question.text,
                Question.expected_points,
                Question.source["code"].astext,
            )
            .join(Question, Answer.question_id == Question.id)
            .where(Question.session_id == interview_id, Answer.point_results.is_(None))
            .order_by(Question.position)
        ).all()
    if user_id is None:
        return
    pending = [
        (
            answer_id,
            AnswerToGrade(
                question=question, expected_points=points, answer=answer, code=code
            ),
        )
        for answer_id, answer, question, points, code in rows
    ]
    # Empty answers need no LLM call, so they go in a group of their own.
    empty = [row for row in pending if not words(row[1].answer)]
    written = [row for row in pending if words(row[1].answer)]
    groups = [empty] if empty else []
    groups += batched(written, MAX_ANSWERS_PER_CALL)

    llm = llm_for_user(user_id, interview_id)
    for group in groups:
        results = grade_answers([item for _, item in group], llm)
        # Save after every group, so a retry only grades what is left.
        with new_session() as db:
            if not _lock_run(db, interview_id, SessionStatus.GRADING, started_at):
                return
            for (answer_id, _), result in zip(group, results, strict=True):
                db.execute(
                    update(Answer)
                    .where(Answer.id == answer_id)
                    .values(
                        point_results=[point.model_dump() for point in result.points],
                        score=result.score,
                        feedback=result.feedback,
                    )
                )
            db.commit()

    with new_session() as db:
        interview = _lock_run(db, interview_id, SessionStatus.GRADING, started_at)
        if interview is None:
            return
        scores = db.execute(
            select(Question.topic, Answer.score)
            .join(Answer, Answer.question_id == Question.id)
            .where(Question.session_id == interview_id)
        ).all()
        interview.score = score_interview([(topic, score) for topic, score in scores]).score
        interview.status = SessionStatus.COMPLETED
        db.commit()


def _lock_run(
    db: Session, interview_id: UUID, status: SessionStatus, started_at: datetime
) -> InterviewSession | None:
    """Lock the interview, but only if this run is still the current one.

    None means it was deleted, or a retry took over from this slow old run.
    """
    return db.scalar(
        select(InterviewSession)
        .where(
            InterviewSession.id == interview_id,
            InterviewSession.status == status,
            InterviewSession.processing_started_at == started_at,
        )
        .with_for_update()
    )


def _fail(
    interview_id: UUID,
    status: SessionStatus,
    started_at: datetime,
    error: Exception,
    message: str,
) -> None:
    # Only the type: the message could hold resume or answer text.
    logger.error("Interview %s failed in %s: %s", interview_id, status, type(error).__name__)
    with new_session() as db:
        interview = _lock_run(db, interview_id, status, started_at)
        if interview:
            interview.status = SessionStatus.FAILED
            interview.error = LIMIT_MESSAGE if isinstance(error, LLMLimitError) else message
            db.commit()
