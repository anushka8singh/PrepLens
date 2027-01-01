"""Measure the quality of the AI: python -m evals.run [--note "what I changed"]

Makes the questions, grades the answers and runs the searches with the code and
prompts of today, then compares them with the labels in evals/data. The first run
makes the files to label. See evals/README.md.
"""

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from itertools import batched
from pathlib import Path
from typing import TypeVar

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.ingest.repo import RepoError
from app.ingest.repo_tasks import _summarise
from app.ingest.resume import ResumeError, extract_text, parse_resume
from app.interview.grading import MAX_ANSWERS_PER_CALL, AnswerToGrade, grade_answers
from app.interview.project_questions import _SEARCHES, ProjectMaterial, find_code
from app.interview.questions import (
    NotEnoughQuestionsError,
    Question,
    ResumeMaterial,
    make_questions,
)
from app.llm.client import GeminiClient, LLMClient
from app.llm.errors import LLMError, LLMInvalidOutputError
from app.models import RepoChunk
from app.retrieval.embeddings import Embedder
from app.retrieval.search import TOP_CHUNKS, search
from evals.cache import CachedEmbedder, CachedLLM
from evals.files import (
    Answers,
    EvalError,
    LabelledAnswer,
    LabelledPoint,
    LabelledQuestion,
    LabelledSearch,
    QuestionSet,
    Searches,
    Sources,
    read,
    save_new_questions,
    write,
)
from evals.repos import IndexedRepo, eval_database, index_repo, latest_commit
from evals.scores import (
    Metric,
    Metrics,
    add_to_history,
    question_metrics,
    read_history,
    table,
)

FOLDER = Path(__file__).parent
T = TypeVar("T")
# Problems of one part. The other parts can still give their numbers.
PROBLEMS = (
    EvalError, LLMError, NotEnoughQuestionsError, RepoError, ResumeError, OSError, DBAPIError,
)  # fmt: skip


