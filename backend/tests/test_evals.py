import json
from collections import Counter
from pathlib import Path

import pytest
from pydantic import TypeAdapter
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.ingest.repo import RepoCommit
from app.ingest.repo_tasks import RepoDescription
from app.interview.grading import AnswerMarks, GradingReply, PointMark
from app.interview.project_questions import CodeSource, ProjectQuestionDraft, ProjectQuestionDrafts
from app.interview.questions import ResumeQuestionDrafts
from app.llm.client import GeminiClient
from app.llm.errors import LLMUnavailableError
from app.llm.prompts import render_prompt
from app.llm.schemas import ParsedResume
from app.retrieval.embeddings import GeminiEmbedder
from evals import repos as eval_repos
from evals.cache import CachedEmbedder, CachedLLM
from evals.files import Answers, EvalError, Sources, read
from evals.run import FOLDER, Evals
from evals.scores import Metric, add_to_history, read_history, table
from tests.test_llm_client import City, Gemini, ok
from tests.test_questions import draft
from tests.test_repo import make_zip
from tests.test_resume import PARSED, make_pdf
from tests.test_retrieval import FakeEmbedder

SHA = "b" * 40
CODE = """import sqlite3


def find_book(book_id):
    database = sqlite3.connect("books.db")
    try:
        return database.execute("SELECT title FROM books").fetchone()
    except sqlite3.Error:
        raise LookupError(book_id)
"""


class ScriptedLLM:
    """Answers by schema, in the same way every time."""

    def __init__(self) -> None:
        self.calls: Counter[str] = Counter()
        self.fail: str | None = None
        self.mark = "covered"

    def generate_json(self, prompt, schema, purpose):
        self.calls[schema.__name__] += 1
        if self.fail == schema.__name__:
            raise LLMUnavailableError("busy")
        if schema is ParsedResume:
            return PARSED
        if schema is RepoDescription:
            return RepoDescription(description="Lends books.")
        if schema is ResumeQuestionDrafts:
            source = "Python, FastAPI, PostgreSQL, Docker"
            return schema(
                questions=[
                    draft(topic, name, source=source)
                    for topic in ("projects", "skills")
                    for name in ("alpha", "beta")
                ]
            )
        if schema is ProjectQuestionDrafts:
            parts = json.loads(prompt.split("<code_parts>\n")[-1].split("\n</code_parts>")[0])
            part = next(p for p in parts if p["name"] == "find_book")
            source = CodeSource(
                chunk_id=part["chunk_id"],
                file=part["file"],
                start_line=part["start_line"],
                end_line=part["end_line"],
            )
            return schema(
                questions=[
                    ProjectQuestionDraft(
                        topic=topic,
                        difficulty="easy",
                        question=question,
                        expected_points=["one", "two", "three"],
                        sample_answer="Because.",
                        source=source,
                    )
                    for topic, question in (
                        ("architecture", "Which modules should call find_book()?"),
                        ("database", "How does find_book() close its connection?"),
                    )
                ]
            )
        assert schema is GradingReply
        items = json.loads(prompt.split("<answers>\n")[-1].split("\n</answers>")[0])
        quote = "" if self.mark == "missing" else "my answer"
        return GradingReply(
            answers=[
                AnswerMarks(
                    answer_number=item["answer_number"],
                    points=[
                        PointMark(point_number=n, quote=quote, status=self.mark)
                        for n in (1, 2, 3)
                    ],
                    feedback="Good.",
                )
                for item in items
            ]
        )


class FakeGitHub:
    downloads = 0

    def latest_commit(self, link: str) -> RepoCommit:
        return RepoCommit("asha", "library", SHA)

    def download(self, commit: RepoCommit) -> bytes:
        assert commit.sha == SHA
        FakeGitHub.downloads += 1
        return make_zip({"app/books.py": CODE})


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM()


