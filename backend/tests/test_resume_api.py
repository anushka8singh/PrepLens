from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest import resume_tasks
from app.llm.errors import LLMConfigError, LLMLimitError
from app.llm.fake import FakeLLMClient
from app.llm.schemas import ParsedResume
from app.models import InterviewSession, Resume
from tests.test_resume import PARSED, make_pdf

NOT_FOUND = (404, "RESUME_NOT_FOUND")


@pytest.fixture
def llm(open_session: Callable[[], Session], monkeypatch: pytest.MonkeyPatch):
    """Queue what the LLM answers in the background: llm(PARSED, some_error)."""
    monkeypatch.setattr(resume_tasks, "new_session", open_session)

    def use(*replies: ParsedResume | Exception) -> FakeLLMClient:
        fake = FakeLLMClient(*replies)
        monkeypatch.setattr(resume_tasks, "get_llm_client", lambda: fake)
        return fake

    return use


@pytest.fixture
def new_user(new_client: Callable[[], TestClient]) -> Callable[[str], TestClient]:
    def sign_up(name: str) -> TestClient:
        client = new_client()
        body = {"username": name, "email": f"{name}@example.com", "password": "12345678"}
        assert client.post("/api/auth/signup", json=body).status_code == 201
        return client

    return sign_up


@pytest.fixture
def asha(new_user: Callable[[str], TestClient]) -> TestClient:
    return new_user("asha")


def upload(client: TestClient, pdf: bytes | None = None, name: str = "cv.pdf"):
    files = {"file": (name, make_pdf() if pdf is None else pdf, "application/pdf")}
    return client.post("/api/resumes", files=files)


