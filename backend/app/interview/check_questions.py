"""Try it by hand: python -m app.interview.check_questions resume.pdf [--count 7]

Uses at least 2 real LLM calls: one reads the resume, one or two make questions.
"""

import argparse
import sys
from pathlib import Path

from app.ingest.resume import ResumeError, extract_text, parse_resume
from app.interview.questions import (
    NotEnoughQuestionsError,
    ResumeMaterial,
    make_questions,
)
from app.llm.client import get_llm_client
from app.llm.errors import LLMError


def main() -> int:
    parser = argparse.ArgumentParser(description="Make questions from a resume PDF.")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--count", type=int, choices=(6, 7, 8), default=7)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    try:
        llm = get_llm_client()
        text = extract_text(args.pdf.read_bytes())
        material = ResumeMaterial(text, parse_resume(text, llm))
        questions = make_questions(material, args.count, llm)
    except (OSError, ResumeError, LLMError, NotEnoughQuestionsError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1

    for number, question in enumerate(questions, start=1):
        print(f"\n{number}. [{question.topic}, {question.difficulty}] {question.text}")
        print(f"   Source: {question.source['line']}")
        for point in question.expected_points:
            print(f"   - {point}")
        print(f"   Sample: {question.sample_answer}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
