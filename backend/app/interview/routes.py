from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks
from sqlalchemy import func, select

from app.auth.dependencies import CurrentUser
from app.core.config import get_settings
from app.core.database import DbSession
from app.core.errors import AppError
from app.ingest.repo_routes import get_own_repo
from app.ingest.resume_routes import get_own_resume
from app.interview.grading import score_interview
from app.interview.schemas import (
    AnswerInput,
    AnswerResponse,
    NextQuestion,
    QuestionResponse,
    SeenQuestion,
    SessionCreate,
    SessionResponse,
    SessionStarted,
)
from app.interview.tasks import (
    PRACTICE_QUESTIONS,
    PRACTICE_TOPICS,
    SOURCE_DELETED,
    fail_stuck_interviews,
    run_grading,
    run_question_making,
)
from app.llm.limits import check_ai_limit
from app.models import (
    Answer,
    InterviewSession,
    LLMUsage,
    Question,
    Repo,
    RepoStatus,
    Resume,
    ResumeStatus,
    SessionStatus,
    SessionType,
    User,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])

MAX_LISTED = 100

# An interview has a resume or a repo, and neither after that one was deleted.
SOURCE_NAME = func.coalesce(
    select(Resume.file_name)
    .where(Resume.id == InterviewSession.resume_id)
    .scalar_subquery(),
    select(Repo.owner + "/" + Repo.name)
    .where(Repo.id == InterviewSession.repo_id)
    .scalar_subquery(),
)


