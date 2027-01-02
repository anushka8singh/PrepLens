"""What the question maker needs to know about a project.

For each topic, a search picks a few parts of the code. The LLM sees only those,
and every question it writes must point back to one of them.
"""

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Literal, get_args
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ingest.personal_details import clean_details
from app.ingest.repo_schemas import RepoSummary
from app.interview.questions import QuestionDraft
from app.llm.client import LLMClient
from app.llm.prompts import render_prompt
from app.retrieval.embeddings import Embedder
from app.retrieval.search import TOP_CHUNKS, search

ProjectTopic = Literal[
    "architecture", "database", "api_backend", "auth_security",
    "error_handling", "testing", "frontend",
]  # fmt: skip

_SEARCHES: dict[ProjectTopic, str] = {
    "architecture": "application entry point that connects the main modules and services",
    "database": "database models, queries and transactions",
    "api_backend": "API endpoint that handles a request and checks the input",
    "auth_security": "login, password check, tokens and user permissions",
    "error_handling": "catch errors, retry and show a message when something fails",
    "testing": "business rules, calculations and parsing with many edge cases",
    "frontend": "user interface component with state, events and data loading",
}

# A search always finds something, and its similarity does not tell if that is
# any good: in tests, "database" got 0.64 in a repo without one, and 0.61 for real
# queries in another. So the code (or its path) must also show a sign of the
# topic. Every project has an architecture and something to test.
_SIGNS: dict[ProjectTopic, re.Pattern[str]] = {
    topic: re.compile(pattern, re.IGNORECASE)
    for topic, pattern in {
        "database": (
            r"\bselect\s[\w\s*,.()]{1,200}\sfrom\b|\b(?:delete\s+from|insert\s+into)\b"
            r"|sqlalchemy|sqlite|\bdb\.(?!json)\w|database|\bcursor(?:\(|\.execute)|\.objects\.|models\.Model|prisma|mongoose|mongodb"
            r"|supabase|firestore|knex|sequelize|typeorm|drizzle|redis|indexeddb"
        ),
        "api_backend": (
            r"\broute[rs]?\b|\b(?:app|api|router|bp|blueprint|server)\.(?:get|post|put|patch|delete"
            r"|route|use)\b|\brequests?\b|\breq\b|endpoint|APIView|\bfetch\(|axios|httpx"
        ),
        "auth_security": (
            r"log_?(?:in|out)\b|sign_?(?:in|up|er|ature)|passwo?rd|token|jwt|oauth|\bauth(?!or(?!i))"
            r"|permission|credential|secret|encrypt|csrf|\bhash(?:ed|er|ing)?\b"
        ),
        "error_handling": (
            r"\bexcept\b|\bcatch\b|\braise\b|\bthrow\b|\bretry|\bfinally\b|error_?handler|onerror"
        ),
        "frontend": (
            r"\.(?:jsx|tsx)\b|\buse(?:State|Effect|Query|Ref|Reducer|Context)\b|document\."
            r"|addEventListener|className=|createElement|render_template|innerHTML"
        ),
    }.items()
}
# Shorter parts, such as one import, give no material for a question.
MIN_LINES = 3


@dataclass
class CodePart:
    chunk_id: UUID
    file: str
    start_line: int
    end_line: int
    symbol: str | None
    code: str
    topics: list[str] = field(default_factory=list)


class CodeSource(BaseModel):
    chunk_id: str
    file: str
    start_line: int
    end_line: int


class ProjectQuestionDraft(QuestionDraft):
    topic: ProjectTopic
    # First, so the model decides on the code before it writes the question.
    source: CodeSource


class ProjectQuestionDrafts(BaseModel):
    questions: list[ProjectQuestionDraft]


def find_code(db: Session, repo_id: UUID, embedder: Embedder) -> list[CodePart]:
    """Search once for each topic. A topic without a good match gets no part.

    The caller must have checked that the repo belongs to the user.
    """
    parts: dict[UUID, CodePart] = {}
    for topic, query in _SEARCHES.items():
        results = search(db, repo_id, query, embedder, limit=3 * TOP_CHUNKS)
        good = [
            result.chunk
            for result in results
            if result.chunk.end_line - result.chunk.start_line + 1 >= MIN_LINES
            and _shows(topic, f"{result.chunk.file_path}\n{result.chunk.code}")
        ]
        for chunk in good[:TOP_CHUNKS]:
            part = parts.setdefault(
                chunk.id,
                CodePart(
                    chunk_id=chunk.id,
                    file=chunk.file_path,
                    start_line=chunk.start_line,
                    end_line=chunk.end_line,
                    symbol=chunk.symbol,
                    code=chunk.code,
                ),
            )
            part.topics.append(topic)
    return list(parts.values())


