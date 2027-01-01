from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.background import LIMIT_MESSAGE, STUCK_MESSAGE
from app.ingest import resume_tasks
from app.interview import routes, tasks
from app.interview.grading import AnswerMarks, GradingReply, PointMark
from app.interview.questions import ResumeQuestionDraft, ResumeQuestionDrafts
from app.llm import usage
from app.llm.client import LLMCall
from app.llm.errors import LLMLimitError
from app.models import Answer, InterviewSession, LLMUsage, Question, Resume, User
from tests.test_resume import PARSED, make_pdf
from tests.test_resume_api import result

TOPICS = ["projects", "experience", "skills", "cs_fundamentals", "behavioral"]
DRAFTS = ResumeQuestionDrafts(
    questions=[
        ResumeQuestionDraft(
            topic=topic,
            difficulty="easy",
            question=f"Why {word}{topic}?",
            expected_points=[f"SECRET-POINT {n}" for n in range(3)],
            sample_answer="SECRET-SAMPLE",
            source="Python, FastAPI, PostgreSQL, Docker",
        )
        for topic in TOPICS
        for word in ("alpha", "beta")
    ]
)


def marks(count: int, *statuses: str) -> GradingReply:
    """Marks for `count` answers. The saved answers all contain "my answer"."""
    return GradingReply(
        answers=[
            AnswerMarks(
                answer_number=number,
                points=[
                    PointMark(point_number=n, status=s, quote="my answer")
                    for n, s in enumerate(statuses, start=1)
                ],
                feedback="Good.",
            )
            for number in range(1, count + 1)
        ]
    )


FULL = ("covered", "covered", "covered")
HALF = ("covered", "partial", "missing")


def add_resume(client: TestClient) -> str:
    files = {"file": ("cv.pdf", make_pdf(), "application/pdf")}
    return client.post("/api/resumes", files=files).json()["id"]


def create(client: TestClient, resume_id: str, count: int = 6, kind: str = "resume"):
    body = {"type": kind, "source_id": resume_id, "question_count": count}
    return client.post("/api/sessions", json=body)


def start(client: TestClient, count: int = 6) -> str:
    """Make a new interview and return its URL."""
    return f"/api/sessions/{create(client, add_resume(client), count).json()['id']}"


def answer_next(client: TestClient, url: str, text: str = "my answer") -> dict:
    question = client.get(f"{url}/next").json()
    path = f"{url}/answers/{question['question']['id']}"
    assert client.put(path, json={"text": text}).status_code == 200
    return question


def answer_all(client: TestClient, url: str, count: int = 6) -> None:
    for _ in range(count):
        answer_next(client, url)


