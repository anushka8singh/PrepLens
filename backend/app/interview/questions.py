"""Make interview questions. Resume and project interviews share this code.

`make_questions` does the common work: ask the LLM, drop bad questions, pick.
A `QuestionMaterial` knows one kind of input: its topics, prompt and sources.
"""

from collections import Counter
from collections.abc import Sequence
from typing import Any, Literal, Protocol, get_args

from pydantic import BaseModel, Field

from app.ingest.personal_details import remove_contact_details
from app.interview.text_match import contains_words, words
from app.llm.client import LLMClient
from app.llm.prompts import render_prompt
from app.llm.schemas import ParsedResume

EXTRA_QUESTIONS = 3
MAX_PER_TOPIC = 2
MIN_POINTS = 3
MAX_POINTS = 5
MAX_LLM_CALLS = 2
# Share of important words two questions may have in common.
DUPLICATE_SIMILARITY = 0.6

Difficulty = Literal["easy", "medium", "hard"]
_DIFFICULTY_ORDER = get_args(Difficulty)


class NotEnoughQuestionsError(Exception):
    """Too few usable questions, even after a second LLM call."""


class QuestionDraft(BaseModel):
    """What the LLM returns for one question, before our checks."""

    topic: str
    difficulty: Difficulty
    question: str
    expected_points: list[str] = Field(
        description="3 to 5 short points, each a separate idea a good answer covers."
    )
    sample_answer: str


class Question(BaseModel):
    """A checked question. `source` has a different shape for each material."""

    topic: str
    difficulty: Difficulty
    text: str
    expected_points: list[str]
    sample_answer: str
    source: dict[str, Any]


class QuestionMaterial(Protocol):
    # Most important first: extra places go to the earlier topics.
    topics: Sequence[str]

    def ask(
        self, llm: LLMClient, count: int, topics: Sequence[str], avoid: Sequence[str]
    ) -> Sequence[QuestionDraft]:
        """Make one LLM call for `count` questions on `topics`, unlike `avoid`."""
        ...

    def find_source(self, draft: QuestionDraft) -> dict[str, Any] | None:
        """Return the source to store, or None if it does not really exist."""
        ...


def make_questions(
    material: QuestionMaterial, question_count: int, llm: LLMClient
) -> list[Question]:
    if len(material.topics) * MAX_PER_TOPIC < question_count:
        raise NotEnoughQuestionsError("Too few topics for this many questions.")
    kept: list[Question] = []
    for _ in range(MAX_LLM_CALLS):
        per_topic = Counter(question.topic for question in kept)
        drafts = material.ask(
            llm,
            count=question_count - len(_pick(kept, material.topics, question_count))
            + EXTRA_QUESTIONS,
            topics=[t for t in material.topics if per_topic[t] < MAX_PER_TOPIC],
            avoid=[question.text for question in kept],
        )
        for draft in drafts:
            question = _check(draft, material)
            if question and not any(_is_duplicate(question, other) for other in kept):
                kept.append(question)

        picked = _pick(kept, material.topics, question_count)
        if len(picked) == question_count:
            return sorted(picked, key=lambda q: _DIFFICULTY_ORDER.index(q.difficulty))

    raise NotEnoughQuestionsError(
        f"Only {len(picked)} of {question_count} questions were usable."
    )


def _check(draft: QuestionDraft, material: QuestionMaterial) -> Question | None:
    text = draft.question.strip()
    answer = draft.sample_answer.strip()
    # dict.fromkeys removes repeated points and keeps the order.
    points = list(dict.fromkeys(p.strip() for p in draft.expected_points if p.strip()))
    if (
        not text
        or not answer
        or draft.topic not in material.topics
        or not MIN_POINTS <= len(points) <= MAX_POINTS
    ):
        return None
    source = material.find_source(draft)
    if source is None:
        return None
    return Question(
        topic=draft.topic,
        difficulty=draft.difficulty,
        text=text,
        expected_points=points,
        sample_answer=answer,
        source=source,
    )


def _pick(
    questions: Sequence[Question], topics: Sequence[str], count: int
) -> list[Question]:
    """Take one question from each topic, then a second one, up to `count`."""
    rounds: list[list[Question]] = [[] for _ in range(MAX_PER_TOPIC)]
    for topic in topics:
        waiting = [question for question in questions if question.topic == topic]
        used: set[str] = set()
        for one_round in rounds:
            if not waiting:
                break
            # Prefer a difficulty this topic does not have yet.
            best = next((q for q in waiting if q.difficulty not in used), waiting[0])
            waiting.remove(best)
            used.add(best.difficulty)
            one_round.append(best)
    return [question for one_round in rounds for question in one_round][:count]


# Words that say how something is asked, not what it is about.
_COMMON_WORDS = frozenset(
    """a an and are as at be by can could describe did do does explain for from had
    handle handled has have how implement implemented in into is it its made make
    of on or project tell that the their this to us use used using was we were what
    when where which while why will with would you your built build choose chose""".split()
)


def _is_duplicate(first: Question, second: Question) -> bool:
    a, b = _important_words(first.text), _important_words(second.text)
    if not a or not b:
        return a == b
    return len(a & b) / len(a | b) >= DUPLICATE_SIMILARITY


def _important_words(text: str) -> set[str]:
    return set(words(text)) - _COMMON_WORDS


# --- Resume interviews ---

ResumeTopic = Literal[
    "projects", "experience", "skills", "cs_fundamentals", "behavioral"
]


class ResumeQuestionDraft(QuestionDraft):
    topic: ResumeTopic
    source: str = Field(
        description="The resume line the question is about, copied exactly."
    )


class ResumeQuestionDrafts(BaseModel):
    questions: list[ResumeQuestionDraft]


class ResumeMaterial:
    topics: Sequence[str] = get_args(ResumeTopic)

    def __init__(self, text: str, parsed: ParsedResume) -> None:
        """`text` comes from extract_text; `parsed` may hold the user's corrections."""
        self._text = remove_contact_details(text)
        self._parsed = parsed

    def ask(
        self, llm: LLMClient, count: int, topics: Sequence[str], avoid: Sequence[str]
    ) -> Sequence[QuestionDraft]:
        prompt = render_prompt(
            "resume_questions_v1",
            count=str(count),
            topics=", ".join(topics),
            already_asked="\n".join(avoid) or "(none)",
            resume_facts=self._parsed.model_dump_json(indent=2),
            resume_text=self._text,
        )
        return llm.generate_json(
            prompt, ResumeQuestionDrafts, purpose="make_questions"
        ).questions

    def find_source(self, draft: QuestionDraft) -> dict[str, Any] | None:
        assert isinstance(draft, ResumeQuestionDraft)
        line = " ".join(draft.source.split())
        if not contains_words(self._text, line):
            return None
        return {"line": line}
