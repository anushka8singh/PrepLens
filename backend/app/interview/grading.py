"""Grade answers. The LLM judges each expected point; code does all the scoring."""

import json
import logging
from collections import defaultdict
from collections.abc import Iterable, Sequence
from itertools import batched
from statistics import fmean
from typing import Literal

from pydantic import BaseModel, Field

from app.interview.text_match import contains_words, words
from app.llm.client import LLMClient
from app.llm.errors import LLMInvalidOutputError
from app.llm.prompts import render_prompt

logger = logging.getLogger(__name__)

MAX_ANSWERS_PER_CALL = 4
MAX_CODE_CHARS = 8_000
WEAK_TOPIC_BELOW = 50.0

PointStatus = Literal["covered", "partial", "missing"]
POINT_VALUES: dict[PointStatus, float] = {"covered": 1.0, "partial": 0.5, "missing": 0.0}


# --- What the LLM returns ---


class PointMark(BaseModel):
    point_number: int
    # The quote comes before the status, so the model looks for evidence first.
    quote: str = Field(
        description="Words copied exactly from the answer. Empty if the point is missing."
    )
    status: PointStatus


class AnswerMarks(BaseModel):
    answer_number: int
    points: list[PointMark]
    feedback: str


class GradingReply(BaseModel):
    answers: list[AnswerMarks]


# --- What the app uses ---


class AnswerToGrade(BaseModel):
    question: str
    expected_points: list[str] = Field(min_length=1)
    answer: str
    # For project questions: the code the question is about.
    code: str | None = None


class PointResult(BaseModel):
    point: str
    status: PointStatus
    quote: str


class GradedAnswer(BaseModel):
    points: list[PointResult]
    score: float
    feedback: str


class InterviewScore(BaseModel):
    score: float
    topic_scores: dict[str, float]
    weak_topics: list[str]


def grade_answers(items: Sequence[AnswerToGrade], llm: LLMClient) -> list[GradedAnswer]:
    """Grade every item and return the results in the same order."""
    results: dict[int, GradedAnswer] = {}
    to_grade: list[int] = []
    for index, item in enumerate(items):
        if words(item.answer):
            to_grade.append(index)
        else:
            results[index] = _no_answer(item)

    for batch in batched(to_grade, MAX_ANSWERS_PER_CALL):
        graded = _grade_batch([items[index] for index in batch], llm)
        results.update(zip(batch, graded, strict=True))
    return [results[index] for index in range(len(items))]


def closeness(statuses: Sequence[PointStatus]) -> float:
    """(covered + 0.5 x partial) / total points x 100"""
    return fmean(POINT_VALUES[status] for status in statuses) * 100


def score_interview(answers: Iterable[tuple[str, float]]) -> InterviewScore:
    """Turn the (topic, score) of every question into the scores of the report."""
    by_topic: dict[str, list[float]] = defaultdict(list)
    for topic, score in answers:
        by_topic[topic].append(score)

    topic_scores = {topic: fmean(scores) for topic, scores in by_topic.items()}
    return InterviewScore(
        score=fmean(score for scores in by_topic.values() for score in scores),
        topic_scores=topic_scores,
        weak_topics=[t for t, score in topic_scores.items() if score < WEAK_TOPIC_BELOW],
    )


def _no_answer(item: AnswerToGrade) -> GradedAnswer:
    points = [PointResult(point=p, status="missing", quote="") for p in item.expected_points]
    return GradedAnswer(points=points, score=0.0, feedback="No answer was given.")


def _grade_batch(items: list[AnswerToGrade], llm: LLMClient) -> list[GradedAnswer]:
    first = _ask(items, llm)
    again = [i for i, item in enumerate(items) if not _is_sound(item, first.get(i))]
    second: dict[int, AnswerMarks] = {}
    if again:
        logger.warning("Regrading %d of %d answers", len(again), len(items))
        reply = _ask([items[i] for i in again], llm)
        second = {i: reply[n] for n, i in enumerate(again) if n in reply}

    # Newest marks first: the regrade wins over the first attempt.
    return [
        _build_result(item, [m for m in (second.get(i), first.get(i)) if m])
        for i, item in enumerate(items)
    ]


def _ask(items: list[AnswerToGrade], llm: LLMClient) -> dict[int, AnswerMarks]:
    """Make one LLM call. Leaves out answers whose points do not line up."""
    # JSON keeps each answer inside its own string, so an answer cannot pretend
    # to be another item or a new expected point.
    data = [
        {
            "answer_number": number,
            "question": item.question,
            "expected_points": [
                {"point_number": n, "point": point}
                for n, point in enumerate(item.expected_points, start=1)
            ],
            **({"code": item.code[:MAX_CODE_CHARS]} if item.code else {}),
            "answer": " ".join(item.answer.split()),
        }
        for number, item in enumerate(items, start=1)
    ]
    prompt = render_prompt(
        "grade_v2", answers=json.dumps(data, ensure_ascii=False, indent=2)
    )
    reply = llm.generate_json(prompt, GradingReply, purpose="grade_answers")

    marks: dict[int, AnswerMarks] = {}
    for answer in reply.answers:
        index = answer.answer_number - 1
        if not 0 <= index < len(items) or index in marks:
            continue
        numbers = sorted(point.point_number for point in answer.points)
        if numbers == list(range(1, len(items[index].expected_points) + 1)):
            marks[index] = answer
    return marks


def _is_sound(item: AnswerToGrade, marks: AnswerMarks | None) -> bool:
    return marks is not None and all(_has_proof(item, mark) for mark in marks.points)


def _has_proof(item: AnswerToGrade, mark: PointMark) -> bool:
    return mark.status == "missing" or contains_words(item.answer, mark.quote)


def _build_result(item: AnswerToGrade, attempts: list[AnswerMarks]) -> GradedAnswer:
    if not attempts:
        raise LLMInvalidOutputError("The model did not grade every expected point.")

    points = []
    for number, point in enumerate(item.expected_points, start=1):
        marks = [m for a in attempts for m in a.points if m.point_number == number]
        # A mark without a real quote gets no credit, even after the regrade.
        mark = next((m for m in marks if _has_proof(item, m)), None)
        if mark is None or mark.status == "missing":
            points.append(PointResult(point=point, status="missing", quote=""))
        else:
            points.append(PointResult(point=point, status=mark.status, quote=mark.quote.strip()))
    return GradedAnswer(
        points=points,
        score=closeness([point.status for point in points]),
        feedback=attempts[0].feedback.strip(),
    )