@dataclass
class Evals:
    data: Path
    llm: LLMClient
    model: str
    embedder: Embedder
    embedding_model: str
    new_calls: int = 0
    metrics: Metrics = field(default_factory=dict)
    # The answers file is made from these, once both kinds are there.
    made: dict[str, list[tuple[str, Question]]] = field(default_factory=dict)

    def run(self) -> None:
        sources = self._sources()
        sets: list[QuestionSet] = []
        if sources.resumes:
            self._part("Resume questions", lambda: self._resume_questions(sources, sets))
        if sources.repos:
            self._part("Repos", lambda: self._repos(sources, sets))
        self.metrics |= question_metrics(sets)
        self._part("Grading", lambda: self._grading(sources))

    def _part(self, name: str, work: Callable[[], None]) -> None:
        print(f"{name}...", flush=True)
        try:
            work()
        except DBAPIError:
            print("  The database did not work. Is it running? docker compose up -d --wait")
        except PROBLEMS as error:
            print(f"  {type(error).__name__}: {error}")

    def _ask(self, work: Callable[[CachedLLM], T]) -> tuple[T, list[str]]:
        """Do one piece of work. Returns its result and the prompts it used."""
        llm = CachedLLM(self.llm, self.model, self.data / "cache" / "llm")
        try:
            return work(llm), llm.prompts
        except (NotEnoughQuestionsError, LLMInvalidOutputError):
            # With the same useless replies, every later run would fail too.
            llm.forget()
            raise
        finally:
            self.new_calls += llm.new_calls

    def _sources(self) -> Sources:
        path = self.data / "sources.json"
        if not path.exists():
            raise EvalError(
                "There is no evals/data/sources.json. Copy evals/sources.example.json "
                "there and put in your resumes and repos."
            )
        sources = read(path, TypeAdapter(Sources))
        open_repos = [repo for repo in sources.repos if not repo.commit]
        for repo in open_repos:
            repo.commit = latest_commit(repo.url)
        if open_repos:
            write(path, sources.model_dump())
        return sources

    # --- Questions ---

    def _resume_questions(self, sources: Sources, sets: list[QuestionSet]) -> None:
        def make(pdf: bytes, llm: LLMClient) -> list[Question]:
            text = extract_text(pdf)
            material = ResumeMaterial(text, parse_resume(text, llm))
            return make_questions(material, sources.questions_per_source, llm)

        labelled, prompts = [], []
        made = []
        for resume in sources.resumes:
            pdf = (self.data / resume.file).read_bytes()
            questions, used = self._ask(lambda llm, pdf=pdf: make(pdf, llm))
            prompts += used
            for number, question in enumerate(questions, start=1):
                name = f"{resume.id}-{number}"
                made.append((name, question))
                labelled.append(_to_label(name, question, question.source["line"]))
        self.made["resume"] = made
        self._save_set("resume", labelled, prompts, sets)

    def _repo_questions(
        self,
        db: Session,
        sources: Sources,
        repos: dict[str, IndexedRepo],
        sets: list[QuestionSet],
    ) -> None:
        def make(repo: IndexedRepo, llm: LLMClient) -> list[Question]:
            summary = _summarise(repo.code, llm)
            if not summary.description:
                # The app goes on without one. Here it would change the questions.
                raise EvalError("The repo could not be described. Please run again.")
            material = ProjectMaterial(summary, find_code(db, repo.id, self.embedder))
            return make_questions(material, sources.questions_per_source, llm)

        labelled, prompts = [], []
        made = []
        for entry in sources.repos:
            repo = repos[entry.id]
            questions, used = self._ask(lambda llm, repo=repo: make(repo, llm))
            prompts += used
            for number, question in enumerate(questions, start=1):
                name = f"{entry.id}-{number}"
                source = question.source
                link = (
                    f"{repo.url}/blob/{entry.commit}/{source['file']}"
                    f"#L{source['start_line']}-L{source['end_line']}"
                )
                made.append((name, question))
                labelled.append(_to_label(name, question, link))
        self.made["project"] = made
        self._save_set("project", labelled, prompts, sets)

    def _save_set(
        self,
        kind: str,
        questions: list[LabelledQuestion],
        prompts: list[str],
        sets: list[QuestionSet],
    ) -> None:
        made = QuestionSet(
            kind=kind,
            model=self.model,
            prompts=list(dict.fromkeys(prompts)),
            questions=questions,
        )
        path, saved = save_new_questions(self.data / "questions", made)
        if _is_finished(f"questions/{path.name}", saved.questions):
            sets.append(saved)

    # --- Repos ---

    def _repos(self, sources: Sources, sets: list[QuestionSet]) -> None:
        with eval_database() as db:
            zips = self.data / "cache" / "repos"
            repos = {
                entry.id: index_repo(db, entry, self.embedder, zips)
                for entry in sources.repos
            }
            self._part("Searches", lambda: self._searches(db, repos))
            self._part(
                "Project questions",
                lambda: self._repo_questions(db, sources, repos, sets),
            )

    def _searches(self, db: Session, repos: dict[str, IndexedRepo]) -> None:
        path = self.data / "searches.json"
        if not path.exists():
            # Start with the searches the app itself makes for every interview.
            new = [
                LabelledSearch(repo=repo, query=query)
                for repo in repos
                for query in _SEARCHES.values()
            ]
            write(path, [item.model_dump() for item in new])
        searches = read(path, Searches)
        done = sum(bool(item.expected) for item in searches)
        if not _all_done(path.name, done, len(searches)):
            return

        hits = 0
        misses = []
        for item in searches:
            if item.repo not in repos:
                raise EvalError(f"searches.json: there is no repo {item.repo!r}.")
            repo_id = repos[item.repo].id
            right = {c for place in item.expected for c in _chunks_at(db, repo_id, place)}
            top = search(db, repo_id, item.query, self.embedder, limit=TOP_CHUNKS)
            if right.isdisjoint(result.chunk.id for result in top):
                misses.append(f"  not found: {item.repo}, {item.query!r}")
            else:
                hits += 1
        self.metrics["search_top_5"] = Metric(
            count=hits, total=len(searches), made_by=[self.embedding_model]
        )
        print(*misses, sep="\n", end="\n" if misses else "")

    # --- Grading ---

    def _grading(self, sources: Sources) -> None:
        path = self.data / "answers.json"
        if not path.exists():
            wanted = {
                kind
                for kind, entries in (("resume", sources.resumes), ("project", sources.repos))
                if entries
            }
            if not wanted or wanted != set(self.made):
                raise EvalError("answers.json is made when all questions are there.")
            new = [
                LabelledAnswer(
                    id=name,
                    question=question.text,
                    code=question.source.get("code"),
                    points=[LabelledPoint(point=p) for p in question.expected_points],
                )
                for made in self.made.values()
                for name, question in made
            ]
            write(path, [item.model_dump() for item in new])
        answers = read(path, Answers)
        if not _is_finished(path.name, answers):
            return

        same = total = 0
        prompts: list[str] = []
        different = []
        # One batch at a time, as in the app. A failure loses only one batch.
        for batch in batched(answers, MAX_ANSWERS_PER_CALL):
            items = [
                AnswerToGrade(
                    question=item.question,
                    expected_points=[point.point for point in item.points],
                    answer=item.answer,
                    code=item.code,
                )
                for item in batch
            ]
            graded, used = self._ask(lambda llm, items=items: grade_answers(items, llm))
            prompts += used
            for item, result in zip(batch, graded, strict=True):
                pairs = zip(item.points, result.points, strict=True)
                for number, (mine, model) in enumerate(pairs, start=1):
                    total += 1
                    if mine.mark == model.status:
                        same += 1
                    else:
                        different.append(
                            f"  {item.id}, point {number}: "
                            f"you {mine.mark}, model {model.status}"
                        )
        self.metrics["marks_match"] = Metric(
            count=same, total=total, made_by=[self.model, *dict.fromkeys(prompts)]
        )
        print(*different, sep="\n", end="\n" if different else "")


