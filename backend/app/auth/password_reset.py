"""Password reset with a one-time link.

The database has only the hash of the token, so nobody who can read it, for
example in a backup, can make a working link.
"""

import logging
import secrets
from datetime import UTC, datetime, timedelta
from hashlib import sha256

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import new_session
from app.core.email import EmailError, send_email
from app.core.security import hash_password
from app.models import PasswordReset, User

logger = logging.getLogger(__name__)

LINK_LIFETIME = timedelta(minutes=30)

_TEXT = """Hello {username},

Someone asked for a new password for your PrepLens account.
Open this link to set one. It works once, for {minutes} minutes:

{link}

Your username is {username}.
If this was not you, ignore this email. Your password stays the same.
"""


def send_reset_link(email: str) -> None:
    """Runs after the reply, so its time does not show if the account exists."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    with new_session() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            return
        db.execute(
            delete(PasswordReset).where(
                PasswordReset.user_id == user.id, PasswordReset.expires_at <= now
            )
        )
        # Earlier links stay valid. Otherwise a stranger could keep breaking them.
        db.add(
            PasswordReset(
                user_id=user.id, token_hash=_hash(token), expires_at=now + LINK_LIFETIME
            )
        )
        db.commit()
        username = user.username

    # A browser never sends the part after # to a server, so the token is in no log.
    link = f"{get_settings().app_url.rstrip('/')}/reset-password#token={token}"
    minutes = int(LINK_LIFETIME.total_seconds() // 60)
    text = _TEXT.format(username=username, link=link, minutes=minutes)
    try:
        send_email(email, "Set a new PrepLens password", text)
    except EmailError as error:
        logger.error("A password reset email was not sent: %s", error)


def reset_password(db: Session, token: str, password: str) -> User | None:
    """Use the token and change the password. None if the token does not work."""
    now = datetime.now(UTC)
    # Lock the user first, so two links used at the same moment wait for each other.
    user = db.scalar(
        select(User)
        .join(PasswordReset, PasswordReset.user_id == User.id)
        .where(PasswordReset.token_hash == _hash(token))
        .with_for_update(of=User)
    )
    if user is None:
        return None
    used = db.execute(
        update(PasswordReset)
        .where(
            PasswordReset.user_id == user.id,
            PasswordReset.token_hash == _hash(token),
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > now,
        )
        .values(used_at=now)
    )
    if used.rowcount == 0:
        db.rollback()
        return None

    user.password_hash = hash_password(password)
    user.token_version = User.token_version + 1
    # The other open links of this user must not change the password again.
    db.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
        .values(used_at=now)
    )
    db.commit()
    return user


def _hash(token: str) -> str:
    # The token is long and random, so a fast hash is safe here.
    return sha256(token.encode(errors="replace")).hexdigest()
