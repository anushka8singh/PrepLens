"""Reports and statistics. Only SQL and Python here, no LLM calls."""

from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import func, select

from app.auth.dependencies import CurrentUser
from app.core.database import DbSession
from app.core.errors import AppError
from app.interview.grading import WEAK_TOPIC_BELOW, score_interview
from app.interview.routes import get_own_interview
from app.models import Answer, InterviewSession, Question, SessionStatus
from app.report.schemas import QuestionReport, Report, TopicStats

router = APIRouter(tags=["report"])


@router.get("/sessions/{session_id}/report", response_model=Report)
def get_report(session_id: UUID, user: CurrentUser, db: DbSession) -> Report:
    interview = get_own_interview(db, user, session_id)
    _check_completed(interview.status)
    rows = db.execute(
        select(Question, Answer)
        .join(Answer, Answer.question_id == Question.id)
        .where(Question.session_id == interview.id)
        .order_by(Question.position)
    ).all()
    scores = score_interview([(question.topic, answer.score) for question, answer in rows])
    return Report(
        **scores.model_dump(),
        id=interview.id,
        type=interview.type,
        created_at=interview.created_at,
        submitted_at=interview.submitted_at,
        questions=[_question_report(question, answer) for question, answer in rows],
    )


@router.post("/answers/{answer_id}/dispute", status_code=204)
def dispute_answer(answer_id: UUID, user: CurrentUser, db: DbSession) -> None:
    """Save "I disagree": the user thinks the grading is wrong. The score does not change."""
    row = db.execute(
        select(Answer, InterviewSession.status)
        .join(Question, Answer.question_id == Question.id)
        .join(InterviewSession, Question.session_id == InterviewSession.id)
        .where(Answer.id == answer_id, InterviewSession.user_id == user.id)
    ).one_or_none()
    if row is None:
        raise AppError(404, "ANSWER_NOT_FOUND", "Answer not found.")
    answer, status = row
    _check_completed(status)
    answer.disputed = True
    db.commit()


@router.get("/stats/topics", response_model=list[TopicStats])
def topic_stats(user: CurrentUser, db: DbSession) -> list[TopicStats]:
    """The average score of each topic over all finished interviews, weakest first."""
    average = func.avg(Answer.score)
    rows = db.execute(
        select(Question.topic, average, func.count())
        .join(Answer, Answer.question_id == Question.id)
        .join(InterviewSession, Question.session_id == InterviewSession.id)
        .where(
            InterviewSession.user_id == user.id,
            InterviewSession.status == SessionStatus.COMPLETED,
        )
        .group_by(Question.topic)
        .order_by(average, Question.topic)
    )
    return [
        TopicStats(
            topic=topic, score=score, question_count=count, weak=score < WEAK_TOPIC_BELOW
        )
        for topic, score, count in rows
    ]


def _check_completed(status: str) -> None:
    if status != SessionStatus.COMPLETED:
        raise AppError(409, "REPORT_NOT_READY", "The report is not ready yet.")


def _question_report(question: Question, answer: Answer) -> QuestionReport:
    return QuestionReport(
        position=question.position,
        topic=question.topic,
        difficulty=question.difficulty,
        text=question.text,
        source=question.source,
        answer_id=answer.id,
        answer=answer.text,
        input_mode=answer.input_mode,
        score=answer.score,
        points=answer.point_results,
        feedback=answer.feedback,
        sample_answer=question.sample_answer,
        disputed=answer.disputed,
    )