def result(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def make_stuck(db: Session, minutes: float) -> Resume:
    """Put the only resume back to work that started some minutes ago."""
    resume = db.scalars(select(Resume)).one()
    resume.status, resume.parsed, resume.error = "processing", None, None
    resume.processing_started_at = datetime.now(UTC) - timedelta(minutes=minutes)
    db.commit()
    return resume


# --- Upload and status ---


def test_upload_returns_202_and_the_resume_becomes_ready(
    asha: TestClient, llm: Callable, db: Session
) -> None:
    fake = llm(PARSED)
    response = upload(asha)

    assert response.status_code == 202
    assert set(response.json()) == {"id", "status"}
    assert response.json()["status"] == "processing"

    body = asha.get(f"/api/resumes/{response.json()['id']}").json()
    assert set(body) == {"id", "status", "file_name", "created_at", "parsed", "error"}
    assert (body["status"], body["file_name"], body["error"]) == ("ready", "cv.pdf", None)
    assert ParsedResume(**body["parsed"]) == PARSED

    assert "98765" not in fake.calls[0].prompt
    saved = db.scalars(select(Resume)).one()
    assert "Library App" in saved.raw_text
    for private in ("%PDF", "Asha", "98765", "gmail", "MG Road", "linkedin"):
        assert private not in str(vars(saved))


@pytest.mark.parametrize(
    ("pdf", "expected"),
    [
        (b"\x89PNG not a pdf", (422, "RESUME_NOT_PDF")),
        (make_pdf("Short"), (422, "RESUME_NO_TEXT")),
        (b"%PDF-" + b"x" * (5 * 1024 * 1024), (422, "RESUME_TOO_LARGE")),
        (b"%PDF-" + b"x" * (6 * 1024 * 1024), (413, "CONTENT_TOO_LARGE")),
    ],
)
def test_bad_file_is_refused_and_nothing_is_saved(
    asha: TestClient, db: Session, pdf: bytes, expected: tuple
) -> None:
    assert result(upload(asha, pdf)) == expected
    assert db.scalars(select(Resume)).all() == []


def test_large_body_without_a_length_is_refused(asha: TestClient) -> None:
    def chunks():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a"\r\n\r\n'
        for _ in range(7):
            yield b"x" * 1024 * 1024

    response = asha.post(
        "/api/resumes",
        content=chunks(),
        headers={"Content-Type": "multipart/form-data; boundary=x"},
    )
    assert result(response) == (413, "CONTENT_TOO_LARGE")


@pytest.mark.parametrize(
    ("name", "saved"),
    [("C:\\Users\\me\\my cv.pdf", "my cv.pdf"), ("../../cv.pdf", "cv.pdf"), ("a/", "resume.pdf")],
)
def test_file_name_is_cleaned(asha, llm, name: str, saved: str) -> None:
    llm(PARSED)
    resume_id = upload(asha, name=name).json()["id"]
    assert asha.get(f"/api/resumes/{resume_id}").json()["file_name"] == saved


# --- Failure and retry ---


def test_failure_then_retry_without_the_pdf(asha: TestClient, llm: Callable) -> None:
    fake = llm(LLMLimitError("HTTP 429"), PARSED)
    url = f"/api/resumes/{upload(asha).json()['id']}"

    failed = asha.get(url).json()
    assert (failed["status"], failed["error"]) == ("failed", resume_tasks.LIMIT_MESSAGE)

    retry = asha.post(f"{url}/retry")
    assert (retry.status_code, retry.json()["status"]) == (202, "processing")
    ready = asha.get(url).json()
    assert (ready["status"], ready["error"]) == ("ready", None)
    assert fake.calls[0].prompt == fake.calls[1].prompt

    assert result(asha.post(f"{url}/retry")) == (409, "CANNOT_RETRY")


@pytest.mark.parametrize("error", [LLMConfigError("secret key"), RuntimeError("PRIVATE")])
def test_error_details_stay_private(asha, llm, caplog, error: Exception) -> None:
    llm(error)
    body = asha.get(f"/api/resumes/{upload(asha).json()['id']}").json()
    assert (body["status"], body["error"]) == ("failed", resume_tasks.FAILED_MESSAGE)
    assert type(error).__name__ in caplog.text
    assert str(error) not in caplog.text


def test_stuck_work_fails_after_10_minutes(asha, llm, db: Session) -> None:
    llm(PARSED, PARSED)
    url = f"/api/resumes/{upload(asha).json()['id']}"

    make_stuck(db, minutes=9.9)
    assert asha.get(url).json()["status"] == "processing"
    assert result(asha.post(f"{url}/retry")) == (409, "CANNOT_RETRY")

    make_stuck(db, minutes=10.1)
    body = asha.get(url).json()
    assert (body["status"], body["error"]) == ("failed", resume_tasks.STUCK_MESSAGE)

    # Retry works on stuck work even if nobody asked for its status first.
    make_stuck(db, minutes=10.1)
    assert asha.post(f"{url}/retry").status_code == 202
    assert asha.get(url).json()["status"] == "ready"


def test_an_old_run_cannot_overwrite_a_newer_one(asha, llm, db: Session) -> None:
    llm(PARSED, LLMLimitError("late"))
    url = f"/api/resumes/{upload(asha).json()['id']}"
    resume = make_stuck(db, minutes=1)

    resume_tasks.run_parsing(resume.id, datetime.now(UTC) - timedelta(minutes=20))
    assert asha.get(url).json()["status"] == "processing"


def test_resume_deleted_during_parsing(llm: Callable) -> None:
    fake = llm()
    resume_tasks.run_parsing(uuid4(), datetime.now(UTC))
    assert fake.calls == []


# --- Corrections and delete ---


def test_patch_changes_only_the_given_parts(asha, llm) -> None:
    llm(PARSED)
    url = f"/api/resumes/{upload(asha).json()['id']}"

    response = asha.patch(url, json={"skills": ["Go", "Rust"]})
    assert response.status_code == 200
    assert response.json() == asha.get(url).json()
    parsed = ParsedResume(**response.json()["parsed"])
    assert parsed == PARSED.model_copy(update={"skills": ["Go", "Rust"]})


@pytest.mark.parametrize(
    "body",
    [
        {"skills": "Python"},
        {"projects": [{"name": "no other fields"}]},
        {"skills": ["x" * 20_001]},
        {"skills": ["bad\u0000"]},
        {"raw_text": "x"},
    ],
)
def test_patch_rejects_bad_input(asha, llm, body: dict) -> None:
    llm(PARSED)
    resume_id = upload(asha).json()["id"]
    response = asha.patch(f"/api/resumes/{resume_id}", json=body)
    assert result(response) == (422, "INVALID_INPUT")


def test_patch_needs_a_ready_resume(asha, llm) -> None:
    llm(LLMLimitError("limit"))
    resume_id = upload(asha).json()["id"]
    response = asha.patch(f"/api/resumes/{resume_id}", json={"skills": []})
    assert result(response) == (409, "RESUME_NOT_READY")


def test_delete_keeps_the_interview(asha, llm, db: Session) -> None:
    llm(PARSED)
    url = f"/api/resumes/{upload(asha).json()['id']}"
    resume = db.scalars(select(Resume)).one()
    db.add(
        InterviewSession(
            user_id=resume.user_id, type="resume", resume_id=resume.id, question_count=7
        )
    )
    db.commit()

    assert asha.delete(url).status_code == 204
    assert result(asha.get(url)) == NOT_FOUND
    db.expire_all()
    assert db.scalars(select(InterviewSession)).one().resume_id is None


# --- Ownership ---

REQUESTS = [
    ("GET", "", None),
    ("PATCH", "", {"skills": ["hacked"]}),
    ("POST", "/retry", None),
    ("DELETE", "", None),
]


@pytest.mark.parametrize(("method", "path", "body"), REQUESTS)
def test_another_user_gets_404_and_changes_nothing(
    asha, new_user, llm, method: str, path: str, body: dict | None
) -> None:
    llm(LLMLimitError("limit") if path else PARSED)
    url = f"/api/resumes/{upload(asha).json()['id']}"
    before = asha.get(url).json()

    ravi = new_user("ravi")
    response = ravi.request(method, url + path, json=body)
    missing = ravi.request(method, f"/api/resumes/{uuid4()}{path}", json=body)

    assert result(response) == NOT_FOUND
    assert response.json() == missing.json()
    assert asha.get(url).json() == before


@pytest.mark.parametrize(("method", "path", "body"), REQUESTS)
def test_every_endpoint_needs_a_login(client, method, path, body) -> None:
    response = client.request(method, f"/api/resumes/{uuid4()}{path}", json=body)
    assert result(response) == (401, "NOT_LOGGED_IN")


def test_upload_needs_a_login(client: TestClient) -> None:
    assert result(upload(client)) == (401, "NOT_LOGGED_IN")
