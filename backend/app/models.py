"""Database tables.

Deletes are done by Postgres (ON DELETE), so they also hold for plain SQL:
- deleting a user deletes everything they own. Only llm_usage keeps its rows, without
  the user, because the daily AI limit of the whole app counts them
- deleting a resume or repo keeps its interviews and clears their resume_id/repo_id
"""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint, false, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

# Changing this needs a migration and new vectors for every chunk.
EMBEDDING_SIZE = 768


class ResumeStatus(StrEnum):
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class RepoStatus(StrEnum):
    FETCHING = "fetching"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    READY = "ready"
    FAILED = "failed"


class SessionType(StrEnum):
    RESUME = "resume"
    PROJECT = "project"


class SessionStatus(StrEnum):
    GENERATING = "generating"
    READY = "ready"
    IN_PROGRESS = "in_progress"
    GRADING = "grading"
    COMPLETED = "completed"
    FAILED = "failed"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class InputMode(StrEnum):
    TYPED = "typed"
    VOICE = "voice"
    MIXED = "mixed"


def _one_of(column: str, values: type[StrEnum]) -> CheckConstraint:
    """Postgres rejects any other value. Easier to change later than a Postgres enum."""
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


def _owner() -> Mapped[UUID]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class User(Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(unique=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    # Goes up after a password reset, so old logins stop working.
    token_version: Mapped[int] = mapped_column(default=0, server_default=text("0"))


class PasswordReset(Base):
    __tablename__ = "password_resets"

    user_id: Mapped[UUID] = _owner()
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class Resume(Base):
    __tablename__ = "resumes"
    __table_args__ = (_one_of("status", ResumeStatus),)

    user_id: Mapped[UUID] = _owner()
    file_name: Mapped[str]
    # The text of the PDF, without personal details.
    raw_text: Mapped[str]
    parsed: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str] = mapped_column(default=ResumeStatus.PROCESSING)
    # Set again by a retry. Used to find work that is stuck.
    processing_started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    error: Mapped[str | None]


class Repo(Base):
    __tablename__ = "repos"
    __table_args__ = (_one_of("status", RepoStatus),)

    user_id: Mapped[UUID] = _owner()
    url: Mapped[str]
    owner: Mapped[str]
    name: Mapped[str]
    commit_sha: Mapped[str]
    status: Mapped[str] = mapped_column(default=RepoStatus.FETCHING)
    # Set again by a retry and by every step. Used to find work that is stuck.
    processing_started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None]


class RepoChunk(Base):
    """A part of a code file. Not named Chunk, which is what the chunker returns."""

    __tablename__ = "chunks"
    # Also the index for repo_id. A repo cannot be saved twice by mistake.
    __table_args__ = (UniqueConstraint("repo_id", "file_path", "start_line"),)

    repo_id: Mapped[UUID] = mapped_column(ForeignKey("repos.id", ondelete="CASCADE"))
    file_path: Mapped[str]
    start_line: Mapped[int]
    end_line: Mapped[int]
    # None for code outside functions and classes.
    symbol: Mapped[str | None]
    code: Mapped[str]
    # Empty until the embedding model has seen this chunk.
    embedding: Mapped[Any | None] = mapped_column(VECTOR(EMBEDDING_SIZE))


class InterviewSession(Base):
    """One interview. Not named Session, which is SQLAlchemy's own class."""

    __tablename__ = "sessions"
    __table_args__ = (_one_of("type", SessionType), _one_of("status", SessionStatus))

    user_id: Mapped[UUID] = _owner()
    type: Mapped[str]
    # The app checks that the right one is set when it creates a session. That
    # cannot be a database rule: the id is cleared when the resume is deleted.
    resume_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("resumes.id", ondelete="SET NULL"), index=True
    )
    repo_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("repos.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(default=SessionStatus.GENERATING)
    # Set again by a submit or retry. Used to find work that is stuck.
    processing_started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    question_count: Mapped[int]
    # Only for practice: the topics to ask about, weakest first.
    topics: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    score: Mapped[float | None]
    submitted_at: Mapped[datetime | None]
    error: Mapped[str | None]

    questions: Mapped[list["Question"]] = relationship(
        order_by="Question.position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        _one_of("difficulty", Difficulty),
        # Also the index for finding a session's questions.
        UniqueConstraint("session_id", "position"),
    )

    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE")
    )
    position: Mapped[int]
    topic: Mapped[str]
    difficulty: Mapped[str]
    text: Mapped[str]
    expected_points: Mapped[list[str]] = mapped_column(JSONB)
    sample_answer: Mapped[str]
    source: Mapped[dict[str, Any]] = mapped_column(JSONB)
    asked_at: Mapped[datetime | None]
    # Empty for now. It is for follow-up questions.
    parent_question_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), index=True
    )

    answer: Mapped["Answer | None"] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (_one_of("input_mode", InputMode),)

    question_id: Mapped[UUID] = mapped_column(
        ForeignKey("questions.id", ondelete="CASCADE"), unique=True
    )
    text: Mapped[str]
    input_mode: Mapped[str] = mapped_column(default=InputMode.TYPED)
    # Empty until the answer is graded.
    point_results: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    score: Mapped[float | None]
    feedback: Mapped[str | None]
    disputed: Mapped[bool] = mapped_column(default=False, server_default=false())


class LLMUsage(Base):
    __tablename__ = "llm_usage"
    # For counting the calls of one user, and of everyone, today.
    __table_args__ = (Index(None, "user_id", "created_at"), Index(None, "created_at"))

    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # Not foreign keys: they stay after the interview or repo is deleted, so
    # deleting does not reset the daily limit.
    interview_id: Mapped[UUID | None]
    repo_id: Mapped[UUID | None]
    purpose: Mapped[str]
    model: Mapped[str]
    # What the provider counts: one for each text in a batch of embeddings.
    requests: Mapped[int] = mapped_column(default=1, server_default=text("1"))
    tokens: Mapped[int | None]
    status: Mapped[str]
