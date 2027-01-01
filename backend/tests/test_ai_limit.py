from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.llm.limits import check_ai_limit
from app.models import InterviewSession, LLMUsage, Repo, Resume, User
from tests.test_database import new_repo, new_user
from tests.test_interview_api import (
    DRAFTS,
    FULL,
    add_resume,
    answer_all,
    create,
    finished,
    marks,
)
from tests.test_repo_api import LINK, Work, work  # noqa: F401
from tests.test_resume import PARSED
from tests.test_resume_api import result, upload

AI_LIMIT = (429, "AI_LIMIT")


@pytest.fixture(autouse=True)
def limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "ai_requests_per_day", 50)
    monkeypatch.setattr(get_settings(), "embedding_requests_per_day", 90)


def use_up(db: Session, requests: int, purpose: str = "grade", hours: int = 0) -> None:
    """Requests of somebody else: the limit is for the whole app."""
    user = db.scalar(select(User).where(User.username == "ravi"))
    db.add(
        LLMUsage(
            user_id=(user or new_user(db, "ravi")).id, purpose=purpose, model="m",
            status="ok", requests=requests,
            created_at=datetime.now(UTC) - timedelta(hours=hours),
        )
    )  # fmt: skip
    db.commit()


def is_open(db: Session, **options: bool) -> bool:
    try:
        check_ai_limit(db, **options)
    except AppError as error:
        assert (error.status, error.code) == AI_LIMIT
        return False
    return True


def test_requests_of_the_last_24_hours_are_added_up(db: Session) -> None:
    assert is_open(db)
    use_up(db, 1000, hours=25)
    use_up(db, 49)
    assert is_open(db)
    use_up(db, 1)
    assert not is_open(db) and not is_open(db, embeddings=True)


def test_deleting_an_account_does_not_reset_the_limit(db: Session) -> None:
    use_up(db, 50)
    db.delete(db.scalars(select(User).where(User.username == "ravi")).one())
    db.commit()
    assert not is_open(db)


def test_embeddings_have_their_own_limit(db: Session) -> None:
    use_up(db, 89, "embed_chunks")
    assert is_open(db, embeddings=True)
    use_up(db, 1, "embed_query")
    assert not is_open(db, embeddings=True)
    assert is_open(db)


def test_no_new_ai_work_starts_at_the_limit(
    asha: TestClient, llm, work: Work, db: Session  # noqa: F811
) -> None:
    fake = llm(PARSED)
    resume_id = add_resume(asha)
    weak = finished(db, {"skills": 0}, resume_id=UUID(resume_id))
    failed = finished(db, {"skills": 0}, resume_id=UUID(resume_id))
    db.get(InterviewSession, UUID(failed.split("/")[-1])).status = "failed"
    owner = db.scalars(select(User).where(User.username == "asha")).one()
    bad_resume = Resume(user_id=owner.id, file_name="b.pdf", raw_text="x", status="failed")
    bad_repo = new_repo(db, owner, status="failed")
    db.add(bad_resume)
    db.commit()
    use_up(db, 50)

    blocked = [
        upload(asha),
        asha.post(f"/api/resumes/{bad_resume.id}/retry"),
        asha.post("/api/repos", json={"url": LINK}),
        asha.post(f"/api/repos/{bad_repo.id}/retry"),
        create(asha, resume_id),
        asha.post(f"{weak}/practice"),
        asha.post(f"{failed}/retry"),
    ]
    assert [result(response) for response in blocked] == [AI_LIMIT] * 7
    assert "try again later" in blocked[0].json()["error"]["message"]
    assert len(fake.calls) == 1 and work.github.downloads == 0
    db.expire_all()
    assert (bad_resume.status, bad_repo.status) == ("failed", "failed")
    assert len(db.scalars(select(Resume)).all()) == 2


def test_only_repos_need_embeddings(asha, llm, work: Work, db: Session) -> None:  # noqa: F811
    llm(PARSED, DRAFTS)
    use_up(db, 90, "embed_chunks")
    assert create(asha, add_resume(asha)).status_code == 202
    assert result(asha.post("/api/repos", json={"url": LINK})) == AI_LIMIT


def test_a_repo_that_is_ready_still_opens(asha, work: Work, db: Session) -> None:  # noqa: F811
    first = asha.post("/api/repos", json={"url": LINK}).json()
    use_up(db, 50)
    again = asha.post("/api/repos", json={"url": LINK})
    assert again.status_code == 202
    assert again.json() == {"id": first["id"], "status": "ready"}
    assert len(db.scalars(select(Repo)).all()) == 1


def test_answers_can_be_saved_and_submitted_at_the_limit(asha, llm, db: Session) -> None:
    llm(PARSED, DRAFTS, marks(4, *FULL), marks(2, *FULL))
    url = f"/api/sessions/{create(asha, add_resume(asha)).json()['id']}"
    use_up(db, 50)
    answer_all(asha, url)
    assert asha.post(f"{url}/submit").status_code == 202
    assert asha.get(url).json()["score"] == 100
