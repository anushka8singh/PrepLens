from datetime import UTC, datetime
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, delete, func, inspect, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.database import Base
from app.models import (
    Answer,
    InterviewSession,
    LLMUsage,
    PasswordReset,
    Question,
    Repo,
    RepoChunk,
    RepoStatus,
    Resume,
    ResumeStatus,
    SessionStatus,
    User,
)
from tests.conftest import migrate

TABLES = {
    "users", "password_resets", "resumes", "repos", "chunks",
    "sessions", "questions", "answers", "llm_usage",
}  # fmt: skip


def add(db: Session, row: Base) -> Any:
    db.add(row)
    db.flush()
    return row


def new_user(db: Session, name: str = "asha") -> User:
    return add(db, User(username=name, email=f"{name}@example.com", password_hash="x"))


def new_resume(db: Session, user: User, **changes: Any) -> Resume:
    values = {"user_id": user.id, "file_name": "cv.pdf", "raw_text": "Python"}
    return add(db, Resume(**(values | changes)))


def new_repo(db: Session, user: User, **changes: Any) -> Repo:
    values = {
        "user_id": user.id,
        "url": "https://github.com/asha/app",
        "owner": "asha",
        "name": "app",
        "commit_sha": "abc123",
    }
    return add(db, Repo(**(values | changes)))


def new_interview(db: Session, user: User, **changes: Any) -> InterviewSession:
    values = {"user_id": user.id, "type": "resume", "question_count": 7}
    return add(db, InterviewSession(**(values | changes)))


def new_question(
    db: Session, interview: InterviewSession, position: int = 1, **changes: Any
) -> Question:
    values = {
        "session_id": interview.id,
        "position": position,
        "topic": "projects",
        "difficulty": "easy",
        "text": "Why Redis?",
        "expected_points": ["fast", "in memory", "TTL"],
        "sample_answer": "Because.",
        "source": {"line": "Added Redis"},
    }
    return add(db, Question(**(values | changes)))


def new_answer(db: Session, question: Question, **changes: Any) -> Answer:
    return add(db, Answer(**({"question_id": question.id, "text": "Fast"} | changes)))


def everything_for(db: Session, user: User) -> None:
    """One row in every table that belongs to a user."""
    resume, repo = new_resume(db, user), new_repo(db, user)
    add(db, RepoChunk(repo_id=repo.id, file_path="a.py", start_line=1, end_line=1, code="x"))
    interview = new_interview(db, user, resume_id=resume.id)
    new_interview(db, user, type="project", repo_id=repo.id)
    first = new_question(db, interview)
    new_question(db, interview, position=2, parent_question_id=first.id)
    new_answer(db, first)
    add(db, PasswordReset(user_id=user.id, token_hash=user.username, expires_at=datetime.now(UTC)))
    add(db, LLMUsage(user_id=user.id, purpose="test", model="m", tokens=5, status="ok"))


def row_counts(db: Session) -> dict[str, int]:
    return {
        table.name: db.scalar(select(func.count()).select_from(table))
        for table in Base.metadata.sorted_tables
    }


# --- Migration ---


def test_migration_builds_an_empty_database_and_can_be_undone(empty_engine: Engine) -> None:
    def tables() -> set[str]:
        return set(inspect(empty_engine).get_table_names()) - {"alembic_version"}

    migrate(empty_engine, "base")
    assert tables() == set()
    migrate(empty_engine, "head")
    assert tables() == TABLES
    migrate(empty_engine, "base")
    assert tables() == set()
    migrate(empty_engine, "head")


def test_migration_matches_the_models(engine: Engine) -> None:
    """Fails when a model changes and nobody makes a migration for it."""
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []


# --- Deletes ---


