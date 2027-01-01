"""Password reset, and deleting an account."""

import json
import logging
import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.auth import password_reset
from app.auth.limiter import ResetLimiter
from app.core.config import get_settings
from app.core.database import Base
from app.core.email import API_URL, EmailError, send_email
from app.models import LLMUsage, PasswordReset, User
from tests.test_auth import PASSWORD, code, login, signup
from tests.test_database import everything_for, row_counts

NEW_PASSWORD = "a new password"


@pytest.fixture
def inbox(open_session, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    """Every sent email: to, subject, text."""
    emails: list[tuple[str, str, str]] = []
    monkeypatch.setattr(get_settings(), "brevo_api_key", SecretStr("PRIVATE-KEY"))
    monkeypatch.setattr(get_settings(), "email_from", "hello@example.com")
    monkeypatch.setattr(password_reset, "new_session", open_session)
    monkeypatch.setattr(password_reset, "send_email", lambda *email: emails.append(email))
    return emails


def forgot(client, email: str = "asha@example.com"):
    return client.post("/api/auth/forgot-password", json={"email": email})


def reset(client, token: str, password: str = NEW_PASSWORD):
    body = {"token": token, "password": password}
    return client.post("/api/auth/reset-password", json=body)


def token_in(email: tuple[str, str, str]) -> str:
    link = re.search(r"http://localhost:5173/reset-password#token=([\w-]+)\n", email[2])
    assert link
    return link[1]


def is_refused(response) -> bool:
    return (response.status_code, code(response)) == (400, "RESET_LINK_INVALID")


# --- Password reset ---


def test_reset_changes_the_password_and_ends_old_logins(new_client, inbox) -> None:
    client, other_computer = new_client(), new_client()
    signup(client)
    login(other_computer)
    assert forgot(client, "Asha@Example.com").status_code == 202
    assert inbox[0][0] == "asha@example.com"
    assert "Your username is asha." in inbox[0][2]

    response = reset(client, token_in(inbox[0]))
    assert (response.status_code, response.content) == (204, b"")
    for browser in (client, other_computer):
        assert browser.get("/api/auth/me").status_code == 401
    assert login(client).status_code == 401
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_a_link_works_only_once(client, inbox) -> None:
    signup(client)
    forgot(client)
    token = token_in(inbox[0])
    assert reset(client, token).status_code == 204
    assert is_refused(reset(client, token, "another password"))
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_a_reset_closes_all_other_links_of_this_user(new_client, inbox) -> None:
    client = new_client()
    signup(client)
    signup(new_client(), username="ravi", email="ravi@example.com")
    forgot(client)
    forgot(client)
    forgot(client, "ravi@example.com")
    first, second, ravi = map(token_in, inbox)
    # An earlier link still works, so a stranger cannot break it with new requests.
    assert reset(client, first).status_code == 204
    assert is_refused(reset(client, second))
    assert reset(client, ravi).status_code == 204


def test_a_link_ends_after_30_minutes(client, db: Session, inbox) -> None:
    signup(client)
    forgot(client)
    left = db.scalars(select(PasswordReset)).one().expires_at - datetime.now(UTC)
    assert timedelta(minutes=29) < left <= timedelta(minutes=30)

    db.execute(update(PasswordReset).values(expires_at=datetime.now(UTC)))
    db.commit()
    assert is_refused(reset(client, token_in(inbox[0])))
    assert login(client).status_code == 200
    # Old rows do not pile up.
    forgot(client)
    assert db.scalar(select(func.count()).select_from(PasswordReset)) == 1


@pytest.mark.parametrize("token", ["", "nonsense", "\u0000", "\ud800"])
def test_a_made_up_token_does_not_work(client, token: str) -> None:
    signup(client)
    body = json.dumps({"token": token, "password": NEW_PASSWORD})
    headers = {"Content-Type": "application/json"}
    response = client.post("/api/auth/reset-password", content=body, headers=headers)
    assert response.status_code in (400, 422)
    assert login(client).status_code == 200


def test_a_short_password_does_not_use_up_the_link(client, inbox) -> None:
    signup(client)
    forgot(client)
    response = reset(client, token_in(inbox[0]), "short")
    assert (response.status_code, code(response)) == (422, "INVALID_INPUT")
    assert reset(client, token_in(inbox[0])).status_code == 204


def test_known_and_unknown_emails_get_the_same_reply(client, inbox) -> None:
    signup(client)
    for _ in range(3):
        known, unknown = forgot(client), forgot(client, "nobody@example.com")
        assert known.status_code == unknown.status_code == 202
        assert known.content == unknown.content
        assert known.headers == unknown.headers
    # The limit must not give it away either.
    known, unknown = forgot(client), forgot(client, "nobody@example.com")
    assert (known.status_code, code(known)) == (429, "TOO_MANY_RESETS")
    assert known.json() == unknown.json()
    assert [email[0] for email in inbox] == ["asha@example.com"] * 3


def test_one_address_can_ask_ten_times_an_hour() -> None:
    now = [0.0]
    limiter = ResetLimiter(clock=lambda: now[0])
    asked = [limiter.start(f"user{n}@example.com", "ip") for n in range(11)]
    assert asked == [True] * 10 + [False]
    assert limiter.start("other@example.com", "other ip")
    now[0] = 60 * 60
    assert limiter.start("user0@example.com", "ip")


def test_only_the_hash_is_stored_and_nothing_is_logged(
    client, db: Session, inbox, monkeypatch, caplog
) -> None:
    def broken(*email: str) -> None:
        inbox.append(email)
        raise EmailError("Brevo refused the email (HTTP 401).")

    monkeypatch.setattr(password_reset, "send_email", broken)
    caplog.set_level(logging.DEBUG)
    signup(client)
    assert forgot(client).status_code == 202
    token = token_in(inbox[0])
    assert token not in str(vars(db.scalars(select(PasswordReset)).one()))
    reset(client, token)
    assert "was not sent: Brevo refused" in caplog.text
    for private in (token, NEW_PASSWORD, "asha@example.com"):
        assert private not in caplog.text


def test_reset_lets_a_locked_out_user_in(client, inbox) -> None:
    signup(client)
    for _ in range(5):
        login(client, password="wrong password")
    assert login(client).status_code == 429
    forgot(client)
    reset(client, token_in(inbox[0]))
    assert login(client, password=NEW_PASSWORD).status_code == 200


def test_says_so_when_emails_are_not_set_up(client) -> None:
    response = forgot(client)
    assert (response.status_code, code(response)) == (503, "EMAIL_NOT_SET_UP")


# --- Sending ---


def test_the_email_goes_to_brevo(inbox) -> None:
    requests = []

    def brevo(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(201, json={"messageId": "1"})

    send_email("asha@example.com", "Hi", "Text", httpx.MockTransport(brevo))
    assert str(requests[0].url) == API_URL
    assert requests[0].headers["api-key"] == "PRIVATE-KEY"
    assert json.loads(requests[0].content) == {
        "sender": {"name": "PrepLens", "email": "hello@example.com"},
        "to": [{"email": "asha@example.com"}],
        "subject": "Hi",
        "textContent": "Text",
    }


@pytest.mark.parametrize("offline", [True, False])
def test_email_errors_hold_no_private_data(inbox, offline: bool) -> None:
    def brevo(request: httpx.Request) -> httpx.Response:
        if offline:
            raise httpx.ConnectError("PRIVATE")
        return httpx.Response(400, json={"message": "PRIVATE"})

    with pytest.raises(EmailError) as caught:
        send_email("asha@example.com", "Hi", "Text", httpx.MockTransport(brevo))
    assert "PRIVATE" not in str(caught.value)
    assert "asha" not in str(caught.value)


# --- Deleting the account ---


def test_deleting_the_account_leaves_no_rows_of_the_user(new_client, db: Session) -> None:
    client, other_computer, ravi = new_client(), new_client(), new_client()
    signup(ravi, username="ravi", email="ravi@example.com")
    everything_for(db, db.scalars(select(User).where(User.username == "ravi")).one())
    db.commit()
    only_ravi = row_counts(db)

    signup(client)
    login(other_computer)
    asha = db.scalars(select(User).where(User.username == "asha")).one()
    asha_id = asha.id
    everything_for(db, asha)
    db.commit()

    response = client.delete("/api/auth/me")
    assert response.status_code == 204
    assert 'preplens_login=""' in response.headers["set-cookie"]
    for browser in (client, other_computer):
        assert browser.get("/api/auth/me").status_code == 401

    db.expire_all()
    # What is left of the AI calls is a number without a user.
    assert row_counts(db) == only_ravi | {"llm_usage": only_ravi["llm_usage"] + 1}
    for table in Base.metadata.tables.values():
        column = {"users": "id"}.get(table.name, "user_id")
        if column in table.c:
            query = select(func.count()).where(table.c[column] == asha_id)
            assert db.scalar(query) == 0, table.name
    assert db.scalar(select(func.count()).where(LLMUsage.user_id.is_(None))) == 1

    assert ravi.get("/api/auth/me").status_code == 200
    assert login(client, password=PASSWORD).status_code == 401
    assert signup(client).status_code == 201  # the name and email are free again


def test_deleting_needs_a_login_and_our_website(client) -> None:
    assert client.delete("/api/auth/me").status_code == 401
    signup(client)
    client.headers["origin"] = "https://evil.example"
    assert client.delete("/api/auth/me").status_code == 403
    client.headers["origin"] = "http://localhost:5173"
    assert client.get("/api/auth/me").status_code == 200
