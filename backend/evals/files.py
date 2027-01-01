"""The files with the hand-made labels. README.md explains each of them."""

import json
import re
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Any, Literal, Self, TypeVar

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from app.interview.grading import PointStatus

T = TypeVar("T")
Id = Annotated[str, StringConstraints(pattern=r"^[\w-]+$")]


class EvalError(Exception):
    """Something to fix by hand. The message says what and where."""


class _Strict(BaseModel):
    # A misspelled field must not be ignored in silence.
    model_config = ConfigDict(extra="forbid")


class ResumeEntry(_Strict):
    id: Id
    file: str


class RepoEntry(_Strict):
    id: Id
    url: str
    # Full hash. Labels point to lines, so the code must never change.
    commit: str = ""


class Sources(_Strict):
    questions_per_source: int = Field(default=5, ge=1, le=8)
    resumes: list[ResumeEntry] = []
    repos: list[RepoEntry] = []

    @model_validator(mode="after")
    def check_ids(self) -> Self:
        ids = [source.id for source in [*self.resumes, *self.repos]]
        if len(ids) != len(set(ids)):
            raise ValueError("every id must be different")
        return self


class LabelledQuestion(_Strict):
    id: str
    topic: str
    question: str
    # The resume line, or a link to the lines on GitHub.
    source: str
    source_correct: bool | None = None
    generic: bool | None = None

    @property
    def is_labelled(self) -> bool:
        return self.source_correct is not None and self.generic is not None


class QuestionSet(_Strict):
    """Questions of one kind, made by one model and one version of the prompts."""

    kind: Literal["resume", "project"]
    model: str
    prompts: list[str]
    questions: list[LabelledQuestion]


class LabelledPoint(_Strict):
    point: str
    mark: PointStatus | Literal[""] = ""


class LabelledAnswer(_Strict):
    id: str
    question: str
    code: str | None = None
    answer: str = ""
    points: list[LabelledPoint] = Field(min_length=1)

    @property
    def is_labelled(self) -> bool:
        return all(point.mark for point in self.points)


class LabelledSearch(_Strict):
    repo: str
    query: str
    # Any of these is right, such as "app/auth/login.py:12".
    expected: list[Annotated[str, StringConstraints(pattern=r"^.+:[1-9]\d*$")]] = []


Answers = TypeAdapter(list[LabelledAnswer])
Searches = TypeAdapter(list[LabelledSearch])


def read(path: Path, shape: TypeAdapter[T]) -> T:
    try:
        # utf-8-sig: Windows editors may add a mark at the start of the file.
        return shape.validate_json(path.read_text(encoding="utf-8-sig"))
    except ValidationError as error:
        first = error.errors()[0]
        place = " > ".join(str(part) for part in first["loc"])
        raise EvalError(f"{path.name}: {place or 'file'}: {first['msg']}") from None


def write(path: Path, data: Any) -> None:
    """Write all or nothing, so a stopped run leaves no half file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def save_new_questions(folder: Path, made: QuestionSet) -> tuple[Path, QuestionSet]:
    """Return the label file of these questions. Make it if there is none yet.

    Other questions get another file name, so labels are never overwritten.
    """
    adapter = TypeAdapter(QuestionSet)
    content = [made.model, made.prompts, [(q.question, q.source) for q in made.questions]]
    digest = sha256(json.dumps(content).encode()).hexdigest()[:6]
    version = re.sub(r"[^\w.-]", "-", made.prompts[-1])
    path = folder / f"{version}-{digest}.json"
    if path.exists():
        return path, read(path, adapter)

    # The same question about the same source does not need a second label.
    known = {
        (question.question, question.source): question
        for old in sorted(folder.glob("*.json"))
        for question in read(old, adapter).questions
        if question.is_labelled
    }
    for question in made.questions:
        if old_label := known.get((question.question, question.source)):
            question.source_correct = old_label.source_correct
            question.generic = old_label.generic
    write(path, made.model_dump())
    return path, made
