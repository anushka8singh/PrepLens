from typing import Annotated

from fastapi import Cookie, Depends

from app.core.database import DbSession
from app.core.errors import AppError
from app.core.security import read_token
from app.models import User

COOKIE_NAME = "preplens_login"


def get_current_user(
    db: DbSession, token: Annotated[str | None, Cookie(alias=COOKIE_NAME)] = None
) -> User:
    data = read_token(token) if token else None
    user = db.get(User, data.user_id) if data else None
    # token_version goes up after a password reset, which ends old logins.
    if user is None or user.token_version != data.token_version:
        raise AppError(401, "NOT_LOGGED_IN", "Please log in.")
    return user


# Use this as a parameter type in every endpoint that needs a login.
CurrentUser = Annotated[User, Depends(get_current_user)]
