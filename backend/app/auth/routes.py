import re

from fastapi import APIRouter, BackgroundTasks, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import COOKIE_NAME, CurrentUser
from app.auth.limiter import login_limiter, reset_limiter, signup_limiter
from app.auth.password_reset import reset_password, send_reset_link
from app.auth.schemas import (
    USERNAME_PATTERN,
    ForgotPasswordRequest,
    LoginRequest,
    ResetPasswordRequest,
    SignupRequest,
    UserResponse,
)
from app.core.client_ip import ClientIp
from app.core.config import get_settings
from app.core.database import DbSession
from app.core.email import is_email_set_up
from app.core.errors import AppError
from app.core.security import (
    TOKEN_LIFETIME,
    create_token,
    hash_password,
    verify_password,
)
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/signup", status_code=201, response_model=UserResponse)
def signup(
    data: SignupRequest, response: Response, db: DbSession, ip: ClientIp
) -> User:
    if not signup_limiter.start(ip):
        raise AppError(
            429,
            "TOO_MANY_SIGNUPS",
            "Too many new accounts from your network. Please try again later.",
        )
    user = User(
        username=data.username,
        email=data.email,
        password_hash=hash_password(data.password.get_secret_value()),
        token_version=0,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        signup_limiter.failed(ip)
        # The database decides, so two signups at the same moment cannot both win.
        if "uq_users_username" in str(error.orig):
            raise AppError(409, "USERNAME_TAKEN", "This username is taken.") from None
        raise AppError(
            409, "EMAIL_TAKEN", "An account with this email already exists."
        ) from None
    _set_login_cookie(response, user)
    return user


@router.post("/login", response_model=UserResponse)
def login(data: LoginRequest, response: Response, db: DbSession, ip: ClientIp) -> User:
    username = data.username.strip().lower()
    if not login_limiter.start(username, ip):
        minutes = get_settings().login_window_minutes
        raise AppError(
            429,
            "TOO_MANY_LOGINS",
            f"Too many failed logins. Please try again in {minutes} minutes.",
        )

    user = None
    if re.fullmatch(USERNAME_PATTERN, username):
        user = db.scalar(select(User).where(User.username == username))
    password = data.password.get_secret_value()
    if not verify_password(password, user.password_hash if user else None):
        raise AppError(401, "WRONG_LOGIN", "Username or password is incorrect.")

    login_limiter.succeeded(username, ip)
    _set_login_cookie(response, user)
    return user


@router.post("/logout", status_code=204)
def logout(response: Response) -> None:
    """Works without a login too, so an expired cookie can always be removed."""
    response.delete_cookie(COOKIE_NAME, **_cookie_options())


@router.get("/me", response_model=UserResponse)
def me(user: CurrentUser) -> User:
    return user


@router.delete("/me", status_code=204)
def delete_account(user: CurrentUser, response: Response, db: DbSession) -> None:
    """Postgres deletes everything the user owns in the same step."""
    db.delete(user)
    db.commit()
    response.delete_cookie(COOKIE_NAME, **_cookie_options())


@router.post("/forgot-password", status_code=202)
def forgot_password(
    data: ForgotPasswordRequest, ip: ClientIp, tasks: BackgroundTasks
) -> None:
    """Every reply is the same for an email with and without an account."""
    if not is_email_set_up():
        raise AppError(
            503, "EMAIL_NOT_SET_UP", "We cannot send emails right now. Please try again later."
        )
    if not reset_limiter.start(data.email, ip):
        raise AppError(
            429, "TOO_MANY_RESETS", "Too many reset emails. Please try again later."
        )
    tasks.add_task(send_reset_link, data.email)


@router.post("/reset-password", status_code=204)
def set_new_password(data: ResetPasswordRequest, db: DbSession, ip: ClientIp) -> None:
    user = reset_password(
        db, data.token.get_secret_value(), data.password.get_secret_value()
    )
    if user is None:
        raise AppError(
            400,
            "RESET_LINK_INVALID",
            "This link does not work any more. Please ask for a new one.",
        )
    # Failed guesses from before must not block the login with the new password.
    login_limiter.succeeded(user.username, ip)


def _set_login_cookie(response: Response, user: User) -> None:
    response.set_cookie(
        COOKIE_NAME,
        create_token(user.id, user.token_version),
        max_age=int(TOKEN_LIFETIME.total_seconds()),
        **_cookie_options(),
    )


def _cookie_options() -> dict:
    return {
        "httponly": True,
        "samesite": "lax",
        "secure": get_settings().app_env == "production",
        "path": "/",
    }