def _shows(topic: ProjectTopic, code: str) -> bool:
    sign = _SIGNS.get(topic)
    return sign is None or bool(sign.search(code))


class ProjectMaterial:
    def __init__(self, summary: RepoSummary, parts: Sequence[CodePart]) -> None:
        # The user can write anything into the summary.
        self._facts = clean_details(summary.model_dump())
        self._parts = {str(part.chunk_id): part for part in parts}
        found = {topic for part in parts for topic in part.topics}
        self.topics: Sequence[str] = [t for t in get_args(ProjectTopic) if t in found]

    def ask(
        self, llm: LLMClient, count: int, topics: Sequence[str], avoid: Sequence[str]
    ) -> Sequence[QuestionDraft]:
        code_parts = [
            {
                "chunk_id": chunk_id,
                "file": part.file,
                "start_line": part.start_line,
                "end_line": part.end_line,
                "name": part.symbol or "(code outside functions)",
                "topics": part.topics,
                "code": part.code,
            }
            for chunk_id, part in self._parts.items()
            if not set(topics).isdisjoint(part.topics)
        ]
        prompt = render_prompt(
            "project_questions_v2",
            count=str(count),
            topics=", ".join(topics),
            already_asked="\n".join(avoid) or "(none)",
            project_facts=json.dumps(self._facts, ensure_ascii=False, indent=2),
            # JSON keeps code inside its own string, so it cannot pretend to be
            # another part.
            code_parts=json.dumps(code_parts, ensure_ascii=False, indent=1),
        )
        return llm.generate_json(
            prompt, ProjectQuestionDrafts, purpose="make_questions"
        ).questions

    def find_source(self, draft: QuestionDraft) -> dict[str, Any] | None:
        assert isinstance(draft, ProjectQuestionDraft)
        source = draft.source
        part = self._parts.get(source.chunk_id.strip())
        if (
            part is None
            or (source.file, source.start_line, source.end_line)
            != (part.file, part.start_line, part.end_line)
            or not _names_code(draft.question, part)
            or not self._all_names_exist(draft.question)
        ):
            return None
        # Our own copy: the report still works after the repo is deleted.
        return {
            "chunk_id": str(part.chunk_id),
            "file": part.file,
            "start_line": part.start_line,
            "end_line": part.end_line,
            "symbol": part.symbol,
            "code": part.code,
        }

    def _all_names_exist(self, question: str) -> bool:
        """The model may name a function or file that it made up."""
        functions = re.findall(r"([A-Za-z_$][\w$]*)\(\)", question)
        files = re.findall(r"[\w./-]*\w\.(?:py|[cm]?[jt]sx?)\b", question)
        code = "\n".join(part.code for part in self._parts.values())
        paths = "\n".join(part.file for part in self._parts.values())
        return all(_mentions(code, name) for name in functions) and all(
            _mentions(paths, name) or _mentions(code, name) for name in files
        )


def _names_code(question: str, part: CodePart) -> bool:
    """The question must say which code it is about."""
    path = PurePosixPath(part.file)
    names = {part.file, path.name}
    if part.symbol:
        names |= {part.symbol, *part.symbol.split(".")}
    else:
        # Code outside functions: anything it sets, such as "app" or "router".
        names |= set(re.findall(r"^(\w+)\s*[:=]", part.code, re.MULTILINE))
    # Also what is defined inside, such as a function in a React component.
    names |= set(
        re.findall(r"\b(?:def|class|function|const|let|var)\s+([\w$]+)", part.code)
    )
    return _mentions_any(question, names - {"default", "exports", "module"})


def _mentions_any(text: str, names: Iterable[str]) -> bool:
    return any(_mentions(text, name) for name in names)


def _mentions(text: str, name: str) -> bool:
    """`name` as a whole word: "login" is not in "loginUser"."""
    return bool(re.search(rf"(?<![\w$]){re.escape(name)}(?![\w$])", text))