@router.post("", status_code=202, response_model=SessionStarted)
def create_session(
    data: SessionCreate, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> InterviewSession:
    return _start(db, user, tasks, data.type, data.source_id, data.question_count)


@router.post("/{session_id}/practice", status_code=202, response_model=SessionStarted)
def practise_weak_topics(
    session_id: UUID, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> InterviewSession:
    """Start a short interview on the weakest topics of a finished one."""
    old = get_own_interview(db, user, session_id)
    if old.status != SessionStatus.COMPLETED:
        raise AppError(409, "NOT_FINISHED", "Finish this interview first.")
    result = score_interview([(q.topic, q.answer.score) for q in old.questions])
    if not result.weak_topics:
        raise AppError(409, "NO_WEAK_TOPICS", "This interview has no weak topics.")
    source_id = old.repo_id if old.type == SessionType.PROJECT else old.resume_id
    if source_id is None:
        raise AppError(409, "SOURCE_DELETED", SOURCE_DELETED)

    weakest = sorted(result.weak_topics, key=lambda t: (result.topic_scores[t], t))
    topics = weakest[:PRACTICE_TOPICS]
    return _start(db, user, tasks, old.type, source_id, PRACTICE_QUESTIONS, topics)


@router.get("", response_model=list[SessionResponse])
def list_sessions(user: CurrentUser, db: DbSession) -> list[SessionResponse]:
    """The newest interviews first."""
    fail_stuck_interviews(db, user.id)
    answered = (
        select(func.count(Answer.id))
        .join(Question, Answer.question_id == Question.id)
        .where(Question.session_id == InterviewSession.id)
        .scalar_subquery()
    )
    rows = db.execute(
        select(InterviewSession, answered, SOURCE_NAME)
        .where(InterviewSession.user_id == user.id)
        .order_by(InterviewSession.created_at.desc(), InterviewSession.id)
        .limit(MAX_LISTED)
    )
    return [_session_response(*row) for row in rows]


@router.get("/{session_id}", response_model=SessionResponse)
def get_session(session_id: UUID, user: CurrentUser, db: DbSession) -> SessionResponse:
    interview = get_own_interview(db, user, session_id)
    answered = sum(question.answer is not None for question in interview.questions)
    source_name = db.scalar(
        select(SOURCE_NAME).where(InterviewSession.id == interview.id)
    )
    return _session_response(interview, answered, source_name)


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: UUID, user: CurrentUser, db: DbSession) -> None:
    db.delete(get_own_interview(db, user, session_id))
    db.commit()


@router.get("/{session_id}/next", response_model=NextQuestion)
def next_question(session_id: UUID, user: CurrentUser, db: DbSession) -> NextQuestion:
    """The first question without a saved answer."""
    interview = get_own_interview(db, user, session_id, lock=True)
    _check_open(interview)
    total = len(interview.questions)
    question = next((q for q in interview.questions if q.answer is None), None)
    if question is None:
        return NextQuestion(done=True, total=total)

    interview.status = SessionStatus.IN_PROGRESS
    question.asked_at = question.asked_at or datetime.now(UTC)
    db.commit()
    return NextQuestion(
        done=False,
        total=total,
        position=question.position,
        question=_question_response(question),
    )


@router.get("/{session_id}/questions/{position}", response_model=SeenQuestion)
def seen_question(
    session_id: UUID, position: int, user: CurrentUser, db: DbSession
) -> SeenQuestion:
    """A question the user has already seen, to go back to it."""
    interview = get_own_interview(db, user, session_id)
    _check_open(interview)
    question = _asked_question(
        next((q for q in interview.questions if q.position == position), None)
    )
    answer = question.answer
    return SeenQuestion(
        position=position,
        total=len(interview.questions),
        question=_question_response(question),
        answer=AnswerResponse.model_validate(answer) if answer else None,
    )


@router.put("/{session_id}/answers/{question_id}", response_model=AnswerResponse)
def save_answer(
    session_id: UUID,
    question_id: UUID,
    data: AnswerInput,
    user: CurrentUser,
    db: DbSession,
) -> Answer:
    limit = get_settings().answer_max_chars
    if len(data.text) > limit:
        raise AppError(
            422, "ANSWER_TOO_LONG", f"An answer can have at most {limit} characters."
        )
    # The lock makes sure no answer changes after a submit.
    interview = get_own_interview(db, user, session_id, lock=True)
    _check_open(interview)
    question = _asked_question(
        next((q for q in interview.questions if q.id == question_id), None)
    )
    if question.answer is None:
        question.answer = Answer(text=data.text, input_mode=data.input_mode)
    else:
        question.answer.text = data.text
        question.answer.input_mode = data.input_mode
    db.commit()
    return question.answer


@router.post("/{session_id}/submit", status_code=202, response_model=SessionStarted)
def submit_session(
    session_id: UUID, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> InterviewSession:
    # The lock makes a double click start the grading only once.
    interview = get_own_interview(db, user, session_id, lock=True)
    _check_open(interview)
    if interview.status != SessionStatus.IN_PROGRESS:
        raise AppError(409, "NOT_STARTED", "Open the first question before you submit.")

    for question in interview.questions:
        if question.answer is None:
            question.answer = Answer(text="")
    interview.status = SessionStatus.GRADING
    interview.submitted_at = interview.processing_started_at = datetime.now(UTC)
    db.commit()
    tasks.add_task(run_grading, interview.id, interview.processing_started_at)
    return interview


@router.post("/{session_id}/retry", status_code=202, response_model=SessionStarted)
def retry_session(
    session_id: UUID, user: CurrentUser, db: DbSession, tasks: BackgroundTasks
) -> InterviewSession:
    interview = get_own_interview(db, user, session_id, lock=True)
    if interview.status != SessionStatus.FAILED:
        raise AppError(409, "CANNOT_RETRY", "Only a failed interview can be retried.")

    check_ai_limit(db)

    # Continue with the step that failed.
    submitted = interview.submitted_at is not None
    interview.status = SessionStatus.GRADING if submitted else SessionStatus.GENERATING
    interview.error = None
    interview.processing_started_at = datetime.now(UTC)
    db.commit()
    tasks.add_task(
        run_grading if submitted else run_question_making,
        interview.id,
        interview.processing_started_at,
    )
    return interview


def _start(
    db: DbSession,
    user: User,
    tasks: BackgroundTasks,
    session_type: str,
    source_id: UUID,
    question_count: int,
    topics: list[str] | None = None,
) -> InterviewSession:
    if session_type == SessionType.PROJECT:
        source = {"repo_id": source_id}
        repo = get_own_repo(db, user, source_id)
        if repo.status != RepoStatus.READY or repo.summary is None:
            raise AppError(409, "REPO_NOT_READY", "This repo is not ready yet.")
    else:
        source = {"resume_id": source_id}
        resume = get_own_resume(db, user, source_id)
        if resume.status != ResumeStatus.READY:
            raise AppError(409, "RESUME_NOT_READY", "This resume is not ready yet.")
    _check_daily_limit(db, user)
    check_ai_limit(db)

    interview = InterviewSession(
        user_id=user.id,
        type=session_type,
        **source,
        question_count=question_count,
        topics=topics,
        status=SessionStatus.GENERATING,
        processing_started_at=datetime.now(UTC),
    )
    db.add(interview)
    db.commit()
    tasks.add_task(run_question_making, interview.id, interview.processing_started_at)
    return interview


def get_own_interview(
    db: DbSession, user: User, session_id: UUID, *, lock: bool = False
) -> InterviewSession:
    """Someone else's interview gives the same 404 as one that does not exist."""
    fail_stuck_interviews(db, user.id)
    query = select(InterviewSession).where(
        InterviewSession.id == session_id, InterviewSession.user_id == user.id
    )
    if lock:
        query = query.with_for_update()
    interview = db.scalar(query)
    if interview is None:
        raise AppError(404, "SESSION_NOT_FOUND", "Interview not found.")
    return interview


def _check_open(interview: InterviewSession) -> None:
    """Questions and answers are open only between `ready` and the submit."""
    if interview.submitted_at is not None:
        raise AppError(
            409, "ALREADY_SUBMITTED", "This interview was already submitted."
        )
    if interview.status not in (SessionStatus.READY, SessionStatus.IN_PROGRESS):
        raise AppError(409, "SESSION_NOT_READY", "The questions are not ready yet.")


def _asked_question(question: Question | None) -> Question:
    """A question not seen yet looks the same as one that does not exist."""
    if question is None or question.asked_at is None:
        raise AppError(404, "QUESTION_NOT_FOUND", "Question not found.")
    return question


def _check_daily_limit(db: DbSession, user: User) -> None:
    # Lock the user, so interviews started at the same moment are all counted.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    since = datetime.now(UTC) - timedelta(days=1)
    started = select(InterviewSession.id).where(
        InterviewSession.user_id == user.id, InterviewSession.created_at > since
    )
    # Deleted interviews are gone from `sessions` but still in `llm_usage`.
    used = select(LLMUsage.interview_id).where(
        LLMUsage.user_id == user.id,
        LLMUsage.created_at > since,
        LLMUsage.purpose == "make_questions",
        LLMUsage.interview_id.is_not(None),
    )
    count = db.scalar(select(func.count()).select_from(started.union(used).subquery()))
    limit = get_settings().interviews_per_day
    if count >= limit:
        raise AppError(
            429,
            "DAILY_LIMIT",
            f"You can start {limit} interviews in 24 hours. Please try again later.",
        )


def _session_response(
    interview: InterviewSession, answered: int, source_name: str | None
) -> SessionResponse:
    return SessionResponse(
        id=interview.id,
        status=interview.status,
        type=interview.type,
        source_name=source_name,
        practice=interview.topics is not None,
        question_count=interview.question_count,
        answered=answered,
        score=interview.score,
        created_at=interview.created_at,
        error=interview.error,
    )


def _question_response(question: Question) -> QuestionResponse:
    source = question.source
    return QuestionResponse(
        id=question.id,
        topic=question.topic,
        text=question.text,
        code=source.get("code"),
        file=source.get("file"),
        start_line=source.get("start_line"),
        end_line=source.get("end_line"),
    )
