"""A full resume interview in the terminal.

python -m app.interview.terminal resume.pdf [--count 7] [--gemini-limit]

--gemini-limit acts as if the limit of Gemini is reached, so Groq does everything.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from app.ingest.resume import ResumeError, extract_text, parse_resume
from app.interview.grading import (
    AnswerToGrade,
    GradedAnswer,
    grade_answers,
    score_interview,
)
from app.interview.questions import (
    NotEnoughQuestionsError,
    Question,
    ResumeMaterial,
    make_questions,
)
from app.llm.client import ClientWithBackup, LLMClient, get_groq_client, get_llm_client
from app.llm.errors import LLMError, LLMLimitError


def run_interview(pdf: bytes, question_count: int, llm: LLMClient) -> None:
    print("Reading your resume...", flush=True)
    text = extract_text(pdf)
    parsed = parse_resume(text, llm)
    print("Making questions. This can take a few minutes...", flush=True)
    questions = make_questions(ResumeMaterial(text, parsed), question_count, llm)

    print("\nType your answer. Press Enter on an empty line to finish it.")
    print("To skip a question, press Enter without typing anything.")
    answers = []
    for number, question in enumerate(questions, start=1):
        print(f"\nQuestion {number} / {len(questions)}\n{question.text}")
        answers.append(read_answer())

    results = grade_with_retry(questions, answers, llm)
    if results is not None:
        print_report(questions, answers, results)


def read_answer() -> str:
    lines = []
    try:
        while line := input("> ").strip():
            lines.append(line)
    except EOFError:
        pass
    return "\n".join(lines)


def grade_with_retry(
    questions: Sequence[Question], answers: Sequence[str], llm: LLMClient
) -> list[GradedAnswer] | None:
    """Keep the typed answers when grading fails, so the user can try again."""
    items = [
        AnswerToGrade(question=q.text, expected_points=q.expected_points, answer=a)
        for q, a in zip(questions, answers, strict=True)
    ]
    while True:
        print("\nGrading your answers...", flush=True)
        try:
            return grade_answers(items, llm)
        except LLMError as error:
            print(f"Grading failed. {error}")
            try:
                choice = input("Press Enter to try again, or type q to quit: ")
            except EOFError:
                return None
            if choice.strip().lower() == "q":
                return None


def print_report(
    questions: Sequence[Question],
    answers: Sequence[str],
    results: Sequence[GradedAnswer],
) -> None:
    total = score_interview(
        (q.topic, r.score) for q, r in zip(questions, results, strict=True)
    )
    print(f"\n{'=' * 60}\nREPORT\n{'=' * 60}")
    print(f"Overall score: {total.score:.0f}%\n\nTopics:")
    for topic, score in total.topic_scores.items():
        print(f"  {topic}: {score:.0f}%")
    print(f"Weak topics: {', '.join(total.weak_topics) or 'none'}")

    for number, (question, answer, result) in enumerate(
        zip(questions, answers, results, strict=True), start=1
    ):
        print(f"\n{'-' * 60}\n{number}. {question.text}")
        print(f"[{question.topic}, {question.difficulty}] Score: {result.score:.0f}%")
        print(f"\nYour answer: {answer or '(skipped)'}\n")
        for point in result.points:
            print(f"  [{point.status}] {point.point}")
        print(f"\nFeedback: {result.feedback}")
        print(f"\nSample answer: {question.sample_answer}")


class _OverLimit:
    """Gemini on a day when its limit is reached."""

    def generate_json(self, prompt: str, schema: type, purpose: str) -> None:
        raise LLMLimitError("Gemini usage limit reached (simulated).")


def main() -> int:
    parser = argparse.ArgumentParser(description="Take a mock interview on a resume.")
    parser.add_argument("pdf", type=Path, help="path to the resume PDF")
    parser.add_argument("--count", type=int, choices=(6, 7, 8), default=7)
    parser.add_argument("--gemini-limit", action="store_true", help="let Groq do it")
    args = parser.parse_args()
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")

    try:
        if args.gemini_limit:
            llm = ClientWithBackup(_OverLimit(), get_groq_client())
        else:
            llm = get_llm_client()
        run_interview(args.pdf.read_bytes(), args.count, llm)
    except (OSError, ResumeError, LLMError, NotEnoughQuestionsError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterview stopped.")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
