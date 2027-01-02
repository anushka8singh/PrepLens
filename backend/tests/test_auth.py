import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import COOKIE_NAME
from app.auth.limiter import LoginLimiter, SignupLimiter
from app.core import security
from app.core.client_ip import client_ip
from app.core.config import get_settings
from app.core.database import get_db
from app.main import app, docs_urls
from app.models import User

PASSWORD = "correct horse"
ASHA = {"username": "asha", "email": "asha@example.com", "password": PASSWORD}


def signup(client: TestClient, **changes: str):
    return client.post("/api/auth/signup", json=ASHA | changes)


def login(client: TestClient, username: str = "asha", password: str = PASSWORD):
    body = {"username": username, "password": password}
    return client.post("/api/auth/login", json=body)


def code(response) -> str:
    """Check the shape of the common error format and return the code."""
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    return body["error"]["code"]


# --- Signup ---


def test_signup_logs_in_and_stores_only_a_hash(client: TestClient, db: Session) -> None:
    response = signup(client)

    assert response.status_code == 201
    assert set(response.json()) == {"id", "username", "email"}
    assert client.get("/api/auth/me").json() == response.json()

    user = db.scalars(select(User)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in str(vars(user))


def test_username_and_email_ignore_case(client: TestClient) -> None:
    signup(client)
    assert code(signup(client, username="ASHA", email="b@example.com")) == "USERNAME_TAKEN"
    taken = signup(client, username="asha2", email="Asha@Example.com")
    assert (taken.status_code, code(taken)) == (409, "EMAIL_TAKEN")
    assert login(client, " Asha ").status_code == 200


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"password": "1234567"}, "password"),
        ({"password": "x" * 129}, "password"),
        ({"username": "ab"}, "username"),
        ({"username": "asha rao"}, "username"),
        ({"username": "asha\u0000"}, "username"),
        ({"email": "not-an-email"}, "email"),
    ],
)
def test_signup_rejects_bad_input(client: TestClient, changes: dict, field: str) -> None:
    response = signup(client, **changes)
    assert (response.status_code, code(response)) == (422, "INVALID_INPUT")
    assert response.json()["error"]["message"].startswith(f"{field}: ")
    assert PASSWORD not in response.text


def test_password_of_8_characters_is_enough(client: TestClient) -> None:
    assert signup(client, password="12345678").status_code == 201


# --- Login ---


def test_login_cookie(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    signup(client)
    cookie = login(client).headers["set-cookie"]
    for part in ("HttpOnly", "SameSite=lax", "Max-Age=604800", "Path=/"):
        assert part in cookie
    assert "Secure" not in cookie

    monkeypatch.setattr(get_settings(), "app_env", "production")
    assert "Secure" in login(client).headers["set-cookie"]


def test_unknown_user_and_wrong_password_look_the_same(client: TestClient) -> None:
    signup(client)
    client.cookies.clear()
    wrong = login(client, password="wrong password")
    unknown = login(client, "nobody")
    odd = login(client, "no\u0000body")

    assert wrong.status_code == unknown.status_code == odd.status_code == 401
    assert wrong.json() == unknown.json() == odd.json()
    assert wrong.json()["error"]["message"] == "Username or password is incorrect."
    assert "set-cookie" not in wrong.headers


def test_unknown_user_costs_a_password_check(monkeypatch: pytest.MonkeyPatch) -> None:
    checked = []
    hasher = security.PasswordHasher()

    class Spy:
        hash = hasher.hash

        def verify(self, password_hash: str, password: str) -> bool:
            checked.append(password)
            return hasher.verify(password_hash, password)

    monkeypatch.setattr(security, "_hasher", Spy())
    assert security.verify_password("anything", None) is False
    assert security.verify_password("nobody has this password", None) is False
    assert len(checked) == 2


@pytest.mark.parametrize("username", ["asha", "nobody"])
def test_five_failed_logins_then_wait(client: TestClient, username: str) -> None:
    signup(client)
    for _ in range(5):
        assert login(client, username, "wrong password").status_code == 401

    blocked = login(client, username.upper())  # even with the right password
    assert (blocked.status_code, code(blocked)) == (429, "TOO_MANY_LOGINS")
    assert login(client, "someone_else").status_code == 401


def test_a_good_login_clears_the_failures(client: TestClient) -> None:
    signup(client)
    for _ in range(2):
        for _ in range(4):
            assert login(client, password="wrong password").status_code == 401
        assert login(client).status_code == 200


def test_limit_ends_after_15_minutes_and_memory_is_freed() -> None:
    now = [0.0]
    limiter = LoginLimiter(clock=lambda: now[0])
    assert [limiter.start("asha", "ip1") for _ in range(6)] == [True] * 5 + [False]
    now[0] = 15 * 60 - 1
    assert not limiter.start("asha", "ip1")
    now[0] = 15 * 60
    assert limiter.start("ravi", "ip1")
    assert set(limiter._attempts) == {"ravi", ("ravi", "ip1")}
    assert limiter.start("asha", "ip1")


def test_a_username_also_has_a_limit_over_all_addresses() -> None:
    limiter = LoginLimiter()
    # Blocked attempts do not count, so one address adds only 5 of the 30.
    allowed = [limiter.start("asha", f"ip{n}") for n in range(6) for _ in range(9)]
    assert allowed == ([True] * 5 + [False] * 4) * 6
    assert not limiter.start("asha", "new ip")
    assert limiter.start("ravi", "ip0")


def test_a_good_login_forgets_only_its_own_failures() -> None:
    limiter = LoginLimiter(clock=lambda: 1.0)
    for ip in ("own", "own", "stranger"):
        limiter.start("asha", ip)
    limiter.succeeded("asha", "own")
    assert len(limiter._attempts["asha"]) == 1
    assert ("asha", "own") not in limiter._attempts
    assert len(limiter._attempts["asha", "stranger"]) == 1


# --- Limits by IP address ---

SECRET = "a made-up proxy secret"


@pytest.fixture
def proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "proxy_secret", SecretStr(SECRET))


