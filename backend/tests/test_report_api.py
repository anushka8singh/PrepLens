from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.interview.grading import GradingReply
from app.llm.errors import LLMLimitError
from app.models import Answer, InterviewSession, Question
from tests.test_interview_api import (
    DRAFTS,
    FULL,
    HALF,
    add_resume,
    answer_all,
    answer_next,
    create,
    get_interview,
    marks,
    start,
)
from tests.test_resume import PARSED
from tests.test_resume_api import result

NONE = ("missing", "missing", "missing")
NOT_READY = (409, "REPORT_NOT_READY")


def graded(*rows: tuple[str, ...]) -> list[GradingReply]:
    """One status row per answer, split into groups of 4 like the real grading."""
    replies = []
    for first in range(0, len(rows), 4):
        reply = GradingReply(answers=[])
        for number, row in enumerate(rows[first : first + 4], start=1):
            [answer] = marks(1, *row).answers
            reply.answers.append(answer.model_copy(update={"answer_number": number}))
        replies.append(reply)
    return replies


def finish(client: TestClient, url: str) -> dict:
    answer_all(client, url)
    client.post(f"{url}/submit")
    return client.get(f"{url}/report").json()


def test_report(asha, llm, db: Session) -> None:
    # Positions 1 to 6: one question for each of the 5 topics, then projects again.
    fake = llm(PARSED, DRAFTS, *graded(FULL, NONE, HALF, HALF, FULL, HALF))
    url = start(asha)
    topics = list(db.scalars(select(Question.topic).order_by(Question.position)))
    assert topics == [
        "projects", "experience", "skills", "cs_fundamentals", "behavioral", "projects",
    ]  # fmt: skip
    report = finish(asha, url)
    calls = len(fake.calls)

    assert report["score"] == pytest.approx((100 + 0 + 50 + 50 + 100 + 50) / 6)
    assert report["score"] == asha.get(url).json()["score"]
    assert report["topic_scores"] == {
        "projects": 75, "experience": 0, "skills": 50, "cs_fundamentals": 50, "behavioral": 100,
    }  # fmt: skip
    assert report["weak_topics"] == ["experience"]
    assert report["submitted_at"] and report["type"] == "resume"

    assert [q["position"] for q in report["questions"]] == [1, 2, 3, 4, 5, 6]
    third = report["questions"][2]
    assert (third["answer"], third["score"], third["feedback"]) == ("my answer", 50, "Good.")
    assert [(p["status"], p["point"]) for p in third["points"]] == [
        ("covered", "SECRET-POINT 0"),
        ("partial", "SECRET-POINT 1"),
        ("missing", "SECRET-POINT 2"),
    ]
    assert third["points"][0]["quote"] == "my answer"
    assert third["sample_answer"] == "SECRET-SAMPLE"
    assert third["source"] == {"line": "Python, FastAPI, PostgreSQL, Docker"}
    assert third["disputed"] is False

    asha.get("/api/stats/topics")
    assert len(fake.calls) == calls


def test_report_of_a_skipped_interview(asha, llm) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    asha.get(f"{url}/next")
    asha.post(f"{url}/submit")
    report = asha.get(f"{url}/report").json()
    assert report["score"] == 0
    assert len(report["weak_topics"]) == 5
    assert report["questions"][0]["answer"] == ""


def test_report_survives_deleting_the_resume(asha, llm) -> None:
    llm(PARSED, DRAFTS, *graded(*[FULL] * 6))
    resume_id = add_resume(asha)
    url = f"/api/sessions/{create(asha, resume_id).json()['id']}"
    report = finish(asha, url)
    asha.delete(f"/api/resumes/{resume_id}")
    assert asha.get(f"{url}/report").json() == report


@pytest.mark.parametrize("status", ["generating", "ready", "in_progress", "grading", "failed"])
def test_nothing_is_shown_before_the_interview_is_completed(
    asha, llm, db: Session, status: str
) -> None:
    llm(PARSED, DRAFTS)
    url = start(asha)
    answer_next(asha, url)
    answer = db.scalars(select(Answer)).one()
    answer.score = 10  # graded, but the others are not
    get_interview(db).status = status
    db.commit()

    responses = [asha.get(f"{url}/report"), asha.post(f"/api/answers/{answer.id}/dispute")]
    assert [result(response) for response in responses] == [NOT_READY] * 2
    assert "SECRET" not in responses[0].text
    assert asha.get("/api/stats/topics").json() == []


# --- Dispute ---


def test_dispute(asha, llm) -> None:
    llm(PARSED, DRAFTS, *graded(*[HALF] * 6))
    url = start(asha)
    before = finish(asha, url)
    path = f"/api/answers/{before['questions'][1]['answer_id']}/dispute"
    for _ in range(2):  # a second click is fine
        assert asha.post(path).status_code == 204

    after = asha.get(f"{url}/report").json()
    assert [q["disputed"] for q in after["questions"]] == [False, True] + [False] * 4
    assert after["score"] == before["score"]


# --- Statistics ---


def test_topic_stats_over_all_finished_interviews(asha, new_user, llm) -> None:
    llm(
        PARSED, DRAFTS, *graded(FULL, NONE, HALF, HALF, FULL, HALF),
        PARSED, DRAFTS, *graded(NONE, HALF, HALF, FULL, FULL, NONE),
        PARSED, LLMLimitError("limit"),
        PARSED, DRAFTS, *graded(*[NONE] * 6),
    )  # fmt: skip
    assert asha.get("/api/stats/topics").json() == []
    for _ in range(2):
        finish(asha, start(asha))
    start(asha)  # fails, so it does not count
    ravi = new_user("ravi")
    finish(ravi, start(ravi))

    rows = asha.get("/api/stats/topics").json()
    assert [tuple(row.values()) for row in rows] == [
        ("experience", 25, 2, True),
        ("projects", 37.5, 4, True),
        ("skills", 50, 2, False),
        ("cs_fundamentals", 75, 2, False),
        ("behavioral", 100, 2, False),
    ]
    assert list(rows[0]) == ["topic", "score", "question_count", "weak"]
    assert all(row["score"] == 0 for row in ravi.get("/api/stats/topics").json())


# --- Ownership ---


def test_another_user_gets_404_and_changes_nothing(asha, new_user, llm, db) -> None:
    llm(PARSED, DRAFTS, *graded(*[FULL] * 6))
    url = start(asha)
    report = finish(asha, url)
    ravi = new_user("ravi")

    for answer_id in (report["questions"][0]["answer_id"], uuid4()):
        response = ravi.post(f"/api/answers/{answer_id}/dispute")
        assert result(response) == (404, "ANSWER_NOT_FOUND")
    assert result(ravi.get(f"{url}/report")) == (404, "SESSION_NOT_FOUND")
    assert ravi.get("/api/stats/topics").json() == []
    assert asha.get(f"{url}/report").json() == report
    assert db.scalars(select(InterviewSession)).one().status == "completed"


def test_every_endpoint_needs_a_login(client: TestClient) -> None:
    for method, path in (
        ("GET", f"/api/sessions/{uuid4()}/report"),
        ("POST", f"/api/answers/{uuid4()}/dispute"),
        ("GET", "/api/stats/topics"),
    ):
        assert result(client.request(method, path)) == (401, "NOT_LOGGED_IN")