@pytest.fixture
def run(tmp_path: Path, llm: ScriptedLLM, engine, monkeypatch: pytest.MonkeyPatch):
    """Run the evals in a folder with one resume and one repo."""
    # Next to the test database, so that real evals can run at the same time.
    url = make_url(str(engine.url)).set(password=engine.url.password)
    monkeypatch.setattr(eval_repos, "database_url", lambda: url)
    monkeypatch.setattr(eval_repos, "get_github", FakeGitHub)
    monkeypatch.setattr(FakeGitHub, "downloads", 0)
    sources = {
        "questions_per_source": 2,
        "resumes": [{"id": "resume1", "file": "resume1.pdf"}],
        "repos": [{"id": "repo1", "url": "https://github.com/asha/library"}],
    }
    (tmp_path / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
    (tmp_path / "resume1.pdf").write_bytes(make_pdf())

    def start() -> Evals:
        evals = Evals(tmp_path, llm, "test-model", FakeEmbedder(), "test-embedding")
        evals.run()
        return evals

    return start


def change(path: Path, edit) -> None:
    """Fill in labels the way a person would: in the file."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    edit(data)
    path.write_text(json.dumps(data), encoding="utf-8-sig")


def label_everything(folder: Path) -> None:
    def questions(data: dict) -> None:
        for number, question in enumerate(data["questions"]):
            question |= {"source_correct": True, "generic": number == 0}

    def answers(data: list) -> None:
        for item in data:
            item["answer"] = "This is my answer."
            for point, mark in zip(
                item["points"], ("covered", "covered", "partial"), strict=True
            ):
                point["mark"] = mark

    def searches(data: list) -> None:
        for item in data:
            item["expected"] = ["app/books.py:5"]

    for path in (folder / "questions").glob("*.json"):
        change(path, questions)
    change(folder / "answers.json", answers)
    change(folder / "searches.json", searches)


def test_first_run_makes_the_files_and_the_labelled_run_has_all_numbers(
    run, llm: ScriptedLLM, tmp_path: Path, capsys
) -> None:
    first = run()
    assert first.metrics == {}
    printed = capsys.readouterr().out
    assert "answers.json (0 of 4 done)" in printed
    assert "searches.json (0 of 7 done)" in printed
    assert json.loads((tmp_path / "sources.json").read_text())["repos"][0]["commit"] == SHA
    assert first.new_calls == 4

    label_everything(tmp_path)
    second = run()
    numbers = {name: (m.count, m.total) for name, m in second.metrics.items()}
    assert numbers == {
        "source_correct": (4, 4),
        "source_correct_resume": (2, 2),
        "source_correct_project": (2, 2),
        "generic": (2, 4),
        "generic_resume": (1, 2),
        "generic_project": (1, 2),
        "marks_match": (8, 12),
        "search_top_5": (7, 7),
    }
    made_by = second.metrics["marks_match"].made_by
    assert made_by[0] == "test-model"
    assert made_by[1].startswith("grade_v2@")
    assert "point 3: you partial, model covered" in capsys.readouterr().out
    # Only the grading was new. Everything else came from the cache.
    assert second.new_calls == 1
    assert run().new_calls == 0
    assert FakeGitHub.downloads == 1


def test_a_new_prompt_asks_for_new_labels_and_keeps_the_old_ones(
    run, llm: ScriptedLLM, tmp_path: Path, monkeypatch
) -> None:
    run()
    label_everything(tmp_path)
    run()
    before = {path: path.read_text("utf-8-sig") for path in (tmp_path / "questions").iterdir()}

    def other_template(name: str, **data: str):
        prompt = render_prompt(name, **data)
        new = type(prompt)(f"{prompt}\nAsk harder questions.")
        new.version = "resume_questions_v3@00000000"
        return new

    monkeypatch.setattr("app.interview.questions.render_prompt", other_template)
    old_reply = llm.generate_json

    def new_reply(prompt, schema, purpose):
        result = old_reply(prompt, schema, purpose)
        if schema is ResumeQuestionDrafts:
            for question in result.questions:
                if question.topic == "skills":
                    question.question += " And how is it tested under heavy load?"
        return result

    llm.generate_json = new_reply
    after = run()
    # The project questions did not change, so they still count.
    assert "source_correct_project" in after.metrics
    assert "source_correct_resume" not in after.metrics
    assert "source_correct" not in after.metrics
    assert {path: path.read_text("utf-8-sig") for path in before} == before
    new = next(p for p in (tmp_path / "questions").iterdir() if p not in before)
    questions = json.loads(new.read_text(encoding="utf-8"))["questions"]
    # The question that stayed the same has its label already.
    assert sorted(str(q["source_correct"]) for q in questions) == ["None", "True"]


def test_one_part_can_fail_without_the_others(
    run, llm: ScriptedLLM, tmp_path: Path, capsys
) -> None:
    llm.fail = "RepoDescription"
    run()
    assert "The repo could not be described" in capsys.readouterr().out
    # Without the project questions the answers file would be only half.
    assert not (tmp_path / "answers.json").exists()
    assert len(list((tmp_path / "questions").iterdir())) == 1
    llm.fail = None
    assert run().new_calls == 2
    assert len(json.loads((tmp_path / "answers.json").read_text("utf-8"))) == 4


def test_useless_replies_are_not_kept(run, llm: ScriptedLLM, tmp_path: Path) -> None:
    change(tmp_path / "sources.json", lambda data: data.update(questions_per_source=8))
    run()
    first = llm.calls["ResumeQuestionDrafts"]
    run()
    assert llm.calls["ResumeQuestionDrafts"] == 2 * first


def test_a_wrong_place_in_the_searches_is_explained(run, tmp_path: Path, capsys) -> None:
    run()
    label_everything(tmp_path)
    change(tmp_path / "searches.json", lambda d: d[0].update(expected=["app/books.py:999"]))
    assert "search_top_5" not in run().metrics
    assert "no indexed code at app/books.py:999" in capsys.readouterr().out


def test_never_runs_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "app_env", "production")
    with pytest.raises(EvalError, match="not in production"), eval_repos.eval_database():
        pass


# --- Cache ---


def test_a_repeated_prompt_gets_its_own_reply(tmp_path: Path) -> None:
    gemini = Gemini(ok('{"name": "Delhi"}'), ok('{"name": "Agra"}'))
    for _ in range(2):
        llm = CachedLLM(gemini.client, "m", tmp_path)
        names = [llm.generate_json("city?", City, "test").name for _ in range(2)]
        assert names == ["Delhi", "Agra"]
    assert len(gemini.requests) == 2
    other = CachedLLM(Gemini(ok('{"name": "Pune"}')).client, "other-model", tmp_path)
    assert other.generate_json("city?", City, "test").name == "Pune"


def test_cache_records_model_and_prompt_but_not_the_prompt_text(tmp_path: Path) -> None:
    prompt = render_prompt("parse_resume_v1", resume_text="PRIVATE-RESUME-TEXT")
    gemini = Gemini(ok('{"name": "Delhi"}'))
    CachedLLM(gemini.client, "m", tmp_path).generate_json(prompt, City, "test")
    # The real SDK sends it like any other text.
    assert json.loads(gemini.requests[0].content)["input"] == str(prompt)
    saved = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert json.loads(saved)["model"] == "m"
    assert json.loads(saved)["prompt"] == prompt.version
    assert "PRIVATE-RESUME-TEXT" not in saved


def test_only_missing_vectors_are_requested(tmp_path: Path, monkeypatch) -> None:
    asked = []

    def embed(self, texts, purpose):
        asked.append(list(texts))
        return [[float(len(text))] for text in texts]

    monkeypatch.setattr(GeminiEmbedder, "_embed", embed)
    assert CachedEmbedder("key", "m", tmp_path).embed_documents(["a"]) == [[1.0]]
    again = CachedEmbedder("key", "m", tmp_path)
    assert again.embed_documents(["bbb", "a", "cc"]) == [[3.0], [1.0], [2.0]]
    assert asked == [["a"], ["bbb", "cc"]]


# --- Files and history ---


def test_a_typing_mistake_is_explained(tmp_path: Path) -> None:
    path = tmp_path / "answers.json"
    answer = {"id": "a", "question": "q", "points": [{"point": "p", "mark": "coverd"}]}
    path.write_text(json.dumps([answer]), encoding="utf-8")
    with pytest.raises(EvalError, match="answers.json: 0 > points > 0 > mark"):
        read(path, Answers)


def test_the_example_is_valid() -> None:
    sources = read(FOLDER / "sources.example.json", TypeAdapter(Sources))
    count = len(sources.resumes) + len(sources.repos)
    assert count * sources.questions_per_source == 30


def marks(count: int, prompt: str = "grade_v2@1") -> dict[str, Metric]:
    return {"marks_match": Metric(count=count, total=10, made_by=["m", prompt])}


def test_history_compares_with_the_last_different_run(tmp_path: Path) -> None:
    path = tmp_path / "history.jsonl"
    assert add_to_history(path, read_history(path), marks(7), "first")
    assert add_to_history(path, read_history(path), marks(9, "grade_v3@2"), "shorter rules")
    # The same run again is not saved, and is not compared with itself.
    history = read_history(path)
    assert not add_to_history(path, history, marks(9, "grade_v3@2"), "")
    assert not add_to_history(path, history, {}, "")
    assert [run.note for run in read_history(path)] == ["first", "shorter rules"]
    line = next(x for x in table(marks(9, "grade_v3@2"), history).splitlines() if "marks" in x)
    assert line.split() == (
        "Same marks as mine 90.0% (9/10) 70.0% at least 80%: yes".split()
    )


@pytest.mark.parametrize(("generic", "expected"), [(19, "yes"), (20, "NO")])
def test_generic_must_be_under_the_target(generic: int, expected: str) -> None:
    metric = Metric(count=generic, total=100, made_by=["m"])
    line = next(x for x in table({"generic": metric}, []).splitlines() if "Generic" in x)
    assert line.endswith(expected)