@pytest.fixture
def no_background(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Background work is only noted down, so the interview stays in that status."""
    started: list[tuple] = []
    for name in ("run_question_making", "run_grading"):
        monkeypatch.setattr(
            routes, name, lambda *args, name=name: started.append((name, *args))
        )
    return started


def get_interview(db: Session) -> InterviewSession:
    db.expire_all()
    return db.scalars(select(InterviewSession)).one()


# --- The whole interview ---


def test_full_interview_never_shows_the_expected_answers(asha, llm, db: Session) -> None:
    llm(PARSED, DRAFTS, marks(4, *FULL), marks(2, *HALF))
    seen: list[str] = []

    def call(method: str, path: str, status: int = 200, **body: object):
        response = asha.request(method, path, json=body or None)
        assert response.status_code == status, response.text
        seen.append(response.text)
        return response.json()

    resume_id = add_resume(asha)
    created = call(
        "POST", "/api/sessions", 202, type="resume", source_id=resume_id, question_count=6
    )
    assert created == {"id": created["id"], "status": "generating"}
    url = f"/api/sessions/{created['id']}"
    assert call("GET", url)["status"] == "ready"

    for position in range(1, 7):
        shown = call("GET", f"{url}/next")
        assert (shown["done"], shown["position"], shown["total"]) == (False, position, 6)
        assert set(shown["question"]) == {
            "id", "topic", "text", "code", "file", "start_line", "end_line",
        }  # fmt: skip
        assert shown["question"]["code"] is shown["question"]["file"] is None
        assert call("GET", url)["status"] == "in_progress"
        path = f"{url}/answers/{shown['question']['id']}"
        saved = call("PUT", path, text="this is my answer", input_mode="voice")
        again = call("GET", f"{url}/questions/{position}")
        assert again["question"] == shown["question"]
        assert again["answer"] == saved == {"text": "this is my answer", "input_mode": "voice"}

    assert call("GET", f"{url}/next") == {
        "done": True, "total": 6, "position": None, "question": None,
    }  # fmt: skip
    call("GET", "/api/sessions")
    assert call("POST", f"{url}/submit", 202)["status"] == "grading"
    call("GET", f"{url}/next", 409)
    call("GET", f"{url}/questions/1", 409)

    body = call("GET", url)
    assert (body["status"], body["answered"]) == ("completed", 6)
    assert body["score"] == pytest.approx((4 * 100 + 2 * 50) / 6)
    assert [row["id"] for row in call("GET", "/api/sessions")] == [created["id"]]

    assert "SECRET" not in "".join(seen)
    assert db.scalars(select(Question)).first().sample_answer == "SECRET-SAMPLE"


def test_an_interview_has_the_name_of_its_resume(asha, llm) -> None:
    llm(PARSED, DRAFTS)
    resume_id = add_resume(asha)
    body = {"type": "resume", "source_id": resume_id, "question_count": 6}
    url = f"/api/sessions/{asha.post('/api/sessions', json=body).json()['id']}"

    def names() -> list[str | None]:
        one, row = asha.get(url).json(), asha.get("/api/sessions").json()[0]
        return [one["source_name"], row["source_name"]]

    file_name = asha.get(f"/api/resumes/{resume_id}").json()["file_name"]
    assert names() == [file_name, file_name]
    asha.delete(f"/api/resumes/{resume_id}")
    assert names() == [None, None]


@pytest.mark.parametrize("status", ["generating", "ready", "in_progress", "grading", "failed"])
def test_expected_answers_are_hidden_in_every_open_status(
    asha, llm, db: Session, status: str
) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    answer_next(asha, url)
    question_id = db.scalars(select(Question).where(Question.position == 1)).one().id
    get_interview(db).status = status
    db.commit()

    for method, path, body in [
        ("GET", "/api/sessions", None),
        ("GET", url, None),
        ("GET", f"{url}/next", None),
        ("GET", f"{url}/questions/1", None),
        ("PUT", f"{url}/answers/{question_id}", {"text": "x"}),
    ]:
        assert "SECRET" not in asha.request(method, path, json=body).text


# --- Create ---


@pytest.mark.parametrize("count", [5, 9])
def test_question_count_must_be_6_to_8(asha, count: int) -> None:
    assert result(create(asha, str(uuid4()), count)) == (422, "INVALID_INPUT")


def test_create_needs_an_own_ready_resume(asha, new_user, llm) -> None:
    llm(LLMLimitError("limit"), PARSED)
    assert result(create(asha, add_resume(asha))) == (409, "RESUME_NOT_READY")

    ravis = add_resume(new_user("ravi"))
    assert result(create(asha, ravis)) == (404, "RESUME_NOT_FOUND")
    assert result(create(asha, ravis, kind="project")) == (404, "REPO_NOT_FOUND")


def test_daily_limit_counts_deleted_interviews(asha, new_user, llm, db: Session) -> None:
    # The same questions again cost a second call, except in the first interview.
    llm(PARSED, *[DRAFTS] * (1 + 5 * 2), PARSED, DRAFTS)
    resume_id = add_resume(asha)
    user_id = db.scalars(select(User)).one().id
    for _ in range(5):
        interview_id = create(asha, resume_id).json()["id"]
        # The real client saves this row. Two calls still mean one interview.
        for _ in range(2):
            db.add(
                LLMUsage(
                    user_id=user_id,
                    interview_id=UUID(interview_id),
                    purpose="make_questions",
                    model="m",
                    status="ok",
                )
            )
        db.commit()
    assert result(create(asha, resume_id)) == (429, "DAILY_LIMIT")

    assert asha.delete(f"/api/sessions/{interview_id}").status_code == 204
    assert result(create(asha, resume_id)) == (429, "DAILY_LIMIT")

    ravi = new_user("ravi")
    old = datetime.now(UTC) - timedelta(hours=25)
    for row in [*db.scalars(select(InterviewSession)), *db.scalars(select(LLMUsage))]:
        row.created_at = old
    db.commit()
    assert create(asha, resume_id).status_code == 202
    assert create(ravi, add_resume(ravi)).status_code == 202


# --- Questions and answers ---


def test_only_seen_questions_can_be_opened_or_answered(asha, llm, db: Session) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    ids = {q.position: q.id for q in db.scalars(select(Question))}
    not_found = (404, "QUESTION_NOT_FOUND")

    assert result(asha.get(f"{url}/questions/1")) == not_found
    assert result(asha.put(f"{url}/answers/{ids[1]}", json={"text": "x"})) == not_found
    asha.get(f"{url}/next")
    assert asha.get(f"{url}/questions/1").json()["answer"] is None
    for bad in (f"{url}/questions/2", f"{url}/questions/0", f"{url}/questions/99"):
        assert result(asha.get(bad)) == not_found
    for bad_id in (ids[2], uuid4()):
        assert result(asha.put(f"{url}/answers/{bad_id}", json={"text": "x"})) == not_found


def test_next_repeats_until_answered_and_answers_can_change(asha, llm) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    first = asha.get(f"{url}/next").json()
    assert asha.get(f"{url}/next").json() == first

    path = f"{url}/answers/{first['question']['id']}"
    for text in ("one", "two", ""):
        assert asha.put(path, json={"text": text}).json()["text"] == text
    assert asha.get(f"{url}/questions/1").json()["answer"]["text"] == ""
    # A skipped question is saved as an empty answer, so it does not come back.
    assert asha.get(f"{url}/next").json()["position"] == 2
    assert asha.get(url).json()["answered"] == 1


def test_answer_limits(asha, llm) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    path = f"{url}/answers/{asha.get(f'{url}/next').json()['question']['id']}"

    assert asha.put(path, json={"text": "x" * 3000}).status_code == 200
    assert result(asha.put(path, json={"text": "x" * 3001})) == (422, "ANSWER_TOO_LONG")
    bad_mode = {"text": "x", "input_mode": "telepathy"}
    assert result(asha.put(path, json=bad_mode)) == (422, "INVALID_INPUT")
    assert asha.put(path, json={"text": "a\u0000b"}).json()["text"] == "ab"


# --- Status order and submit ---


def test_nothing_is_open_while_questions_are_made(asha, llm, no_background) -> None:
    llm(PARSED)
    url = start(asha)
    for response in (
        asha.get(f"{url}/next"),
        asha.get(f"{url}/questions/1"),
        asha.put(f"{url}/answers/{uuid4()}", json={"text": "x"}),
        asha.post(f"{url}/submit"),
    ):
        assert result(response) == (409, "SESSION_NOT_READY")
    assert result(asha.post(f"{url}/retry")) == (409, "CANNOT_RETRY")


def test_submit_needs_an_opened_question(asha, llm) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    assert result(asha.post(f"{url}/submit")) == (409, "NOT_STARTED")
    assert asha.get(url).json()["status"] == "ready"


def test_second_submit_does_not_grade_twice_and_answers_are_locked(
    asha, llm, request, db: Session
) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    question = answer_next(asha, url)
    started = request.getfixturevalue("no_background")

    assert asha.post(f"{url}/submit").status_code == 202
    submitted = (409, "ALREADY_SUBMITTED")
    assert result(asha.post(f"{url}/submit")) == submitted
    assert [name for name, *_ in started] == ["run_grading"]

    path = f"{url}/answers/{question['question']['id']}"
    for status in ("grading", "failed", "completed"):
        get_interview(db).status = status
        db.commit()
        assert result(asha.put(path, json={"text": "changed"})) == submitted
        assert result(asha.post(f"{url}/submit")) == submitted
        assert result(asha.get(f"{url}/next")) == submitted
    assert "changed" not in db.scalars(select(Answer.text)).all()


def test_all_empty_answers_score_zero_without_the_llm(asha, llm, db: Session) -> None:
    fake = llm(PARSED, DRAFTS)
    url = start(asha)
    asha.get(f"{url}/next")
    asha.post(f"{url}/submit")

    body = asha.get(url).json()
    assert (body["status"], body["score"], body["answered"]) == ("completed", 0, 6)
    assert len(fake.calls) == 2  # the resume and the questions


# --- Failure, retry and stuck work ---


def test_failed_question_making_can_be_retried(asha, llm) -> None:
    llm(PARSED, LLMLimitError("HTTP 429"), DRAFTS)
    url = start(asha)
    body = asha.get(url).json()
    assert (body["status"], body["error"]) == ("failed", LIMIT_MESSAGE)
    assert result(asha.get(f"{url}/next")) == (409, "SESSION_NOT_READY")

    retry = asha.post(f"{url}/retry")
    assert (retry.status_code, retry.json()["status"]) == (202, "generating")
    body = asha.get(url).json()
    assert (body["status"], body["error"]) == ("ready", None)
    assert result(asha.post(f"{url}/retry")) == (409, "CANNOT_RETRY")


def test_retry_grades_only_answers_without_a_result(asha, llm, db: Session) -> None:
    fake = llm(PARSED, DRAFTS, marks(4, *FULL), RuntimeError("PRIVATE"), marks(2, *HALF))
    url = start(asha)
    for number in range(1, 7):
        answer_next(asha, url, f"my answer is number{number}")
    asha.post(f"{url}/submit")

    body = asha.get(url).json()
    assert (body["status"], body["error"]) == ("failed", tasks.GRADING_FAILED)
    assert body["score"] is None
    graded = db.scalars(select(Answer).where(Answer.score.is_not(None))).all()
    assert len(graded) == 4

    assert asha.post(f"{url}/retry").json()["status"] == "grading"
    body = asha.get(url).json()
    assert (body["status"], body["score"]) == ("completed", pytest.approx(500 / 6))
    retried = fake.calls[-1].prompt
    assert [n for n in range(1, 7) if f"number{n}" in retried] == [5, 6]


def test_a_saved_resume_works_again_and_its_report_outlives_it(asha, llm) -> None:
    fake = llm(PARSED, DRAFTS, marks(4, *FULL), marks(2, *HALF), DRAFTS, DRAFTS)
    resume_id = add_resume(asha)
    first = f"/api/sessions/{create(asha, resume_id).json()['id']}"
    answer_all(asha, first)
    asha.post(f"{first}/submit")
    report = asha.get(f"{first}/report")
    assert report.status_code == 200

    second = f"/api/sessions/{create(asha, resume_id).json()['id']}"
    assert asha.get(second).json()["status"] == "ready"
    assert [call.purpose for call in fake.calls].count("parse_resume") == 1

    assert asha.delete(f"/api/resumes/{resume_id}").status_code == 204
    assert asha.get(f"{first}/report").json() == report.json()
    assert asha.get(f"{second}/next").json()["position"] == 1


def drafts(*names: str) -> ResumeQuestionDrafts:
    """Two usable questions for each topic, different for other names."""
    return ResumeQuestionDrafts(
        questions=[
            base.model_copy(update={"question": f"Why {name}{base.topic}?"})
            for base, name in zip(DRAFTS.questions, names * len(TOPICS), strict=True)
        ]
    )


def texts_of(db: Session, url: str) -> set[str]:
    query = select(Question.text).where(Question.session_id == UUID(url.split("/")[-1]))
    return set(db.scalars(query))


def test_a_second_interview_has_other_questions(asha, llm, db: Session) -> None:
    both = drafts("alpha", "beta").questions + drafts("gamma", "delta").questions
    fake = llm(PARSED, DRAFTS, ResumeQuestionDrafts(questions=both))
    resume_id = add_resume(asha)
    first = f"/api/sessions/{create(asha, resume_id).json()['id']}"
    answer_next(asha, first, "PRIVATE-ANSWER")
    second = f"/api/sessions/{create(asha, resume_id).json()['id']}"

    old, new = texts_of(db, first), texts_of(db, second)
    assert len(old) == len(new) == 6 and not old & new
    prompt = fake.calls[-1].prompt
    assert all(text in prompt for text in old)
    assert "SECRET" not in prompt and "PRIVATE-ANSWER" not in prompt


def test_only_own_questions_on_the_same_resume_are_earlier(
    asha, new_user, llm, db: Session
) -> None:
    fake = llm(PARSED, DRAFTS, PARSED, DRAFTS, PARSED, DRAFTS)
    ravi = new_user("ravi")
    for client in (asha, asha, ravi):  # three resumes with the same content
        start(client)
        assert "<already_asked>\n(none)\n" in fake.calls[-1].prompt

    # Not even if a row of another user points to this resume.
    asha_id = db.scalars(select(User.id).where(User.username == "asha")).one()
    own = db.scalars(select(Resume).where(Resume.user_id == asha_id)).first()
    for interview in db.scalars(select(InterviewSession)):
        if interview.user_id == asha_id:
            interview.resume_id = None
        else:
            interview.resume_id = own.id
    db.commit()
    fake = llm(DRAFTS)
    create(asha, str(own.id))
    assert "<already_asked>\n(none)\n" in fake.calls[-1].prompt


def test_only_the_newest_30_questions_are_earlier(asha, llm, db: Session) -> None:
    fake = llm(PARSED, DRAFTS)
    resume_id = add_resume(asha)
    user_id = db.scalars(select(User.id)).one()
    for age in range(5):
        interview = InterviewSession(
            user_id=user_id, type="resume", resume_id=UUID(resume_id), question_count=8,
            status="completed", created_at=datetime.now(UTC) - timedelta(days=age + 2),
        )  # fmt: skip
        interview.questions = [
            Question(
                position=n, topic="skills", difficulty="easy", text=f"old{age}n{n}?",
                expected_points=["a"], sample_answer="b", source={},
            )
            for n in range(1, 9)
        ]  # fmt: skip
        db.add(interview)
    db.commit()

    create(asha, resume_id)
    prompt = fake.calls[-1].prompt
    assert [prompt.count(f"old{age}n") for age in range(5)] == [8, 8, 8, 6, 0]


# --- Practice on weak topics ---


def finished(db: Session, scores: dict[str, float], **source: object) -> str:
    """The URL of a graded interview of asha with these topic scores."""
    asha_id = db.scalars(select(User.id).where(User.username == "asha")).one()
    interview = InterviewSession(
        user_id=asha_id, type="resume", question_count=len(scores), status="completed",
        submitted_at=datetime.now(UTC), created_at=datetime.now(UTC) - timedelta(days=2),
        **source,
    )  # fmt: skip
    interview.questions = [
        Question(
            position=n, topic=topic, difficulty="easy", text=f"Old {topic}?",
            expected_points=["SECRET-POINT"], sample_answer="SECRET-SAMPLE", source={},
            answer=Answer(text="PRIVATE-ANSWER", score=score, point_results=[], feedback="x"),
        )
        for n, (topic, score) in enumerate(scores.items(), start=1)
    ]  # fmt: skip
    db.add(interview)
    db.commit()
    return f"/api/sessions/{interview.id}"


def on_topic(topic: str, *names: str) -> list[ResumeQuestionDraft]:
    return [
        DRAFTS.questions[0].model_copy(
            update={"topic": topic, "question": f"Why {name}{topic}?"}
        )
        for name in names
    ]


def newest_topics(db: Session, url: str) -> list[str]:
    query = select(Question.topic).where(Question.session_id == UUID(url.split("/")[-1]))
    return sorted(db.scalars(query))


def test_practice_asks_four_questions_on_the_weak_topic(asha, llm, db: Session) -> None:
    drafts = ResumeQuestionDrafts(questions=on_topic("skills", "a", "b", "c", "d"))
    fake = llm(PARSED, drafts)
    old = finished(db, {"projects": 50, "skills": 49.9}, resume_id=UUID(add_resume(asha)))

    response = asha.post(f"{old}/practice")
    assert response.status_code == 202
    assert set(response.json()) == {"id", "status"}
    url = f"/api/sessions/{response.json()['id']}"
    body = asha.get(url).json()
    assert (body["status"], body["question_count"], body["practice"]) == ("ready", 4, True)
    assert asha.get(old).json()["practice"] is False
    assert newest_topics(db, url) == ["skills"] * 4

    prompt = fake.calls[-1].prompt
    assert "Use only these topics: skills\n" in prompt and "Old skills?" in prompt
    assert "SECRET" not in prompt and "PRIVATE-ANSWER" not in prompt


def test_practice_uses_the_three_weakest_topics_also_in_a_retry(
    asha, llm, db: Session
) -> None:
    llm(PARSED, LLMLimitError("limit"))
    scores = {"projects": 40, "skills": 10, "behavioral": 30, "experience": 20, "cs_fundamentals": 90}
    old = finished(db, scores, resume_id=UUID(add_resume(asha)))
    url = f"/api/sessions/{asha.post(f'{old}/practice').json()['id']}"
    assert asha.get(url).json()["status"] == "failed"

    # The scores no longer matter: the retry uses the saved topics.
    for answer in db.scalars(select(Answer)):
        answer.score = 100
    db.commit()
    fake = llm(DRAFTS)
    assert asha.post(f"{url}/retry").status_code == 202
    assert "Use only these topics: skills, experience, behavioral\n" in fake.calls[0].prompt
    assert newest_topics(db, url) == ["behavioral", "experience", "skills", "skills"]


def test_practice_without_enough_questions_says_so(asha, llm, db: Session) -> None:
    few = ResumeQuestionDrafts(questions=on_topic("skills", "a"))
    llm(PARSED, few, few)
    old = finished(db, {"skills": 0}, resume_id=UUID(add_resume(asha)))
    url = f"/api/sessions/{asha.post(f'{old}/practice').json()['id']}"
    assert asha.get(url).json()["error"] == tasks.NOT_ENOUGH_PRACTICE


def test_practice_errors(asha, new_user, llm, db: Session, no_background) -> None:
    llm(PARSED)
    resume_id = UUID(add_resume(asha))
    good = finished(db, {"skills": 50}, resume_id=resume_id)
    weak = finished(db, {"skills": 0}, resume_id=resume_id)
    assert result(asha.post(f"{good}/practice")) == (409, "NO_WEAK_TOPICS")
    ravi = new_user("ravi")
    assert result(ravi.post(f"{weak}/practice")) == (404, "SESSION_NOT_FOUND")

    interview = db.get(InterviewSession, UUID(weak.split("/")[-1]))
    for status in ("generating", "ready", "in_progress", "grading", "failed"):
        interview.status = status
        db.commit()
        assert result(asha.post(f"{weak}/practice")) == (409, "NOT_FINISHED")
    interview.status = "completed"
    db.commit()

    for _ in range(5):
        assert asha.post(f"{weak}/practice").status_code == 202
    assert result(asha.post(f"{weak}/practice")) == (429, "DAILY_LIMIT")

    asha.delete(f"/api/resumes/{resume_id}")
    assert result(asha.post(f"{weak}/practice")) == (409, "SOURCE_DELETED")
    assert result(asha.post(f"/api/sessions/{uuid4()}/practice")) == (404, "SESSION_NOT_FOUND")


def test_practice_needs_a_login(client: TestClient) -> None:
    response = client.post(f"/api/sessions/{uuid4()}/practice")
    assert result(response) == (401, "NOT_LOGGED_IN")


def test_deleted_resume_gives_a_clear_error(asha, llm) -> None:
    llm(PARSED, LLMLimitError("limit"))
    resume_id = add_resume(asha)
    url = f"/api/sessions/{create(asha, resume_id).json()['id']}"
    asha.delete(f"/api/resumes/{resume_id}")
    asha.post(f"{url}/retry")
    assert asha.get(url).json()["error"] == tasks.SOURCE_DELETED


@pytest.mark.parametrize("path", ["", "list"])
def test_stuck_work_fails_after_10_minutes(asha, llm, no_background, db, path) -> None:
    llm(PARSED)
    url = start(asha)

    def status() -> dict:
        return asha.get(url).json() if not path else asha.get("/api/sessions").json()[0]

    for minutes, expected in ((9.9, "generating"), (10.1, "failed")):
        get_interview(db).processing_started_at = datetime.now(UTC) - timedelta(minutes=minutes)
        db.commit()
        assert status()["status"] == expected
    assert status()["error"] == STUCK_MESSAGE
    assert asha.post(f"{url}/retry").status_code == 202
    assert status()["status"] == "generating"


def test_an_old_run_cannot_change_a_newer_one(asha, llm, no_background, db) -> None:
    llm(PARSED, DRAFTS, LLMLimitError("late"), marks(1, *FULL))
    url = start(asha)
    old = datetime.now(UTC) - timedelta(minutes=20)
    interview_id = get_interview(db).id
    tasks.run_question_making(interview_id, old)
    tasks.run_question_making(interview_id, old)  # fails late
    assert db.scalars(select(Question)).all() == []
    assert asha.get(url).json()["status"] == "generating"


# --- LLM usage ---


def test_every_llm_call_is_saved(asha, llm, db, open_session, monkeypatch) -> None:
    """Uses the real llm_for_user on top of a fake client."""
    real_llm_for_user = usage.llm_for_user
    fake = llm(PARSED, DRAFTS, marks(1, *HALF))

    def fake_client(on_call: Callable[[LLMCall], None]):
        class Client:
            def generate_json(self, prompt: str, schema: type, purpose: str):
                on_call(LLMCall(purpose, "test-model", 12, "ok"))
                return fake.generate_json(prompt, schema, purpose)

        return Client()

    monkeypatch.setattr(usage, "new_session", open_session)
    monkeypatch.setattr(usage, "get_llm_client", fake_client)
    for module in (tasks, resume_tasks):
        monkeypatch.setattr(module, "llm_for_user", real_llm_for_user)

    url = start(asha)
    answer_next(asha, url)
    asha.post(f"{url}/submit")

    interview = get_interview(db)
    rows = db.scalars(select(LLMUsage)).all()
    assert {(r.purpose, r.interview_id) for r in rows} == {
        ("parse_resume", None),
        ("make_questions", interview.id),
        ("grade_answers", interview.id),
    }
    assert {(r.user_id, r.model, r.tokens, r.status) for r in rows} == {
        (interview.user_id, "test-model", 12, "ok")
    }


def test_usage_error_does_not_lose_the_answer(open_session, monkeypatch) -> None:
    saved = []
    monkeypatch.setattr(usage, "new_session", open_session)
    monkeypatch.setattr(usage, "get_llm_client", lambda on_call: saved.append(on_call))
    usage.llm_for_user(uuid4())  # a user who does not exist any more
    saved[0](LLMCall("test", "m", None, "ok"))


# --- Ownership ---

REQUESTS = [
    ("GET", "", None),
    ("DELETE", "", None),
    ("GET", "/next", None),
    ("GET", "/questions/1", None),
    ("PUT", "/answers/{question}", {"text": "hacked"}),
    ("POST", "/submit", None),
    ("POST", "/retry", None),
]


def test_another_user_gets_404_and_changes_nothing(asha, new_user, llm) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    question = answer_next(asha, url)["question"]["id"]
    before = [asha.get(url).json(), asha.get(f"{url}/questions/1").json()]
    ravi = new_user("ravi")

    for method, path, body in REQUESTS:
        path = path.format(question=question)
        response = ravi.request(method, url + path, json=body)
        assert result(response) == (404, "SESSION_NOT_FOUND"), path
    assert ravi.get("/api/sessions").json() == []
    assert [asha.get(url).json(), asha.get(f"{url}/questions/1").json()] == before


def test_every_endpoint_needs_a_login(client: TestClient) -> None:
    url = f"/api/sessions/{uuid4()}"
    not_logged_in = (401, "NOT_LOGGED_IN")
    assert result(client.get("/api/sessions")) == not_logged_in
    assert result(create(client, str(uuid4()))) == not_logged_in
    for method, path, body in REQUESTS:
        response = client.request(method, url + path.format(question=uuid4()), json=body)
        assert result(response) == not_logged_in, path


def test_delete(asha, llm, db: Session) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    answer_next(asha, url)
    assert asha.delete(url).status_code == 204
    assert result(asha.get(url)) == (404, "SESSION_NOT_FOUND")
    assert db.scalars(select(Question)).all() == []
