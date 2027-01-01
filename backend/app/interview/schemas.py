"""What the API sends and accepts. The report has its own schemas.

No schema here has expected points or sample answers, so FastAPI removes them
even if an endpoint returns a whole database row by mistake.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.models import InputMode, SessionStatus, SessionType


class SessionCreate(BaseModel):
    type: SessionType
    source_id: UUID = Field(description="The id of the resume or repo.")
    question_count: int = Field(ge=6, le=8)


class SessionStarted(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: SessionStatus


class SessionResponse(SessionStarted):
    type: SessionType
    # The file name of the resume or owner/name of the repo. Empty when it was deleted.
    source_name: str | None
    # A short interview on the weak topics of an earlier one.
    practice: bool
    question_count: int
    answered: int
    score: float | None
    created_at: datetime
    error: str | None


class QuestionResponse(BaseModel):
    id: UUID
    topic: str
    text: str
    # Only for project questions: the code and where it is in the repo.
    code: str | None
    file: str | None
    start_line: int | None
    end_line: int | None


class AnswerInput(BaseModel):
    # Postgres cannot store the zero character.
    text: Annotated[str, AfterValidator(lambda text: text.replace("\x00", ""))]
    input_mode: InputMode = InputMode.TYPED


class AnswerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    text: str
    input_mode: InputMode


class NextQuestion(BaseModel):
    done: bool
    total: int
    position: int | None = None
    question: QuestionResponse | None = None


class SeenQuestion(BaseModel):
    position: int
    total: int
    question: QuestionResponse
    answer: AnswerResponse | None