def via_proxy(ip: str, secret: str = SECRET) -> dict[str, str]:
    return {"x-real-ip": ip, "x-proxy-secret": secret}


def test_a_stranger_cannot_lock_the_user_out(client: TestClient, proxy: None) -> None:
    signup(client)
    client.headers.update(via_proxy("203.0.113.9"))
    for _ in range(5):
        assert login(client, password="wrong password").status_code == 401
    assert code(login(client, password="wrong password")) == "TOO_MANY_LOGINS"

    client.headers.update(via_proxy("198.51.100.7"))
    assert login(client).status_code == 200


def many_signups(client: TestClient, count: int, start: int = 0) -> list[int]:
    return [
        signup(client, username=f"user{n}", email=f"user{n}@example.com").status_code
        for n in range(start, start + count)
    ]


def test_five_signups_from_one_address(client: TestClient, proxy: None) -> None:
    client.headers.update(via_proxy("203.0.113.9"))
    assert many_signups(client, 4) == [201] * 4
    # These make no account, so they do not count.
    for _ in range(3):
        assert signup(client, username="user0").status_code == 409
    assert many_signups(client, 1, start=4) == [201]

    blocked = signup(client)
    assert (blocked.status_code, code(blocked)) == (429, "TOO_MANY_SIGNUPS")
    assert "try again later" in blocked.json()["error"]["message"]
    client.headers.update(via_proxy("198.51.100.7"))
    assert signup(client).status_code == 201


def test_signup_limit_ends_after_an_hour() -> None:
    now = [0.0]
    limiter = SignupLimiter(clock=lambda: now[0])
    assert [limiter.start("ip") for _ in range(6)] == [True] * 5 + [False]
    now[0] = 60 * 60
    assert limiter.start("ip")


def test_twenty_signup_attempts_from_one_address(client: TestClient) -> None:
    signup(client)
    # Nobody can go through a long list of emails to see who has an account.
    statuses = [signup(client, username=f"user{n}").status_code for n in range(20)]
    assert statuses == [409] * 19 + [429]


@pytest.mark.parametrize("secret", ["", "wrong"])
@pytest.mark.parametrize("configured", ["", SECRET])
def test_a_faked_address_does_not_help(
    client: TestClient, monkeypatch, configured: str, secret: str
) -> None:
    monkeypatch.setattr(get_settings(), "proxy_secret", SecretStr(configured))
    statuses = []
    for n in range(6):
        fake = f"203.0.113.{n}"
        client.headers.update(via_proxy(fake, secret) | {"x-forwarded-for": fake})
        statuses += many_signups(client, 1, start=n)
    assert statuses == [201] * 5 + [429]


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("203.0.113.9", "203.0.113.9"),
        ("::ffff:203.0.113.9", "203.0.113.9"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("not an address", "10.0.0.1"),
        ("", "10.0.0.1"),
    ],
)
def test_reading_the_address(proxy: None, header: str, expected: str) -> None:
    assert read_address(via_proxy(header)) == expected


def test_strange_letters_in_the_secret_are_only_wrong(proxy: None) -> None:
    assert read_address(via_proxy("203.0.113.9", "\xe9")) == "10.0.0.1"


