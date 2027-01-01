"""The backend for the Playwright tests: a new database and nothing from outside.

The LLM, the embedding model, GitHub and the emails are fakes.

Playwright starts it by itself, see frontend/playwright.config.ts.
"""

import json
import os
import time

import uvicorn
from pydantic import BaseModel

# Also sets a fixed secret and removes the Gemini key.
from tests.conftest import app, interview_tasks, migrate, resume_tasks, temporary_database

from app.auth import password_reset, routes as auth_routes
from app.core.config import get_settings
from app.core.database import get_engine
from app.ingest import repo_routes, repo_tasks
from app.ingest.repo_tasks import RepoDescription
from app.interview.grading import AnswerMarks, GradingReply, PointMark
from app.interview.project_questions import (
    CodeSource,
    ProjectQuestionDraft,
    ProjectQuestionDrafts,
)
from app.interview.questions import ResumeQuestionDraft, ResumeQuestionDrafts
from app.llm.schemas import ParsedResume, Project
from tests.test_repo_api import FakeGitHub
from tests.test_retrieval import FakeEmbedder

PORT = 8010

# Every source is a line of frontend/e2e/resume.pdf.
QUESTIONS = [
    ("projects", "How did you design the tables of Library App?", "Library App"),
    ("projects", "What made the book search fast?", "Made book search faster with an index"),
    ("skills", "When do you prefer a list over a dictionary in Python?", "Python, SQL"),
    ("skills", "Explain an outer join.", "Python, SQL"),
    # Only the practice interview gets this far in the list.
    ("skills", "How would you test a Python function that reads a file?", "Python, SQL"),
    ("skills", "Why can a SQL query with a subquery be slow?", "Python, SQL"),
    ("skills", "What does a Python generator save?", "Python, SQL"),
    ("skills", "When would you add a second index to a table?", "Python, SQL"),
    ("cs_fundamentals", "What happens during a context switch?", "Python, SQL"),
    ("cs_fundamentals", "Why does binary search need sorted data?", "Python, SQL"),
    ("behavioral", "Tell me about a deadline you missed.", "Library App"),
    ("behavioral", "How do you handle feedback from a teammate?", "Library App"),
]


# The repo behind tests.test_repo_api.LINK. The frontend test looks for the
# comment in search.ts: as HTML, it would run and set window.hacked.
REPO_FILES = {
    "README.md": "# Library\nIt lends books.",
    "requirements.txt": "fastapi\nsqlalchemy\n",
    "app/books.py": """import sqlite3


def find_books(db, title):
    try:
        return db.execute("SELECT * FROM books WHERE title = ?", (title,)).fetchall()
    except sqlite3.Error:
        return []
""",
    "app/login.py": """def check_password(user, password):
    if not user:
        raise ValueError("Wrong login")
    return user.password_hash == make_hash(password)
""",
    "web/search.ts": """export async function searchBooks(title: string) {
  // <img src="x" onerror="window.hacked = true">
  const response = await fetch(`/books?title=${title}`)
  return response.json()
}
""",
}
PROJECT_QUESTIONS = [
    ("web/search.ts", "architecture", "Why is searchBooks() in its own file?"),
    ("web/search.ts", "api_backend", "What does searchBooks() do if the title has a & in it?"),
    ("app/login.py", "auth_security", "Why does check_password() compare hashes?"),
    ("app/login.py", "testing", "Which cases would you test for check_password()?"),
    ("app/books.py", "database", "How does find_books() stop SQL injection?"),
    ("app/books.py", "error_handling", "What is lost when find_books() returns an empty list?"),
]

PARSED = ParsedResume(
    skills=["Python", "SQL"],
    projects=[Project(name="Library App", description="Lends books.", tech_stack=["SQL"])],
    experience=[],
    education=[],
)
ANSWER_KEY = {
    "difficulty": "easy",
    "expected_points": ["Names the idea", "Gives a reason", "Names a limit"],
    "sample_answer": "A made-up sample answer.",
}


class FakeLLM:
    """Answers by the kind of call, so the tests can run in any order."""

    def generate_json(self, prompt: str, schema: type[BaseModel], purpose: str) -> BaseModel:
        if schema is ParsedResume:
            return PARSED
        if schema is ResumeQuestionDrafts:
            return ResumeQuestionDrafts(
                questions=[
                    ResumeQuestionDraft(
                        topic=topic, question=question, source=source, **ANSWER_KEY
                    )
                    for topic, question, source in QUESTIONS
                ]
            )
        if schema is RepoDescription:
            return RepoDescription(description="Lends books.")
        if schema is ProjectQuestionDrafts:
            return _project_questions(_block(prompt, "code_parts"))
        assert schema is GradingReply, purpose
        return _marks(len(_block(prompt, "answers")))


def _block(prompt: str, tag: str) -> list[dict]:
    """The JSON the prompt has between two tags."""
    return json.loads(prompt.rpartition(f"<{tag}>")[2].partition(f"</{tag}>")[0])


def _project_questions(parts: list[dict]) -> ProjectQuestionDrafts:
    by_file = {
        part["file"]: CodeSource(**{key: part[key] for key in CodeSource.model_fields})
        for part in parts
        if part["name"] != "(code outside functions)"
    }
    return ProjectQuestionDrafts(
        questions=[
            ProjectQuestionDraft(
                topic=topic, question=question, source=by_file[file], **ANSWER_KEY
            )
            for file, topic, question in PROJECT_QUESTIONS
        ]
    )


class SlowEmbedder(FakeEmbedder):
    """Slow enough to see the progress in the browser."""

    def embed_documents(self, texts):
        time.sleep(1.5)
        return super().embed_documents(texts)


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


def fake_emails() -> None:
    """Keep the emails in memory, where the browser test can read them."""
    emails: list[dict[str, str]] = []
    auth_routes.is_email_set_up = lambda: True
    password_reset.send_email = lambda to, subject, text: emails.append(
        {"to": to, "text": text}
    )
    app.add_api_route("/api/test/emails", lambda: emails)


def main() -> None:
    fake_emails()
    github, embedder = FakeGitHub(), SlowEmbedder()
    github.files = REPO_FILES
    for module in (resume_tasks, interview_tasks, repo_tasks):
        module.llm_for_user = lambda *ids, **more: FakeLLM()
    for module in (interview_tasks, repo_tasks):
        module.get_embedder = lambda *args, **more: embedder
    for module in (repo_routes, repo_tasks):
        module.get_github = lambda: github

    with temporary_database("_e2e") as url:
        os.environ["APP_URL"] = os.environ["ALLOWED_ORIGINS"]
        os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)
        get_settings.cache_clear()
        migrate(get_engine(), "head")
        uvicorn.run(app, port=PORT, log_level="warning")
        get_engine().dispose()


if __name__ == "__main__":
    main()
