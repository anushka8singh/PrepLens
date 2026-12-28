"""Save every LLM request in llm_usage, for limits and debugging."""

import logging
from uuid import UUID

from sqlalchemy.exc import DBAPIError

from app.core.database import new_session
from app.llm.client import LLMCall, LLMClient, get_llm_client
from app.models import LLMUsage

logger = logging.getLogger(__name__)


def llm_for_user(user_id: UUID, interview_id: UUID | None = None) -> LLMClient:
    """The LLM client to use for a user's work. It never stores any text."""

    def save(call: LLMCall) -> None:
        try:
            with new_session() as db:
                db.add(LLMUsage(user_id=user_id, interview_id=interview_id, **call._asdict()))
                db.commit()
        except DBAPIError as error:
            # For example, the account was deleted meanwhile. Do not lose the answer.
            logger.warning("LLM usage was not saved: %s", type(error).__name__)

    return get_llm_client(on_call=save)