def read_address(headers: dict[str, str]) -> str:
    raw = [(key.encode(), value.encode("latin-1")) for key, value in headers.items()]
    scope = {"type": "http", "headers": raw, "client": ("10.0.0.1", 1234)}
    return client_ip(Request(scope))


# --- Staying logged in ---


def token(**changes: object) -> str:
    claims = {"sub": str(uuid4()), "ver": 0, "exp": datetime.now(UTC) + timedelta(days=1)}
    secret = changes.pop("secret", get_settings().jwt_secret.get_secret_value())
    algorithm = changes.pop("algorithm", "HS256")
    claims = {k: v for k, v in (claims | changes).items() if v is not None}
    return jwt.encode(claims, secret, algorithm=algorithm)


def me_with(client: TestClient, value: str):
    client.cookies.clear()
    return client.get("/api/auth/me", headers={"Cookie": f"{COOKIE_NAME}={value}"})


def test_logout(client: TestClient) -> None:
    signup(client)
    assert client.post("/api/auth/logout").status_code == 204
    response = client.get("/api/auth/me")
    assert (response.status_code, code(response)) == (401, "NOT_LOGGED_IN")
    assert client.post("/api/auth/logout").status_code == 204


def test_bad_tokens_are_refused(client: TestClient) -> None:
    user_id = signup(client).json()["id"]
    assert me_with(client, token(sub=user_id)).status_code == 200

    for bad in (
        "nonsense",
        token(sub=user_id, exp=datetime.now(UTC) - timedelta(seconds=1)),
        token(sub=user_id, secret="another secret with more than 32 characters"),
        token(sub=user_id, secret="", algorithm="none"),
        token(sub=user_id, exp=None),
        token(sub=user_id, ver=None),
        token(sub="not-a-uuid"),
        token(),  # a user who does not exist
    ):
        assert me_with(client, bad).status_code == 401


def test_new_token_version_ends_old_logins(client: TestClient, db: Session) -> None:
    signup(client)
    db.scalars(select(User)).one().token_version += 1
    db.commit()
    assert client.get("/api/auth/me").status_code == 401
    assert login(client).status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_app_needs_a_long_jwt_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "jwt_secret", SecretStr("short"))
    with pytest.raises(RuntimeError, match="JWT_SECRET"), TestClient(app):
        pass


# --- Origin and errors ---


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example", "null", "http://localhost:5173.evil.example", None],
)
def test_other_websites_cannot_change_data(client: TestClient, origin: str | None) -> None:
    if origin is None:
        del client.headers["origin"]
    else:
        client.headers["origin"] = origin
    response = signup(client)
    assert (response.status_code, code(response)) == (403, "WRONG_ORIGIN")
    assert client.get("/api/health").status_code == 200


def test_built_in_errors_use_our_format(client: TestClient) -> None:
    assert code(client.get("/api/nothing")) == "NOT_FOUND"
    assert code(client.get("/api/auth/login")) == "METHOD_NOT_ALLOWED"
    assert code(client.post("/api/auth/login", content="{")) == "INVALID_INPUT"


def test_a_crash_shows_and_logs_no_private_data(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    private = "PRIVATE ROW"  # a variable: the log does show lines of code

    def broken():
        raise RuntimeError(private)

    app.dependency_overrides[get_db] = broken
    caplog.set_level(logging.DEBUG)
    response = login(client)

    assert (response.status_code, code(response)) == (500, "SERVER_ERROR")
    assert "Unexpected RuntimeError" in caplog.text
    assert "in broken" in caplog.text
    assert private not in caplog.text + response.text


# --- Production ---


@pytest.mark.parametrize(
    "origins", ["", "http://localhost:5173", "https://preplens.example,http://localhost:5173"]
)
def test_production_does_not_start_with_an_open_origin(monkeypatch, origins: str) -> None:
    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.setattr(get_settings(), "allowed_origins", origins)
    with pytest.raises(RuntimeError, match="ALLOWED_ORIGINS"), TestClient(app):
        pass
    monkeypatch.setattr(get_settings(), "allowed_origins", "https://preplens.example")
    with TestClient(app):
        pass


def test_api_docs_are_closed_in_production() -> None:
    for app_env, status in (("production", 404), ("development", 200)):
        docs = TestClient(FastAPI(**docs_urls(app_env)))
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert docs.get(path).status_code == status


def test_every_reply_has_security_headers(client: TestClient) -> None:
    wrong_origin = client.post("/api/auth/logout", headers={"Origin": "https://evil.example"})
    for response in (client.get("/api/health"), client.get("/api/auth/me"), wrong_origin):
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
