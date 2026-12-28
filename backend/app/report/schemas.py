from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.interview.grading import InterviewScore, PointResult
from app.models import Difficulty, InputMode, SessionType


class QuestionReport(BaseModel):
    position: int
    topic: str
    difficulty: Difficulty
    text: str
    source: dict[str, Any]
    answer_id: UUID
    answer: str
    input_mode: InputMode
    score: float
    points: list[PointResult]
    feedback: str
    sample_answer: str
    disputed: bool


class Report(InterviewScore):
    """The overall score, topic scores and weak topics come from InterviewScore."""

    id: UUID
    type: SessionType
    created_at: datetime
    submitted_at: datetime
    questions: list[QuestionReport]


class TopicStats(BaseModel):
    topic: str
    score: float
    question_count: int
    weak: bool
