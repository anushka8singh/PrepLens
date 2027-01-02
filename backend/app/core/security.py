"""Password hashing, login tokens and the Origin check."""

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import NamedTuple
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.errors import error_response

TOKEN_LIFETIME = timedelta(days=7)
MIN_SECRET_LENGTH = 32
_ALGORITHM = "HS256"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Pass None for an unknown user. That takes just as long as a wrong password,
    so the response time does not show which usernames exist."""
    try:
        _hasher.verify(password_hash or _unused_hash(), password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


@lru_cache
def _unused_hash() -> str:
    return _hasher.hash("nobody has this password")


class TokenData(NamedTuple):
    user_id: UUID
    token_version: int


def jwt_secret() -> str:
    secret = get_settings().jwt_secret.get_secret_value()
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"JWT_SECRET must have at least {MIN_SECRET_LENGTH} characters. "
            "Make one and add it to .env (see README.md)."
        )
    return secret


def create_token(user_id: UUID, token_version: int) -> str:
    claims = {
        "sub": str(user_id),
        "ver": token_version,
        "exp": datetime.now(UTC) + TOKEN_LIFETIME,
    }
    return jwt.encode(claims, jwt_secret(), algorithm=_ALGORITHM)


def read_token(token: str) -> TokenData | None:
    """None if the token is expired, changed or not ours."""
    try:
        claims = jwt.decode(
            token,
            jwt_secret(),
            algorithms=[_ALGORITHM],
            options={"require": ["sub", "ver", "exp"]},
        )
        return TokenData(UUID(claims["sub"]), claims["ver"])
    except (jwt.InvalidTokenError, ValueError):
        return None


class AddSecurityHeaders:
    """The API sends private JSON: no browser should store it, guess its type or
    show it inside another website."""

    _HEADERS = {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
    }

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def add(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(self._HEADERS)
            await send(message)

        await self.app(scope, receive, add)


def check_production_origins() -> None:
    """In production, a forgotten setting must not let localhost change data."""
    settings = get_settings()
    if settings.app_env == "production" and not all(
        origin.startswith("https://") for origin in settings.allowed_origin_list
    ):
        raise RuntimeError(
            "ALLOWED_ORIGINS must be the https address of the website in production."
        )


class CheckOrigin:
    """Stop other websites from changing data with a logged-in user's cookie.

    Browsers always send Origin with these requests, so a missing one is refused.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in _SAFE_METHODS:
            origin = Headers(scope=scope).get("origin")
            if origin not in get_settings().allowed_origin_list:
                response = error_response(
                    403, "WRONG_ORIGIN", "This request came from an unknown website."
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
