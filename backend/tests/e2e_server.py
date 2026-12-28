"""The backend for the Playwright test: a new database and the fake LLM client.

Playwright starts it by itself, see frontend/playwright.config.ts.
"""

import os

import uvicorn

# Also sets a fixed secret and removes the Gemini key.
from tests.conftest import app, interview_tasks, migrate, resume_tasks, temporary_database

from app.core.config import get_settings
from app.core.database import get_engine
from app.interview.grading import AnswerMarks, GradingReply, PointMark
from app.interview.questions import ResumeQuestionDraft, ResumeQuestionDrafts
from app.llm.fake import FakeLLMClient
from app.llm.schemas import ParsedResume, Project

PORT = 8010

# Every source is a line of frontend/e2e/resume.pdf.
QUESTIONS = [
    ("projects", "How did you design the tables of Library App?", "Library App"),
    ("projects", "What made the book search fast?", "Made book search faster with an index"),
    ("skills", "When do you prefer a list over a dictionary in Python?", "Python, SQL"),
    ("skills", "Explain an outer join.", "Python, SQL"),
    ("cs_fundamentals", "What happens during a context switch?", "Python, SQL"),
    ("cs_fundamentals", "Why does binary search need sorted data?", "Python, SQL"),
    ("behavioral", "Tell me about a deadline you missed.", "Library App"),
    ("behavioral", "How do you handle feedback from a teammate?", "Library App"),
]


def replies() -> list:
    """What the LLM says, in the order of the calls."""
    return [
        ParsedResume(
            skills=["Python", "SQL"],
            projects=[
                Project(name="Library App", description="Lends books.", tech_stack=["SQL"])
            ],
            experience=[],
            education=[],
        ),
        ResumeQuestionDrafts(
            questions=[
                ResumeQuestionDraft(
                    topic=topic,
                    difficulty="easy",
                    question=question,
                    expected_points=["Names the idea", "Gives a reason", "Names a limit"],
                    sample_answer="A made-up sample answer.",
                    source=source,
                )
                for topic, question, source in QUESTIONS
            ]
        ),
        # The test answers five questions, and one call grades up to four.
        _marks(4),
        _marks(1),
    ]


def _marks(count: int) -> GradingReply:
    points = [
        PointMark(point_number=1, quote="used an index", status="covered"),
        PointMark(point_number=2, quote="search was faster", status="partial"),
        PointMark(point_number=3, quote="", status="missing"),
    ]
    return GradingReply(
        answers=[
            AnswerMarks(answer_number=n, points=points, feedback="Name a limit too.")
            for n in range(1, count + 1)
        ]
    )


def main() -> None:
    llm = FakeLLMClient(*replies())
    for module in (resume_tasks, interview_tasks):
        module.llm_for_user = lambda *ids: llm

    with temporary_database("_e2e") as url:
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        get_settings.cache_clear()
        migrate(get_engine(), "head")
        uvicorn.run(app, port=PORT, log_level="warning")
        get_engine().dispose()


if __name__ == "__main__":
    main()
