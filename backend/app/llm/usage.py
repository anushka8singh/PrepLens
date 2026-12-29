"""Save every LLM request in llm_usage, for limits and debugging."""

import logging
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import DBAPIError

from app.core.database import new_session
from app.llm.client import LLMCall, LLMClient, get_llm_client
from app.models import LLMUsage

logger = logging.getLogger(__name__)


def save_usage(
    user_id: UUID, interview_id: UUID | None = None, repo_id: UUID | None = None
) -> Callable[[LLMCall], None]:
    """What to do with every request made for this user. It never stores any text."""

    def save(call: LLMCall) -> None:
        try:
            with new_session() as db:
                db.add(
                    LLMUsage(
                        user_id=user_id,
                        interview_id=interview_id,
                        repo_id=repo_id,
                        **call._asdict(),
                    )
                )
                db.commit()
        except DBAPIError as error:
            # For example, the account was deleted meanwhile. Do not lose the answer.
            logger.warning("LLM usage was not saved: %s", type(error).__name__)

    return save


def llm_for_user(
    user_id: UUID, interview_id: UUID | None = None, repo_id: UUID | None = None
) -> LLMClient:
    """The LLM client to use for a user's work."""
    return get_llm_client(on_call=save_usage(user_id, interview_id, repo_id))