@pytest.mark.parametrize("plain_sql", [True, False])
def test_deleting_a_user_deletes_only_their_data(db: Session, plain_sql: bool) -> None:
    asha, ravi = new_user(db, "asha"), new_user(db, "ravi")
    everything_for(db, ravi)
    only_ravi = row_counts(db) | {"users": 1}
    everything_for(db, asha)
    assert all(count > only_ravi[name] for name, count in row_counts(db).items())
    assert all(only_ravi.values())

    if plain_sql:
        db.execute(delete(User).where(User.id == asha.id))
    else:
        db.delete(asha)
    db.flush()

    # The app-wide AI limit still counts the calls, but nothing says whose they were.
    assert row_counts(db) == only_ravi | {"llm_usage": only_ravi["llm_usage"] + 1}
    db.expire_all()
    owners = db.scalars(select(LLMUsage.user_id)).all()
    assert sorted(map(str, owners)) == sorted([str(ravi.id), "None"])


@pytest.mark.parametrize(
    ("make", "column", "kind"),
    [(new_resume, "resume_id", "resume"), (new_repo, "repo_id", "project")],
)
def test_deleting_the_input_keeps_the_interview(
    db: Session, make: Any, column: str, kind: str
) -> None:
    user = new_user(db)
    source = make(db, user)
    interview = new_interview(db, user, type=kind, **{column: source.id})
    question = new_question(db, interview)
    new_answer(db, question)

    db.delete(source)
    db.flush()
    db.expire_all()

    assert getattr(interview, column) is None
    assert interview.type == kind
    assert interview.questions == [question]
    assert question.answer.text == "Fast"


def test_deleting_an_interview_keeps_the_resume(db: Session) -> None:
    user = new_user(db)
    resume = new_resume(db, user)
    interview = new_interview(db, user, resume_id=resume.id)
    new_answer(db, new_question(db, interview))

    db.delete(interview)
    db.flush()

    counts = row_counts(db)
    assert (counts["sessions"], counts["questions"], counts["answers"]) == (0, 0, 0)
    assert counts["resumes"] == 1


# --- Values ---


def test_defaults(db: Session) -> None:
    user = new_user(db)
    interview = new_interview(db, user)
    answer = new_answer(db, new_question(db, interview))
    db.expire_all()

    assert user.token_version == 0
    assert user.created_at.tzinfo is not None
    assert new_resume(db, user).status == ResumeStatus.PROCESSING
    assert new_repo(db, user).status == RepoStatus.FETCHING
    assert interview.status == SessionStatus.GENERATING
    assert (answer.input_mode, answer.disputed) == ("typed", False)
    assert answer.score is None and answer.point_results is None


def test_every_status_is_accepted(db: Session) -> None:
    user = new_user(db)
    for status in ResumeStatus:
        new_resume(db, user, status=status)
    for status in RepoStatus:
        new_repo(db, user, status=status)
    for status in SessionStatus:
        new_interview(db, user, status=status)


@pytest.mark.parametrize(
    ("make_bad_row", "constraint"),
    [
        (lambda db, u, s, q: new_resume(db, u, status="done"), "ck_resumes_status"),
        (lambda db, u, s, q: new_repo(db, u, status="done"), "ck_repos_status"),
        (lambda db, u, s, q: new_interview(db, u, status="done"), "ck_sessions_status"),
        (lambda db, u, s, q: new_interview(db, u, type="video"), "ck_sessions_type"),
        (lambda db, u, s, q: new_question(db, s, 2, difficulty="x"), "ck_questions_difficulty"),
        (lambda db, u, s, q: new_question(db, s, 1), "uq_questions_session_id_position"),
        (lambda db, u, s, q: new_answer(db, q), "uq_answers_question_id"),
        (lambda db, u, s, q: new_answer(db, q, input_mode="x"), "ck_answers_input_mode"),
        (lambda db, u, s, q: new_user(db, "asha"), "uq_users_"),
    ],
)
def test_database_rejects_bad_rows(db: Session, make_bad_row: Any, constraint: str) -> None:
    user = new_user(db, "asha")
    interview = new_interview(db, user)
    question = new_question(db, interview)
    new_answer(db, question)

    # pg8000 uses IntegrityError only for duplicates, so check the constraint name.
    with pytest.raises(DBAPIError, match=constraint):
        make_bad_row(db, user, interview, question)


def test_questions_come_back_in_order(db: Session) -> None:
    interview = new_interview(db, new_user(db))
    for position in (3, 1, 2):
        new_question(db, interview, position)
    db.expire_all()
    assert [q.position for q in interview.questions] == [1, 2, 3]