def _to_label(name: str, question: Question, source: str) -> LabelledQuestion:
    return LabelledQuestion(
        id=name, topic=question.topic, question=question.text, source=source
    )


def _is_finished(name: str, items: Sequence[LabelledQuestion | LabelledAnswer]) -> bool:
    return _all_done(name, sum(item.is_labelled for item in items), len(items))


def _all_done(name: str, done: int, total: int) -> bool:
    if done < total or not total:
        print(f"  To label: evals/data/{name} ({done} of {total} done)")
        return False
    return True


def _chunks_at(db: Session, repo_id, place: str) -> list:
    file, _, line = place.rpartition(":")
    found = db.scalars(
        select(RepoChunk.id).where(
            RepoChunk.repo_id == repo_id,
            RepoChunk.file_path == file,
            RepoChunk.start_line <= int(line),
            RepoChunk.end_line >= int(line),
        )
    ).all()
    if not found:
        raise EvalError(f"searches.json: no indexed code at {place}.")
    return list(found)


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure the quality of the AI.")
    parser.add_argument("--note", default="", help="what you changed, for the history")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.ERROR, format="%(message)s")

    settings = get_settings()
    data = FOLDER / "data"
    key = settings.gemini_api_key.get_secret_value()
    try:
        evals = Evals(
            data=data,
            # No backup model: the numbers must belong to one model.
            llm=GeminiClient(key, settings.gemini_model),
            model=settings.gemini_model,
            embedder=CachedEmbedder(
                key, settings.gemini_embedding_model, data / "cache" / "vectors"
            ),
            embedding_model=settings.gemini_embedding_model,
        )
        evals.run()
    except PROBLEMS as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1

    path = FOLDER / "history.jsonl"
    history = read_history(path)
    print(f"\n{table(evals.metrics, history)}")
    print(f"\nModel: {evals.model}. New LLM calls: {evals.new_calls}.")
    for version in dict.fromkeys(v for m in evals.metrics.values() for v in m.made_by[1:]):
        print(f"  {version}")
    if add_to_history(path, history, evals.metrics, args.note):
        print("Saved in evals/history.jsonl.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
