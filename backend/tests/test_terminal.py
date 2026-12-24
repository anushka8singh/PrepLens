import pymupdf
import pytest

from app.interview.grading import AnswerMarks, GradingReply, PointMark
from app.interview.questions import ResumeQuestionDraft, ResumeQuestionDrafts
from app.interview.terminal import run_interview
from app.llm.errors import LLMLimitError
from app.llm.fake import FakeLLMClient
from app.llm.schemas import ParsedResume

LINE = "Backend Intern at Acme Labs, added Redis caching to the orders API"
TOPICS = ["projects", "projects", "experience", "experience", "skills", "behavioral"]


def resume_pdf() -> bytes:
    lines = ["Skills", "Python, Redis", "Experience", *[LINE] * 4]
    with pymupdf.open() as document:
        document.new_page().insert_text((40, 50), lines, fontsize=9)
        return document.tobytes()


def questions() -> ResumeQuestionDrafts:
    return ResumeQuestionDrafts(
        questions=[
            ResumeQuestionDraft(
                topic=topic,
                difficulty="easy",
                question=f"Why word{n}?",
                expected_points=[f"secret point {n}{letter}" for letter in "abc"],
                sample_answer=f"Sample {n}.",
                source=LINE,
            )
            for n, topic in enumerate(TOPICS)
        ]
    )


def marks(number: int, *statuses: str) -> AnswerMarks:
    return AnswerMarks(
        answer_number=number,
        points=[
            PointMark(point_number=n, status=s, quote="" if s == "missing" else "fast")
            for n, s in enumerate(statuses, start=1)
        ],
        feedback=f"Feedback {number}.",
    )


# Two real answers (the first has two lines) and four skipped questions.
TYPED = ["It is fast", "and simple", "", "Very fast", "", "", "", "", ""]
GRADES = GradingReply(
    answers=[
        marks(1, "covered", "covered", "covered"),
        marks(2, "covered", "partial", "missing"),
    ]
)


@pytest.fixture
def typing(monkeypatch: pytest.MonkeyPatch):
    """Replace the keyboard with a list of lines. Returns what is not typed yet."""

    def start(lines: list[str]) -> list[str]:
        waiting = list(lines)

        def fake_input(prompt: str = "") -> str:
            print(prompt)
            if not waiting:
                raise EOFError
            return waiting.pop(0)

        monkeypatch.setattr("builtins.input", fake_input)
        return waiting

    return start


def new_llm(*grading: GradingReply | Exception) -> FakeLLMClient:
    parsed = ParsedResume(skills=[], projects=[], experience=[], education=[])
    return FakeLLMClient(parsed, questions(), *grading)


def test_full_interview(typing, capsys: pytest.CaptureFixture[str]) -> None:
    waiting = typing(TYPED)
    llm = new_llm(GRADES)

    run_interview(resume_pdf(), 6, llm)

    interview, report = capsys.readouterr().out.split("REPORT")
    assert waiting == []
    assert "Question 6 / 6" in interview
    assert "secret point" not in interview and "Sample" not in interview
    assert '"answer": "It is fast and simple"' in llm.calls[2].prompt

    assert "Overall score: 25%" in report  # (100 + 50 + 0 x 4) / 6
    assert "Weak topics: " in report
    assert "[partial] secret point" in report
    assert "Feedback 1." in report
    assert report.count("(skipped)") == 4
    assert all(f"Sample {n}." in report for n in range(6))


def test_answers_survive_a_grading_failure(typing, capsys) -> None:
    typing([*TYPED, ""])
    run_interview(resume_pdf(), 6, new_llm(LLMLimitError("Limit reached."), GRADES))

    output = capsys.readouterr().out
    assert "Grading failed. Limit reached." in output
    assert "Overall score: 25%" in output


@pytest.mark.parametrize("after_failure", [["q"], []])
def test_can_quit_after_a_grading_failure(typing, capsys, after_failure) -> None:
    typing([*TYPED, *after_failure])
    run_interview(resume_pdf(), 6, new_llm(LLMLimitError("Limit reached.")))
    assert "REPORT" not in capsys.readouterr().out
